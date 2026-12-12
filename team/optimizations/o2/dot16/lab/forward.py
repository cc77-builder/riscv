"""One TinyStories 15M BOS binary for the submission TA/FR, NQ/PQ and the published library."""
import argparse
from pathlib import Path
import struct
import numpy as np
from common import HERE, digest, fixture, link, namespaced, pin, qualify, require, sha
from greedy_bound.trained_screen import convert
from small_layout.model_layout import scale_fields

TA = "68ece1e0b8d7fbce6e3ea7167818058b2c74b19691f8e06ef15e917be396e037"
NQ = "593aea945846a91f8c5e3db895aa8ee6fa1648b4ef0a7b23d8a1054bc77f9823"
DEC = "9cbea03faabedeba7b7ae9eff71e79d897365825cdb36ef36cb3825395264db3"
MODEL = "daaa7f9c93d71e90aa58cc62ab1b77ff3e938e3e614de95f7177305be21f4b4b"
GOLD = "041c8acfc7785b6bcabe8040dfb53a306b22d3ae27f95ef035179d61526c2069"


def legacy(raw, out):
    """Produce precisely the five read-only arguments of r2_w2_init from GS32."""
    fields = list(scale_fields())
    paths = {s: out/(s+".bin") for s in ("weights", "embedding", "packed", "tails", "w2")}
    paths["weights"].write_bytes(raw)
    with paths["packed"].open("xb") as main, paths["tails"].open("xb") as tail, \
         paths["w2"].open("xb") as other:
        for i in [*range(1, 43), 0]:
            p, n, g = fields[i]
            q = np.frombuffer(raw, "i1", n*g*32, p-n*g*32).reshape(n, g, 32)
            s = np.frombuffer(raw, "<f4", n*g, p).reshape(n, g)
            if i == 0:
                paths["embedding"].write_bytes((q*s[:, :, None]).tobytes())
            padded = (n+287)//288*288
            w = np.zeros((padded, g, 32), dtype="i1")
            w[:n] = q
            (main if g == 9 else other).write(w.reshape(-1, 8, g, 32).transpose(0, 2, 1, 3).tobytes())
            if padded != n:
                scales = np.ones((288, g), dtype="<f4")
                scales[:n % 288] = s[-(n % 288):]
                tail.write(scales.tobytes())
    require([p.stat().st_size for p in paths.values()] ==
            [17101440, 36864000, 172*82944, 13*10368, 6*221184], "Legacy layout")
    return paths


def build(root, ckpt, out, candidate=None):
    out.mkdir()
    seed = root/"seed/build-01"
    obj = root/"base/objects"
    ta = pin(seed/"source/consumer-w2-norm.o", TA)
    nq = pin(seed/"consumer-first-forward-w2np.o", NQ)
    pub = pin(root/"delivery/libvdot.a", DEC)
    model = pin(root/"delivery/model.bin", MODEL)
    oracle = pin(root/"screen/gold.bin", GOLD).read_bytes()[:156092]
    raw = convert(ckpt, out/"gs32.bin")
    require(sha(raw) == "c156fdab422ec63dd1a819edbd51b67f53bba112ce089c89b0c011611abca599", "GS32")
    parts = legacy(raw, out)
    (out/"gold.bin").write_bytes(oracle)
    parts.update(model=model, gold=out/"gold.bin")
    logits = np.frombuffer(oracle, "<f4", 32000, 14244)
    require(np.isfinite(logits).all(), "Oracle logits")
    win = int(logits.argmax())
    score = int(logits.view("<u4")[win])
    flags = [f"-DEXPECTED_ID={win}", f"-DEXPECTED_SCORE={score}u"]
    namespaced(ta, out/"ta.o", "ta_")
    namespaced(pub, out/"release.a", "dec_", ("vdot_bind", "vdot_step"))
    inputs = [HERE/"forward.c", out/"fixture.S", out/"ta.o", nq, obj/"fused.o", obj/"w2.o",
              obj/"q288.o", out/"release.a"]
    methods = ["ta", "fr", "nq", "pq", "logits", "greedy"]
    if candidate:
        parts.update(next_model=candidate/"model.bin")
        namespaced(candidate/"libvdot.a", out/"next.a", "next_")
        inputs.append(out/"next.a")
        flags.append("-DCANDIDATE")
        methods.extend(["next_logits", "next_greedy"])
    fixture(out, parts)
    nm = link(root, out, inputs, flags)
    for key, p in parts.items():
        require(nm[key+"_end"]-nm[key] == p.stat().st_size and nm[key] % 64 == 0, key)
    meta = dict(model=MODEL, checkpoint=digest(ckpt), gs32=sha(raw), oracle=sha(oracle), token=1, pos=0,
                winner=win, score=score, ta=TA, nq=NQ, library=DEC,
                candidate=digest(candidate/"libvdot.a") if candidate else None,
                fields={k:digest(p) for k,p in parts.items()}, inputs={p.name:digest(p) for p in inputs})

    def check(m, rows):
        r, = rows
        greedy = m in (5, 7)
        require(r[:2] == (m, 0) and r[3] > 0 and r[5] > 0 and r[6:9] == (1, win, score)
                and r[10:] == (28092 if greedy else 156092, 1)
                and (0 < r[9] <= 32000 if greedy else r[9] == 32000), r)

    tests = [("wrong_last_logit", "logits", "gold", 14244+128000-1, 11),
             ("wrong_kv", "greedy", "gold", 156091, 11),
             ("wrong_state", "ta", "gold", 0, 11)]
    if candidate:
        tests.extend([("wrong_candidate_anchor","next_greedy","next_model",8+21*4+3,1),
                      ("wrong_candidate_logit","next_logits","gold",14244+128000-1,11),
                      ("wrong_candidate_kv","next_greedy","gold",156091,11)])
    qualify(root, out, nm, {s:(i,1) for i,s in enumerate(methods)}, "bos", meta, check, tests)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "checkpoint", "out"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--candidate", type=Path)
    a = ap.parse_args()
    build(a.root.resolve(), a.checkpoint.resolve(), a.out.resolve(), a.candidate and a.candidate.resolve())
