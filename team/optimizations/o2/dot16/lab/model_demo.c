/* A known prompt, an independent branch, and two output modes on the same
 * second token. Requires the trained XSQRS001 model, RV64 and VLEN=128. */
#include "vdot_final.h"
extern const unsigned char compact_model[],compact_end[];
__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0xac39b821);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");
    __builtin_unreachable();
}

struct session_work demo_work __attribute__((aligned(64)));
float demo_kv[2*12*288] __attribute__((aligned(64)));
static float copy_kv[2*12*288] __attribute__((aligned(64)));
volatile uint32_t demo_result[6];

int session_main(void) {
    struct kv_session s,t;
    struct vdot_pick selected;
    const size_t length=(uintptr_t)compact_end-(uintptr_t)compact_model;
    if (!vdot_bind(compact_model,length-1) || vdot_bind(compact_model,length)) return 1;
    if (session_init(&s,compact_model,demo_kv,sizeof demo_kv,1)) return 2;
    if (vdot_step(&demo_work,&s,1,0,VDOT_PROMPT_KV,NULL)) return 3;
    if (session_grow(&s,compact_model,demo_kv,sizeof demo_kv,2)) return 4;
    if (session_init(&t,compact_model,copy_kv,sizeof copy_kv,2) || session_fork(&s,&t)) return 5;
    if (s.used!=1 || t.used!=1 || !session_fork(&s,&t)) return 6;
    if (vdot_step(&demo_work,&s,9038,1,VDOT_GREEDY,&selected)) return 7;
    if (vdot_step(&demo_work,&t,9038,1,VDOT_LOGITS,NULL)) return 8;
    if (s.used!=2 || t.used!=2 || memcmp(demo_kv,copy_kv,sizeof demo_kv)) return 9;
    unsigned best=0,bits;
    for (unsigned i=1;i<32000;i++) if (demo_work.logits[i]>demo_work.logits[best]) best=i;
    memcpy(&bits,demo_work.logits+best,4);
    if (best!=selected.id || bits!=selected.bits || !selected.rows || selected.rows>32000) return 10;
    demo_result[0]=best;
    demo_result[1]=bits;
    demo_result[2]=selected.rows;
    demo_result[3]=s.used;
    demo_result[4]=t.used;
    demo_result[5]=sizeof demo_kv;
    return 0;
}
