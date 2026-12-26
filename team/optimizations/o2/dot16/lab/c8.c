/* Call the release ABI exactly. One cold observation, then 12 warm windows.
 * The caller, input, guards and dynamic call sequence are identical for all. */
#include "guest.h"
#include "selected_gemv_c8.h"
extern void lab_c8_dot16(const int8_t *, void *);
extern const int8_t input[3][288], copy_input[3][288];
extern const int32_t expected[3][8][4];
typedef void (*kernel)(const int8_t *, void *);
#ifdef DOT8_SWEEP
extern void lab_c8_offset(const int8_t *,void *);
extern void lab_c8_slide(const int8_t *,void *);
static kernel const impl[]={xs_c8_gemv_8x32,xs_c8_gemv_8x32_rvv,lab_c8_dot16,
                            lab_c8_offset,lab_c8_slide};
#else
static kernel const impl[]={xs_c8_gemv_8x32,xs_c8_gemv_8x32_rvv,lab_c8_dot16};
#endif
static struct { uint64_t l[2]; int32_t y[8][4]; uint64_t r[2]; } sink __attribute__((aligned(64)));

int session_main(void) {
    unsigned m=selector;
    if (m>=sizeof(impl)/sizeof(*impl)) return 1;
    kernel k=impl[m];
    for (unsigned i=0;i<=12;i++) {
        unsigned d=i?(i-1)/4:0;
        unsigned n=i?16:1;
        const int8_t *x=input[d];
        memset(&sink,0x9a,sizeof(sink));
        __asm__ volatile("csrwi vcsr,0\n\tvsetivli zero,3,e32,m1,ta,ma":::"memory");
        struct stamp start=begin_window();
        for (unsigned j=0;j<n;j++) k(x,sink.y);
        struct stamp end=end_window();
        uint64_t ins=end.i-start.i,cyc=end.c-start.c;
        unsigned vl,vtype,vstart,vcsr;
        __asm__ volatile("csrr %0,vl\n\tcsrr %1,vtype\n\tcsrr %2,vstart\n\tcsrr %3,vcsr"
                     :"=r"(vl),"=r"(vtype),"=r"(vstart),"=r"(vcsr)::"memory");
        if (vl!=8 || vtype || vstart || vcsr!=7) return 2;
        if (memcmp(sink.y,expected[d],128) || memcmp(x,copy_input[d],288)) return 3;
        for (unsigned j=0;j<2;j++)
            if (sink.l[j]!=UINT64_C(0x9a9a9a9a9a9a9a9a)||sink.l[j]!=sink.r[j]) return 4;
        uint64_t row[]={m,i,0,0,cyc,ins,d,n,vl,vtype,vcsr,128};
        for (unsigned j=0;j<12;j++) report[i][j]=row[j];
    }
    publish(13);
    return 0;
}
