#include <stdint.h>
#include <klib.h>
#include <string.h>
#include "packed_ws.h"
__thread int errno;
uintptr_t __stack_chk_guard=0x9157a6c2d384ef09ull;
unsigned char team_tls_area[96] __attribute__((aligned(16)));
volatile uint32_t target_control[3] __attribute__((section(".data"),used))={3,0,1};
volatile uint64_t target_report[64];
#define SHAPE(K) extern const int8_t w##K[],trans##K[],act##K[]; \
    extern const float ws##K[],xs##K[],gold##K[]
SHAPE(288); SHAPE(768);
extern void research_quad_expand(int8_t *,const int8_t *,unsigned);
extern void research_quad_pack_rvv(uint8_t *,const int8_t *,unsigned);
typedef void grouped_fn(const void *,const int8_t *,const void *,const float *,float *,unsigned,unsigned);
extern grouped_fn research_quad_grouped,research_quad_schedule;
static float output[2][288] __attribute__((aligned(64)));
static int8_t expanded[768*4] __attribute__((aligned(64)));
static uint8_t repacked[288*768] __attribute__((aligned(64)));
static uint64_t cycles(void) {uint64_t v;__asm__ volatile("fence iorw,iorw\nrdcycle %0\nfence iorw,iorw":"=r"(v)::"memory");return v;}
static uint64_t insts(void) {uint64_t v;__asm__ volatile("fence iorw,iorw\nrdinstret %0\nfence iorw,iorw":"=r"(v)::"memory");return v;}
static void fail(unsigned code,unsigned at) {
    target_report[0]=code;target_report[1]=at;
    if(target_control[2])printf("SCHEDULE_REJECT code=%u at=%u\n",code,at);
    __asm__ volatile("mv a0,%0\n.word 0x0005006b"::"r"((uintptr_t)code):"a0","memory");
    for(;;){}
}
void __stack_chk_fail(void) {fail(90,0);}
static void run_shape(unsigned k,const int8_t *w,const int8_t *trans,const int8_t *x,
                      const float *ws,const float *xs,const float *gold,unsigned mode) {
    unsigned groups=k/32;
    struct packed_ws_slot slots[8];
    unsigned ix=k==288?8:24;
    for (unsigned token=0;token<2;++token) {
        const int8_t *activation=x+token*k;const float *scale=xs+token*groups;
        float *out=output[token];__asm__ volatile("csrwi fcsr,0":::"memory");
        uint64_t c=cycles(),i=insts();
        if(mode==0) {
            if(k==288) {
                struct q288_packed_ws_context ctx={w,activation,(const void*)ws,scale,out,slots,0};
                q288_dot16_whole8_narrow_packed_ws(&ctx);
            } else {
                struct q768_packed_ws_context ctx={w,activation,(const void*)ws,scale,out,slots,0};
                q768_dot16_whole8_narrow_packed_ws(&ctx);
            }
        } else {
            research_quad_expand(expanded,activation,groups);
            grouped_fn *kernel=mode==1?research_quad_schedule:research_quad_grouped;
            kernel(trans,expanded,ws,scale,out,groups,36);
        }
        uint64_t i1=insts(),c1=cycles();unsigned flags;__asm__ volatile("frcsr %0":"=r"(flags)::"memory");
        target_report[ix+3*token]=c1-c;target_report[ix+3*token+1]=i1-i;target_report[ix+3*token+2]=flags;
    }
    if(memcmp(output,gold,sizeof(output)))fail(81,k);
    uint64_t c=cycles(),i=insts();
    research_quad_pack_rvv(repacked,w,288*k/256);
    uint64_t i1=insts(),c1=cycles();
    if(memcmp(repacked,trans,288*k))fail(82,k);
    target_report[ix+6]=c1-c;target_report[ix+7]=i1-i;
    if(target_control[2]) {
        for(unsigned t=0;t<2;++t)
            printf("SHAPE k=%u token=%u cycles=%u instret=%u flags=%u\n",k,t,(unsigned)target_report[ix+3*t],
                   (unsigned)target_report[ix+3*t+1],(unsigned)target_report[ix+3*t+2]);
        printf("REPACK k=%u cycles=%u instret=%u\n",k,(unsigned)(c1-c),(unsigned)(i1-i));
    }
}
static void measure_expand(unsigned k,const int8_t *x,unsigned ix) {
    for(unsigned token=0;token<2;++token) {
        const int8_t *src=x+token*k;
        uint64_t start=cycles(),begin=insts();
        research_quad_expand(expanded,src,k/32);
        uint64_t end_i=insts(),end=cycles();
        target_report[ix+2*token]=end-start;target_report[ix+2*token+1]=end_i-begin;
        for(unsigned j=0;j<k;++j)for(unsigned lane=0;lane<4;++lane)
            if(expanded[(j/4)*16+lane*4+j%4]!=src[j])fail(83,j);
        if(target_control[2])printf("EXPAND k=%u token=%u cycles=%u instret=%u\n",k,token,(unsigned)(end-start),(unsigned)(end_i-begin));
    }
}
int team_forward_main(void) {
    unsigned method=target_control[0],mode;
    if(method==0x45585031u) {
        measure_expand(288,act288,8);measure_expand(768,act768,24);
        target_report[0]=0x45585031u;target_report[1]=method;
        if(target_control[2])printf("EXPAND_PASS shapes=2 tokens=2\n");
        return 0;
    }
    if(method==0x4e575331u)mode=0;
    else if(method==0x47505258u)mode=1;
    else if(method==0x51443432u)mode=2;
    else {fail(80,method);return 1;}
    run_shape(288,w288,trans288,act288,ws288,xs288,gold288,mode);
    run_shape(768,w768,trans768,act768,ws768,xs768,gold768,mode);
    target_report[0]=0x53434844;target_report[1]=method;
    if(target_control[2])printf("SCHEDULE_PASS rows=288 shapes=2 tokens=2\n");
    return 0;
}
