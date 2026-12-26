/* Common RV64 guest support. Program output and reference checks are outside
 * the two counter windows. Pass uart=0 only to the independent NEMU runner. */
#ifndef LAB_GUEST_H
#define LAB_GUEST_H
#include <stdint.h>
#include <stddef.h>
#include <string.h>

__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0x9157a6c2d384ef09);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");
    __builtin_unreachable();
}
volatile uint32_t selector __attribute__((section(".data")))=0;
volatile uint32_t uart __attribute__((section(".data")))=0;
volatile uint64_t report[128][12];
extern void __am_uartlite_putchar(char);
/* Follow the submission counter order. All counter accesses are directly
 * surrounded by fences, with no compiler-inserted instructions in between. */
struct stamp { uint64_t c,i; };
static inline __attribute__((always_inline)) struct stamp begin_window(void) {
    struct stamp t;
    __asm__ volatile("fence rw,rw\n\trdinstret %0\n\tfence rw,rw\n\trdcycle %1\n\tfence rw,rw"
                     :"=r"(t.i),"=r"(t.c)::"memory");
    return t;
}
static inline __attribute__((always_inline)) struct stamp end_window(void) {
    struct stamp t;
    __asm__ volatile("fence rw,rw\n\trdcycle %0\n\tfence rw,rw\n\trdinstret %1\n\tfence rw,rw"
                     :"=r"(t.c),"=r"(t.i)::"memory");
    return t;
}
static inline unsigned flags(void) {
    unsigned x;
    __asm__ volatile("frcsr %0":"=r"(x)::"memory");
    return x;
}
static void publish(unsigned count) {
    if (!uart) return;
    for (unsigned i=0;i<count;i++) {
        const char *p="LAB";
        while (*p) __am_uartlite_putchar(*p++);
        for (unsigned k=0;k<12;k++) {
            __am_uartlite_putchar(' ');
            uint64_t word=report[i][k];
            int j=60;
            while (j && !(word>>j)) j-=4;
            for (;j>=0;j-=4) __am_uartlite_putchar("0123456789abcdef"[(word>>j)&15]);
        }
        __am_uartlite_putchar('\n');
    }
}
#endif
