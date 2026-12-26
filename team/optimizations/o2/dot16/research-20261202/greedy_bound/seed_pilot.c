#include "seed_cert.h"
extern const int8_t weights[],activation[];
extern const float input_scales[],activation_scales[],largest[];
extern const struct seed_bound entries[];
extern const uint32_t expected[][2];
static uint32_t accepted,score_bits;

int timed(unsigned mode) {
    unsigned row=mode ? 0u : 1u;
    union { float f; uint32_t u; } score;
    accepted=greedy_certify_seed(weights+row*32,input_scales+row,activation,activation_scales,
                                 entries[row],largest[0],&score.f);
    score_bits=score.u;
    return 1;
}

int verify(unsigned mode) {
    return accepted==expected[mode][0] && score_bits==expected[mode][1];
}
