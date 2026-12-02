"""Derive the fixed-shape study routes from the frozen first-forward source."""
from pathlib import Path
import shutil

from build_forward import replace_once

HERE = Path(__file__).resolve().parent
# code, symbol suffix, packed scales, RVV comparator, continuous classifier
METHODS = (
    (0x4E575331, "packed_nq", True, False, False),
    (0x50575331, "packed_pq", True, True, False),
    (0x4E434C31, "class_nq", False, False, True),
    (0x57434C31, "packed_class_nq", True, False, True),
    (0x4E465131, "fused_nq", False, False, False),
)


def class_kernel(source, entry, result):
    start = source.index(".global " + entry + "\n")
    end = source.index(".size " + entry, start)
    end = source.index("\n", end)
    body = source[start:end].replace(entry, result).replace(".L", ".L" + result + "_")
    body = replace_once(body, "li t2, 36", "li t2, 4000")
    return ".balign 64\n" + body + "\n"


def prepare(source):
    packed = HERE.parent / "whole2" / "packed-ws"
    for name in ("pack.c", "packed.S", "packed_ws.h"):
        shutil.copyfile(packed / name, source / name)
    for name in ("packed_routes.inc", "swiglu.inc", "pack_scales.S"):
        shutil.copyfile(HERE / name, source / name)
    quant = (source / "quantize.S").read_text().replace("r2_quantize_gs32_rvv", "research_quantize_premax")
    quant = replace_once(quant, "  ld a3, 0(a0)", "  mv t1, a3\n  ld a3, 0(a0)")
    lo, hi = quant.index("  vand.vx v16, v8, t6"), quant.index("  beqz t0, .Lquantize_restore_scalar")
    quant = quant[:lo] + "  mv t0, t1\n" + quant[hi:]
    # This private helper consumes exactly one known group with a caller-supplied maximum.
    quant = replace_once(quant, "  bne t0, t2, .Lquantize_scalar", "  bne t0, t2, .Lquantize_scalar\n  bne a2, t2, .Lquantize_scalar")
    (source / "premax.S").write_text(quant)
    normal = (source / "dot16.S").read_text()
    scales = (source / "packed.S").read_text()
    (source / "class.S").write_text(".option norvc\n.option norelax\n.text\n"
        + class_kernel(normal, "q288_dot16_whole8_narrow", "q288_classifier_contiguous")
        + class_kernel(scales, "q288_dot16_whole8_narrow_packed_ws", "q288_classifier_packed_contiguous"))
    make = source / "Makefile"
    make.write_text(replace_once(make.read_text(), "SRCS = main.c", "SRCS = packed.S pack.c pack_scales.S class.S premax.S main.c"))

    inc = source / "consumer.inc"
    routes = inc.read_text()
    anchor = "__attribute__((noinline)) static float* consumer_dot16_quantize_cache("
    template = anchor + routes.split(anchor)[1]
    cfile = source / "consumer.c"
    consumer = cfile.read_text()
    consumer = replace_once(consumer, '#include "consumer.inc"', '#include "packed_routes.inc"\n#include "swiglu.inc"\n#include "consumer.inc"')
    entry_anchor = "__attribute__((noinline)) float *r2_w2_dot16_quantize_forward("
    entry = entry_anchor + consumer.split(entry_anchor)[1]
    mainfile = source / "main.c"
    main = mainfile.read_text()
    prototypes, cases, packed_cases = [], [], []
    classifier_call = "route_dot16(s->logits, &s->xq, w->wcls, dim, p->vocab_size);"
    for code, name, packed_scales, rvv, classifier in METHODS:
        label = f"0x{code:08x}u"
        new = template.replace("consumer_dot16_quantize_cache", "consumer_" + name)
        if name == "fused_nq":
            start = new.index("        // SwiGLU non-linearity")
            stop = new.index("        route_dot16(s->xb, &s->hq", start)
            new = new[:start] + "        research_swiglu(s, hidden_dim);\n" + new[stop:]
        if classifier:
            new = replace_once(new, classifier_call,
                f"classifier_contiguous(s->logits, &s->xq, w->wcls, {int(packed_scales)});")
        if packed_scales:
            lines = new.splitlines()
            for i, line in enumerate(lines):
                if "route_dot16(" in line:
                    assert line.rstrip().endswith(");")
                    lines[i] = line.replace("route_dot16(", "route_packed(").rstrip()[:-2] + f", {int(not rvv)});"
            new = "\n".join(lines) + "\n"
            packed_cases.append("case " + label + ":")
        routes += new
        consumer += entry.replace("r2_w2_dot16_quantize_forward", "research_" + name).replace(
            "consumer_dot16_quantize_cache", "consumer_" + name)
        prototypes.append(f"extern float *research_{name}(struct r2_consumer_state *,int,int);")
        cases.append(f"case {label}: return research_{name}(&target_state,1,0);")
    inc.write_text(routes)
    cfile.write_text(consumer)
    main = replace_once(main, "extern unsigned char fixture_w2_packed[]", "\n".join(prototypes)
        + "\nextern void research_prepare_scales(unsigned);\nextern unsigned char fixture_w2_packed[]")
    main = replace_once(main, "default: reject(88,0);", "\n        ".join(cases) + "\n        default: reject(88,0);")
    main = replace_once(main, "    errno=12345;", """
    switch (target_control[0]) {
        """ + "\n        ".join(packed_cases) + """
        {
            uint64_t pack_start = cycle();
            research_prepare_scales(1);
            target_report[22] = cycle() - pack_start;
            target_report[23] = 172u*288u*9u*4u + 6u*288u*24u*4u;
            break;
        }
    }
    errno=12345;""")
    main = replace_once(main, "    complete_compare();", """
    if (uart && target_report[23])
        printf("PACK cycles=%u bytes=%u\\n",(unsigned)target_report[22],(unsigned)target_report[23]);
    complete_compare();""")
    mainfile.write_text(main)
