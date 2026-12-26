#include <stdint.h>
__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0x9157a6c2d384ef09);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");
    __builtin_unreachable();
}
extern int anchor_run(void);
volatile uint64_t anchor_report[32];
volatile unsigned anchor_mode __attribute__((section(".data")))=2;
volatile unsigned anchor_length __attribute__((section(".data")))=5;
volatile unsigned anchor_uart __attribute__((section(".data")))=0;
extern void __am_uartlite_putchar(char);
void anchor_print(const uint64_t *fields,unsigned count) {
    const char *tag="ANCHOR_WINDOW";
    while (*tag) __am_uartlite_putchar(*tag++);
    for (unsigned i=0;i<count;++i) {
        __am_uartlite_putchar(' ');
        for (int j=60;j>=0;j-=4) __am_uartlite_putchar("0123456789abcdef"[(fields[i]>>j)&15]);
    }
    __am_uartlite_putchar('\n');
}
int session_main(void) { return anchor_run(); }
