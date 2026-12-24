/* 赛题 2.3 的三类基础测试：正数、负数、边界值，输出可直接阅读。
 * 每组输入分别用 vdot 与等价的标准 RVV 序列计算，再与标量结果核对完整 128 位。
 * 源寄存器未使用的高位填 0xA5，目的寄存器预先填 0xFF，用来发现误读和漏写。
 * 编译时加 DOT16=1 则改测 dot16 扩展（16 对 INT8）。
 */
#include <am.h>
#include <klib.h>
#include <stdint.h>

asm(".option arch,+v");      /* 只让汇编器接受向量指令，编译器不会自动使用 */

typedef struct { const char *name; int n; int8_t a[16], b[16]; } test_t;
#define R4(x) x, x, x, x
#define R8(x) R4(x), R4(x)
static const test_t tests[] = {
#ifndef DOT16
    {"正数", 8, {1, 2, 3, 4, 5, 6, 7, 8}, {1, 2, 3, 4, 5, 6, 7, 8}},
    {"负数", 8, {R8(-1)}, {R8(1)}},
    {"边界最大值", 8, {R8(-128)}, {R8(-128)}},
    {"边界最小值", 8, {R8(-128)}, {R8(127)}},
#else
    {"正数", 16, {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16}, {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16}},
    {"边界最大值", 16, {R8(-128), R8(-128)}, {R8(-128), R8(-128)}},
    {"边界最小值", 16, {R8(-128), R8(-128)}, {R8(127), R8(127)}},
#endif
};

static uint8_t x[16] __attribute__((aligned(16))), y[16] __attribute__((aligned(16)));
static uint32_t out[4] __attribute__((aligned(16)));

static void run(int n, int custom) {
    asm volatile("vsetivli zero,16,e8,m1,ta,ma\n vle8.v v8,(%0)\n vle8.v v9,(%1)\n vmv.v.i v10,-1" ::"r"(x), "r"(y) : "memory");
    if (custom && n == 8)
        asm volatile("vsetivli zero,8,e8,m1,ta,ma\n .insn r 0x0b,0,1,x10,x8,x9");   /* vdot.vv v10,v9,v8 */
    else if (custom)
        asm volatile("vsetivli zero,16,e8,m1,ta,ma\n .insn r 0x0b,0,7,x10,x8,x9");  /* dot16 v10,v9,v8 */
    else
        asm volatile("vsetvli zero,%0,e8,m1,ta,ma\n vwmul.vv v12,v9,v8\n"
                     "vsetivli zero,4,e32,m1,ta,ma\n vmv.v.i v10,0\n"
                     "vsetvli zero,%0,e16,m2,tu,ma\n vwredsum.vs v10,v12,v10" ::"r"(n));
    asm volatile("vs1r.v v10,(%0)" ::"r"(out) : "memory");
}

static void show(const int8_t *v, int n) {
    int same = 1;
    for (int i = 1; i < n; i++) same &= v[i] == v[0];
    if (same) { printf("[%d 重复 %d 次]", v[0], n); return; }
    printf("[");
    for (int i = 0; i < n; i++) printf(i ? " %d" : "%d", v[i]);
    printf("]");
}

int main(void) {
    int bad = 0, count = sizeof(tests) / sizeof(tests[0]);
    asm volatile("li t0,0x600\n csrs mstatus,t0" ::: "t0");
    for (int k = 0; k < count; k++) {
        const test_t *t = &tests[k];
        int32_t want = 0;
        for (int i = 0; i < 16; i++) {
            x[i] = i < t->n ? (uint8_t)t->a[i] : 0xA5;
            y[i] = i < t->n ? (uint8_t)t->b[i] : 0xA5;
            if (i < t->n) want += (int32_t)t->a[i] * t->b[i];
        }
        printf("BASIC %d %s ", k + 1, t->name);
        show(t->a, t->n);
        printf(" · ");
        show(t->b, t->n);
        printf("，应为 %d\n", want);
        for (int custom = 1; custom >= 0; custom--) {
            run(t->n, custom);
            int ok = out[0] == (uint32_t)want && !out[1] && !out[2] && !out[3];
            bad += !ok;
            printf("BASIC   %s 0x%08x%08x%08x%08x = %d %s\n", custom ? (t->n == 8 ? "vdot " : "dot16") : "RVV  ",
                   out[3], out[2], out[1], out[0], (int32_t)out[0], ok ? "正确" : "错误");
        }
    }
    printf("BASIC 共 %d 组，错误 %d\n", count, bad);
    return bad != 0;
}
