"""Serialize the sorted tied classifier once, with inverse embedding IDs and panel bounds."""
from hashlib import sha256
import io
import struct
import numpy as np

from greedy_bound.anchor_tiles import build_bounds
from greedy_bound.certificate import unpack_model
from small_embedding.compact_model import header
from small_embedding.pack_raw import write_model

OUTER=struct.Struct("<8s14I")
MAGIC=b"XSANCH01"
ROWS=32000
PANEL=288
PANELS=(ROWS+PANEL-1)//PANEL


def encode(raw_file):
    raw=raw_file.read_bytes()
    q,s=unpack_model(raw)
    if not np.all((s==0)|((s>=2**-30)&(s<=2**10))):raise ValueError("Classifier scale envelope")
    anchor,dist,largest=build_bounds(q,s)
    ids=np.argsort(-dist,kind="stable").astype("<u2")
    inverse=np.empty(ROWS,dtype="<u2")
    inverse[ids]=np.arange(ROWS,dtype="<u2")
    radii=np.maximum.reduceat(dist[ids],np.arange(0,ROWS,PANEL))
    with io.BytesIO() as model:
        write_model(raw_file,model)
        inner=bytearray(model.getvalue())
    _,offsets,inner_size=header()
    first=172-PANELS
    w0=offsets[1]+first*82944;s0=offsets[3]+first*10368
    ordered_q=q[ids].reshape(-1,8,9,32).transpose(0,2,1,3)
    ordered_s=s[ids].reshape(-1,8,9).transpose(0,2,1)
    inner[w0:w0+q.nbytes]=ordered_q.tobytes()
    inner[s0:s0+s.nbytes]=ordered_s.tobytes()
    # Decode through the public original token ID to authenticate every tied row.
    out_q=np.frombuffer(inner,"i1",q.size,w0).reshape(-1,9,8,32).transpose(0,2,1,3).reshape(q.shape)
    out_s=np.frombuffer(inner,"<f4",s.size,s0).reshape(-1,9,8).transpose(0,2,1).reshape(s.shape)
    if (not np.array_equal(out_q[inverse],q) or not np.array_equal(out_s[inverse].view("<u4"),s.view("<u4")) or
        not np.array_equal(ids[inverse],np.arange(ROWS))):raise ValueError("Classifier or embedding permutation changed values")
    ids_at=OUTER.size+inner_size;inverse_at=ids_at+ids.nbytes;radii_at=inverse_at+inverse.nbytes
    size=radii_at+radii.nbytes
    meta=OUTER.pack(MAGIC,ROWS,288,32,PANEL,OUTER.size,inner_size,ids_at,inverse_at,radii_at,PANELS,anchor,size,
                    struct.unpack("<I",struct.pack("<f",largest))[0],0)
    blob=b"".join((meta,inner,ids.tobytes(),inverse.tobytes(),radii.tobytes()))
    if len(blob)!=size or any(x%64 for x in (ids_at,inverse_at,radii_at)):raise ValueError("Invalid outer format")
    return blob,dict(anchor=int(anchor),rows=ROWS,embedding_coordinates=ROWS*288,inner_bytes=inner_size,outer_bytes=size,
                     overhead=size-inner_size,permutation_each=ids.nbytes,radii_bytes=radii.nbytes,
                     weight_sha256=sha256(raw).hexdigest(),container_sha256=sha256(blob).hexdigest())
