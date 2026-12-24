#include <am.h>
#include <klib.h>
#include "vecmix.h"
extern unsigned long vecmix_run(void);
int main(void) {
    unsigned long digest = vecmix_run();
    printf("VECMIX seed=%d cases=%d digest=%08x%08x\n", VECMIX_SEED, VECMIX_COUNT,
           (unsigned)(digest >> 32), (unsigned)digest);
    return 0;
}
