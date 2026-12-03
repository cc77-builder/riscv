#ifndef RESEARCH_GREEDY_NORM_H
#define RESEARCH_GREEDY_NORM_H
#include <stdint.h>
static inline double greedy_root(double n) {
    double result;
    __asm__("fsqrt.d %0,%1":"=f"(result):"f"(n));
    return result;
}

/* RNE on the fixed finite-weight model. The guard accounts for rounding both
 * the GS32 result and the upper bound; see the proof alongside this source. */
static inline int greedy_norms(const int8_t *x,const float *scales,float full_norm,
                               float *tail_length,float *guard) {
    double total=0,tail=0;
    for (unsigned g=0;g<9;++g) {
        unsigned sum=0;
        for (unsigned i=0;i<32;++i) {
            int v=x[g*32+i];
            sum+=(unsigned)(v*v);
        }
        double s=scales[g],norm=(double)sum*s*s;
        total+=norm;
        if (g>=3) tail+=norm;
    }
    if (!(total<1.e20 && full_norm<1.e10f)) return 0;
    *tail_length=(float)greedy_root(tail);
    *guard=(float)((1.0+(double)full_norm*greedy_root(total))*0x1p-15);
    return 1;
}
#endif
