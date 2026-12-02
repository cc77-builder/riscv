"""Isolate the original classifier, tail-only, and continuous routes on the real position-0 input."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

from build_forward import replace_once
from reuse_oracle import FROZEN
from study_forward import class_kernel


def prepare(source, fixture):
    gold = fixture/"host-state-p0.bin"
    state = gold.read_bytes()
    if (len(state),sha256(state).hexdigest()) != FROZEN[gold.name]:
        raise ValueError("Unexpected upstream state")
    # The complete fixed RunState ends with logits, then both 6*256*288 binary32 KV caches.
    offset = len(state) - 2*6*256*288*4 - 32000*4
    logits = state[offset:offset+32000*4]
    meta = dict(source=str(gold),state_sha256=sha256(state).hexdigest(),logit_offset=offset,
                logit_bytes=len(logits),logits_sha256=sha256(logits).hexdigest())
    (source.parent/"classifier-fixture.json").write_text(json.dumps(meta,indent=2)+"\n")
    # The other two frozen states are unused by this one-token classifier-only guest.
    fixture_asm = source/"fixture.S"
    asm = fixture_asm.read_text()
    cut = asm.index(".global fixture_gold_1\n")
    fixture_asm.write_text(asm[:cut])
    class_asm = source/"class.S"
    last = class_kernel((source/"dot16.S").read_text(),"q288_dot16_whole8_narrow","q288_classifier_last32",4)
    class_asm.write_text(class_asm.read_text()+last)
    consumer = source/"consumer.c"
    code = consumer.read_text()
    start = code.index("__attribute__((noinline)) static void route_matmul(")
    end = code.index("static void route_fr(",start)
    original = code[start:end]
    tail_only = original.replace("static void route_matmul(", "static void route_trim_last(",1)
    tail_only = replace_once(tail_only,"        struct q288_context c={", """
        if (valid==32 && w==model.wcls) {
            struct q288_context last={packed_model+(size_t)block*82944,x->q,w->s+row*9,
                                      x->s,out+row,slots,0};
            q288_classifier_last32(&last);
            continue;
        }
        struct q288_context c={""")
    code = code[:end] + "extern void q288_classifier_last32(struct q288_context *);\n" + tail_only + code[end:]
    code += """
void research_class_only(unsigned route,int8_t *q,float *scales,float *out) {
    QuantizedTensor x={q,scales};
    if(route==0x434c5031u) route_dot16(out,&x,model.wcls,288,32000);
    else if(route==0x434c5431u) route_trim_last(out,&x,model.wcls,288,32000,q288_dot16_whole8_narrow);
    else classifier_contiguous(out,&x,model.wcls,0);
}
"""
    consumer.write_text(code)
    shutil.copyfile(Path(__file__).with_name("classifier_main.c"),source/"main.c")
