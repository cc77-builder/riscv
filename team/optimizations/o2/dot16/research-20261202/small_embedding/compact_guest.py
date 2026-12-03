"""Generate a compact-only consumer, retaining the default row-major guest separately."""
from pathlib import Path
import shutil
from build_forward import replace_once
from small_layout.model_layout import DIRECT_NQ, DIRECT_PQ

HERE = Path(__file__).resolve().parent
COMPACT_NQ, COMPACT_PQ = 0x434D5031, 0x434D5032


def prepare(source, model_path, fixture):
    from small_embedding.compact_model import build
    data, receipt = build(fixture)
    model_path = model_path.resolve(strict=True)
    if model_path.read_bytes() != data:
        raise ValueError("The compact file differs from the linked model's independent inputs")
    dest = source/"fixture.S"
    original = dest.read_text()
    tail = original[original.index(".balign 16\n.global fixture_gold\n"):]
    dest.write_text('.section .rodata.fixture,"a"\n.balign 64\n.global compact_model\ncompact_model:\n'
                    + f'.incbin "{model_path}"\n.global compact_end\ncompact_end:\n' + tail)
    shutil.copyfile(HERE/"decode.S",source/"decode.S")
    shutil.copyfile(HERE/"compact_init.inc",source/"compact_init.inc")
    make = source/"Makefile"
    make.write_text(replace_once(make.read_text(),"SRCS = packed.S","SRCS = decode.S packed.S"))
    consumer = source/"consumer.c"
    consumer.write_text(replace_once(consumer.read_text(),'#include "packed_routes.inc"',
                                     '#include "compact_init.inc"\n#include "packed_routes.inc"'))
    route = source/"packed_routes.inc"
    route.write_text(replace_once(route.read_text(),"left < 288 ? tail_model + m->tail * 288 * 9 : w->s + row * 9",
                                  "w->s + row * 9"))
    inc = source/"consumer.inc"
    text=inc.read_text()
    cut=text.index("static float* consumer_direct_nq")
    old="memcpy(x, w->token_embedding_table + token*dim, dim * sizeof(float));"
    if text[cut:].count(old)!=2:
        raise ValueError("Expected one embedding access per compact consumer")
    inc.write_text(text[:cut]+text[cut:].replace(old,"research_decode_embedding(x, w->wcls->q, w->wcls->s, (unsigned)token);"))
    main=source/"main.c"
    text=main.read_text()
    cut=text.index("volatile uint32_t research_scale_format")
    end=text.index("    negative=target_control[1];",cut)
    text=text[:cut]+"""extern const unsigned char compact_model[],compact_end[];
extern int research_compact_init(const unsigned char *,size_t);
int team_forward_main(void) {
"""+text[end:]
    begin=text.index("    check(r2_w2_init(")
    end=text.index(")==0,84);", begin)+len(")==0,84);")
    text=text[:begin]+"    check(research_compact_init(compact_model,compact_end-compact_model)==0,84);"+text[end:]
    start=text.index("    switch(method) {")
    end=text.index("        default: reject(88,0);",start)
    cases=text[start:end].splitlines()
    compact_cases=[line.replace(f"0x{old:08x}",f"0x{new:08x}")
                   for old,new in ((DIRECT_NQ,COMPACT_NQ),(DIRECT_PQ,COMPACT_PQ))
                   for line in cases if f"case 0x{old:08x}u:" in line]
    if len(compact_cases)!=2:
        raise ValueError("Missing compact method")
    main.write_text(text[:start]+"    switch(method) {\n"+"\n".join(compact_cases)+"\n"+text[end:])
    return receipt
