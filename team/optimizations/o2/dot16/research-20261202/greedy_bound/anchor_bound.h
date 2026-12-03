#ifndef RESEARCH_ANCHOR_BOUND_H
#define RESEARCH_ANCHOR_BOUND_H
#include "greedy_norm.h"

struct anchor_query {float score; double length, margin;};
/* w and ws point to one real row in the original packed-eight GS32 layout.
 * Immutable model metadata admits normal scales in [2^-30,2^10] or zero. */
static inline int anchor_query_init(struct anchor_query *out,const int8_t *w,const float *ws,
                                    const int8_t *x,const float *xs,float largest) {
    float score=0;
    unsigned squares[9],safe=1;
    for (unsigned g=0;g<9;++g) {
        int dot=0;
        unsigned sq=0;
        for (unsigned j=0;j<32;++j) {
            int a=x[g*32+j];
            dot+=a*w[g*256+j];
            sq+=(unsigned)(a*a);
        }
        squares[g]=sq;
        float sx=xs[g];
        safe &= sx==0 || (sx>=0x1p-30f && sx<=0x1p30f);
        float weighted=(float)dot*ws[g*8];
        score+=weighted*sx;
    }
    out->score=score;
    unsigned fcsr;
    __asm__ volatile("frcsr %0":"=r"(fcsr):"f"(score):"memory");
    if (!safe || fcsr>>5 || !(fcsr&1)) return 0;
    double sq=0;
    for (unsigned g=0;g<9;++g) { double scale=xs[g]; sq+=(double)squares[g]*scale*scale; }
    out->length=greedy_root(sq);
    out->margin=(1.0+out->length*(double)largest)*0x1p-14;
    __asm__ volatile("fscsr %0"::"r"(fcsr),"f"(out->margin):"memory");
    return 1;
}
static inline int anchor_cannot_win(const struct anchor_query *q,float radius,float best) {
    return (double)q->score+q->length*(double)radius+q->margin<(double)best;
}
#endif
