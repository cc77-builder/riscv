#include "guest.h"

#define DECL(n) extern int traps##n(void); \
    extern void mix##n(const int8_t *,uint8_t *,unsigned); \
    extern const uint8_t answers##n[TRIALS][240]
DECL(8);
DECL(16);
extern const int8_t pairs[TRIALS][32];
static uint8_t dst[TRIALS][240] __attribute__((aligned(64)));
int session_main(void) {
    unsigned m=selector;
    if (m>1) return 1;
    void (*fn)(const int8_t *,uint8_t *,unsigned)=m?mix16:mix8;
    const void *gold=m?(const void *)answers16:(const void *)answers8;
    struct stamp start=begin_window();
    fn(&pairs[0][0],&dst[0][0],TRIALS);
    struct stamp end=end_window();
    unsigned vl,vtype,vstart,vcsr;
    __asm__ volatile("csrr %0,vl\n\tcsrr %1,vtype\n\tcsrr %2,vstart\n\tcsrr %3,vcsr"
                    :"=r"(vl),"=r"(vtype),"=r"(vstart),"=r"(vcsr)::"memory");
    if (vl!=(m?16u:8u) || vtype || vstart || vcsr!=5 || flags()) return 2;
    if (memcmp(dst,gold,sizeof(dst))) return 3;
    if ((m?traps16:traps8)()) return 4;
    uint64_t row[]={m,0,0,0,end.c-start.c,end.i-start.i,vl,TRIALS,TRIALS*7,TRIALS*7,8,sizeof(dst)};
    for (unsigned j=0;j<12;j++) report[0][j]=row[j];
    publish(1);
    return 0;
}
