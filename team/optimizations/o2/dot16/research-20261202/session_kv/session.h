#ifndef RESEARCH_KV_SESSION_H
#define RESEARCH_KV_SESSION_H
#include <stddef.h>
#include <stdint.h>
#include <string.h>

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

/* Copy an explicitly selected causal prefix into an empty session. */
static inline int session_fork(const struct kv_session *src,struct kv_session *dst) {
    if (!src || !dst || !src->model || src->model!=dst->model || dst->used ||
        !src->storage || !dst->storage || !session_kv_bytes(src->capacity) ||
        !session_kv_bytes(dst->capacity) || src->used>src->capacity || src->used>dst->capacity) return -1;
    uintptr_t a=(uintptr_t)src->storage,b=(uintptr_t)dst->storage;
    if ((a<=b && b-a<session_kv_bytes(src->capacity)) ||
        (a>b && a-b<session_kv_bytes(dst->capacity))) return -1;
    size_t live=(size_t)src->used*288*sizeof(float);
    for (unsigned slab=0;slab<12;++slab)
        memcpy(dst->storage+(size_t)slab*dst->capacity*288,src->storage+(size_t)slab*src->capacity*288,live);
    dst->used=src->used;
    return 0;
}

/* Borrow a larger allocation from the same caller. Private KV consists of 12
 * slabs (six key, six value) with one old or new capacity stride per slab. */
static inline int session_grow(struct kv_session *s,const void *model,float *dst,size_t bytes,unsigned capacity) {
    size_t required=session_kv_bytes(capacity);
    if (!s || !model || s->model!=model || !s->storage || !s->capacity || s->used>s->capacity ||
        !dst || ((uintptr_t)dst&15) || capacity<=s->capacity || !required || bytes<required) return -1;
    uintptr_t previous=(uintptr_t)s->storage, next=(uintptr_t)dst;
    if ((next>previous && next-previous<session_kv_bytes(s->capacity)) ||
        (next<previous && previous-next<required)) return -1;
    if (s->used) {
        size_t live=(size_t)s->used*288*sizeof(float);
        for (unsigned slab=12;slab--;) {
            float *dest=dst+(size_t)slab*capacity*288;
            float *src=s->storage+(size_t)slab*s->capacity*288;
            if (dest!=src) memmove(dest,src,live);
        }
    }
    s->storage=dst;
    s->capacity=capacity;
    return 0;
}
#endif
