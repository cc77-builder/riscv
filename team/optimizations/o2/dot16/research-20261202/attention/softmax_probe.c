#include <stdint.h>
extern float scores[];
extern const uint32_t expected[];
extern void softmax(float *,int);
extern void research_ordered_softmax(float *,int);
__thread int errno;

int timed(unsigned mode) {
    if (mode) research_ordered_softmax(scores,COUNT);
    else softmax(scores,COUNT);
    return 1;
}

int verify(unsigned mode) {
    (void)mode;
    for (unsigned i=0;i<COUNT;++i) {
        union { float f; uint32_t bits; } value={.f=scores[i]};
        if (value.bits!=expected[i]) return 0;
    }
    return 1;
}
