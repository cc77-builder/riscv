"""Extend the timing harness to the frozen upstream sequence 1, 7, 19."""
from build_forward import replace_once


def prepare(source):
    fixture = source / "fixture.S"
    text = fixture.read_text()
    line, = [l for l in text.splitlines() if l.endswith('host-state-p0.bin"')]
    for pos in (1, 2):
        text += f".balign 16\n.global fixture_gold_{pos}\nfixture_gold_{pos}:\n" + line.replace("-p0.", f"-p{pos}.") + "\n"
    fixture.write_text(text)
    main = source / "main.c"
    text = main.read_text()
    text = replace_once(text, "static unsigned uart,method,negative;", """
static unsigned uart,method,negative;
volatile uint32_t research_tokens __attribute__((section(".data"),used)) = 1;
volatile uint32_t research_vector_pack __attribute__((section(".data"),used)) = 1;
static const int token_ids[] = {1,7,19};
extern unsigned char fixture_gold_1[],fixture_gold_2[];
""")
    text = replace_once(text, "    const alias_word *actual=", """
    const unsigned char *expected = research_tokens==3 ? fixture_gold_2 :
                                    research_tokens==2 ? fixture_gold_1 : fixture_gold;
    const alias_word *actual=""")
    text = replace_once(text, "(const alias_word*)fixture_gold;", "(const alias_word*)expected;")
    text = replace_once(text, "a[j]!=fixture_gold[j]", "a[j]!=expected[j]")
    text = replace_once(text, "first_forward_dispatch(void)", "first_forward_dispatch(unsigned position)")
    text = text.replace(",1,0);", ",token_ids[position],(int)position);")
    text = replace_once(text, "check(negative<=1 && uart<=1,82);",
                        "check(negative<=1 && uart<=1 && research_tokens>=1 && research_tokens<=3 && research_vector_pack<=1,82);")
    text = replace_once(text, "research_prepare_scales(1);", "research_prepare_scales(research_vector_pack);")
    text = replace_once(text, "first_forward_dispatch();", "first_forward_dispatch(0);")
    text = replace_once(text, "    check(logits==target_state.logits", """
    /* Keep the recurrent state and scale cache live. Defer UART and the large comparison
     * until the last requested token. Save each token's exception flags separately. */
    for (unsigned pos = 1; pos < research_tokens; ++pos) {
        __asm__ volatile("csrwi fcsr,0":::"memory");
        uint64_t begin = cycle(), before = instret();
        float *next = first_forward_dispatch(pos);
        uint64_t after = instret(), end = cycle();
        unsigned fl = fcsr();
        check(next==target_state.logits && errno==12345 && fl==1 && after>before && end>begin,89);
        unsigned ix = 24+(pos-1)*3;
        target_report[ix] = end-begin;
        target_report[ix+1] = after-before;
        target_report[ix+2] = fl;
    }
    check(logits==target_state.logits""")
    text = replace_once(text, "    if (uart && target_report[23])", """
    if (uart) for (unsigned pos=1; pos<research_tokens; ++pos) {
        unsigned ix = 24+(pos-1)*3;
        printf("WARM pos=%u cycles=%u instret=%u flags=%u\\n",pos,(unsigned)target_report[ix],
               (unsigned)target_report[ix+1],(unsigned)target_report[ix+2]);
    }
    if (uart && target_report[23])""")
    main.write_text(text)
