#ifndef VDOT_PREFIX_H
#define VDOT_PREFIX_H
#include "session.h"
#include "cache.h"

/* Entry, token IDs and session storage are disjoint. The caller retains the
 * immutable bound model. A miss leaves the empty destination unchanged. */
static inline size_t vdot_prefix_save(struct research_prefix *entry,size_t bytes,const int32_t *tokens,
                                      unsigned count,const struct kv_session *s) {
    if (!s || !s->storage || s->used!=count || !session_kv_bytes(s->capacity)) return 0;
    return research_prefix_capture_strided(entry,bytes,s->model,tokens,count,s->storage,
                                           s->storage+(size_t)6*s->capacity*288,s->capacity);
}
static inline int vdot_prefix_resume(const struct research_prefix *entry,size_t bytes,const int32_t *tokens,
                                     unsigned count,struct kv_session *s) {
    if (!s || !s->storage || s->used || !session_kv_bytes(s->capacity)) return 0;
    if (!research_prefix_restore_strided(entry,bytes,s->model,tokens,count,s->storage,
                                         s->storage+(size_t)6*s->capacity*288,s->capacity)) return 0;
    s->used=count;return 1;
}
#endif
