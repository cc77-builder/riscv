/* Standard 288-output GS32 GEMV. The first six pointers of every assembly
 * entry have identical offsets. The seventh word is reserved and zero. */
#include "guest.h"
struct args {
    const int8_t *w,*x;
    const float *ws,*xs;
    float *y;
    void *slots;
    uintptr_t reserved;
};
_Static_assert(sizeof(struct args)==56 && offsetof(struct args,slots)==40,"assembly ABI");
typedef void (*kernel)(struct args *);
#include "methods.h"
static struct {
    uint64_t before[2]; float y[288]; uint64_t middle[2];
    int32_t slots[8][4]; uint64_t after[2];
} buf __attribute__((aligned(64)));

int session_main(void) {
    unsigned m=selector;
    if (m>=sizeof(methods)/sizeof(methods[0])) return 1;
    struct trial t=methods[m];
    struct args a={t.w,t.x,t.ws,t.xs,buf.y,buf.slots,0};
    memset(&buf,0xc5,sizeof(buf));
    __asm__ volatile("csrwi fcsr,0\n\tcsrwi vstart,0\n\tcsrwi vcsr,7":::"memory");
    struct stamp start=begin_window();
    t.fn(&a);
    struct stamp end=end_window();
    uint64_t ins=end.i-start.i,c=end.c-start.c;
    unsigned vl,vtype,vstart,vcsr,f=flags();
    __asm__ volatile("csrr %0,vl\n\tcsrr %1,vtype\n\tcsrr %2,vstart\n\tcsrr %3,vcsr"
                     :"=r"(vl),"=r"(vtype),"=r"(vstart),"=r"(vcsr)::"memory");
    if (vl!=8 || vtype || vstart || vcsr!=7 || f!=1) return 2;
    if (memcmp(buf.y,t.gold,sizeof(buf.y))) return 3;
    if (memcmp(buf.slots,t.dots,sizeof(buf.slots))) return 4;
    for (unsigned j=0;j<2;j++)
        if (buf.before[j]!=UINT64_C(0xc5c5c5c5c5c5c5c5) ||
            buf.before[j]!=buf.middle[j] || buf.before[j]!=buf.after[j]) return 5;
    uint64_t row[]={m,0,0,0,c,ins,t.k,288,vl,vcsr,f,1280};
    for (unsigned j=0;j<12;j++) report[0][j]=row[j];
    publish(1);
    return 0;
}
