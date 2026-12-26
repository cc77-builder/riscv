/* In-memory exact-prefix cache for the fixed 6-layer, 288-wide, 256-position
 * model. The entry, token array and active state must be disjoint. The caller
 * owns an aligned buffer and keeps the selected model immutable while entries
 * exist. A restored workspace starts zeroed and continues at position count. */
#ifndef RESEARCH_PREFIX_CACHE_H
#define RESEARCH_PREFIX_CACHE_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum { PREFIX_LAYERS = 6, PREFIX_LIMIT = 256, PREFIX_WIDTH = 288 };
struct research_prefix {
    const void *model;
    unsigned count;
    uint32_t tag;
    unsigned char bytes[];
};

static inline size_t research_prefix_bytes(unsigned count) {
    if (!count || count >= PREFIX_LIMIT) return 0;
    return sizeof(struct research_prefix) + count * sizeof(int32_t)
           + 2u * PREFIX_LAYERS * count * PREFIX_WIDTH * sizeof(float);
}

static inline size_t research_prefix_capture_strided(struct research_prefix *entry, size_t capacity,
        const void *model, const int32_t *tokens, unsigned count, const float *key, const float *value,
        unsigned stride) {
    size_t need = research_prefix_bytes(count);
    if (!need || count>stride || stride>PREFIX_LIMIT || capacity < need || !entry || !model || !tokens || !key || !value) return 0;
    for (unsigned i = 0; i < count; ++i) if ((uint32_t)tokens[i] >= 32000u) return 0;
    size_t token_bytes = count * sizeof(*tokens);
    memcpy(entry->bytes, tokens, token_bytes);
    unsigned char *dst = entry->bytes + token_bytes;
    size_t layer_bytes = count * PREFIX_WIDTH * sizeof(float);
    for (unsigned l = 0; l < PREFIX_LAYERS; ++l) {
        size_t start = l * stride * PREFIX_WIDTH;
        memcpy(dst, key + start, layer_bytes);
        memcpy(dst + layer_bytes, value + start, layer_bytes);
        dst += 2 * layer_bytes;
    }
    entry->model = model;
    entry->count = count;
    entry->tag = UINT32_C(0x4b565031);
    return need;
}

static inline int research_prefix_restore_strided(const struct research_prefix *entry, size_t capacity,
        const void *model, const int32_t *tokens, unsigned count, float *key, float *value,unsigned stride) {
    size_t need = research_prefix_bytes(count);
    if (!need || count>stride || stride>PREFIX_LIMIT || capacity < need || !entry || !model || !tokens || !key || !value ||
        entry->tag != UINT32_C(0x4b565031) || entry->model != model || entry->count != count)
        return 0;
    size_t token_bytes = count * sizeof(*tokens);
    if (memcmp(tokens, entry->bytes, token_bytes) != 0) return 0;
    const unsigned char *src = entry->bytes + token_bytes;
    size_t layer_bytes = count * PREFIX_WIDTH * sizeof(float);
    for (unsigned l = 0; l < PREFIX_LAYERS; ++l) {
        size_t start = l * stride * PREFIX_WIDTH;
        memcpy(key + start, src, layer_bytes);
        memcpy(value + start, src + layer_bytes, layer_bytes);
        src += 2 * layer_bytes;
    }
    return 1;
}
static inline size_t research_prefix_capture(struct research_prefix *entry,size_t capacity,const void *model,
        const int32_t *tokens,unsigned count,const float *key,const float *value) {
    return research_prefix_capture_strided(entry,capacity,model,tokens,count,key,value,PREFIX_LIMIT);
}
static inline int research_prefix_restore(const struct research_prefix *entry,size_t capacity,const void *model,
        const int32_t *tokens,unsigned count,float *key,float *value) {
    return research_prefix_restore_strided(entry,capacity,model,tokens,count,key,value,PREFIX_LIMIT);
}
#endif
