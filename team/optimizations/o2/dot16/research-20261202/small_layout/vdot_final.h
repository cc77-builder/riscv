#ifndef VDOT_FINAL_H
#define VDOT_FINAL_H
#include "session.h"

/* Bind one immutable, 64-byte-aligned XSQRB001 model before creating sessions.
 * A worker is exclusive to one in-flight call. Rebinding invalidates old sessions. */
enum vdot_output { VDOT_PROMPT_KV, VDOT_LOGITS, VDOT_GREEDY };
struct vdot_pick { unsigned id,bits,rows; };
int vdot_bind(const void *model,size_t bytes);
int vdot_step(struct session_work *,struct kv_session *,int token,unsigned position,
              enum vdot_output output,struct vdot_pick *pick);
#endif
