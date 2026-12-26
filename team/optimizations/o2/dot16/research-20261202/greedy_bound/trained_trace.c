/* Export reached GS32 activations from the original quantized llama2.c forward. */
#define main unused_observer_main
#include "observe.c"
#undef main

int main(int argc,char **argv) {
    require(argc==2 && fesetround(FE_TONEAREST)==0,"checkpoint and RNE required");
    Transformer t={0};
    build_transformer(&t,argv[1]);
    require(t.config.dim==288 && t.config.hidden_dim==768 && t.config.n_layers==6 &&
            t.config.vocab_size==32000 && t.config.seq_len==256 && GS==32,"qualified model shape");
    unsigned token=1;
    for (int pos=0;pos<8;++pos) {
        float *logits=forward(&t,(int)token,pos);
        require(logits==t.state.logits,"complete trained forward");
        unsigned next=(unsigned)sample_argmax(logits,t.config.vocab_size);
        require(fwrite(&token,4,1,stdout)==1 && fwrite(&next,4,1,stdout)==1 &&
                fwrite(t.state.xq.q,1,288,stdout)==288 && fwrite(t.state.xq.s,4,9,stdout)==9 &&
                fwrite(logits,4,32000,stdout)==32000,"trained forward record");
        token=next;
    }
    free_transformer(&t);
    return fflush(stdout)!=0;
}
