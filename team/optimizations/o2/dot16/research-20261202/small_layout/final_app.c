/* Bare-metal sample. The host supplies token IDs only. All output is computed here. */
#include "vdot_final.h"
extern const unsigned char compact_model[],compact_end[];
extern const unsigned prompt_tokens[];
volatile unsigned prompt_length __attribute__((section(".data")))=12;
volatile unsigned fork_at __attribute__((section(".data")))=0;
volatile unsigned initial_capacity __attribute__((section(".data")))=1;
volatile uint64_t final_report[264];
struct session_work final_worker __attribute__((aligned(16)));
static float initial_kv[12*288*2] __attribute__((aligned(16)));
float final_kv[12*288*256] __attribute__((aligned(16)));
__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0x14629d31);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");__builtin_unreachable();
}
static uint64_t instructions(void) {
    uint64_t n;__asm__ volatile("rdinstret %0":"=r"(n)::"memory");return n;
}
int session_main(void) {
    unsigned length=prompt_length,cap=initial_capacity,branch=fork_at;
    if (length<1 || length>256 || cap>2 || cap>length || (branch && (branch!=cap || branch>=length))) return 1;
    const size_t bytes=(size_t)(compact_end-compact_model);
    uint64_t start=instructions();
    if (vdot_bind(compact_model,bytes)) return 2;
    final_report[1]=instructions()-start;
    struct kv_session s;
    if (session_init(&s,compact_model,cap?initial_kv:final_kv,cap?sizeof(initial_kv):sizeof(final_kv),cap?cap:256)) return 3;
    uint64_t total=0;
    for (unsigned i=0;i<length;++i) {
        if (cap && i==cap) {
            start=instructions();
            if (branch) {
                struct kv_session dest,alien;
                if (session_init(&dest,compact_model,final_kv,sizeof(final_kv),256)) return 4;
                alien=dest;alien.model=&s;
                if (!session_fork(&s,&alien) || !session_fork(&s,&s) || session_fork(&s,&dest)) return 5;
                s=dest;
            } else if (session_grow(&s,compact_model,final_kv,sizeof(final_kv),256)) return 6;
            final_report[3]=instructions()-start;
        }
        __asm__ volatile("csrwi fcsr,0":::"memory");
        start=instructions();
        int rc=vdot_step(&final_worker,&s,(int)prompt_tokens[i],i,i+1==length?VDOT_LOGITS:VDOT_PROMPT_KV,NULL);
        uint64_t delta=instructions()-start;
        unsigned flags;__asm__ volatile("frcsr %0":"=r"(flags)::"memory");
        if (rc || flags!=1 || s.used!=i+1) return 7;
        final_report[8+i]=delta;total+=delta;
    }
    final_report[0]=s.used;final_report[2]=total;final_report[4]=bytes;
    return 0;
}
