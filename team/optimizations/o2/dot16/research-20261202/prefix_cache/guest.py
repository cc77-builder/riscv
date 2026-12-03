"""Bind an independently reached two-token KV entry and two divergent suffix golds."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from build_forward import replace_once
from reuse_oracle import FROZEN, REVISION

HERE=Path(__file__).resolve().parent
REQUESTS={0x4B560100 + b*3 + mode:(suffix,mode)
          for b,suffix in enumerate((19,31999)) for mode in range(3)}


def prepare(source, fixture, receipt):
    receipt=receipt.resolve(strict=True)
    data=json.loads(receipt.read_text())
    if (data["status"]!="PASS" or data["revision"]!=REVISION or data["prefix"]!=[1,7] or
        data["branch_sha256"]["19"]!=FROZEN["host-state-p2.bin"][1] or data["full_bytes_compared"]!=3691424):
        raise ValueError("Expected independent divergent continuations from the frozen prefix")
    alternate=receipt.parent/"branch-31999.bin"
    if alternate.stat().st_size!=3691424 or sha256(alternate.read_bytes()).hexdigest()!=data["branch_sha256"]["31999"]:
        raise ValueError("Alternate suffix state mismatch")
    state=(fixture/"host-state-p1.bin").read_bytes()
    if sha256(state).hexdigest()!=FROZEN["host-state-p1.bin"][1]:raise ValueError("Wrong prefix state")
    start,stride,live=152480,256*288*4,2*288*4
    chunks=[state[start+i*stride:start+i*stride+live] for i in range(12)]
    packed=b"".join(v for pair in zip(chunks[:6],chunks[6:]) for v in pair)
    payload=source/"prefix-kv.bin"
    payload.write_bytes(packed)
    asm=source/"fixture.S"
    with asm.open("a") as f:
        f.write(f'.balign 16\n.global fixture_prefix\nfixture_prefix:\n.quad compact_model\n'
                f'.word 2,0x4b565031,1,7\n.incbin "{payload}"\n.global fixture_prefix_end\nfixture_prefix_end:\n'
                f'.balign 16\n.global fixture_gold_branch\nfixture_gold_branch:\n.incbin "{alternate}"\n')
    for name in ("cache.h","request.inc"):
        shutil.copyfile(HERE/name,source/name)
    main=source/"main.c";text=main.read_text()
    # The original complete_compare precedes the dispatch. Forward declarations
    # keep the alternate golden selection outside the timed request.
    marker="static void complete_compare(void) {"
    text=replace_once(text,marker,"static unsigned request_suffix;\nextern unsigned char fixture_gold_branch[];\n"+marker)
    text=replace_once(text,"    const alias_word *actual=",
                      "    if(request_suffix) expected=request_suffix==19 ? fixture_gold_2 : fixture_gold_branch;\n    const alias_word *actual=")
    start=text.index("__attribute__((noinline,noclone)) static float *first_forward_dispatch(")
    text=text[:start]+'#include "request.inc"\n'+text[start:]
    anchor="        default: reject(88,0);"
    cases="".join(f"        case 0x{method:08x}u: return prefix_request({suffix},{mode});\n"
                  for method,(suffix,mode) in REQUESTS.items())
    text=replace_once(text,anchor,cases+anchor)
    main.write_text(replace_once(text,"    complete_compare();","    check_prefix_request();\n    complete_compare();"))
    return dict(prefix=data["prefix"],branch_sha256=data["branch_sha256"],entry_bytes=data["cache_bytes"],
                payload_sha256=sha256(packed).hexdigest(),fork_receipt_sha256=sha256(receipt.read_bytes()).hexdigest())
