#include <stdint.h>

/* Two independent states require all logits. Share a 32-row block in the
 * local cache before advancing through the matrix. The workspaces are private. */
struct context {
    const int8_t *weights, *x;
    const uint32_t *scales, *xs;
    uint32_t *out;
    void *slots;
    uintptr_t reserved;
};
extern const int8_t second_activation[];
extern const uint32_t second_activation_scales[];
extern void packed_kernel(const struct context *);
extern void chunk_kernel(const struct context *);
#ifdef REGISTER_PAIR
extern void register_pair_kernel(const struct context *);
#endif

void batch_probe(const struct context *base, unsigned blocked) {
#ifdef REGISTER_PAIR
    if (blocked) {
        register_pair_kernel(base);
        return;
    }
#endif
    unsigned rows_per_call = blocked ? 32 : ROWS;
    void (*kernel)(const struct context *) = blocked ? chunk_kernel : packed_kernel;
    struct context c = *base;
    for (unsigned row = 0; row < ROWS; row += rows_per_call) {
        c.weights = base->weights + row * GROUPS * 32;
        c.scales = base->scales + row * GROUPS;
        c.x = base->x;
        c.xs = base->xs;
        c.out = base->out + row;
        kernel(&c);
        c.x = second_activation;
        c.xs = second_activation_scales;
        c.out = base->out + ROWS + row;
        kernel(&c);
    }
}
