/* Last-layer final-head scores and probabilities from the original trained forward. */
#define main unused_observer_main
#include "observe.c"
#undef main
#include "state_layout.h"

int main(int argc,char **argv) {
    require(argc==3 && fesetround(FE_TONEAREST)==0,"checkpoint and context");
    int length=atoi(argv[2]);
    require(length>=1 && length<=256,"context range");
    Transformer t={0};
    build_transformer(&t,argv[1]);
    require(GS==32 && t.config.dim==D && t.config.n_layers==L && t.config.n_heads==6 &&
            t.config.n_kv_heads==6 && t.config.seq_len==S && t.config.vocab_size==V,"trained model shape");
    uint32_t trajectory[256];int token=1;
    for(int pos=0;pos<length;++pos) {
        trajectory[pos]=(uint32_t)token;
        token=sample_argmax(forward(&t,token,pos),V);
    }
    unsigned char *state=malloc(FULL_STATE_BYTES);
    require(state && full_save_state(&t.state,state)==FULL_STATE_BYTES,"complete trained state");
    require(fwrite(trajectory,4,length,stdout)==(size_t)length,"trajectory");
    require(fwrite(state,1,FULL_STATE_BYTES,stdout)==FULL_STATE_BYTES,"state");
    const float *q=t.state.q+240;
    for(int pos=0;pos<length;++pos) {
        const float *k=t.state.key_cache+(5*S+pos)*D+240;
        float score=0.0f;
        for(unsigned j=0;j<48;++j) score+=q[j]*k[j];
        score/=sqrtf(48.0f);
        require(fwrite(&score,4,1,stdout)==1,"pre-softmax score");
    }
    free(state);
    free_transformer(&t);
    return fflush(stdout)!=0;
}
