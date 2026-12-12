#ifndef XS_C8_FAST_H
#define XS_C8_FAST_H

/* Bare metal RV64 lp64d, VS enabled, VLEN=128 only. Arguments point at
 * distinct 16-byte aligned buffers of 288 and 128 bytes. See CONTRACT.md.
 * The original xs_c8_gemv_8x32 entry and its profile are unchanged. */
#include "selected_gemv_c8.h"
#if XS_C8_GEMV_API_VERSION != 1
#error "Need the C8 API version 1 header"
#endif

#define XS_C8_FAST_API_VERSION 1
#if XS_C8_GEMV_FORCE_RVV
#define xs_c8_fast_8x32 xs_c8_gemv_8x32_rvv
#define xs_c8_fast16_8x32 xs_c8_gemv_8x32_rvv
#else
/* The default fast path uses only the competition's 8-byte dot. */
void xs_c8_fast_8x32(const int8_t *packed_ax, void *output_slots);
/* Explicit opt-in. Requires the independent dot16 extension. */
void xs_c8_fast16_8x32(const int8_t *packed_ax, void *output_slots);
#endif

#endif
