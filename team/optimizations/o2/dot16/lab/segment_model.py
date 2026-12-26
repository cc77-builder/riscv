"""Pack the immutable GS32 checkpoint using exact row tiles and a segment bound."""
from pathlib import Path
import struct
import numpy as np
from common import pin, require, save, sha
from forward import MODEL
from small_layout.model_layout import scale_fields
from small_layout.shared_model import HEADER

MAGIC=b"XSQRS001"
GS32="c156fdab422ec63dd1a819edbd51b67f53bba112ce089c89b0c011611abca599"
DENOM=4096
PREFIX=24*288+12*768


def original(raw,i):
    p,n,g=list(scale_fields())[i]
    return (np.frombuffer(raw,"i1",n*g*32,p-n*g*32).reshape(n,g,32),
            np.frombuffer(raw,"<f4",n*g,p).reshape(n,g))


def matrix(q,s,idx):
    return (q[idx]*s[idx,:,None].astype("f8")).reshape(-1,288)


def upward(norm):
    return np.nextafter(np.asarray(norm*(1+2**-36),"<f4"),np.float32(np.inf))


def exact_norm_check(vectors,radii,shift):
    """Independent integer proof for EVERY row, including the final partial panel.

    This checkpoint has scale multiples of 2^-37. With t on a 2^-12 grid,
    2^49 times each residual is an exactly represented integer. Calculate the
    sum of squares in Python integers and compare the serialized FP32 dyadic.
    """
    z=np.ldexp(vectors,shift)
    require(np.max(np.abs(z))<2**52 and np.all(z==np.rint(z)),"Inexact coordinate")
    for row,r in zip(z.astype("i8").tolist(),radii,strict=True):
        n,d=float(r).as_integer_ratio()
        require(n>0 and sum(x*x for x in row)*d*d <= (n<<shift)**2,"Underestimated radius")


