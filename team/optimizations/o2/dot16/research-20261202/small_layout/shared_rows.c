#include <stdint.h>
#include <stddef.h>
extern const int8_t weights[],activation[],template_row[];
extern const int8_t original_weights[];
extern const float original_scales[];
extern const float input_scales[],activation_scales[],expected[];
extern const uint16_t positions[];
extern void dense_all(void *),dense_only(void *);
extern void shared_group_scores(const float *,const float *,const float *,float *,unsigned);
#ifdef PRELOADED
extern void shared_preloaded_scores(const float *,const float *,const float *,float *,unsigned);
extern void shared_scatter(const float *,const uint16_t *,float *,unsigned);
#endif
static float computed[ROWS] __attribute__((aligned(64)));
static float output[ROWS] __attribute__((aligned(64)));
static unsigned char slots[128] __attribute__((aligned(64)));

int timed(unsigned method) {
    const void *args[]={weights,activation,input_scales,activation_scales,computed,slots,NULL};
    if (method==2) {
        args[0]=original_weights;args[2]=original_scales;args[4]=output;
        dense_all(args);
        return 1;
    }
    if (!method) dense_all(args);
    else {
        dense_only(args);
        float dots[9];
        for (unsigned g=0;g<9;++g) {
            int32_t dot=0;
            for (unsigned j=0;j<32;++j) dot+=(int)activation[g*32+j]*template_row[g*32+j];
            dots[g]=(float)dot;
        }
        const float *tail_scales=input_scales+DENSE_ROWS*9;
#ifdef PRELOADED
        if (method==3) {
            shared_preloaded_scores(dots,activation_scales,tail_scales,computed+DENSE_ROWS,(ROWS-DENSE_ROWS)/8);
            shared_scatter(computed,positions,output,ROWS);
            return 1;
        }
#endif
        shared_group_scores(dots,activation_scales,tail_scales,computed+DENSE_ROWS,(ROWS-DENSE_ROWS)/8);
    }
    for (unsigned i=0;i<ROWS;++i) output[positions[i]]=computed[i];
    return 1;
}
int verify(unsigned mode) {
    (void)mode;
    for (unsigned i=0;i<ROWS;++i) {
        union {float f;uint32_t u;} actual={.f=output[i]},want={.f=expected[i]};
        if (actual.u!=want.u) return 0;
    }
    return 1;
}
