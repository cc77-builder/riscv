/* External C client. This file cannot call the laboratory symbols. */
#include "guest.h"
#include <xs_c8_fast.h>
extern const int8_t vectors[][288];
extern const uint8_t answers[][128];
static int8_t source[288+128] __attribute__((aligned(64)));
static uint8_t dest[128+128] __attribute__((aligned(64)));
static int intact(const void *base, unsigned begin, unsigned end, unsigned bytes) {
    const uint8_t *p=base;
    unsigned mismatch=0;
    for (unsigned i=0;i<begin;i++) mismatch|=p[i]^0xa5;
    for (unsigned i=end;i<bytes;i++) mismatch|=p[i]^0xa5;
    return mismatch==0;
}
int session_main(void) {
    unsigned vl=0,vt=0,vs=0,vc=0;
    for (unsigned i=0;i<TRIALS;i++) {
        unsigned s=16+16*(i%4),d=16+16*((i/4)%4);
        memset(source,0xa5,sizeof source);
        memset(dest,0xa5,sizeof dest);
        memcpy(source+s,vectors[i],288);
        __asm__ volatile("csrwi vcsr,0\n\tvsetivli zero,3,e32,m1,ta,ma":::"memory");
#if USE_WIDE
        xs_c8_fast16_8x32(source+s,dest+d);
#else
        xs_c8_fast_8x32(source+s,dest+d);
#endif
        __asm__ volatile("csrr %0,vl\n\tcsrr %1,vtype\n\tcsrr %2,vstart\n\tcsrr %3,vcsr"
                         :"=r"(vl),"=r"(vt),"=r"(vs),"=r"(vc)::"memory");
        if (vl!=8 || vt!=0 || vs!=0 || vc!=7) return 11;
        if (memcmp(source+s,vectors[i],288)) return 12;
        if (memcmp(dest+d,answers[i],128)) return 13;
        if (!intact(source,s,s+288,sizeof source) || !intact(dest,d,d+128,sizeof dest)) return 14;
    }
    report[0][0]=TRIALS;
    report[0][1]=vl;
    report[0][2]=vc;
    report[0][3]=USE_WIDE;
    report[0][4]=XS_C8_GEMV_FORCE_RVV;
    publish(1);
    return 0;
}
