#!/usr/bin/env python3
"""生成标准 RVV 随机回归，覆盖共享点积改动涉及的执行单元。

共享乘法器版本改动了向量整数乘法、整数加法和浮点乘加的求和电路。这里用随机和
边界操作数交错执行标准指令与 vdot，由 DiffTest 在每条指令退休时比对架构状态。
用法：generate.py 输出目录 [--seed N] [--count N]
"""
import argparse
from pathlib import Path
import random

VV, VX = "vv", "vx"
INT = ["vadd", "vsub", "vand", "vxor", "vminu", "vmin", "vmaxu", "vmax", "vsaddu", "vsadd", "vssubu", "vssub",
       "vaaddu", "vaadd", "vasubu", "vasub", "vmseq", "vmsne", "vmsltu", "vmslt", "vmsleu", "vmsle",
       "vmul", "vmulh", "vmulhu", "vmulhsu", "vsll", "vsrl", "vsra", "vssrl", "vssra"]
MACC = ["vmacc", "vnmsac", "vmadd", "vnmsub"]
WIDE = ["vwaddu", "vwadd", "vwsubu", "vwsub", "vwmul", "vwmulu", "vwmulsu"]
WIDEW = ["vwaddu", "vwadd", "vwsubu", "vwsub"]
WMACC = ["vwmacc", "vwmaccu", "vwmaccsu"]
CARRY = ["vadc", "vsbc"]
RED = ["vredsum", "vredand", "vredor", "vredxor", "vredminu", "vredmin", "vredmaxu", "vredmax"]
FP = ["vfadd", "vfsub", "vfmul", "vfmin", "vfmax"]
FMA = ["vfmacc", "vfnmacc", "vfmsac", "vfnmsac", "vfmadd", "vfnmadd", "vfmsub", "vfnmsub"]
FWIDE = ["vfwmul", "vfwadd", "vfwsub"]
FWMA = ["vfwmacc", "vfwnmacc", "vfwmsac", "vfwnmsac"]


def bits(rng, sew, fp):
    if fp:
        exp, frac = {32: (8, 23), 64: (11, 52)}[sew]
        kind = rng.randrange(12)
        e = {0: 0, 1: (1 << exp) - 1, 2: 1, 3: (1 << exp) - 2}.get(kind, (1 << (exp - 1)) - 1 + rng.randint(-24, 24))
        f = rng.choice([0, 1, (1 << frac) - 1]) if kind in (0, 1, 4, 5) else rng.getrandbits(frac)
        return rng.getrandbits(1) << (sew - 1) | e << frac | f
    top = (1 << sew) - 1
    return rng.choice([0, 1, top, top >> 1, (top >> 1) + 1, *[rng.getrandbits(sew)] * 5])


