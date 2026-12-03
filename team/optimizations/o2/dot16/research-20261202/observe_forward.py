"""Attach uniformly placed cycle probes or byte dumps to the fixed study methods."""
from build_forward import replace_once
from study_forward import FUSION_COMBINATIONS, METHODS, activation_function

CAPTURE = """
struct layer_capture {
    float input[768], gate[768], activation[768];
    int8_t quant[768];
    float scales[24];
    uint32_t initial_flags, final_flags;
};
struct layer_capture research_layers[6];
_Static_assert(sizeof(struct layer_capture)==10088,"layer capture size");
static inline unsigned capture_flags(void) {
    unsigned flags;
    __asm__ volatile("frcsr %0" : "=r"(flags) :: "memory");
    return flags;
}
"""
COUNTERS = """
uint64_t research_segments[7];
static inline uint64_t measure_cycles(void) {
    uint64_t c;
    __asm__ volatile("fence iorw,iorw\\nrdcycle %0\\nfence iorw,iorw" : "=r"(c) :: "memory");
    return c;
}
"""


def prepare(source, capture, fusion_combinations=False):
    inc = source/"consumer.inc"
    text = inc.read_text()
    routes = METHODS + FUSION_COMBINATIONS if fusion_combinations else METHODS
    methods = ["dot16_quantize_cache","paired16_quantize_cache", *[m[1] for m in routes]]
    for name in methods:
        head = "__attribute__((noinline)) static float* consumer_" + name + "("
        lhs, body = text.split(head)
        func_end = body.index("\n}")
        func, rhs = body[:func_end], body[func_end:]
        fn = activation_function(name)
        start = f"        {fn}(s, hidden_dim);" if fn else "        // SwiGLU non-linearity"
        end, = [l for l in func.splitlines() if "(s->xb, &s->hq, w->w2" in l]
        classifier, = [l for l in func.splitlines() if "(s->logits, &s->xq, w->wcls" in l]
        if capture:
            before = """
        struct layer_capture *sample = &research_layers[l];
        memcpy(sample->input,s->hb,sizeof(sample->input));
        memcpy(sample->gate,s->hb2,sizeof(sample->gate));
        sample->initial_flags=capture_flags();
"""
            after = """
        sample->final_flags=capture_flags();
        memcpy(sample->activation,s->hb,sizeof(sample->activation));
        memcpy(sample->quant,s->hq.q,sizeof(sample->quant));
        memcpy(sample->scales,s->hq.s,sizeof(sample->scales));
"""
        else:
            before = "        uint64_t begin_activation = measure_cycles();\n"
            after = "        research_segments[l] = measure_cycles() - begin_activation;\n"
            func = replace_once(func, classifier,
                "    uint64_t begin_class = measure_cycles();\n"+classifier+
                "\n    research_segments[6] = measure_cycles() - begin_class;")
        func = replace_once(func,start,before+start)
        func = replace_once(func,end,after+end)
        text = lhs+head+func+rhs
    inc.write_text((CAPTURE if capture else COUNTERS) + text)
    if not capture:
        mainfile=source/"main.c"
        main=mainfile.read_text()
        main=replace_once(main,"    complete_compare();","""
    extern uint64_t research_segments[7];
    if (uart) {
        printf("PROFILE classifier=%u\\n",(unsigned)research_segments[6]);
        for (unsigned l=0; l<6; ++l)
            printf("PROFILE layer=%u swiglu_quant=%u\\n",l,(unsigned)research_segments[l]);
    }
    complete_compare();""")
        mainfile.write_text(main)
