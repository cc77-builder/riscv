/* Return the original vocabulary ID and exact score for a fixed real-model sample. */
#include <stddef.h>
#include "anchor_bound.h"
extern const int8_t activation[],weights[];
extern const float activation_scales[],input_scales[],largest[],radii[];
extern const uint16_t original_ids[];
extern const uint32_t expected[];
extern void dense_sample(const void *),one_tile(const void *);
static float output[ROWS] __attribute__((aligned(64)));
static unsigned char slots[128] __attribute__((aligned(64)));
static unsigned best_id,scored;
static float best_score;

static void evaluate(unsigned first,unsigned count,void (*kernel)(const void *)) {
    const void *args[]={weights+(size_t)first*288,activation,input_scales+(size_t)first*9,
                        activation_scales,output+first,slots,NULL};
    kernel(args);
    for (unsigned i=first;i<first+count;++i) {
        unsigned id=original_ids[i];
        if (output[i]>best_score || (output[i]==best_score && id<best_id)) {
            best_score=output[i];best_id=id;
        }
    }
    scored+=count;
}
int timed(unsigned mode) {
    best_score=-__builtin_inff();best_id=0xffffffffu;scored=0;
    struct anchor_query q;
    const unsigned last=ROWS-1,base=last/8*8;
    if (mode && anchor_query_init(&q,weights+base*288+(last%8)*32,input_scales+base*9+(last%8),
                                  activation,activation_scales,largest[0])) {
        best_score=q.score;best_id=original_ids[last];
        for (unsigned i=0;i<ROWS;i+=8) {
            if (anchor_cannot_win(&q,radii[i/8],best_score)) break;
            evaluate(i,8,one_tile);
        }
    } else evaluate(0,ROWS,dense_sample);
    return 1;
}
int verify(unsigned mode) {
    union {float f;uint32_t u;} bits={.f=best_score};
    return best_id==expected[0] && bits.u==expected[1] && scored==expected[mode ? 3 : 2];
}
