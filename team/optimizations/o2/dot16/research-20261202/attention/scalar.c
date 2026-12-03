#include <stddef.h>
extern void *memset(void *, int, size_t);
void scalar_values(float *xb, const float *value, const float *att, unsigned count, unsigned stride) {
    memset(xb, 0, 48 * sizeof(float));
    for (unsigned t = 0; t < count; ++t) {
        const float *v = value + t * stride;
        float a = att[t];
        for (unsigned i = 0; i < 48; ++i) xb[i] += a * v[i];
    }
}

void scalar_scores(float *out, const float *key, const float *q, unsigned count, unsigned stride, float denom) {
    for (unsigned t = 0; t < count; ++t) {
        float sum = 0.0f;
        for (unsigned i = 0; i < 48; ++i) sum += q[i] * key[t*stride+i];
        out[t] = sum / denom;
    }
}
