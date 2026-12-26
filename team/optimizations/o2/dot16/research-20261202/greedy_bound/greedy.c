/* The returned index and score implement the upstream greedy (temperature=0) contract. */
#include <stdint.h>
#include "greedy_norm.h"
extern const int8_t activation[288];
extern const float activation_scales[9], full_norm[];
extern float output[ROWS], tail_length, guard;
extern void packed_kernel(void *), pruned_kernel(void *);
extern unsigned char args[];
extern unsigned rejected_tiles;

struct decision { unsigned index, score; };
struct decision result;
void choose(unsigned candidate) {
    unsigned flags=0;
    int ready=0;
    if (candidate) {
        __asm__ volatile("frflags %0":"=r"(flags)::"memory");
        ready=greedy_norms(activation,activation_scales,full_norm[0],&tail_length,&guard);
        __asm__ volatile("fsflags %0"::"r"(flags):"memory");
    }
    if (ready) pruned_kernel(args);
    else packed_kernel(args);
    unsigned best=0;
    for (unsigned i=1;i<ROWS;++i) if (output[i]>output[best]) best=i;
    union { float f; unsigned u; } bits={.f=output[best]};
    result=(struct decision){best,bits.u};
}
