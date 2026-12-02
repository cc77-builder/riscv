"""Build a focused target from a verified capture of the six actual SwiGLU inputs."""
from pathlib import Path
import hashlib
import json
import shutil
from build_forward import replace_once


def prepare(source, fixture):
    here=Path(__file__).resolve().parent
    captures=json.loads((here/"receipts/layers-capture01.json").read_text())
    if hashlib.sha256(fixture.read_bytes()).hexdigest() not in {v["sha256"] for v in captures}:
        raise ValueError("Unverified layer fixture")
    (source/"fixture.S").write_text(f'.section .rodata.fixture,"a"\n.balign 64\n.global layer_fixture\nlayer_fixture:\n.incbin "{fixture.resolve()}"\n')
    shutil.copyfile(here/"layer_main.c",source/"main.c")
    inc=(source/"consumer.inc").read_text()
    template=inc.split("static float* consumer_dot16_quantize_cache(")[1].split("\n}")[0]
    before=template.index("        // SwiGLU non-linearity")
    after=template.index("        route_dot16(s->xb, &s->hq",before)
    body=template[before:after]
    c=source/"consumer.c"
    c.write_text(c.read_text()+"""
void research_layer(unsigned fused,float *input,float *gate,int8_t *q,float *scale) {
    RunState state;
    state.hb=input;state.hb2=gate;state.hq=(QuantizedTensor){q,scale};
    RunState *s=&state;
    const int hidden_dim=768;
    GS=32;
    if(fused==2) {
        research_swiglu_vector(s,hidden_dim);
    } else if(fused) {
        research_swiglu(s,hidden_dim);
    } else {
"""+body+"    }\n}\n")
