/* Independent one-token prompts, always starting from an empty upstream state. */
#define main unused_observer_main
#include "observe.c"
#undef main
#include "state_layout.h"

static void emit(const void *data,size_t size) {
    require(fwrite(data,1,size,stdout)==size,"complete survey record");
}

int main(int argc,char **argv) {
    require(argc>=2 && fesetround(FE_TONEAREST)==0,"RNE and at least one prompt");
    int full=!strcmp(argv[1],"--full");
    int variant=full && argc>=4 && (!strcmp(argv[2],"--duplicate-last") || !strcmp(argv[2],"--double-last"));
    require(!full || argc>=3+variant,"full state request needs a token");
    unsigned char *snapshot=full ? malloc(FULL_STATE_BYTES) : NULL;
    require(!full || snapshot,"full state allocation");
    Transformer t={0};
    t.config=(Config){D,H,L,6,6,V,S};
    random_state=UINT32_C(0x53485041);
    size_t weight_bytes;
    unsigned char *weights=make_weights(&t,&weight_bytes);
    emit(weights,weight_bytes);
    emit(t.weights.token_embedding_table,(size_t)V*D*sizeof(float));
    if (variant) {
        const float factor=!strcmp(argv[2],"--double-last") ? 2.0f : 1.0f;
        QuantizedTensor *tied=t.weights.wcls;
        require(tied==t.weights.q_tokens,"tied classifier and embedding");
        memcpy(tied->q,tied->q+(V-1)*D,D);
        for (unsigned g=0;g<D/32;++g) tied->s[g]=factor*tied->s[(V-1)*(D/32)+g];
        for (unsigned j=0;j<D;++j) t.weights.token_embedding_table[j]=(float)tied->q[j]*tied->s[j/32];
    }
    for (int i=1+full+variant;i<argc;++i) {
        char *end=NULL;
        long token=strtol(argv[i],&end,10);
        require(end && !*end && token>=0 && token<V,"valid token");
        t.state=(RunState){0};
        malloc_run_state(&t.state,&t.config);
        require(forward(&t,(int)token,0)==t.state.logits,"complete independent forward");
        if (full) {
            require(full_save_state(&t.state,snapshot)==FULL_STATE_BYTES,"full state");
            emit(snapshot,FULL_STATE_BYTES);
        } else {
            emit(t.state.xq.q,288);
            emit(t.state.xq.s,9*sizeof(float));
            emit(t.state.logits,V*sizeof(float));
        }
        free_run_state(&t.state);
    }
    require(!fflush(stdout),"flush survey");
    free(t.weights.token_embedding_table); free(t.weights.q_tokens);
    free(t.weights.wq); free(t.weights.wk); free(t.weights.wv); free(t.weights.wo);
    free(t.weights.w1); free(t.weights.w2); free(t.weights.w3); free(weights); free(snapshot);
    return 0;
}
