"""Bind the layout tag to method selection in the paired full-forward guest."""
from build_forward import replace_once
from small_layout.model_layout import DIRECT_NQ, DIRECT_PQ, FORMAT_V1


def prepare_guest(source):
    main = source / "main.c"
    text = main.read_text()
    first = text.index("    switch (target_control[0]) {")
    last = text.index("    errno=12345;", first)
    if text[first:last].count("research_prepare_scales(") != 1:
        raise ValueError("Expected exactly one runtime preparation block")
    text = text[:first] + text[last:]
    text = replace_once(text, "int team_forward_main(void) {", f"""
volatile uint32_t research_scale_format __attribute__((section(".data"),used)) = 0x57530000u;
int team_forward_main(void) {{
    unsigned direct = target_control[0] == {DIRECT_NQ}u || target_control[0] == {DIRECT_PQ}u;
    check(research_scale_format == (direct ? {FORMAT_V1}u : 0x57530000u), 90);
""")
    main.write_text(text)
    fixture = source / "fixture.S"
    text = fixture.read_text()
    for name in ("weights", "tail_scales"):
        text = replace_once(text, ".balign 16\n.global fixture_"+name+"\n",
                            ".balign 64\n.global fixture_"+name+"\n")
    fixture.write_text(text)
