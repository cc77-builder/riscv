"""Replay reached prompts by changing only fixture data in one qualified greedy ELF."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from greedy_bound.guest import FULL,BOUNDED,CERTIFIED,public_state
from reference_forward import symbols
from restore_nq import HASHES
from reuse_oracle import FROZEN,compile_upstream,check_frozen,read_record


def digest(data):
    return sha256(data).hexdigest()


def replay(root,out,base,names,slot,token,method,state,decision,corrupt=False):
    image=bytearray(base)
    off=lambda symbol:names[symbol]-names["_start"]
    first=off("fixture_gold")
    # The only writes to the common executable image are these data fields.
    # All four are beyond the last executable section, checked by the caller.
    image[first:first+len(state)]=state
    struct.pack_into("<i",image,off("token_ids"),token)
    struct.pack_into("<II",image,off("greedy_gold"),decision[0],decision[1]^int(corrupt))
    struct.pack_into("<III",image,off("target_control"),method,0,0)
    if digest(image[:slot])!=digest(base[:slot]):raise ValueError("Executable text changed")
    mode={FULL:"dense",BOUNDED:"bounded",CERTIFIED:"certified"}[method]
    if corrupt:mode+="-negative"
    prefix=f"{token}-{mode}"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        cwd=Path(tmp);target=cwd/"target.bin";target.write_bytes(image)
        plan=cwd/"dump-plan.txt"
        plan.write_text(f"report.bin {names['target_report']:x} 512\nstate.bin {names['target_guarded']:x} {len(state)+32}\n")
        argv=[root/"reference-tools/reference-runner",root/"inputs/reference.so",target,cwd,
              "builtin","20000000","90",plan,"1"]
        with (out/(prefix+".log")).open("wb") as log:
            proc=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT,timeout=100)
        run=json.loads((cwd/"reference-result.json").read_text())
        data=(cwd/"report.bin").read_bytes();report=struct.unpack("<64Q",data)
        guard=struct.pack("<QQ",*([0xb5e9c13f6a0742d8]*2))
        if ((cwd/"state.bin").read_bytes()!=guard+public_state(state)+guard or
            report[2]!=method or report[20]!=1 or report[40:42]!=decision):
            raise ValueError(f"Unmatched decision, flags or public state: {prefix}")
        if corrupt:
            if run["reason"]!="bad_trap" or (report[3],report[9])!=(97,0):raise ValueError("Missed negative")
        elif (proc.returncode!=0 or run["reason"]!="good_trap" or run["halt_pc"]!=names["full_success_trap"] or
              report[3]!=0 or report[8]!=len(state)):
            raise ValueError("Missing complete state acceptance")
        (out/(prefix+".report")).write_bytes(data)
        if method==CERTIFIED and (report[50] not in (0,1) or (report[50] and (report[40]!=token or report[42]))):
            raise ValueError("Invalid certificate route")
        trace={"seed_certified":report[50]} if method==CERTIFIED else {}
        return dict(mode=mode,id=report[40],score_bits=report[41],skipped=report[42],forward_instret=report[18]-report[17],**trace,
                    image_sha256=digest(image),public_sha256=digest(public_state(state)),trap=run["reason"])


def code_end(elf,names,mutable=("token_ids","greedy_gold","fixture_gold","target_control")):
    sections=subprocess.check_output(["riscv64-linux-gnu-objdump","-h",elf],text=True).splitlines()
    ends=[]
    for ix,line in enumerate(sections[:-1]):
        fields=line.split()
        if len(fields)>=7 and fields[0].isdigit() and "CODE" in sections[ix+1]:
            ends.append(int(fields[3],16)+int(fields[2],16))
    if not ends or min(names[k] for k in mutable)<max(ends):
        raise ValueError("Fixture patches must stay outside executable code")
    return max(ends)-names["_start"]


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("git_dir","root","survey","build","out"):ap.add_argument(name,type=Path)
    a=ap.parse_args()
    r,b,out=a.root.resolve(),a.build.resolve(),a.out.resolve();out.mkdir()
    survey=json.loads((a.survey/"result.json").read_text());rows=survey["records"]
    if survey["status"]!="PASS" or len({v["token"] for v in rows})!=16:raise ValueError("Failed survey")
    if digest((r/"inputs/reference.so").read_bytes())!=HASHES["reference.so"]:raise ValueError("Wrong reference")
    manifest=json.loads((b/"build-result.json").read_text());elf=b/"first-forward-w2np.elf"
    base=(b/"first-forward-w2np.bin").read_bytes();names=symbols(elf)
    if digest(elf.read_bytes())!=manifest["elf"] or digest(base)!=manifest["common_bin"]:raise ValueError("Build mismatch")
    slot=code_end(elf,names)
    checks={"token_ids":struct.pack("<iii",1,7,19),"target_control":struct.pack("<III",3,0,1),
            "greedy_gold":struct.pack("<II",manifest["greedy"]["oracle"][0]["id"],manifest["greedy"]["oracle"][0]["score_bits"])}
    for k,value in checks.items():
        off=names[k]-names["_start"]
        if base[off:off+len(value)]!=value:raise ValueError(f"Unexpected {k} fixture")
    first=names["fixture_gold"]-names["_start"]
    if digest(base[first:first+3691424])!=FROZEN["host-state-p0.bin"][1]:raise ValueError("Wrong full state")
    results=[]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        exe,pins=compile_upstream(a.git_dir,Path(tmp),HERE/"survey.c")
        with subprocess.Popen([exe,"--full",*[str(v["token"]) for v in rows]],stdout=subprocess.PIPE) as proc:
            for n in ("weights.bin","embedding.bin"):
                check_frozen(n,read_record(proc.stdout,FROZEN[n][0]),r/"seed/build-01/fixture")
            for v in rows:
                token=v["token"];state=read_record(proc.stdout,3691424)
                fixture=state[9600:9924]+state[24480:152480]
                if digest(fixture)!=v["fixture_sha256"]:raise ValueError("Independent state stream changed")
                candidate=v["winner"];bits=struct.unpack_from("<I",state,24480+4*candidate)[0];decision=(candidate,bits)
                pair=[replay(r,out,base,names,slot,token,m,state,decision) for m in (FULL,BOUNDED)]
                if pair[0]["skipped"] or pair[1]["skipped"]!=v["tiles_skipped"]:raise ValueError("Unexpected pruning decisions")
                results.append(dict(token=token,upstream_sha256=digest(state),dense=pair[0],bounded=pair[1]))
                mode=BOUNDED
                if CERTIFIED in manifest["greedy"]["methods"]:
                    mode=CERTIFIED
                    results[-1]["certified"]=replay(r,out,base,names,slot,token,mode,state,decision)
                if token==31999:negative=replay(r,out,base,names,slot,token,mode,state,decision,True)
            if proc.stdout.read(1) or proc.wait():raise ValueError("Incomplete host stream")
    result=dict(status="PASS",elf_sha256=manifest["elf"],text_prefix_sha256=digest(base[:slot]),source_sha256=pins,
                reference_sha256=HASHES["reference.so"],requests=results,negative=negative)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print([(v["token"],v["dense"]["forward_instret"],v["bounded"]["forward_instret"]) for v in results])


if __name__=="__main__":main()
