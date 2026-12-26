#ifndef RESEARCH_GREEDY_SEED_CERT_H
#define RESEARCH_GREEDY_SEED_CERT_H
#include "greedy_norm.h"

struct seed_bound { float competitor_dot_upper, seed_squared_norm_upper; };

static inline int greedy_projection_bound(const int32_t dots[9],const uint32_t squares[9],
        const float *ws,const float *xs,struct seed_bound bound,float largest,float score) {
    double inner=0,activation_sq=0;
    for (unsigned g=0;g<9;++g) {
        double sx=xs[g],sw=ws[8*g];
        inner+=(double)dots[g]*sw*sx;
        activation_sq+=(double)squares[g]*sx*sx;
    }
    double weight_sq=bound.seed_squared_norm_upper;
    if (!(weight_sq>0 && weight_sq<1.e20 && activation_sq<1.e20 && inner>=0 && largest<1.e10f))
        return 0;
    /* Any nonnegative projection coefficient is valid. Using the stored
     * upper weight norm in the residual also bounds the exact original norm. */
    double alpha=inner/weight_sq, length=alpha*alpha*weight_sq;
    double residual=activation_sq-2.0*alpha*inner+length;
    residual+=(1.0+activation_sq+length)*0x1p-34;
    if (!(residual>=0)) return 0;
    double upper=alpha*(double)bound.competitor_dot_upper+greedy_root(residual)*(double)largest;
    double margin=(1.0+greedy_root(activation_sq)*(double)largest)*0x1p-15;
    return (double)score>upper+margin;
}

/* The caller binds the offline table to immutable classifier weights.
 * w points at the hinted lane in the first packed eight-row GS32 tile group;
 * the next group for that lane is 256 bytes away. */
static inline int greedy_certify_seed(const int8_t *w,const float *ws,const int8_t *x,const float *xs,
        struct seed_bound bound,float largest,float *score) {
    int32_t dots[9];
    uint32_t squares[9];
    float result=0;
    for (unsigned g=0;g<9;++g) {
        int dot=0;
        unsigned sq=0;
        for (unsigned j=0;j<32;++j) {
            int a=x[g*32+j];
            dot+=a*w[g*256+j];
            sq+=(unsigned)(a*a);
        }
        dots[g]=dot;
        squares[g]=sq;
        float weighted=(float)dot*ws[8*g];
        result+=weighted*xs[g];
    }
    *score=result;
    unsigned fcsr;
    __asm__ volatile("frcsr %0":"=r"(fcsr)::"memory");
    int pass=(fcsr>>5)==0 && greedy_projection_bound(dots,squares,ws,xs,bound,largest,result);
    __asm__ volatile("fscsr %0"::"r"(fcsr):"memory");
    return pass;
}
#endif
