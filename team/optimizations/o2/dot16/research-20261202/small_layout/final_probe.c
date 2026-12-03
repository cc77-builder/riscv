/* External client for the shipped static library. Host compares the saved fields. */
#include "vdot_final.h"
extern const unsigned char compact_model[],compact_end[];
volatile unsigned probe_mode __attribute__((section(".data")))=1;
#ifdef FINAL_NATIVE
extern volatile unsigned anchor_mode,anchor_uart;
extern void anchor_print(const uint64_t *,unsigned);
extern const unsigned char expected_fields[];
static uint64_t cycles(void) {
    uint64_t n;__asm__ volatile("fence iorw,iorw\n\trdcycle %0\n\tfence iorw,iorw":"=r"(n)::"memory");return n;
}
#endif
volatile uint64_t probe_report[24];
static struct session_work w __attribute__((aligned(16)));
static float a[12*288*2] __attribute__((aligned(16))), b[12*288*3] __attribute__((aligned(16)));
unsigned char probe_trace[835852];
#ifndef FINAL_NATIVE
__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0xac39b821);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");__builtin_unreachable();
}
#endif
static uint64_t count(void) {
    uint64_t n;__asm__ volatile("rdinstret %0":"=r"(n)::"memory");return n;
}
#ifdef FINAL_NATIVE
int anchor_run(void) {
    unsigned mode=anchor_mode;
    unsigned length=1;
    uint64_t before=cycles();
#else
int session_main(void) {
    unsigned mode=probe_mode;
    unsigned length=5;
#endif
    if (mode!=VDOT_GREEDY && mode!=VDOT_LOGITS) return 1;
    uint64_t start=count();
    if (vdot_bind(compact_model,compact_end-compact_model)) return 2;
    probe_report[1]=count()-start;
#ifdef FINAL_NATIVE
    uint64_t bind_cycles=cycles()-before;
#endif
    struct kv_session sessions[2];
    if (session_init(sessions,compact_model,a,sizeof(a),2) || session_init(sessions+1,compact_model,b,sizeof(b),3)) return 3;
    unsigned order[]={0,1,0,1,1},tokens[]={1,31999,9038,1,7};size_t at=0;
    for (unsigned i=0;i<length;++i) {
        struct kv_session *s=sessions+order[i];struct vdot_pick pick={0};
        if (!vdot_step(&w,s,tokens[i],s->used+1,mode,&pick) ||
            (mode==VDOT_GREEDY && !vdot_step(&w,s,tokens[i],s->used,mode,NULL))) return 4;
        __asm__ volatile("csrwi fcsr,0":::"memory");
#ifdef FINAL_NATIVE
        before=cycles();
#endif
        start=count();
        int rc=vdot_step(&w,s,tokens[i],s->used,mode,mode==VDOT_GREEDY?&pick:NULL);
        probe_report[2+i]=count()-start;
#ifdef FINAL_NATIVE
        uint64_t forward_cycles=cycles()-before;
#endif
        unsigned flags;__asm__ volatile("frcsr %0":"=r"(flags)::"memory");
        if (rc || flags!=1) return 5;
        probe_report[7+i]=pick.id;probe_report[12+i]=pick.bits;probe_report[17+i]=pick.rows;
#define SAVE(ptr,n) do {size_t amount=(n);if (at+amount>sizeof(probe_trace)) return 6;memcpy(probe_trace+at,ptr,amount);at+=amount;} while(0)
        SAVE(&w,offsetof(struct session_work,att));
        if (mode==VDOT_LOGITS) {SAVE(w.logits,sizeof(w.logits));}
        for (unsigned h=0;h<6;++h) {
            unsigned stride=s->capacity,used=s->used;
            SAVE(w.att+h*stride,used*4);
            SAVE(s->storage+h*stride*288,used*288*4);
            SAVE(s->storage+(h+6)*stride*288,used*288*4);
        }
#undef SAVE
        probe_report[0]=i+1;
#ifdef FINAL_NATIVE
        if (mode==VDOT_LOGITS) {
            if (at!=156092 || memcmp(probe_trace,expected_fields,at)) return 7;
        } else {
            if (at!=28092 || memcmp(probe_trace,expected_fields,14244) ||
                memcmp(probe_trace+14244,expected_fields+14244+128000,at-14244)) return 7;
        }
        unsigned best=0;const float *scores=(const float *)(expected_fields+14244);
        for (unsigned j=1;j<32000;++j) if (scores[j]>scores[best]) best=j;
        unsigned bits;memcpy(&bits,scores+best,4);
        if (mode==VDOT_GREEDY && (pick.id!=best || pick.bits!=bits)) return 8;
        uint64_t fields[]={mode,0,bind_cycles,probe_report[1],forward_cycles,probe_report[2],
                           flags,best,bits,mode==VDOT_GREEDY?pick.rows:32000,156092};
        if (anchor_uart) anchor_print(fields,11);
        probe_report[7]=best;probe_report[12]=bits;probe_report[17]=fields[9];
#endif
    }
    probe_report[22]=at;return 0;
}
