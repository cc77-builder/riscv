/* Only reachable by the compact archive. All matrices are an integral
 * number of 8-row tiles. W1/W3 each run once for 96 tiles, with no padding. */
#include "packed_ws.h"
struct shared_args {
    const int8_t *q,*x;
    const float *scales,*xs;
    float *out;
    void *slots;
    uintptr_t tiles;
};
_Static_assert(offsetof(struct shared_args,tiles)==48,"tile-count argument");
extern void shared_dense_kernel(struct shared_args *);

__attribute__((noinline)) static void route_packed(float *out, QuantizedTensor *x,
        QuantizedTensor *w, int n, int d, int dot) {
    struct packed_ws_slot slots[8];
    if (dot && n==768 && d==288) {
        struct q768_packed_ws_context c={w->q,x->q,(const void *)w->s,x->s,out,slots,0};
        q768_dot16_whole8_narrow_packed_ws(&c);
    } else if (dot && n==288 && (d==288 || d==768)) {
        struct shared_args c={w->q,x->q,w->s,x->s,out,slots,(unsigned)d/8};
        shared_dense_kernel(&c);
    } else {
        /* Classifier and embedding use the separate tied-row path. */
        __builtin_trap();
    }
}
