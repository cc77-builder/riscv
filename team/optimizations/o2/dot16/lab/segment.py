"""Build a separately named, data-only-trained segment candidate from the frozen consumer."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from common import HERE, SRC, CC, digest, require, save, pin
from segment_model import pack
from small_layout.final_build import prepare

LAYOUT=SRC/"small_layout"


def once(s,a,b):
    require(s.count(a)==1,("Ambiguous adaptation",a))
    return s.replace(a,b)


def shared_kernel():
    """Keep the 9 dot results + 9 activation scales live across a template panel."""
    shared=(LAYOUT/"shared_rows.S").read_text()
    start=shared.index(".Lshared_tile:")
    end=shared.index("  vse32.v v8, (a3)",start)
    lines=[]
    for j in range(9):
        lines.append(f"  flw ft{j}, {4*j}(a0)")
        lines.append(f"  flw {('ft9' if j==8 else 'fa'+str(j))}, {4*j}(a1)")
    lines+=[".Lshared_tile:","  vmv.v.i v8, 0"]
    for j in range(9):
        v="v"+str(10+j*2)
        lines+= [f"  vle32.v {v}, (a2)","  addi a2, a2, 32"]
    for j in range(9):
        v="v"+str(10+j*2)
        lines.append(f"  vfmul.vf {v}, {v}, ft{j}")
    for j in range(9):
        v="v"+str(10+j*2)
        lines.append(f"  vfmul.vf {v}, {v}, {('ft9' if j==8 else 'fa'+str(j))}")
    # Keep the FP32 additions in their original left-to-right order.
    lines.extend(f"  vfadd.vv v8, v8, v{10+j*2}" for j in range(9))
    return shared[:start]+"\n".join(lines)+"\n"+shared[end:]


def source(base,out,template_unroll):
    prepare(base,out)
    shutil.copyfile(HERE/"segment_route.inc",out/"packed_routes.inc")
    shutil.copyfile(HERE/"segment_query.inc",out/"segment_query.inc")
    s=(out/"shared_init.inc").read_text().split("int research_compact_init(")[0]
    s=once(s,"block*82944","block*288")
    s=once(s,"block*288*9","block*9")
    s=once(s,"block+=(m->rows+287)/288;","if (i<36) block+=m->rows;")
    s=once(s,"block!=172","block!=16128")
    (out/"shared_init.inc").write_text(s)
    s=(LAYOUT/"shared_consumer.inc").read_text()
    s=s[:s.index("struct shared_args {")]+s[s.index("static void shared_logits"):]
    for old,new in [
        ("float largest;","float largest;\n    unsigned other;"),
        ('"XSQRB001"','"XSQRS001"'),
        ('if (!bounded && memcmp(data,"XSQRD001",8))','if (!bounded)'),
        ("60*82944","16128*288"),("60*10368","16128*36"),
        ("bounded?21:17","22"),("groups,NULL,0,0};","groups,NULL,0,0,h[21]};"),
        ("h[19]>=32000 ||","h[19]>=32000 || h[21]>=32000 || h[21]==h[19] ||")]:
        s=once(s,old,new)
    (out/"shared_consumer.inc").write_text(s)
    s=(LAYOUT/"final_decode.inc").read_text()
    s=s[:s.index("static void final_top1")]+'#include "segment_query.inc"\n\n'+s[s.index("static int final_step"):]
    (out/"final_decode.inc").write_text(s.replace("XSQRB001","XSQRS001"))
    for p in ("final_api.inc","vdot_final.h"):
        (out/p).write_text(once((LAYOUT/p).read_text(),"XSQRB001","XSQRS001"))
    (out/"shared_rows.S").write_text(shared_kernel() if template_unroll else (LAYOUT/"shared_rows.S").read_text())


def library(root,out,template_unroll=True,stock=False):
    base=root/"base"
    source(base,out,template_unroll)
    if stock:
        from stock8 import adapt
        adapt(base,out)
    commands=json.loads((base/"commands.json").read_text())
    cmd=commands[0].copy()
    require(Path(cmd[-1])==base/"source/consumer.c" and Path(cmd[-2])==base/"consumer-core.o" and
            "-ffp-contract=off" in cmd,"Unsupported compile plan")
    cmd[-2:]=[str(out/"session-core.o"),str(out/"probe.c")]
    for inc in (SRC/"session_kv",LAYOUT,SRC/"greedy_bound"):
        cmd.insert(cmd.index("-c"),"-I"+str(inc))
    deps=list(map(Path,commands[1][6:]))
    require(deps and all(p.is_relative_to(base) for p in deps),"Unexpected build dependency")
    deps.extend(base/"objects"/n for n in ("attention_scores.o","attention_values.o","attention_softmax.o","decode.o","packed.o"))
    if stock:
        deps=[p for p in deps if p.name not in {"dot16.o","w2_np.o","paired16.o","packed.o"}]
    invocations=[cmd]
    for p in ("dense","shared_rows"):
        invocations.append([CC+"gcc","-march=rv64gcv","-mabi=lp64d","-c",out/(p+".S"),"-o",out/(p+".o")])
    obj=[out/"session-core.o",out/"dense.o",out/"shared_rows.o",*deps]
    invocations+=[
        [CC+"ld","-r","--gc-sections","-u","vdot_bind","-u","vdot_step",*obj,"-o",out/"vdot.o"],
        [CC+"objcopy","--strip-debug",out/"vdot.o"],
        [CC+"ar","rcsD",out/"libvdot.a",out/"vdot.o"]]
    save(out/"commands.json",[list(map(str,c)) for c in invocations])
    for cmd in invocations:
        subprocess.run(cmd,cwd=out,check=True)
    syms=subprocess.check_output([CC+"nm","-g",out/"libvdot.a"],text=True)
    require(all(" T "+key+"\n" in syms for key in ("vdot_bind","vdot_step","shared_dense_kernel"))
            and "session_gold" not in syms and "target_guarded" not in syms,"Public API or dead code")
    for key in ("packed_routes.inc","shared_init.inc","segment_query.inc","shared_consumer.inc","final_decode.inc"):
        require(str(out/key) in (out/"session-core.d").read_text(),"Wrong include: "+key)
    shutil.copyfile(root/"delivery/probe.ld",out/"probe.ld")
    files=[out/k for k in ("vdot_final.h","libvdot.a","model.bin","probe.ld")]
    return dict(template_unroll=template_unroll,objects={str(p):digest(p) for p in deps},
                files={p.name:dict(sha256=digest(p),bytes=p.stat().st_size) for p in files})


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","weights","out"):
        ap.add_argument(name,type=Path)
    ap.add_argument("--base-template",action="store_true")
    ap.add_argument("--stock8",action="store_true",help="Generate only the original competition ISA")
    a=ap.parse_args()
    out=a.out.resolve()
    out.mkdir()
    root=a.root.resolve()
    meta=pack(root,a.weights.resolve(),out)
    result=library(root,out,not a.base_template,a.stock8)
    if a.stock8:
        result["isa"]="dot8"
    save(out/"result.json",dict(**result,packing=meta))
    print(result["files"])