def certificate(q,s,ids,ends,a):
    require(np.all((s>0)&(s<2**-8)) and np.all(np.ldexp(s.astype("f8"),37)%1==0),
            "Unexpected classifier grid")
    dense=int(ends[0])
    origin=matrix(q,s,[a])[0]
    # Pick the actual vocabulary row nearest to the mean of the distant half.
    # The reference order is decreasing distance from a. No tokens or outputs
    # are used to select the line. Ties use the smallest original token ID.
    far=ids[:dense//2]
    mean=sum((matrix(q,s,u).sum(0) for u in np.array_split(far,32)),np.zeros(288))/len(far)
    distance=np.empty(32000)
    for u in np.array_split(ids,64):
        distance[u]=np.linalg.norm(matrix(q,s,u)-mean,axis=1)
    b=int(distance.argmin())
    axis=matrix(q,s,[b])[0]-origin
    d2=float(np.sum(axis*axis))
    require(a!=b and d2>0,"Degenerate segment")
    panels=[];order=[];coeff=np.zeros(32000,"<u2");largest=0.
    first=0
    for end in ends:
        bank=ids[first:end]
        r=np.empty(len(bank),"<f4")
        for j in range(0,len(bank),256):
            ix=bank[j:j+256]
            w=matrix(q,s,ix)
            largest=max(largest,float(np.linalg.norm(w,axis=1).max()))
            u=w-origin
            if first==0:
                coeff[ix]=np.rint(DENOM*np.clip(np.sum(u*axis,axis=1)/d2,0.,1.))
            u-=axis*(coeff[ix,None].astype("f8")/DENOM)
            r[j:j+len(ix)]=upward(np.linalg.norm(u,axis=1))
        perm=np.argsort(-r,kind="stable")
        order.append(bank[perm])
        panels.append(r[perm[::288]])
        first=int(end)
    return np.concatenate(order),np.concatenate(panels),b,float(upward(largest)),coeff


def verify(raw,blob,coeff):
    magic,*h=HEADER.unpack_from(blob)
    require(magic==MAGIC and h[16]==len(blob) and h[17]+4*h[18]==len(blob),"Size")
    dense=h[6]
    ids=np.frombuffer(blob,"<u2",32000,h[13])
    inverse=np.frombuffer(blob,"<u2",32000,h[14])
    ends=np.r_[dense,np.frombuffer(blob,"<u4",h[7],h[15])].astype("i4")
    require(np.array_equal(ids[inverse],np.arange(32000)) and ends[-1]==32000,"Tied embedding")
    require(blob[h[8]:h[8]+14976]==raw[:14976],"RMS")
    for cols,ix,qo,so in [(288,[*range(1,31),*range(37,43)],h[9],h[11]),
                          (768,range(31,37),h[10],h[12])]:
        for i in ix:
            q,s=original(raw,i)
            n,g=s.shape
            w=np.frombuffer(blob,"i1",q.size,qo).reshape(-1,g,8,32).transpose(0,2,1,3)
            scales=np.frombuffer(blob,"<u4",s.size,so).reshape(-1,g,8).transpose(0,2,1)
            require(cols==g*32 and np.array_equal(w.reshape(q.shape),q) and
                    np.array_equal(scales.reshape(s.shape),s.view("<u4")),f"Matrix {i}")
            qo+=q.nbytes;so+=s.nbytes
        if cols==288:
            require(qo==h[9]+PREFIX*288 and so==h[11]+PREFIX*36,"Hidden size")
            cq,cs=qo,so
        else:
            require(qo==h[11] and so==h[13],"W2")
    q,s=original(raw,0)
    weights=np.frombuffer(blob,"i1",(dense+h[7]*8)*288,cq).reshape(-1,9,8,32)
    require(cq+weights.nbytes==h[10] and cs+s.nbytes==h[12],"Classifier")
    scales=np.frombuffer(blob,"<u4",s.size,cs).reshape(-1,9,8).transpose(0,2,1).reshape(s.shape)
    require(np.array_equal(scales[inverse],s.view("<u4")),"Classifier scales")
    radii=np.frombuffer(blob,"<f4",h[18],h[17])
    largest=struct.unpack("<f",struct.pack("<I",h[20]))[0]
    a,b=matrix(q,s,[h[19],h[21]])
    first=at=0
    for bank,end in enumerate(ends):
        prior=float("inf")
        for j in range(first,end,288):
            ix=ids[j:min(j+288,end)]
            tiles=np.arange(j//8,(j+len(ix))//8) if not bank else np.full(len(ix)//8,dense//8+bank-1)
            require(np.array_equal(weights[tiles].transpose(0,2,1,3).reshape(-1,9,32),q[ix]),"Classifier q")
            require(radii[at]<=prior and np.all(coeff[ix]<=(0 if bank else DENOM)),"Invalid suffix")
            w=matrix(q,s,ix)
            exact_norm_check(w,[largest]*len(ix),37)
            exact_norm_check(w-a-(b-a)*(coeff[ix,None]/DENOM),[radii[at]]*len(ix),49)
            prior=float(radii[at]);at+=1
        first=int(end)
    require(at==len(radii),"Unused table entry")
    return dict(matrices=43,certified_rows=32000,certified_lengths=32000,panels=at)


def pack(root,weights,out):
    raw=pin(weights,GS32).read_bytes()
    old=pin(root/"delivery/model.bin",MODEL).read_bytes()
    magic,*h=HEADER.unpack_from(old)
    require(magic==b"XSQRB001" and h[6:8]==[15104,3],"Base model")
    dense=h[6]
    ids=np.frombuffer(old,"<u2",32000,h[13])
    ends=np.frombuffer(old,"<u4",h[7],h[15])
    q,s=original(raw,0)
    order,radii,b,largest,coeff=certificate(q,s,ids,[dense,*ends],h[19])
    inv=np.empty_like(order);inv[order]=np.arange(32000)
    def trim(offset,stride):
        # The 24 square matrices already have complete tiles. Drop 96 zeros
        # from each padded W1/W3, retaining 96 complete 8-row tiles per matrix.
        x=offset+24*288*stride
        return old[offset:x]+b"".join(old[j:j+768*stride] for j in range(x,x+12*864*stride,864*stride))
    templates=old[h[9]+(60*288+dense)*288:h[10]]
    dense_q=q[order[:dense]].reshape(-1,8,9,32).transpose(0,2,1,3).tobytes()
    new_s=s[order].reshape(-1,8,9).transpose(0,2,1).tobytes()
    sections=[raw[:14976],trim(h[9],288)+dense_q+templates,old[h[10]:h[11]],
              trim(h[11],36)+new_s,old[h[12]:h[13]],order.tobytes(),inv.tobytes(),ends.tobytes(),radii.tobytes()]
    blob=bytearray(128);offsets=[]
    for section in sections:
        blob.extend(bytes((-len(blob))%64));offsets.append(len(blob));blob.extend(section)
    fields=[*h[:8],*offsets[:8],len(blob),offsets[8],len(radii),h[19],
            struct.unpack("<I",struct.pack("<f",largest))[0],b]
    blob[:128]=HEADER.pack(MAGIC,*fields,*([0]*(30-len(fields))))
    require(len(old)-len(blob)==12*96*(288+36),"Unexplained size change")
    proof=verify(raw,blob,coeff)
    (out/"model.bin").write_bytes(blob)
    (out/"coeff.bin").write_bytes(coeff.tobytes()) # independent offline witness only
    meta=dict(gs32=GS32,previous=MODEL,model=sha(blob),coeff=sha(coeff.tobytes()),anchors=[h[19],b],
              bytes=len(blob),saved=len(old)-len(blob),proof=proof)
    save(out/"packing.json",meta)
    return meta
