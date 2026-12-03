#include <stdint.h>
extern void softmax(float *,int);
extern void research_ordered_softmax(float *,int);
extern const uint32_t fixture[], lengths[], rounds[];
extern const unsigned ncases;
__thread int errno;

struct control_record {uint32_t count, flags, mismatched, scalar_flags, vector_flags;};
volatile struct control_record control_result;
volatile uint32_t control_inject=0x53540000;
static float left[256],right[256];
static uint32_t bits(float v) {
    union {float f;uint32_t u;} x={.f=v};
    return x.u;
}
int compare_cases(void) {
    unsigned at=0;
    for(unsigned i=0;i<ncases;++i) {
        unsigned len=lengths[i];
        for(unsigned k=0;k<len;++k) {
            union { float f; uint32_t u; } v={.u=fixture[at+k]};
            left[k]=right[k]=v.f;
        }
        unsigned start=rounds[i]*32+(i&1 ? 8 : 0);
        unsigned a,b;
        __asm__ volatile("fscsr %0"::"r"(start):"memory");
        softmax(left,(int)len);
        __asm__ volatile("frcsr %0":"=r"(a)::"memory");
        __asm__ volatile("fscsr %0"::"r"(start):"memory");
        research_ordered_softmax(right,(int)len);
        __asm__ volatile("frcsr %0":"=r"(b)::"memory");
        control_result.scalar_flags=a; control_result.vector_flags=b;
        control_result.flags|=a&31;
        if(a!=b) return 1;
        for(unsigned k=0;k<len;++k) {
            unsigned flip=(control_inject&1) && i+1==ncases && k+1==len;
            if(bits(left[k])!=(bits(right[k])^flip)) {
                control_result.mismatched=k+1;
                return 1;
            }
        }
        control_result.count=i+1;
        at+=len;
    }
    return 0;
}
