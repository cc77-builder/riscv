"""Compile a separately selectable greedy-only forward and exact decision checks."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import numpy as np
from build_forward import replace_once
from greedy_bound.certificate import bounds,unpack_model
from greedy_bound.kernel import pruning_kernel
from reuse_oracle import FROZEN
from study_forward import class_kernel

HERE=Path(__file__).resolve().parent
FULL,BOUNDED,CERTIFIED=0x47524631,0x47524231,0x47525331
LOGITS_BEGIN,LOGITS_END=24480,152480


def public_state(full):
    return full[:LOGITS_BEGIN]+bytes(LOGITS_END-LOGITS_BEGIN)+full[LOGITS_END:]


def prepare(source,fixture,seed_receipt=None):
    raw=(fixture/"weights.bin").read_bytes()
    if sha256(raw).hexdigest()!=FROZEN["weights.bin"][1]:raise ValueError("Unqualified weights")
    tile,largest=bounds(*unpack_model(raw))
    table=source/"greedy-norms.bin"
    table.write_bytes(tile.tobytes()+largest.tobytes())
    methods=[FULL,BOUNDED]
    extra={}
    if seed_receipt:
        receipt=json.loads(seed_receipt.read_text())
        path=seed_receipt.resolve().with_name("seed-bounds.bin")
        content=path.read_bytes()
        if (receipt["status"]!="PASS" or receipt["format"]!="greedy-seed-dot-upper-v1" or
            (receipt["rows"],receipt["columns"],receipt["directed_competitors"])!=(32000,2,32000*31999) or
            receipt["model_sha256"]!=sha256(raw).hexdigest() or receipt["table_bytes"]!=len(content) or
            len(content)!=32000*8 or sha256(content).hexdigest()!=receipt["table_sha256"] or
            receipt["generator_sha256"]!=sha256((HERE/"projection.py").read_bytes()).hexdigest()):
            raise ValueError("Projection bounds do not match the fixed classifier and exporter")
        with (source/"fixture.S").open("a") as f:
            f.write(f'.balign 64\n.global greedy_seed_table\ngreedy_seed_table:\n.incbin "{path}"\n')
        shutil.copyfile(HERE/"seed_cert.h",source/"seed_cert.h")
        methods.append(CERTIFIED)
        extra["seed_table"]=receipt
    with (source/"fixture.S").open("a") as f:
        f.write(f'.balign 64\n.global greedy_tile_norms\ngreedy_tile_norms:\n.incbin "{table}",0,16000\n'
                f'.global greedy_full_norm\ngreedy_full_norm:\n.incbin "{table}",16000,4\n')
    original=(source/"packed.S").read_text()
    entry="q288_dot16_whole8_narrow_packed_ws"
    dense=class_kernel(original,entry,"research_greedy_full",4000)
    pruned=pruning_kernel(class_kernel(original,entry,"research_greedy_pruned",4000))
    for old,new in (("  la t4, tile_norms","  ld t4, 56(a0)"),
                    ("  la t6, tail_length\n  flw ft4, 0(t6)","  flw ft4, 64(a0)"),
                    ("  la t6, guard\n  flw ft5, 0(t6)","  flw ft5, 68(a0)"),
                    ("  li t6, 0xff800000\n  fmv.w.x ft1, t6\n  fmv.s ft6, ft1",
                     "  flw ft1, 72(a0)\n  fsub.s ft6, ft1, ft5"),
                    ("  la t6, rejected_tiles\n  sw t3, 0(t6)","  sw t3, 76(a0)")):
        pruned=replace_once(pruned,old,new)
    (source/"greedy_kernels.S").write_text(".option norvc\n.option norelax\n.text\n"+dense+pruned)
    make=source/"Makefile";make.write_text(replace_once(make.read_text(),"SRCS = ","SRCS = greedy_kernels.S "))
    for n in ("greedy_norm.h","greedy_api.h"):
        shutil.copyfile(HERE/n,source/n)
    shutil.copyfile(HERE/"consumer.inc",source/"greedy_consumer.inc")
    with (source/"consumer.c").open("a") as f:
        if seed_receipt:f.write("\n#define RESEARCH_SEED_CERT 1\n")
        f.write('\n#include "greedy_consumer.inc"\n')
    oracle=[]
    for pos in range(3):
        name=f"host-state-p{pos}.bin";state=(fixture/name).read_bytes()
        if sha256(state).hexdigest()!=FROZEN[name][1]:raise ValueError("Unqualified upstream state")
        scores=np.frombuffer(state,"<f4",32000,LOGITS_BEGIN);winner=int(np.argmax(scores))
        oracle.append(dict(id=winner,score_bits=int(scores.view("<u4")[winner]),upstream_sha256=FROZEN[name][1],
                           public_sha256=sha256(public_state(state)).hexdigest()))
    main=source/"main.c";text=main.read_text()
    mark="static void complete_compare(void) {"
    declarations="""#include "greedy_api.h"
