/* Fork two independent continuations from one exact two-token prefix. */
#define main unused_observer_main
#include "observe.c"
#undef main
#include "state_layout.h"
#include "cache.h"

static void restart(Transformer *t) {
    free_run_state(&t->state);
    t->state = (RunState){0};
    malloc_run_state(&t->state, &t->config);
}

static void write_record(const void *data, size_t bytes) {
    require(fwrite(data, 1, bytes, stdout) == bytes, "complete binary record");
}

int main(void) {
    require(sizeof(float)==4 && sizeof(int)==4 && fesetround(FE_TONEAREST)==0, "binary32 RNE");
    Transformer t = {0};
    t.config = (Config){D,H,L,6,6,V,S};
    size_t weight_bytes;
    random_state = UINT32_C(0x53485041);
    unsigned char *weights = make_weights(&t, &weight_bytes);
    write_record(weights, weight_bytes);
    write_record(t.weights.token_embedding_table, (size_t)V*D*sizeof(float));
    malloc_run_state(&t.state, &t.config);
    const int32_t prefix[] = {1,7}, miss[] = {1,8}, suffix[] = {19,31999};
    size_t used = research_prefix_bytes(2);
    struct research_prefix *entry = malloc(used);
    unsigned char *gold = malloc(FULL_STATE_BYTES), *resumed = malloc(FULL_STATE_BYTES);
    require(entry && gold && resumed, "pilot allocations");
    for (int b=0; b<2; ++b) {
        restart(&t);
        for (int pos=0; pos<2; ++pos) {
            require(forward(&t,prefix[pos],pos)==t.state.logits, "prefix result");
            if (b==0) {
                require(full_save_state(&t.state, gold)==FULL_STATE_BYTES, "prefix snapshot");
                write_record(gold,FULL_STATE_BYTES);
            }
        }
        if (b==0) {
            require(research_prefix_capture(entry,used,weights,prefix,2,t.state.key_cache,t.state.value_cache)==used,
                    "capture exact prefix");
            require(!research_prefix_capture(entry,used-1,weights,miss,2,t.state.key_cache,t.state.value_cache),
                    "undersized capture");
        }
        require(forward(&t,suffix[b],2)==t.state.logits, "uninterrupted suffix");
        require(full_save_state(&t.state,gold)==FULL_STATE_BYTES, "full baseline state");
        restart(&t);
        require(!research_prefix_restore(entry,used,weights,miss,2,t.state.key_cache,t.state.value_cache) &&
                !research_prefix_restore(entry,used,&t,prefix,2,t.state.key_cache,t.state.value_cache) &&
                !research_prefix_restore(entry,used-1,weights,prefix,2,t.state.key_cache,t.state.value_cache),
                "reject incorrect prefix, model and size");
        require(full_save_state(&t.state,resumed)==FULL_STATE_BYTES, "fresh workspace");
        for (size_t i=0; i<FULL_STATE_BYTES; ++i) require(resumed[i]==0,"miss leaves workspace untouched");
        require(research_prefix_restore(entry,used,weights,prefix,2,t.state.key_cache,t.state.value_cache),
                "exact cache hit");
        require(forward(&t,suffix[b],2)==t.state.logits, "resumed branch");
        require(full_save_state(&t.state,resumed)==FULL_STATE_BYTES && !memcmp(gold,resumed,FULL_STATE_BYTES),
                "complete branched state matches independent replay");
        write_record(gold,FULL_STATE_BYTES);
    }
    uint64_t entry_bytes=used;
    write_record(&entry_bytes,sizeof(entry_bytes));
    require(fflush(stdout)==0,"reference flush");
    free(entry); free(gold); free(resumed); free_run_state(&t.state);
    free(t.weights.token_embedding_table); free(t.weights.q_tokens);
    free(t.weights.wq); free(t.weights.wk); free(t.weights.wv); free(t.weights.wo);
    free(t.weights.w1); free(t.weights.w2); free(t.weights.w3); free(weights);
    return 0;
}
