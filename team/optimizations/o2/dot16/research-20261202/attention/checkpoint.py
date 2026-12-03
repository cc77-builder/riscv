"""Replay one reached prompt position with the original KV layout and per-head counters."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from build_forward import replace_once
from reuse_oracle import REVISION, FROZEN
from small_embedding.compact_guest import COMPACT_NQ

HERE=Path(__file__).resolve().parent
VALUES, BOTH, ALL_PHASES = 0x41545631, 0x41544231, 0x41545331


def prepare(source, receipt,ordered_softmax=False):
    receipt=receipt.resolve(strict=True)
    data=json.loads(receipt.read_text())
    rows=data["positions"]
    if (data["status"]!="PASS" or data["revision"]!=REVISION or len(rows)<3 or
            any(r["position"]!=i for i,r in enumerate(rows)) or
            any(rows[i]["sha256"]!=FROZEN[f"host-state-p{i}.bin"][1] for i in range(3))):
        raise ValueError("Expected reached positions from the qualified original model")
    previous, final=rows[-2:]
    for item,key in ((previous,"previous_file"),(final,"final_file")):
        name=f"host-state-p{item['position']}.bin"
        path=receipt.parent/name
        if data[key]!=name or path.stat().st_size!=3691424 or sha256(path.read_bytes()).hexdigest()!=item["sha256"]:
            raise ValueError("Invalid replay state")
    pos,token=final["position"],final["token"]
    assembly=source/"fixture.S"
    text=assembly.read_text()
    cut=text.index(".balign 16\n.global fixture_gold\n")
    assembly.write_text(text[:cut]+f"""
.balign 16
.global fixture_gold
.global fixture_gold_1
.global fixture_gold_2
fixture_gold:
fixture_gold_1:
fixture_gold_2:
.incbin "{receipt.parent/data['final_file']}"
.global fixture_gold_end
fixture_gold_end:
.section .data.attention,"aw",@progbits
.balign 64
.global target_guarded
target_guarded:
.zero 16
.global research_previous_state
research_previous_state:
.incbin "{receipt.parent/data['previous_file']}"
.zero 16
""")
    for name in ("scores.S","values.S"):
        shutil.copyfile(HERE/name,source/("attention_"+name))
    make=source/"Makefile"
    make.write_text(replace_once(make.read_text(),"SRCS = decode.S","SRCS = attention_values.S attention_scores.S decode.S"))
    c=source/"consumer.c";text=c.read_text()
    anchor='#include "consumer.inc"'
    counters="""
uint64_t research_atten_counters[7];
extern void research_attention_values_48(float *,const float *,const float *,unsigned,unsigned);
extern void research_attention_scores_48(float *,const float *,const float *,unsigned,unsigned,float);
static inline uint64_t atten_cycles(void) {
    uint64_t value;
    __asm__ volatile("fence iorw,iorw\\nrdcycle %0\\nfence iorw,iorw":"=r"(value)::"memory");
    return value;
}
static inline uint64_t atten_inst(void) {
    uint64_t value;
    __asm__ volatile("fence iorw,iorw\\nrdinstret %0\\nfence iorw,iorw":"=r"(value)::"memory");
    return value;
}
"""
    text=replace_once(text,anchor,counters+anchor)
    first=text.index("__attribute__((noinline)) float *research_direct_nq(")
    end=text.index("__attribute__((noinline)) float *research_direct_pq(",first)
    base=text[first:end]
    ordinary=replace_once(base,"consumer_direct_nq(&t,token,position);","consumer_direct_nq(&t,token,position,0);")
    new=base.replace("research_direct_nq(","research_atten_step(").replace("int token,int position) {","int token,int position,unsigned mode) {")
    new=replace_once(new,"consumer_direct_nq(&t,token,position);","consumer_direct_nq(&t,token,position,mode);")
    c.write_text(text[:first]+ordinary+new+text[end:])
    inc=source/"consumer.inc";text=inc.read_text()
    first=text.index("static float* consumer_direct_nq(");end=text.index("static float* consumer_direct_pq(",first)
    body=text[first:end]
    body=replace_once(body,"int token, int pos) {","int token, int pos, unsigned mode) {")
    a=body.index("            // iterate over all timesteps")
    b=body.index("            // softmax",a)
    c0=body.index("            // weighted sum",b)
    e=body.index("\n        }\n",c0)
    score,soft,val=body[a:b],body[b:c0],body[c0:e]
    methods=[(COMPACT_NQ,0),(VALUES,1),(BOTH,3)]
    if ordered_softmax:
        shutil.copyfile(HERE/"softmax.S",source/"attention_softmax.S")
        make.write_text(replace_once(make.read_text(),"SRCS = ","SRCS = attention_softmax.S "))
        c.write_text(replace_once(c.read_text(),'#include "consumer.inc"',
                                  'extern void research_ordered_softmax(float *,int);\n#include "consumer.inc"'))
        soft=replace_once(soft,"softmax(att, pos + 1);",
                          "if (mode & 4) research_ordered_softmax(att,pos+1); else softmax(att,pos+1);")
        methods.append((ALL_PHASES,7))
    block="""            uint64_t c0=atten_cycles(), i0=atten_inst();
            if (mode & 2) {
                const float *keys=s->key_cache+loff+(h/kv_mul)*head_size;
                research_attention_scores_48(att,keys,q,pos+1,kv_dim,sqrtf(head_size));
            } else {
"""+score+"""            }
            uint64_t i1=atten_inst(), c1=atten_cycles();
