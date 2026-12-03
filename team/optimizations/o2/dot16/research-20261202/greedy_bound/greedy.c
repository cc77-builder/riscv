/* The returned index and score implement the upstream greedy (temperature=0) contract. */
#include <stdint.h>
extern const int8_t activation[288];
extern const float activation_scales[9], full_norm[];
extern float output[ROWS], tail_length, guard;
extern void packed_kernel(void *), pruned_kernel(void *);
extern unsigned char args[];
extern unsigned rejected_tiles;
static inline double root(double n) {
    double ans;
    __asm__("fsqrt.d %0,%1":"=f"(ans):"f"(n));
    return ans;
}

static int prepare_bound(void) {
    double total=0,tail=0;
    for (unsigned g=0;g<9;++g) {
        unsigned sum=0;
        for (unsigned i=0;i<32;++i) {
            int x=activation[g*32+i];
            sum+=(unsigned)(x*x);
        }
        double s=activation_scales[g], norm=(double)sum*s*s;
        total+=norm;
        if (g>=3) tail+=norm;
    }
    if (!(total<1.e20 && full_norm[0]<1.e10f)) return 0;
    tail_length=(float)root(tail);
    guard=(float)((1.0+(double)full_norm[0]*root(total))*0x1p-15);
    return 1;
}

struct decision { unsigned index, score; };
struct decision result;
void choose(unsigned candidate) {
    unsigned flags=0;
    int ready=0;
    if (candidate) {
        __asm__ volatile("frflags %0":"=r"(flags)::"memory");
        ready=prepare_bound();
        __asm__ volatile("fsflags %0"::"r"(flags):"memory");
    }
    if (ready) pruned_kernel(args);
    else packed_kernel(args);
    unsigned best=0;
    for (unsigned i=1;i<ROWS;++i) if (output[i]>output[best]) best=i;
    union { float f; unsigned u; } bits={.f=output[best]};
    result=(struct decision){best,bits.u};
}
