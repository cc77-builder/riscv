#ifndef RESEARCH_GREEDY_API_H
#define RESEARCH_GREEDY_API_H
#include <stdint.h>
struct r2_consumer_state;
struct greedy_result { uint32_t id, score_bits, skipped, certified; };
int research_compact_greedy_step(struct r2_consumer_state *state,int token,int position,
                                 unsigned bounded,float scratch[32000],struct greedy_result *pick);
#endif