"""+soft+"""            uint64_t i2=atten_inst(), c2=atten_cycles();
            if (mode & 1) {
                const float *values=s->value_cache+loff+(h/kv_mul)*head_size;
                research_attention_values_48(s->xb+h*head_size,values,att,pos+1,kv_dim);
            } else {
"""+val+"""
            }
            uint64_t i3=atten_inst(), c3=atten_cycles();
            research_atten_counters[0]++;
            research_atten_counters[1]+=c1-c0; research_atten_counters[2]+=c2-c1; research_atten_counters[3]+=c3-c2;
            research_atten_counters[4]+=i1-i0; research_atten_counters[5]+=i2-i1; research_atten_counters[6]+=i3-i2;
"""
    inc.write_text(text[:first]+body[:a]+block+body[e:]+text[end:])
    main=source/"main.c";text=main.read_text()
    text=replace_once(text,"static const int token_ids[] = {1,7,19};","")
    text=replace_once(text,"struct target_guarded_state target_guarded __attribute__((aligned(16)));",
                      "extern struct target_guarded_state target_guarded;")
    text=replace_once(text,"extern float *research_direct_nq(", "extern uint64_t research_atten_counters[7];\nextern float *research_atten_step(struct r2_consumer_state *,int,int,unsigned);\nextern float *research_direct_nq(")
    a=text.index("    switch(method) {");b=text.index("        default: reject(88,0);",a)
    text=text[:a]+"    switch(method) {\n"+"".join(
        f"        case 0x{code:08x}u: return research_atten_step(&target_state,{token},{pos},{mode});\n"
        for code,mode in methods)+text[b:]
    text=replace_once(text,"research_tokens>=1 && research_tokens<=3","research_tokens==1")
    text=replace_once(text,"CONSUMER_BEGIN token=1 position=0",f"CONSUMER_BEGIN token={token} position={pos}")
    text=replace_once(text,"    complete_compare();",f"""
    for(unsigned i=0;i<7;++i) target_report[40+i]=research_atten_counters[i];
    target_report[47]={token}; target_report[48]={pos};
    if(uart) printf("ATTENTION heads=%u qk=%u softmax=%u values=%u qki=%u softmaxi=%u valuesi=%u\\n",
        (unsigned)target_report[40],(unsigned)target_report[41],(unsigned)target_report[42],
        (unsigned)target_report[43],(unsigned)target_report[44],(unsigned)target_report[45],(unsigned)target_report[46]);
    complete_compare();""")
    main.write_text(text)
    return dict(position=pos,token=token,previous_sha256=previous["sha256"],final_sha256=final["sha256"],
                upstream_receipt_sha256=sha256(receipt.read_bytes()).hexdigest())
