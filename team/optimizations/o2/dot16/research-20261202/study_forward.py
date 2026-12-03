"""Derive the fixed-shape study routes from the frozen first-forward source."""
from pathlib import Path
import shutil

from build_forward import replace_once
from scale_oracle import FUSED_PACKED, FUSED_PACKED_CLASS, W2_METHODS

HERE = Path(__file__).resolve().parent
# code, symbol suffix, packed scales, RVV comparator, continuous classifier
METHODS = (
    (0x4E575331, "packed_nq", True, False, False),
    (0x50575331, "packed_pq", True, True, False),
    (0x4E434C31, "class_nq", False, False, True),
    (0x57434C31, "packed_class_nq", True, False, True),
    (0x4E465131, "fused_nq", False, False, False),
    (0x56465131, "vector_fused_nq", False, False, False),
)
FUSION_COMBINATIONS = (
    (FUSED_PACKED, "packed_vector_fused_nq", True, False, False),
    (0x43564631, "class_vector_fused_nq", False, False, True),
    (FUSED_PACKED_CLASS, "packed_class_vector_fused_nq", True, False, True),
)


def activation_function(name):
    if name == "fused_nq":
        return "research_swiglu"
    if name.endswith("vector_fused_nq"):
        return "research_swiglu_vector"
    return None


def class_kernel(source, entry, result, groups=4000):
    start = source.index(".global " + entry + "\n")
    end = source.index(".size " + entry, start)
    end = source.index("\n", end)
    body = source[start:end].replace(entry, result).replace(".L", ".L" + result + "_")
    body = replace_once(body, "li t2, 36", f"li t2, {groups}")
    return ".balign 64\n" + body + "\n"


def keep_w2_routes(path):
    text=replace_once(path.read_text(),"static struct q288_packed_ws_scales panel_scales[172];\n","")
    first=text.index("    for (unsigned i = 0; i < 37; ++i)")
    text=text[:first]+text[text.index("    for (unsigned layer = 0; layer < 6; ++layer)",first):]
    first=text.index("    if (n == 288) {")
    text=text[:first]+text[text.index("    matmul(out, x, w, n, d);",first):]
    path.write_text(text[:text.index("extern void q288_classifier_contiguous")])


def prepare(source, quad=False, w2_only=False, fusion_combinations=False, direct=False):
    packed = HERE.parent / "whole2" / "packed-ws"
    for name in ("pack.c", "packed.S", "packed_ws.h"):
        shutil.copyfile(packed / name, source / name)
    for name in ("packed_routes.inc", "swiglu.inc", "pack_scales.S","swiglu_vector.S"):
        shutil.copyfile(HERE / name, source / name)
    methods = METHODS + FUSION_COMBINATIONS if fusion_combinations else METHODS
    if direct:
        from small_layout.model_layout import DIRECT_NQ, DIRECT_PQ
        methods = ((DIRECT_NQ, "direct_nq", True, False, False),
                   (DIRECT_PQ, "direct_pq", True, True, False))
        shutil.copyfile(HERE/"small_layout/direct_routes.inc", source/"packed_routes.inc")
    if w2_only:
        keep_w2_routes(source/"packed_routes.inc")
        methods=tuple((code,name,True,name.endswith("_pq"),False) for name,code in W2_METHODS.items())
    if quad:
        shutil.copyfile(HERE/"multi/kernel.S", source/"quad.S")
        shutil.copyfile(HERE/"multi/kernel_grouped.S", source/"quad_grouped.S")
        shutil.copyfile(HERE/"multi/routes.inc", source/"quad_routes.inc")
        methods += ((0x51443431,"quad4_nq",False,False,False),
                    (0x51443432,"quad4_grouped",False,False,False))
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
    make.write_text(replace_once(make.read_text(), "SRCS = main.c", "SRCS = packed.S pack.c pack_scales.S class.S premax.S swiglu_vector.S main.c"))
    if quad:
        make.write_text(replace_once(make.read_text(), "SRCS = packed.S", "SRCS = quad.S quad_grouped.S packed.S"))

    inc = source / "consumer.inc"
    routes = inc.read_text()
    anchor = "__attribute__((noinline)) static float* consumer_dot16_quantize_cache("
    template = anchor + routes.split(anchor)[1]
    cfile = source / "consumer.c"
    consumer = cfile.read_text()
    consumer = replace_once(consumer, '#include "consumer.inc"', '#include "packed_routes.inc"\n#include "swiglu.inc"\n#include "consumer.inc"')
    if quad:
        consumer = replace_once(consumer, '#include "consumer.inc"', '#include "quad_routes.inc"\n#include "consumer.inc"')
    entry_anchor = "__attribute__((noinline)) float *r2_w2_dot16_quantize_forward("
    entry = entry_anchor + consumer.split(entry_anchor)[1]
    mainfile = source / "main.c"
    main = mainfile.read_text()
    prototypes, cases, packed_cases = [], [], []
    classifier_call = "route_dot16(s->logits, &s->xq, w->wcls, dim, p->vocab_size);"
    for code, name, packed_scales, rvv, classifier in methods:
        label = f"0x{code:08x}u"
        new = template.replace("consumer_dot16_quantize_cache", "consumer_" + name)
        if name in ("quad4_nq","quad4_grouped"):
            new = new.replace("route_dot16(", "route_quad(" if name=="quad4_nq" else "route_grouped(")
            packed_cases.append("case " + label + ":")
        fn = activation_function(name)
        if fn:
            start = new.index("        // SwiGLU non-linearity")
            stop = new.index("        route_dot16(s->xb, &s->hq", start)
            new = new[:start] + f"        {fn}(s, hidden_dim);\n" + new[stop:]
        if classifier:
            new = replace_once(new, classifier_call,
                f"classifier_contiguous(s->logits, &s->xq, w->wcls, {int(packed_scales)});")
        if packed_scales:
            lines = new.splitlines()
            for i, line in enumerate(lines):
                if "route_dot16(" in line:
                    if w2_only and "w->w2 + l" not in line:
                        if rvv: lines[i]=line.replace("route_dot16(", "route_paired16(")
                        continue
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
            uint64_t pack_start = cycle(), pack_i0 = instret();
            research_prepare_scales(1);
            target_report[32] = instret() - pack_i0;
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
    if quad:
        main = replace_once(main, "    errno=12345;", """
    if (target_control[0]==0x51443431u || target_control[0]==0x51443432u) {
        extern void research_quad_prepare(unsigned);
        uint64_t start=cycle(), begin=instret();
        research_quad_prepare(target_control[0]==0x51443432u);
        target_report[33]=instret()-begin;
        target_report[30]=cycle()-start;
        target_report[31]=172u*82944u+6u*221184u;
    }
    errno=12345;""")
    if w2_only:
        main=replace_once(main,"172u*288u*9u*4u + 6u*288u*24u*4u","6u*288u*24u*4u")
    mainfile.write_text(main)
