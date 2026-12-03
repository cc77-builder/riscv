/* Time capture and restore from cold resident input, then check the copied bytes. */
#include "cache.h"

#define TOKENS 2u
#define KV_WORDS (PREFIX_LAYERS * PREFIX_LIMIT * PREFIX_WIDTH)
#define LIVE_WORDS (TOKENS * PREFIX_WIDTH)
#define DATA_BYTES (2u * PREFIX_LAYERS * LIVE_WORDS * sizeof(float))
#define ENTRY_BYTES (sizeof(struct research_prefix) + TOKENS * sizeof(int32_t) + DATA_BYTES)

extern const float source_key[], source_value[];
extern const uint32_t expected[];
extern const unsigned char model_id;
extern const struct research_prefix stored;
static const int32_t ids[TOKENS] = {1,7};
static float key[KV_WORDS], value[KV_WORDS];
static struct {
    uint64_t before[2];
    unsigned char buffer[ENTRY_BYTES];
    uint64_t after[2];
} result;
typedef uint32_t word __attribute__((may_alias));

int timed(unsigned mode) {
    if (mode == 0)
        return research_prefix_capture((struct research_prefix *)result.buffer,ENTRY_BYTES,&model_id,
                                       ids,TOKENS,source_key,source_value)==ENTRY_BYTES;
    return research_prefix_restore(&stored,ENTRY_BYTES,&model_id,ids,TOKENS,key,value);
}

int verify(unsigned mode) {
    const struct research_prefix *entry = (const struct research_prefix *)result.buffer;
    if (mode == 0 && (entry->tag!=stored.tag || entry->model!=&model_id || entry->count!=TOKENS ||
                      memcmp(entry->bytes,ids,sizeof(ids)) || result.before[0] || result.before[1] ||
                      result.after[0] || result.after[1])) return 0;
    const word *payload = (const word *)(result.buffer+sizeof(struct research_prefix)+sizeof(ids));
    for (unsigned l=0; l<PREFIX_LAYERS; ++l) {
        unsigned offset=l*PREFIX_LIMIT*PREFIX_WIDTH;
        const word *k=mode ? (const word *)(key+offset) : payload+2*l*LIVE_WORDS;
        const word *v=mode ? (const word *)(value+offset) : payload+(2*l+1)*LIVE_WORDS;
        const word *gold=expected+2*l*LIVE_WORDS;
        for (unsigned i=0; i<LIVE_WORDS; ++i)
            if (k[i]!=gold[i] || v[i]!=gold[LIVE_WORDS+i]) return 0;
        if (mode && (k[LIVE_WORDS] || v[LIVE_WORDS])) return 0;
    }
    return 1;
}
