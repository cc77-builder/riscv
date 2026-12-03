"""Add exact, uninstrumented attention kernels to the selectable compact forward."""
from pathlib import Path
import shutil
from textwrap import indent

from build_forward import replace_once

HERE = Path(__file__).resolve().parent
SCORES_MIN_CONTEXT = 12
FAST_DECODE, FAST_PROMPT = 0x41544C31, 0x41545031
PROTOTYPES = """
extern void research_attention_values_48(float *,const float *,const float *,unsigned,unsigned);
extern void research_attention_scores_48(float *,const float *,const float *,unsigned,unsigned,float);
"""


def install(source):
    for name in ("scores.S", "values.S"):
        shutil.copyfile(HERE/name, source/("attention_" + name))
    make = source/"Makefile"
    make.write_text(replace_once(make.read_text(), "SRCS = decode.S",
                                 "SRCS = attention_values.S attention_scores.S decode.S"))
    consumer = source/"consumer.c"
    anchor = '#include "consumer.inc"'
    consumer.write_text(replace_once(consumer.read_text(), anchor, PROTOTYPES + anchor))


def select_in_head(body):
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
    return body[:start] + new_scores + body[softmax:weighted] + new_values + body[end:]
