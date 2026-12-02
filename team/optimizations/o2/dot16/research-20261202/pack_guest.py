"""Use the frozen model binder to time K288 and K768 preparation separately."""
from pathlib import Path
import shutil
from build_forward import replace_once
from scale_oracle import buffers


def prepare(source,fixture):
    here=Path(__file__).resolve().parent
    shutil.copyfile(here/"pack_main.c",source/"main.c")
    route=source/"packed_routes.inc"
    text=route.read_text()
    start=text.index("void research_prepare_scales(unsigned use_vector)")
    end=text.index("__attribute__((noinline)) static void route_packed",start)
    body=text[start:end].replace("research_prepare_scales","research_prepare_k288",1)
    body=replace_once(body,"    for (unsigned layer = 0; layer < 6; ++layer) {",
        "}\n\nvoid research_prepare_k768(unsigned use_vector) {\n    for (unsigned layer = 0; layer < 6; ++layer) {")
    body+="""
void research_prepare_scales(unsigned use_vector) {
    research_prepare_k288(use_vector); research_prepare_k768(use_vector);
}
const void *research_scale_table(unsigned k) {return k==288?(const void*)panel_scales:(const void*)w2_scales;}
"""
    route.write_text(text[:start]+body+text[end:])
    asm=source/"fixture.S"
    text=asm.read_text()
    for name,data in buffers(fixture).items():
        p=source.parent/(name+"-gold.bin"); p.write_bytes(data)
        text+=f'.balign 64\n.global gold_{name}\ngold_{name}:\n.incbin "{p}"\n'
    asm.write_text(text)
