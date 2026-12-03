"""Expose a known-token prompt path that emits logits only when the caller needs them."""
from build_forward import replace_once
from small_embedding.compact_guest import COMPACT_NQ

PREFILL_NQ = 0x50464C31


def prepare(source):
    inc=source/"consumer.inc"
    text=inc.read_text()
    first=text.index("static float* consumer_direct_nq(")
    last=text.index("static float* consumer_direct_pq(",first)
    body=text[first:last]
    body=replace_once(body,"int token, int pos) {","int token, int pos, int emit_logits) {")
    body=replace_once(body,"    route_packed(s->logits,", "    if (emit_logits) route_packed(s->logits,")
    inc.write_text(text[:first]+body+text[last:])
    c=source/"consumer.c"
    text=c.read_text()
    first=text.index("__attribute__((noinline)) float *research_direct_nq(")
    last=text.index("__attribute__((noinline)) float *research_direct_pq(",first)
    original=text[first:last]
    normal=replace_once(original,"consumer_direct_nq(&t,token,position);","consumer_direct_nq(&t,token,position,1);")
    step=replace_once(original,"float *research_direct_nq(","int research_compact_prompt_step(")
    step=replace_once(step,"int token,int position) {","int token,int position,int last,float **logits) {")
    step=replace_once(step,"if(!initialized || !state ||", "if(!logits) return -1;\n    *logits=NULL;\n    if((last!=0 && last!=1) || !initialized || !state ||")
    step=replace_once(step,"return NULL;","return -1;")
    step=replace_once(step,"return consumer_direct_nq(&t,token,position);",
                      "consumer_direct_nq(&t,token,position,last);\n    if(last) *logits=state->logits;\n    return 0;")
    c.write_text(text[:first]+normal+step+text[last:])
    main=source/"main.c"
    text=main.read_text()
    text=replace_once(text,"extern float *research_direct_nq(", "extern int research_compact_prompt_step(struct r2_consumer_state *,int,int,int,float **);\nextern float *research_direct_nq(")
    line,=[x for x in text.splitlines() if f"case 0x{COMPACT_NQ:08x}u:" in x]
    text=replace_once(text,line,line+f"""
        case 0x{PREFILL_NQ:08x}u: {{
            unsigned last = position + 1 == research_tokens;
            float *available = NULL;
            check(research_compact_prompt_step(&target_state,token_ids[position],(int)position,last,&available)==0,91);
            check(available == (last ? target_state.logits : NULL),92);
            return target_state.logits;
        }}""")
    main.write_text(text)
