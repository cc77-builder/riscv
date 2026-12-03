"""Add exact, uninstrumented attention kernels to the selectable compact forward."""
from pathlib import Path
import shutil
from textwrap import indent

from build_forward import replace_once

HERE = Path(__file__).resolve().parent
SCORES_MIN_CONTEXT = 12
FAST_DECODE, FAST_PROMPT = 0x41544C31, 0x41545031
ORDERED_DECODE, ORDERED_PROMPT, ORDERED_KV_PROMPT = 0x41534C31, 0x41535031, 0x4B565331
SOFTMAX_MIN_CONTEXT = 12
PROTOTYPES = """
extern void research_attention_values_48(float *,const float *,const float *,unsigned,unsigned);
extern void research_attention_scores_48(float *,const float *,const float *,unsigned,unsigned,float);
"""


def install_softmax(source):
    shutil.copyfile(HERE/"softmax.S",source/"attention_softmax.S")
    make=source/"Makefile"
    make.write_text(replace_once(make.read_text(),"SRCS = ","SRCS = attention_softmax.S "))
    c=source/"consumer.c"
    anchor='#include "consumer.inc"'
    c.write_text(replace_once(c.read_text(),anchor,'extern void research_ordered_softmax(float *,int);\n'+anchor))


def install(source,ordered_softmax=False):
    for name in ("scores.S", "values.S"):
        shutil.copyfile(HERE/name, source/("attention_" + name))
    make = source/"Makefile"
    make.write_text(replace_once(make.read_text(), "SRCS = decode.S",
                                 "SRCS = attention_values.S attention_scores.S decode.S"))
    consumer = source/"consumer.c"
    anchor = '#include "consumer.inc"'
    consumer.write_text(replace_once(consumer.read_text(), anchor, PROTOTYPES + anchor))
    if ordered_softmax:install_softmax(source)


def select_in_head(body,ordered_softmax=False):
    """Preserve the frozen scalar loops as fallbacks in the same forward function."""
    start = body.index("            // iterate over all timesteps")
    softmax = body.index("            // softmax", start)
    weighted = body.index("            // weighted sum", softmax)
    end = body.index("\n        }\n", weighted)
    score = body[start:softmax].rstrip()
    values = body[weighted:end].rstrip()
    new_scores = f"""            if (fast_attention && head_size == 48 && pos + 1 >= {SCORES_MIN_CONTEXT}) {{
                const float *keys = s->key_cache + loff + (h / kv_mul) * head_size;
                research_attention_scores_48(att, keys, q, pos + 1, kv_dim, sqrtf(head_size));
            }} else {{
{indent(score, '    ')}
            }}

"""
    new_values = f"""            if (fast_attention && head_size == 48) {{
                const float *values = s->value_cache + loff + (h / kv_mul) * head_size;
                research_attention_values_48(s->xb + h * head_size, values, att, pos + 1, kv_dim);
            }} else {{
{indent(values, '    ')}
            }}"""
    normalize=body[softmax:weighted]
    if ordered_softmax:
        normalize=replace_once(normalize,"softmax(att, pos + 1);",
            f"if ((fast_attention & 4) && pos+1 >= {SOFTMAX_MIN_CONTEXT}) research_ordered_softmax(att,pos+1);\n"
            "            else softmax(att,pos+1);")
    return body[:start] + new_scores + normalize + new_values + body[end:]
