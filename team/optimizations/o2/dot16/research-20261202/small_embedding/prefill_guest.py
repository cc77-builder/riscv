"""Expose a known-token prompt path that emits logits only when the caller needs them."""
from build_forward import replace_once
from small_embedding.compact_guest import COMPACT_NQ

PREFILL_NQ = 0x50464C31
KV_ONLY_PROMPT = 0x4B565031


def prepare(source, fast_attention=False,kv_only_prompt=False,ordered_softmax=False):
    if fast_attention:
        from attention.live import (install,select_in_head,FAST_DECODE,FAST_PROMPT,
                                    ORDERED_DECODE,ORDERED_PROMPT,ORDERED_KV_PROMPT)
        install(source,ordered_softmax)
    inc=source/"consumer.inc"
    text=inc.read_text()
    first=text.index("static float* consumer_direct_nq(")
    last=text.index("static float* consumer_direct_pq(",first)
    body=text[first:last]
    body=replace_once(body,"int token, int pos) {","int token, int pos, int emit_logits) {")
    body=replace_once(body,"    route_packed(s->logits,", "    if (emit_logits) route_packed(s->logits,")
    if fast_attention:
        body=replace_once(body,"int emit_logits) {","int emit_logits, int fast_attention) {")
        body=select_in_head(body,ordered_softmax)
    if kv_only_prompt:
        # Intermediate prompt positions expose only persistent KV. The next
        # complete position overwrites transient query, attention and FFN state.
        marker="        // qkv matmuls for this position"
        body=replace_once(body,marker,"        int last_layer_kv = (fast_attention & 2) && !emit_logits && l+1==p->n_layers;\n"+marker)
        body=replace_once(body,"        route_packed(s->q,","        if (!last_layer_kv) route_packed(s->q,")
        body=replace_once(body,"for (int v = 0; v < rotn; v++)","for (int v = last_layer_kv; v < rotn; v++)")
        marker="        // multihead attention. iterate over all heads"
        body=replace_once(body,marker,"        if (last_layer_kv) return s->logits;\n\n"+marker)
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
    if fast_attention:
        normal=replace_once(normal,"consumer_direct_nq(&t,token,position,1);","consumer_direct_nq(&t,token,position,1,0);")
        step=replace_once(step,"__attribute__((noinline)) int research_compact_prompt_step(",
                          "static int compact_step(")
        step=replace_once(step,"int last,float **logits) {","int last,int fast,float **logits) {")
        step=replace_once(step,"consumer_direct_nq(&t,token,position,last);",
                          "consumer_direct_nq(&t,token,position,last,fast);")
        entries=[("research_compact_prompt_step",0),("research_compact_attention_step",1)]
        if kv_only_prompt:entries.append(("research_known_prompt_step",2))
        if ordered_softmax:
            entries.append(("research_ordered_attention_step",5))
            if kv_only_prompt:entries.append(("research_ordered_known_prompt_step",7))
        for name,fast in entries:
            step+=f"""
int {name}(struct r2_consumer_state *state,int token,int position,int last,float **logits) {{
    return compact_step(state,token,position,last,{fast},logits);
}}
"""
    c.write_text(text[:first]+normal+step+text[last:])
    main=source/"main.c"
    text=main.read_text()
    text=replace_once(text,"extern float *research_direct_nq(", "extern int research_compact_prompt_step(struct r2_consumer_state *,int,int,int,float **);\nextern float *research_direct_nq(")
    line,=[x for x in text.splitlines() if f"case 0x{COMPACT_NQ:08x}u:" in x]
    methods=[(PREFILL_NQ,"research_compact_prompt_step","position + 1 == research_tokens")]
    if fast_attention:
        prototype="extern int research_compact_prompt_step(struct r2_consumer_state *,int,int,int,float **);"
        declarations=[prototype.replace("research_compact_prompt_step",name) for name,_ in entries]
        text=replace_once(text,prototype,"\n".join(declarations))
        methods.extend(((FAST_DECODE,"research_compact_attention_step","1"),
                        (FAST_PROMPT,"research_compact_attention_step","position + 1 == research_tokens")))
        if kv_only_prompt:
            methods.append((KV_ONLY_PROMPT,"research_known_prompt_step","position + 1 == research_tokens"))
        if ordered_softmax:
            methods.extend(((ORDERED_DECODE,"research_ordered_attention_step","1"),
                            (ORDERED_PROMPT,"research_ordered_attention_step","position + 1 == research_tokens")))
            if kv_only_prompt:methods.append((ORDERED_KV_PROMPT,"research_ordered_known_prompt_step","position + 1 == research_tokens"))
    token_expr="token_ids[position % 3]" if "token_ids[position % 3]" in line else "token_ids[position]"
    cases=""
    for method,step_name,last_expr in methods:
        cases+=f"""
        case 0x{method:08x}u: {{
            unsigned last = {last_expr};
            float *available = NULL;
            check({step_name}(&target_state,{token_expr},(int)position,last,&available)==0,91);
            check(available == (last ? target_state.logits : NULL),92);
            return target_state.logits;
        }}"""
    text=replace_once(text,line,line+cases)
    main.write_text(text)
