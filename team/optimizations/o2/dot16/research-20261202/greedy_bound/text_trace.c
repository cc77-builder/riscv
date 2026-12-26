/* Each process starts a fresh trained model and encodes one fixed test prompt. */
#define main unused_observer_main
#include "observe.c"
#undef main

int main(int argc,char **argv) {
    require(argc==4 && fesetround(FE_TONEAREST)==0,"checkpoint, tokenizer and text required");
    Transformer model={0};Tokenizer tokenizer={0};
    build_transformer(&model,argv[1]);build_tokenizer(&tokenizer,argv[2],32000);
    int tokens[256],count=0;
    require(strlen(argv[3])+4<256,"input fits tokenizer output buffer");
    encode(&tokenizer,argv[3],1,0,tokens,&count);
    require(count>=2 && count+2<=256 && tokens[0]==1,"encoded prompt extent");
    require(fwrite(&count,4,1,stdout)==1 && fwrite(tokens,4,count,stdout)==(size_t)count,"prompt IDs");
    for (int i=0;i<count+2;++i) {
        float *logits=forward(&model,tokens[i],i);
        if (i+1<count) continue;
        unsigned winner=(unsigned)sample_argmax(logits,32000);
        if (i<count+1) tokens[i+1]=(int)winner;
        require(fwrite(&winner,4,1,stdout)==1 && fwrite(model.state.xq.q,1,288,stdout)==288 &&
                fwrite(model.state.xq.s,4,9,stdout)==9 && fwrite(logits,4,32000,stdout)==32000,"complete score record");
    }
    free_tokenizer(&tokenizer);free_transformer(&model);
    return fflush(stdout)!=0;
}
