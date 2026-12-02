#include <stdint.h>
#include <klib.h>
#include "consumer_w2.h"
__thread int errno;
uintptr_t __stack_chk_guard=0x9157a6c2d384ef09ull;
unsigned char team_tls_area[96] __attribute__((aligned(16)));
volatile uint32_t target_control[3] __attribute__((section(".data"),used))={3,0,1};
volatile uint64_t target_report[64];
#define FIXTURE(x) extern const unsigned char fixture_##x[],fixture_##x##_end[]
FIXTURE(weights);FIXTURE(embedding);FIXTURE(packed);FIXTURE(tail_scales);FIXTURE(w2_packed);
extern const uint64_t gold_panel_scales[],gold_w2_scales[];
extern void research_prepare_k288(unsigned),research_prepare_k768(unsigned);
extern const void *research_scale_table(unsigned);
static uint64_t cycles(void) {uint64_t v;__asm__ volatile("fence iorw,iorw\nrdcycle %0\nfence iorw,iorw":"=r"(v)::"memory");return v;}
static uint64_t insts(void) {uint64_t v;__asm__ volatile("fence iorw,iorw\nrdinstret %0\nfence iorw,iorw":"=r"(v)::"memory");return v;}
static void fail(unsigned code,unsigned index) {
    target_report[0]=code;target_report[1]=index;
    if(target_control[2])printf("PACK_REJECT code=%u word=%u\n",code,index);
    __asm__ volatile("mv a0,%0\n.word 0x0005006b"::"r"((uintptr_t)code):"a0","memory");
    for(;;){}
}
void __stack_chk_fail(void) {fail(90,0);}
int team_forward_main(void) {
    unsigned mode=target_control[0];unsigned rvv=mode==0x52565753u;
    if(!rvv && mode!=0x42595753u)fail(80,0);
    uint64_t c=cycles(),i=insts();
    int rc=r2_w2_init(fixture_weights,fixture_weights_end-fixture_weights,
        fixture_embedding,fixture_embedding_end-fixture_embedding,fixture_packed,fixture_packed_end-fixture_packed,
        fixture_tail_scales,fixture_tail_scales_end-fixture_tail_scales,fixture_w2_packed,fixture_w2_packed_end-fixture_w2_packed);
    uint64_t i1=insts(),c1=cycles();
    if(rc)fail(81,0);
    target_report[4]=c1-c;target_report[5]=i1-i;
    c=cycles();i=insts();research_prepare_k288(rvv);i1=insts();c1=cycles();
    target_report[6]=c1-c;target_report[7]=i1-i;
    c=cycles();i=insts();research_prepare_k768(rvv);i1=insts();c1=cycles();
    target_report[8]=c1-c;target_report[9]=i1-i;
    if(target_control[2]) {
        printf("BIND cycles=%u instret=%u\n",(unsigned)target_report[4],(unsigned)target_report[5]);
        printf("PACK_SHAPE k=288 panels=172 cycles=%u instret=%u\n",(unsigned)target_report[6],(unsigned)target_report[7]);
        printf("PACK_SHAPE k=768 panels=6 cycles=%u instret=%u\n",(unsigned)target_report[8],(unsigned)target_report[9]);
    }
    typedef uint64_t word __attribute__((may_alias));
    const word *a=research_scale_table(288),*b=research_scale_table(768);
    for(unsigned n=0;n<1783296/8;++n)if(a[n]!=gold_panel_scales[n])fail(82,n);
    for(unsigned n=0;n<165888/8;++n)if(b[n]!=gold_w2_scales[n])fail(83,n);
    target_report[0]=0x5041434b;target_report[1]=mode;
    if(target_control[2])printf("PACKING_PASS bytes=1949184\n");
    return 0;
}
