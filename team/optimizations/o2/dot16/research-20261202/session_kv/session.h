#ifndef RESEARCH_KV_SESSION_H
#define RESEARCH_KV_SESSION_H
#include <stddef.h>
#include <stdint.h>

/* One workspace per active worker. Outputs are valid until that worker's next
 * call. Each session owns its KV storage and tracks its next causal position. */
struct session_work {
    float x[288],xb[288],xb2[288],hb[768],hb2[768];
    int8_t xq[288]; float xs[9]; int8_t hq[768]; float hs[24];
    float q[288],k[288],v[288],att[6*256],logits[32000];
};
struct kv_session {
    const void *model;
    float *storage;
    unsigned capacity,used;
};
_Static_assert(sizeof(struct session_work)==148388,"shared scratch with one scale per GS32 group");
static inline size_t session_kv_bytes(unsigned capacity) {
    return capacity && capacity<=256 ? (size_t)capacity*2*6*288*sizeof(float) : 0;
}
static inline int session_init(struct kv_session *s,const void *model,float *storage,size_t bytes,unsigned capacity) {
    size_t needed=session_kv_bytes(capacity);
    if (!s || !model || !storage || ((uintptr_t)storage&15) || !needed || bytes<needed) return -1;
    *s=(struct kv_session){model,storage,capacity,0};
    return 0;
}
static inline int session_ready(const struct kv_session *s,const void *model,unsigned position) {
    return s && s->model==model && s->used==position && position<s->capacity;
}
#endif
