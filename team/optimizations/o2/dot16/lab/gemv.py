"""One program with independently checked real K=288 and K=768 matrix-vector calls."""
import argparse
from pathlib import Path
import numpy as np
from common import HERE, digest, fixture, link, pin, qualify, require
from forward import GOLD
from small_layout.model_layout import scale_fields
from kernels import one_kernel


def operands(root,out,k,weights):
    # Final layer W2 + its true activations, or 288 classifier rows + final xq.
    oracle = pin(root/"screen/gold.bin",GOLD).read_bytes()
    raw = pin(weights,"c156fdab422ec63dd1a819edbd51b67f53bba112ce089c89b0c011611abca599").read_bytes()
    groups = k//32
    start = 9600 if k==288 else 9600+288+36
    x = np.frombuffer(oracle,"i1",k,start).reshape(groups,32)
    xs = np.frombuffer(oracle,"<f4",groups,start+k)
    p,n,g = list(scale_fields())[0 if k==288 else 36]
    require(groups==g, "Wrong shape")
    q = np.frombuffer(raw,"i1",288*k,p-n*k).reshape(288,g,32)
    ws = np.frombuffer(raw,"<f4",288*g,p).reshape(288,g)
    dot = (q.astype("i4")*x).sum(axis=2,dtype="i4")
    y = np.zeros(288,"<f4")
    for j in range(g):
        y += dot[:,j].astype("<f4") * ws[:,j] * xs[j]
    if k==288:
        require(y.tobytes()==oracle[14244:14244+1152],"Classifier reference")
    else:
        require(y.tobytes()==oracle[1152:2304],"W2 reference")
    slots = np.zeros((8,4),"<i4")
    slots[:,0] = dot[-8:,-1]
    files={}
    for key,array in dict(w=q.reshape(36,8,g,32).transpose(0,2,1,3), x=x, ws=ws, xs=xs,
                          tiled=ws.reshape(36,8,g).transpose(0,2,1), gold=y, dots=slots).items():
        name = key+str(k)
        files[name]=out/(name+".bin")
        files[name].write_bytes(array.tobytes())
    return files


def build(root,out,variants,weights):
    out.mkdir()
    packed = root/"base/source/packed.S"
    source = packed.read_text()
    lines = ['.option norvc','.option norelax','.text']
    fields = {}
    declarations = []
    entries = []
    cases = {}
    ids = {}
    for k in (288,768):
        data = operands(root,out,k,weights)
        fields.update(data)
        for key in data:
            typ="int8_t" if key in (f"w{k}",f"x{k}") else "float"
            declarations.append(f"extern const {typ} {key}[];")
        for tag,name in [("ta","q288_tail_vdot" if k==288 else "q768_ta"),
                         ("fr","q288_fused_rvv4" if k==288 else "q768_fr"),
                         ("nq",f"q{k}_dot16_whole8_narrow"),("pq",f"q{k}_paired16_rvv"),
                         ("packed",f"q{k}_dot16_whole8_narrow_packed_ws"),
                         ("rvv",f"q{k}_paired16_rvv_packed_ws")]+[(v,f"lab_{v}_{k}") for v in variants]:
            if tag in variants:
                lines.append(one_kernel(source,k,name,tag))
            names = ("w","x","ws" if tag in ("ta","fr","nq","pq") else "tiled","xs","gold","dots")
            declarations.append(f"extern void {name}(struct args *);")
            entries.append("    {"+name+","+ ",".join(t+str(k) for t in names) + f",{k}"+"},")
            ids[len(cases)]=k
            cases[f"{tag}{k}"]=(len(cases),1)
    lines.append('.section .note.GNU-stack,"",@progbits')
    (out/"variant.S").write_text("\n".join(lines)+"\n")
    (out/"methods.h").write_text("\n".join(declarations)+"""
struct trial { kernel fn; const int8_t *w,*x; const float *ws,*xs,*gold,*dots; unsigned k; };
static const struct trial methods[]={
"""+"\n".join(entries)+"\n};\n")
    fixture(out,fields)
    obj = root/"base/objects"
    inputs=[HERE/"gemv.c",out/"fixture.S",out/"variant.S",obj/"fused.o",obj/"w2.o",
            root/"base/dot16.o",root/"base/w2_np.o",root/"base/paired16.o",obj/"packed.o"]
    nm=link(root,out,inputs,["-I"+str(out)])
    def check(m,rows):
        r,=rows
        require(r[:4]==(m,0,0,0) and r[5]>0 and r[6:]==(ids[m],288,8,7,1,1280),r)
    meta=dict(labels=variants,inputs={p.name:digest(p) for p in inputs},
              arrays={s:digest(p) for s,p in fields.items()})
    if set(variants)&{"segbyte","seg64","shift8"}:
        from one_read_audit import inspect
        meta["access"]=inspect((out/"guest.bin").read_bytes(),nm)
    qualify(root,out,nm,cases,"gemv",meta,check,
            [("corrupt_y","packed288","gold288",1151,3),("corrupt_high","ta768","dots768",127,4)])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    ap.add_argument("variants",nargs="*",default=["hint1","hint2","hint4","hint7","both4","load4"])
    ap.add_argument("--weights",type=Path,help="GS32 weights.bin from forward.py")
    a=ap.parse_args()
    build(a.root.resolve(),a.out.resolve(),a.variants,a.weights or a.root/"bos-02/weights.bin")