def generate(out, seed, count):
    rng = random.Random(seed)
    code, table = [], []

    def vector(sew, fp, regs):
        """regs 个 128 位寄存器的数据，返回在表中的偏移。"""
        at = len(table) * 8
        value = 0
        for _ in range(regs):
            value = 0
            for i in range(128 // sew):
                value |= bits(rng, sew, fp) << (i * sew)
            table.extend([value & (2**64 - 1), value >> 64])
        return at

    def load(reg, at, n):
        code.extend([f"li t1,{at}", "add t1,s1,t1", f"vl{n}re64.v v{reg},(t1)"])

    code.append("li t0,0x600\n csrs mstatus,t0")       # mstatus.VS
    code.append("li t0,0x6000\n csrs mstatus,t0")      # mstatus.FS
    code.append("la s1,vecmix_data\n la s2,vecmix_out\n csrwi fcsr,0")
    for index in range(count):
        group = rng.choices(["int", "macc", "wide", "widew", "wmacc", "carry", "red", "fp", "fma", "fwide", "fwma", "dot"],
                            [6, 4, 3, 2, 3, 2, 2, 3, 6, 2, 3, 3])[0]
        fp = group in ("fp", "fma", "fwide", "fwma")
        wide = group in ("wide", "widew", "wmacc", "fwide", "fwma")
        sew = rng.choice([32] if fp and wide else [32, 64] if fp else [8, 16, 32] if wide else [8, 16, 32, 64])
        lmul = rng.choice([1, 1, 2])
        vlmax = 128 * lmul // sew
        vl = rng.choice([vlmax, vlmax, vlmax, rng.randint(1, vlmax)])
        masked = rng.random() < 0.3 and group not in ("carry", "dot")
        load(8, vector(sew, fp, lmul), lmul)
        load(12, vector(sew * 2 if group == "widew" else sew, fp, 2 * lmul), 2 * lmul)
        load(16, vector(sew * 2 if wide else sew, fp, 2 * lmul), 2 * lmul)
        load(0, vector(8, False, 1), 1)
        if group == "dot":
            code.append("vsetivli zero,8,e8,m1,ta,ma")
            n = rng.randint(1, 4)                       # 连续点积，含同目的寄存器覆盖
            for k in range(n):
                rd, a, b = rng.choice([16, 17, 18, 19]), rng.choice([8, 12, 13]), rng.choice([8, 12, 13])
                code.append(f".insn r 0x0b,0,1,x{rd},x{a},x{b}  # vdot.vv v{rd},v{b},v{a}")
                if rng.random() < .5:
                    code.append(f"vadd.vv v{rd},v{rd},v{a}")
        else:
            code.append(f"li t2,{vl}\n vsetvli zero,t2,e{sew},m{lmul},{rng.choice(['ta','tu'])},{rng.choice(['ma','mu'])}")
            if group in ("fp", "fma", "fwide", "fwma"):
                code.append(f"csrwi frm,{rng.randrange(5)}")
            code.append(f"csrwi vxrm,{rng.randrange(4)}")
            m = ",v0.t" if masked else ""
            op = {"int": INT, "macc": MACC, "wide": WIDE, "widew": WIDEW, "wmacc": WMACC, "carry": CARRY, "red": RED,
                  "fp": FP, "fma": FMA, "fwide": FWIDE, "fwma": FWMA}[group]
            for _ in range(rng.randint(1, 3)):
                name = rng.choice(op)
                compare = name.startswith("vms")
                rd = 20 if compare else 16
                if group in ("macc", "wmacc", "fma", "fwma"):
                    code.append(f"{name}.vv v{rd},v8,v12{m}")
                elif group == "carry":
                    code.append(f"{name}.vvm v{rd},v12,v8,v0")
                elif group == "widew":
                    code.append(f"{name}.wv v{rd},v12,v8{m}")
                elif group == "red":
                    code.append(f"{name}.vs v{rd},v12,v8{m}")
                else:
                    code.append(f"{name}.vv v{rd},v12,v8{m}")
        code.append(f"vs4r.v v16,(s2)\n csrr t0,fcsr")
        # 把结果折叠进校验和，由程序最后打印
        code.append("ld t3,0(s2)\n ld t4,8(s2)\n ld t5,16(s2)\n ld t6,24(s2)")
        code.append("xor t3,t3,t5\n add t4,t4,t6\n xor s0,s0,t3\n add s0,s0,t4\n slli t3,s0,13\n srli t4,s0,51\n or s0,t3,t4\n add s0,s0,t0")
    text = [".text", ".option norvc", ".globl vecmix_run", ".type vecmix_run,@function", "vecmix_run:",
            "addi sp,sp,-32", "sd s0,0(sp)", "sd s1,8(sp)", "sd s2,16(sp)", f"li s0,{seed}", *code,
            "mv a0,s0", "ld s0,0(sp)", "ld s1,8(sp)", "ld s2,16(sp)", "addi sp,sp,32", "ret",
            ".section .rodata", ".balign 64", "vecmix_data:", *(f".dword 0x{x:x}" for x in table),
            ".bss", ".balign 64", "vecmix_out: .space 64", '.section .note.GNU-stack,"",@progbits']
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / "vecmix.S").write_text("\n".join(text) + "\n")
    (Path(out) / "vecmix.h").write_text(f"#define VECMIX_COUNT {count}\n#define VECMIX_SEED {seed}\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out")
    p.add_argument("--seed", type=int, default=20261223)
    p.add_argument("--count", type=int, default=1500)
    a = p.parse_args()
    generate(a.out, a.seed, a.count)
