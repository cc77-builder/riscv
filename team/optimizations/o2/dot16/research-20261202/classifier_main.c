#include <stdint.h>
#include <klib.h>
#include "consumer_w2.h"

__thread int errno;
uintptr_t __stack_chk_guard=0x9157a6c2d384ef09ull;
unsigned char team_tls_area[96] __attribute__((aligned(16)));
volatile uint32_t target_control[3] __attribute__((section(".data"),used))={3,0,1};
volatile uint64_t target_report[64];

#define FIXTURE(x) extern const unsigned char fixture_##x[],fixture_##x##_end[]
FIXTURE(weights); FIXTURE(embedding); FIXTURE(packed); FIXTURE(tail_scales); FIXTURE(w2_packed);
extern const struct r2_consumer_state fixture_gold;
extern void research_class_only(unsigned, int8_t *, float *, float *);
_Static_assert(sizeof(struct r2_consumer_state)==R2_CONSUMER_STATE_BYTES,"upstream RunState extent");
_Static_assert(offsetof(struct r2_consumer_state,logits)+32000u*4+2u*6*256*288*4==R2_CONSUMER_STATE_BYTES,"logit span");

struct {
    uint64_t before[2];
    float logits[32000];
    uint64_t after[2];
} class_guarded __attribute__((aligned(64)));
static int8_t activation[288] __attribute__((aligned(64)));
static float scales[9] __attribute__((aligned(16)));
typedef uint32_t bits32 __attribute__((may_alias));
static const uint64_t guard=UINT64_C(0xb5e9c13f6a0742d8);

static inline uint64_t cycles(void) {
    uint64_t v;
    __asm__ volatile("fence iorw,iorw\nrdcycle %0\nfence iorw,iorw":"=r"(v)::"memory");
    return v;
}
static inline uint64_t insts(void) {
    uint64_t v;
    __asm__ volatile("fence iorw,iorw\nrdinstret %0\nfence iorw,iorw":"=r"(v)::"memory");
    return v;
}
static void fail(unsigned code,unsigned row) {
    target_report[6]=code; target_report[7]=row;
    if(target_control[2]) printf("CLASS_REJECT code=%u row=%u\n",code,row);
    __asm__ volatile("mv a0,%0\n.word 0x0005006b"::"r"((uintptr_t)code):"a0","memory");
    for(;;) {}
}
void __stack_chk_fail(void) { fail(90,0); }

int team_forward_main(void) {
    unsigned mode=target_control[0];
    if((mode!=0x434c5031u && mode!=0x434c5431u && mode!=0x434c5331u) ||
       target_control[1]>1 || target_control[2]>1) fail(80,0);
    if(r2_w2_init(fixture_weights,fixture_weights_end-fixture_weights,
                  fixture_embedding,fixture_embedding_end-fixture_embedding,
                  fixture_packed,fixture_packed_end-fixture_packed,
                  fixture_tail_scales,fixture_tail_scales_end-fixture_tail_scales,
                  fixture_w2_packed,fixture_w2_packed_end-fixture_w2_packed)) fail(81,0);

    bits32 *const actual=(bits32 *)class_guarded.logits;
    const bits32 *const expected=(const bits32 *)fixture_gold.logits;
    for(unsigned i=0;i<2;++i) class_guarded.before[i]=class_guarded.after[i]=guard;
    for(unsigned row=0;row<32000;++row) actual[row]=UINT32_C(0x7fc12345);
    memcpy(activation,fixture_gold.xq,sizeof(activation));
    memcpy(scales,fixture_gold.xs,sizeof(scales));
    errno=12345;
    __asm__ volatile("csrwi fcsr,0":::"memory");
    uint64_t c0=cycles(), i0=insts();
    research_class_only(mode,activation,scales,class_guarded.logits);
    uint64_t i1=insts(), c1=cycles();
    unsigned flags;
    __asm__ volatile("csrr %0,fcsr":"=r"(flags)::"memory");
    target_report[0]=0x434c4153; target_report[1]=mode; target_report[2]=32000;
    target_report[3]=flags; target_report[4]=c1-c0; target_report[5]=i1-i0;
    if(c1==c0 || i1==i0 || errno!=12345) fail(82,0);
    if(target_control[2])
        printf("CLASS_WINDOW rows=32000 cycles=%u instret=%u flags=%u\n",
               (unsigned)(c1-c0),(unsigned)(i1-i0),flags);
    if(target_control[1]) actual[31999]^=1u;
    for(unsigned row=0;row<32000;++row) if(actual[row]!=expected[row]) fail(94,row);
    if(memcmp(activation,fixture_gold.xq,sizeof(activation)) ||
       memcmp(scales,fixture_gold.xs,sizeof(scales))) fail(95,0);
    for(unsigned i=0;i<2;++i)
        if(class_guarded.before[i]!=guard || class_guarded.after[i]!=guard) fail(96,i);
    if(target_control[2]) printf("CLASS_PASS rows=32000 input_bytes=324 guard_bytes=32\n");
    return 0;
}
