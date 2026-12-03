"""Build upward-rounded tile bounds for the fixed, tied GS32 classifier."""
import numpy as np

ROWS, GROUPS, WIDTH, CUT = 32000, 9, 32, 3
WEIGHTS_OFFSET = (2*6*288+288)*4
X_OFFSET = (3*288+2*768)*4


def unpack_model(raw):
    weights=np.frombuffer(raw,"i1",ROWS*GROUPS*WIDTH,WEIGHTS_OFFSET).reshape(ROWS,GROUPS,WIDTH)
    scales=np.frombuffer(raw,"<f4",ROWS*GROUPS,WEIGHTS_OFFSET+ROWS*GROUPS*WIDTH).reshape(ROWS,GROUPS)
    if not np.all(np.isfinite(scales)):raise ValueError("Non-finite classifier scale")
    return weights,scales


def activation(state):
    x=np.frombuffer(state,"i1",GROUPS*WIDTH,X_OFFSET).reshape(GROUPS,WIDTH)
    xs=np.frombuffer(state,"<f4",GROUPS,X_OFFSET+GROUPS*WIDTH)
    return x,xs


def bounds(weights,scales):
    norms2=(weights.astype("f8")**2).sum(2)*scales.astype("f8")**2
    tile=np.sqrt(norms2[:,CUT:].sum(1)).reshape(-1,8).max(1)
    largest=np.sqrt(norms2.sum(1)).max()
    # One binary32 step covers the rounding in the binary64 construction.
    return np.nextafter(tile.astype("<f4"),np.float32(np.inf)),np.nextafter(np.float32(largest),np.float32(np.inf))


def exact_groups(weights,scales,x,xs):
    dots=(weights.astype("i4")*x).sum(2,dtype="i4")
    return np.cumsum(dots.astype("<f4")*scales*xs,axis=1,dtype="<f4")


def screen(weights,scales,state,prompt_token):
    x,xs=activation(state)
    logits=np.frombuffer(state,"<f4",ROWS,24480)
    return screen_activation(weights,scales,x,xs,logits,prompt_token,bounds(weights,scales))


def screen_activation(weights,scales,x,xs,logits,prompt_token,norms):
    partial=exact_groups(weights,scales,x,xs)
    if not np.array_equal(logits.view("<u4"),partial[:,-1].view("<u4")):
        raise ValueError("Frozen classifier scores differ")
    tile,largest=norms
    xsq=(x.astype("f8")**2).sum(1)*xs.astype("f8")**2
    guard=np.float32((1+float(largest)*np.sqrt(xsq.sum()))*2**-15)
    tail=np.float32(np.sqrt(xsq[CUT:].sum()))
    high=partial[:,CUT-1].reshape(-1,8).max(1)+tile*tail
    seed_tile=prompt_token//8
    incumbent=logits[prompt_token]
    winner=prompt_token
    skipped=0
    for i,values in enumerate(logits.reshape(-1,8)):
        if high[i]<np.float32(incumbent-guard):
            if values.max()>=incumbent:raise ValueError("Bound discarded a contender")
            skipped+=1
            continue
        candidate=i*8+int(np.argmax(values))
        if logits[candidate]>incumbent or (logits[candidate]==incumbent and candidate<winner):
            winner,incumbent=candidate,logits[candidate]
    if winner!=np.argmax(logits):raise ValueError("Incorrect streaming greedy decision")
    return dict(seed_tile=seed_tile,initial_score=float(logits[prompt_token]),winner=winner,
                winner_score=float(incumbent),tiles_skipped=skipped,tiles=len(tile),
                groups_avoided=skipped*(GROUPS-CUT),total_groups=len(tile)*GROUPS)
