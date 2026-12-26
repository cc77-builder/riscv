"""Small, offline-only search for a worthwhile improvement over the segment bound.
Not a deployed certificate. All transforms and radii are estimated in binary64.
"""
import argparse
from pathlib import Path
import struct
import numpy as np
from common import GOLD, pin, require, save
from segment_model import GS32, HEADER, MAGIC, matrix, original, upward

PACKED="9571ad7f78f01b35f9ba175d84b2ee4c1f9bb7b8295ea781c80a3f1ab341b48c"


def probe(root):
    raw=pin(root/"bos-03/weights.bin",GS32).read_bytes()
    model=pin(root/"segment-01/model.bin",PACKED).read_bytes()
    gold=pin(root/"screen/gold.bin",GOLD).read_bytes()
    magic,*h=HEADER.unpack_from(model)
    require(magic==MAGIC and h[6]==15104,"Expected classifier")
    q,s=original(raw,0)
    dense=np.frombuffer(model,"<u2",h[6],h[13]).astype(int)
    ends=h[19],h[21]
    anchors=matrix(q,s,list(ends))
    gamma=np.abs(np.frombuffer(raw,"<f4",288,12*288*4).astype("f8"))
    limit=struct.unpack("<f",struct.pack("<I",h[20]))[0]
    x=[];scores=[];at=0
    for pos in (0,0,1,1,2):
        scales=np.frombuffer(gold,"<f4",9,at+9888).astype("f8")
        x.append(np.frombuffer(gold,"i1",288,at+9600)*np.repeat(scales,32))
        scores.append(np.frombuffer(gold,"<f4",32000,at+14244))
        at+=156092+pos*13848
    require(at==len(gold),"Trailing data")
    w=matrix(q,s,dense)
    x=np.stack(x)
    scores=np.stack(scores)
    norm=lambda z:np.linalg.norm(z,axis=-1)
    top=scores[:,ends].max(axis=1).astype("f8")
    margin=(1+limit*norm(x))*2**-14

    def residual(v,a):
        axis=a[1]-a[0]
        diff=v-a[0]
        coeff=np.rint(4096*np.clip((diff@axis)/(axis@axis),0,1))/4096
        diff-=coeff[:,None]*axis
        return diff

    def screen(r,query):
        radius=upward(norm(r))
        order=np.argsort(-radius,kind="stable")
        lengths=norm(query)
        visited=np.zeros(len(x),int)
        best=top.copy()
        for first in range(0,len(dense),288):
            block=order[first:first+288]
            bound=top+radius[block[0]]*lengths+margin
            lo=scores[:,dense[block]].max(axis=1)
            require((lo<=bound).all(),"Observed underbound")
            take=bound>=best
            best=np.where(take,np.maximum(best,lo),best)
            visited+=take*len(block)
        require((best==scores.max(axis=1)).all(),"Unexpected winner outside dense set")
        return dict(rows=visited.tolist(),total=int(visited.sum()))

    baseline=residual(w,anchors)
    results={"segment":screen(baseline,x)}
    scale=np.sqrt(gamma)
    results["sqrt_rms"]=screen(residual(w*scale,anchors*scale),x/scale)
    values,basis=np.linalg.eigh(baseline.T@baseline)
    require(values.min()>0,"Singular residual covariance")
    for exponent in (0.125,0.25,0.375,0.5):
        scale=(values/values.mean())**(-exponent)
        results["covariance_"+str(exponent)]=screen(
            residual((w@basis)*scale,(anchors@basis)*scale),(x@basis)/scale)
    require(results["segment"]["total"]==38592,"Initial panel count")
    return dict(scope="OFFLINE_DENSE_ROWS_ONLY",inputs=dict(weights=GS32,packed=PACKED,oracle=GOLD),
                anchors=ends,dense=len(w),block=288,probes=len(x),results=results)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    require(not a.out.exists(),"New result required")
    save(a.out,probe(a.root))
