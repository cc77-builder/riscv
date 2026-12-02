#include <stdint.h>
#include <string.h>
#include <klib.h>
#include "packed_ws.h"

enum { PANELS=16, ROWS=288, K=288, GROUPS=9 };
__thread int errno;
uintptr_t __stack_chk_guard=0x9157a6c2d384ef09ull;
unsigned char team_tls_area[96] __attribute__((aligned(16)));
volatile uint32_t target_control[3] __attribute__((section(".data"),used))={3,0,1};
volatile uint64_t target_report[64];
extern const int8_t w288[],trans288[],act288[];
extern const float ws288[],xs288[],gold288[];
extern void research_quad_expand(int8_t *,const int8_t *,unsigned);
typedef void grouped_fn(const void *,const int8_t *,const void *,const float *,float *,unsigned,unsigned);
extern grouped_fn research_quad_grouped,research_quad_schedule;
static float output[2][PANELS*ROWS] __attribute__((aligned(64)));
static int8_t expanded[4*K] __attribute__((aligned(64)));

static uint64_t cycles(void) {
    uint64_t n;
    __asm__ volatile("fence iorw,iorw\nrdcycle %0\nfence iorw,iorw":"=r"(n)::"memory");
    return n;
}
static uint64_t retired(void) {
    uint64_t n;
    __asm__ volatile("fence iorw,iorw\nrdinstret %0\nfence iorw,iorw":"=r"(n)::"memory");
    return n;
}
static void fail(unsigned code) {
    target_report[0]=code;
    if(target_control[2])printf("STREAM_REJECT code=%u\n",code);
    __asm__ volatile("mv a0,%0\n.word 0x0005006b"::"r"((uintptr_t)code):"a0","memory");
    for(;;){}
}
void __stack_chk_fail(void) {fail(90);}

int team_forward_main(void) {
    unsigned method=target_control[0];
    unsigned packed=(method==0x4e575331u);
    if(!packed && method!=0x47505258u && method!=0x51443432u)fail(80);
    grouped_fn *entry=method==0x47505258u?research_quad_schedule:research_quad_grouped;
    struct packed_ws_slot slots[8];

    for(unsigned token=0;token<2;++token) {
        const int8_t *activation=act288+token*K;
        const float *scales=xs288+token*GROUPS;
        __asm__ volatile("csrwi fcsr,0":::"memory");
        uint64_t c0=cycles(),i0=retired();
        if(!packed)research_quad_expand(expanded,activation,GROUPS);
        for(unsigned panel=0;panel<PANELS;++panel) {
            float *out=output[token]+panel*ROWS;
            const float *ws=ws288+panel*ROWS*GROUPS;
            if(packed) {
                struct q288_packed_ws_context ctx={w288+panel*ROWS*K,activation,(const void*)ws,scales,out,slots,0};
                q288_dot16_whole8_narrow_packed_ws(&ctx);
            } else {
                entry(trans288+panel*ROWS*K,expanded,ws,scales,out,GROUPS,ROWS/8);
            }
        }
        uint64_t i1=retired(),c1=cycles();
        unsigned flags;
        __asm__ volatile("frcsr %0":"=r"(flags)::"memory");
        target_report[4+token*3]=c1-c0;
        target_report[5+token*3]=i1-i0;
        target_report[6+token*3]=flags;
    }
    if(memcmp(output,gold288,sizeof(output)))fail(81);
    for(unsigned t=0;t<2;++t) {
        if(target_report[6+t*3])fail(82);
        if(target_control[2])printf("STREAM token=%u panels=%u cycles=%u instret=%u flags=%u\n",
                t,PANELS,(unsigned)target_report[4+t*3],(unsigned)target_report[5+t*3],(unsigned)target_report[6+t*3]);
    }
    target_report[0]=0x5354524du;target_report[1]=method;target_report[2]=PANELS;
    if(target_control[2])printf("STREAM_PASS rows=4608 tokens=2\n");
    return 0;
}
