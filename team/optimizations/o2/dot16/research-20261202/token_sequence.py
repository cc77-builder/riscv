"""Run a contiguous token sequence with a final independent full-state comparison."""
from hashlib import sha256
import json

from build_forward import replace_once
from reuse_oracle import FROZEN, REVISION


def load_oracle(receipt):
    data = json.loads(receipt.read_text())
    rows = data["positions"]
    if not (data["status"] == "PASS" and data["revision"] == REVISION and
            data["kind"] == "upstream_host_reference" and data["state_bytes"] == 3691424 and
            data["frozen_byte_comparisons"] == list(FROZEN) and 4 <= len(rows) <= 256):
        raise ValueError("Unqualified upstream reuse reference")
    for i, row in enumerate(rows):
        if row["position"] != i or row["token"] != (1,7,19)[i%3]:
            raise ValueError("Unexpected reference sequence")
        if i < 3 and row["sha256"] != FROZEN[f"host-state-p{i}.bin"][1]:
            raise ValueError("Reference prefix differs from the frozen sequence")
    name = f"host-state-p{len(rows)-1}.bin"
    final = receipt.resolve().with_name(name)
    if data["final_file"] != name or final.stat().st_size != data["state_bytes"] or sha256(final.read_bytes()).hexdigest() != rows[-1]["sha256"]:
        raise ValueError("Invalid independent final state")
    return final, len(rows)


def prepare(source, oracle=None,explicit_prompt=False):
    fixture = source / "fixture.S"
    text = fixture.read_text()
    line, = [l for l in text.splitlines() if l.endswith('host-state-p0.bin"')]
    if oracle:
        final, count = load_oracle(oracle)
        text += f'.balign 16\n.global fixture_gold_last\nfixture_gold_last:\n.incbin "{final}"\n'
    else:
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
    if oracle:
        text = replace_once(text, "extern unsigned char fixture_gold_1[],fixture_gold_2[];",
                            f"extern unsigned char fixture_gold_last[];\nvolatile uint64_t research_warm[{3*(count-1)}];")
        text = replace_once(text, "research_tokens==3 ? fixture_gold_2 :\n                                    research_tokens==2 ? fixture_gold_1 : fixture_gold",
                            "research_tokens==1 ? fixture_gold : fixture_gold_last")
        text = replace_once(text, "research_tokens>=1 && research_tokens<=3",
                            f"(research_tokens==1 || research_tokens=={count})")
        if explicit_prompt:
            tokens=[r["token"] for r in json.loads(oracle.read_bytes())["positions"]]
            table=",".join(map(str,tokens))
            text=replace_once(text,"static const int token_ids[] = {1,7,19};",
                              "static const volatile int token_ids[] = {"+table+"};")
        else:text = text.replace("token_ids[position]", "token_ids[position % 3]")
        # Warm triples must stay disjoint from the original scale and weight counters.
        text = text.replace("24+(pos-1)*3", "(pos-1)*3").replace("target_report[ix", "research_warm[ix")
    main.write_text(text)
