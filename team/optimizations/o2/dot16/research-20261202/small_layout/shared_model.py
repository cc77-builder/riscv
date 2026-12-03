"""Store repeated integer classifier rows once, retaining every independent scale."""
from collections import Counter
from hashlib import sha256
import io
import struct
import numpy as np

from greedy_bound.certificate import unpack_model
from small_embedding.compact_model import header,SECTION_BYTES
from small_embedding.pack_raw import write_model

HEADER=struct.Struct("<8s30I")
MAGIC=b"XSQRD001"
ROWS=32000
PREFIX_PANELS=60


def pack_weights(q):
    return q.reshape(-1,8,9,32).transpose(0,2,1,3).tobytes()


def encode(raw_file, *, bounded=False):
    raw=raw_file.read_bytes()
    q,s=unpack_model(raw)
    patterns=Counter(v.tobytes() for v in q)
    selection=[]
    for pattern,count in patterns.most_common(3):
        if count<16:break
        one=np.frombuffer(pattern,"i1").reshape(9,32)
        idx=np.flatnonzero(np.all(q==one,axis=(1,2)))[:count//8*8]
        selection.append((one,idx))
    if not selection:raise ValueError("No repeated integer rows worth storing as a complete tile")
    selected=np.concatenate([idx for _,idx in selection])
    dense=np.flatnonzero(~np.isin(np.arange(ROWS),selected))
    if bounded:
        from small_layout.shared_bound_screen import ordered_banks
        if not np.all((s==0) | ((s>=2**-30) & (s<=2**10))):
            raise ValueError("Scales outside the certified bound")
        anchor,largest,banks,radii=ordered_banks(q,s,[dense,*[i for _,i in selection]])
        dense,*common=banks
        selection=[(one,idx) for (one,_),idx in zip(selection,common,strict=True)]
        selected=np.concatenate(common)
    ids=np.concatenate([dense,selected]).astype("<u2")
    inverse=np.empty(ROWS,dtype="<u2");inverse[ids]=np.arange(ROWS,dtype="<u2")
    ends=(len(dense)+np.cumsum([len(i) for _,i in selection])).astype("<u4")
    with io.BytesIO() as out:
        write_model(raw_file,out);original=out.getvalue()
    _,offs,size=header()
    def section(n):
        return original[offs[n]:offs[n]+SECTION_BYTES[n]]
    dense_q=pack_weights(q[dense]) if len(dense) else b""
    templates=b"".join(pack_weights(np.repeat(one[None,:,:],8,axis=0)) for one,_ in selection)
    packed_q=section(1)[:PREFIX_PANELS*82944]+dense_q+templates
    packed_s=section(3)[:PREFIX_PANELS*10368]+s[ids].reshape(-1,8,9).transpose(0,2,1).tobytes()
    sections=[section(0),packed_q,section(2),packed_s,section(4),ids.tobytes(),inverse.tobytes(),ends.tobytes()]
    payload=bytearray(HEADER.size);offsets=[]
    for value in sections:
        payload.extend(bytes((-len(payload))%64));offsets.append(len(payload));payload.extend(value)
    metadata=[]
    if bounded:
        payload.extend(bytes((-len(payload))%64))
        table=np.concatenate(radii).astype("<f4")
        metadata=[len(payload),len(table),anchor,struct.unpack("<I",struct.pack("<f",largest))[0]]
        payload.extend(table.tobytes())
    fields=[288,768,6,6,ROWS,32,len(dense),len(selection),*offsets,len(payload),*metadata]
    payload[:HEADER.size]=HEADER.pack(b"XSQRB001" if bounded else MAGIC,*fields,*([0]*(30-len(fields))))
    # Reconstruct every original quantized coordinate and scale from the serialized offsets.
    start=offsets[1]+PREFIX_PANELS*82944
    blocks=np.frombuffer(payload,"i1",len(dense_q)+len(templates),start).reshape(-1,9,8,32)
    packed_row=np.arange(ROWS)
    low=len(dense)
    for i,high in enumerate(ends):
        packed_row[low:high]=len(dense)+8*i+(np.arange(low,high)%8);low=int(high)
    flat=blocks.transpose(0,2,1,3).reshape(-1,9,32)
    all_s=np.frombuffer(payload,"<u4",ROWS*9,offsets[3]+PREFIX_PANELS*10368).reshape(-1,9,8).transpose(0,2,1).reshape(-1,9)
    if (not np.array_equal(ids[inverse],np.arange(ROWS)) or not np.array_equal(flat[packed_row[inverse]],q)
        or not np.array_equal(all_s[inverse],s.view("<u4"))):raise ValueError("Serialized tied matrix changed")
    blob=bytes(payload)
    return blob,dict(sha256=sha256(blob).hexdigest(),ordinary_sha256=sha256(original).hexdigest(),raw_sha256=sha256(raw).hexdigest(),
                     ordinary_bytes=size,bytes=len(blob),saved_bytes=size-len(blob),percent_saved=100*(1-len(blob)/size),
                     shared_group_rows=[len(idx) for _,idx in selection],dense_rows=len(dense),
                     template_tile_bytes=len(templates),permutation_bytes=ids.nbytes+inverse.nbytes,
                     exact_int8_coordinates=ROWS*288,exact_scale_words=ROWS*9,
                     distinct_whole_q=len(patterns),unique_q_and_scales=len({q[i].tobytes()+s[i].tobytes() for i in range(ROWS)}))
