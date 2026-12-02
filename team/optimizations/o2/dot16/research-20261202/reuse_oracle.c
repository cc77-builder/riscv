/* Native uninterrupted forward reference. Stdout is a fixed-size binary stream. */
#define main unused_observer_main
#include "observe.c"
#undef main
#include "state_layout.h"

static void emit(const void *data, size_t bytes) {
    require(fwrite(data, 1, bytes, stdout) == bytes, "complete binary reference record");
}

int main(int argc, char **argv) {
    require(argc == 2, "one token count");
    char *end;
    long count = strtol(argv[1], &end, 10);
    require(*end == '\0' && count >= 3 && count <= S, "token count within KV cache");
    require(sizeof(float) == 4 && fesetround(FE_TONEAREST) == 0, "binary32 RNE");
    Transformer t = {0};
    t.config = (Config){D,H,L,6,6,V,S};
    size_t bytes;
    random_state = UINT32_C(0x53485041);
    unsigned char *weights = make_weights(&t, &bytes);
    emit(weights, bytes);
    emit(t.weights.token_embedding_table, (size_t)V * D * sizeof(float));
    malloc_run_state(&t.state, &t.config);
    unsigned char *snapshot = malloc(FULL_STATE_BYTES);
    require(snapshot != NULL, "snapshot allocation");
    const int tokens[] = {1,7,19};
    for (int pos = 0; pos < count; ++pos) {
        float *logits = forward(&t, tokens[pos % 3], pos);
        require(logits == t.state.logits, "original forward result");
        for (int i = 0; i < V; ++i) require(isfinite(logits[i]), "finite logits");
        require(full_save_state(&t.state, snapshot) == FULL_STATE_BYTES, "complete state");
        emit(snapshot, FULL_STATE_BYTES);
    }
    require(fflush(stdout) == 0, "binary reference flush");
    free(snapshot);
    free_run_state(&t.state);
    free(t.weights.token_embedding_table);
    free(t.weights.q_tokens);
    free(t.weights.wq); free(t.weights.wk); free(t.weights.wv); free(t.weights.wo);
    free(t.weights.w1); free(t.weights.w2); free(t.weights.w3);
    free(weights);
    return 0;
}