static float greedy_scratch[32000] __attribute__((aligned(64)));
static struct greedy_result decisions[3];
static unsigned greedy_active;
"""
    declarations+="static const uint32_t greedy_gold[3][2]={"+",".join(
        "{"+f"{v['id']}u,0x{v['score_bits']:08x}u"+"}" for v in oracle)+"};\n"
    text=replace_once(text,mark,declarations+mark)
    a="    const alias_word *actual="
    validation="""    if (greedy_active) {
        const unsigned char *observed=(const unsigned char*)&target_state;
        for(unsigned i=0;i<research_tokens;++i) {
            target_report[40+3*i]=decisions[i].id;
            target_report[41+3*i]=decisions[i].score_bits;
            target_report[42+3*i]=decisions[i].skipped;
            if(uart) printf("GREEDY pos=%u id=%u score=%08x skipped=%u\\n",i,
                            decisions[i].id,decisions[i].score_bits,decisions[i].skipped);
            if(decisions[i].id!=greedy_gold[i][0] || decisions[i].score_bits!=greedy_gold[i][1]) reject(97,i);
        }
        _Static_assert(offsetof(struct r2_consumer_state,logits)==24480 &&
                       offsetof(struct r2_consumer_state,key)==152480,"fixed public state");
        for(unsigned i=0;i<R2_CONSUMER_STATE_BYTES;i+=8) {
            alias_word want=0;
            if(i<24480 || i>=152480) want=*(const alias_word*)(expected+i);
            if(*(const alias_word*)(observed+i)!=want) reject(94,i);
        }
        target_report[8]=R2_CONSUMER_STATE_BYTES;
        return;
    }
"""
    if seed_receipt:
        marker="            if(decisions[i].id!=greedy_gold"
        detail="""            target_report[50+i]=decisions[i].certified;
            if(uart && greedy_active==3) printf("SEED_CERT pos=%u pass=%u\\n",i,decisions[i].certified);
"""
        validation=replace_once(validation,marker,detail+marker)
    text=replace_once(text,a,validation+a)
    cases=""
    for bounded,method in enumerate(methods):
        cases+=f"""        case 0x{method:08x}u:
            greedy_active={bounded+1};
            check(research_compact_greedy_step(&target_state,token_ids[position],(int)position,{bounded},
                                               greedy_scratch,&decisions[position])==0,98);
            return target_state.logits;
"""
    text=replace_once(text,"        default: reject(88,0);",cases+"        default: reject(88,0);")
    old="    if(negative)((unsigned char*)&target_state.logits[31999])[0]^=1;"
    main.write_text(replace_once(text,old,"    if(negative && greedy_active) decisions[research_tokens-1].score_bits^=1;\n    else "+old.strip()))
    return dict(methods=methods,oracle=oracle,norm_bytes=table.stat().st_size,norm_sha256=sha256(table.read_bytes()).hexdigest(),
                scratch_bytes=128000,public_logits="untouched",**extra)
