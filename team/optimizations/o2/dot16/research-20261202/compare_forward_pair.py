"""Compare terminal full-forward measurements for the same stimulus on one core."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from restore_nq import HASHES
from study_emu import selected_uart
from summarize_reuse import first_forward_timestamps, reference_retirements


def read(path):
    return json.loads(path.read_text())


def measure(path):
    run=path/"run"
    if not (run/"result.json").is_file():
        raise SystemExit(f"Awaiting {run/'result.json'}")
    result,stim=read(run/"result.json"),read(path/"stimulus.json")
    build=Path(stim["build"])
    manifest=read(build/"build-result.json")
    reference=Path(stim["reference"])
    ref=read(reference)
    core=stim.get("hardware","f149")
    raw=(run/"stdout.log").read_bytes()
    logs=re.sub(r"\x1b\[[\d;]*m","",raw.decode()).splitlines()
    markers=[l for l in logs if l.startswith("CONSUMER_")]
    pos=result.get("first_position",0)
    first=result.get("first_token",1)
    if (result["status"]!="PASS" or result["exit_code"]!=0 or result["hardware_sha256"]!=HASHES[core] or
        result["flash_sha256"]!=HASHES["boot.bin"] or result["reference_sha256"]!=HASHES["reference.so"] or
        ref["status"]!="PASS" or ref["negative"] or not all(ref["checks"].values()) or
        (ref["method"],ref["tokens"])!=(result["method"],result["tokens"]) or
        sha256(raw).hexdigest()!=result["stdout_sha256"] or markers!=result["transcript"] or len(markers)!=3 or
        markers[0]!=f"CONSUMER_BEGIN token={first} position={pos}" or markers[-1]!="CONSUMER_PASS bytes=3691424 flags=1" or
        not any("Difftest enabled" in l for l in logs) or
        sum(f"HIT GOOD TRAP at pc = {manifest['trap']}" in l for l in logs)!=1 or
        "--seed=1" not in result["argv"] or "--ram-size=128MB" not in result["argv"]):
        raise ValueError(f"Invalid full-state run: {path}")
    for name,tag in (("first-forward-w2np.elf","elf"),("first-forward-w2np.bin","common_bin")):
        if sha256((build/name).read_bytes()).hexdigest()!=manifest[tag]:
            raise ValueError(f"Changed common build artifact: {name}")
    selected=sha256(selected_uart(build,ref,stim.get("scalar_pack",False))).hexdigest()
    if selected!=stim["uart_image_sha256"] or selected!=result["image_sha256"]:
        raise ValueError("Target and independently validated guest selection differ")
    first_forward_timestamps(result)
    warm=result["warm"]
    if [w["position"] for w in warm]!=list(range(1,result["tokens"])) or any(w["flags"]!=1 for w in warm):
        raise ValueError("Warm state or ordering mismatch")
    cycles=[result["cycles"],*[w["cycles"] for w in warm]]
    inst=[result["instret"],*[w["instret"] for w in warm]]
    if inst!=reference_retirements(reference.parent,result["method"],result["tokens"],bool(manifest.get("reuse_tokens"))):
        raise ValueError("Hardware and reference per-window retirements differ")
    if pos and ref["checkpoint"]!=manifest["attention_state"]:
        raise ValueError("Reachable state identity differs")
    request=ref.get("prefix_request")
    if request!=result.get("prefix_request"):
        raise ValueError("Evaluated prefix or work charged to the timed request differs")
    decisions=ref.get("greedy",{}).get("decisions")
    if decisions!=result.get("greedy_decisions"):
        raise ValueError("Native greedy decisions differ from the qualified reference")
    certified=ref.get("greedy",{}).get("seed_certified")
    if certified!=result.get("seed_certified"):
        raise ValueError("Native seed certificate flags differ from the qualified reference")
    attention=result.get("attention")
    if attention:
        reference_counts=ref["attention_instructions"]
        if attention["instret"]!=[reference_counts[n] for n in ("scores","softmax","values")]:
            raise ValueError("Hardware and reference attention instruction counts differ")
    prep=sum(w["cycles"] for w in result.get("pack",[]))
    horizon=(request["prefix"]+[request["suffix"]]) if request else [(1,7,19)[i%3] for i in range(result["tokens"])]
    if pos:horizon=[first]
    identity=dict(elf=manifest["elf"],common_bin=manifest["common_bin"],hardware=core,
                  flash=HASHES["boot.bin"],reference=HASHES["reference.so"],start_position=pos,
                  input_tokens=horizon,final_state=ref["state_sha256"],
                  previous_state=ref.get("checkpoint",{}).get("previous_sha256"))
    if decisions:
        identity["greedy_winners"]=[(p["id"],p["score_bits"]) for p in decisions]
        identity["upstream_full_state"]=ref["greedy"]["upstream_full_state"]
    row=dict(method=hex(result["method"]),image_sha256=selected,cycles=cycles,matched_instret=inst,
             prepare_cycles=prep,forward_cycles=sum(cycles),including_preparation=prep+sum(cycles),
             attention=attention,prefix_request=request,greedy_decisions=decisions,stdout_sha256=result["stdout_sha256"])
    if certified is not None:row["seed_certified"]=certified
    return identity,row


def compare(baseline,candidate):
    identity,base=measure(baseline)
    other,trial=measure(candidate)
    if identity!=other:raise ValueError("Different program, core, initial position, input sequence or final state")
    if base["image_sha256"]==trial["image_sha256"]:raise ValueError("Expected two distinct software selections")
    metrics={}
    for name in ("forward_cycles","including_preparation"):
        before,after=base[name],trial[name]
        metrics[name]=dict(baseline=before,candidate=after,saved=before-after,percent_saved=100*(before-after)/before)
    return dict(status="PASS",identity=identity,baseline=base,candidate=trial,metrics=metrics)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline",type=Path)
    p.add_argument("candidate",type=Path)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    data=json.dumps(compare(a.baseline,a.candidate),indent=2)+"\n"
    if a.out:a.out.write_text(data)
    print(data,end="")
