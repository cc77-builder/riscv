/* Bare-metal sample. The host supplies token IDs only. All output is computed here. */
#include "vdot_final.h"
#ifdef VDOT_KEYED_PREFIX
#include "vdot_prefix.h"
static unsigned char prefix_entry[27672] __attribute__((aligned(16)));
#endif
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
#ifdef VDOT_KEYED_PREFIX
                struct research_prefix *entry=(void *)prefix_entry;
                const int32_t *ids=(const int32_t *)prompt_tokens;
                uint64_t save_start=instructions();
                if (cap!=2 || research_prefix_bytes(cap)!=sizeof(prefix_entry) ||
                    vdot_prefix_save(entry,sizeof(prefix_entry),ids,cap,&s)!=sizeof(prefix_entry)) return 8;
                final_report[6]=instructions()-save_start;
                uint64_t hit_start=instructions();
                if (!vdot_prefix_resume(entry,sizeof(prefix_entry),ids,cap,&dest)) return 9;
                final_report[5]=instructions()-hit_start;
                struct kv_session miss=dest;miss.used=0;
                if (vdot_prefix_resume(entry,sizeof(prefix_entry),ids,cap,&alien) ||
                    vdot_prefix_resume(entry,sizeof(prefix_entry),ids+1,cap,&miss) ||
                    vdot_prefix_resume(entry,sizeof(prefix_entry)-1,ids,cap,&miss) || miss.used ||
                    vdot_prefix_resume(entry,sizeof(prefix_entry),ids,cap,&dest)) return 10;
#else
                if (!session_fork(&s,&alien) || !session_fork(&s,&s) || session_fork(&s,&dest)) return 5;
#endif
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
