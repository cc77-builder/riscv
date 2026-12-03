"""Two small memory-scheduling trials for the already packed kernel."""
from build_forward import replace_once


def transform(kernel, variant, k, tiles):
    if variant == "prefetch2":
        kernel = replace_once(kernel, "  li t2,", f"  li t4, {tiles*8*k}\n  add t4, a2, t4\n  li t2,")
        # Three low immediate bits encode the Zicbop read hint. All hints stay within the input.
        anchor = "  vl2re8.v v14, (a1)"
        hints = "\n".join(f"  ori zero, t5, {offset+1}" for offset in (0, 64, 128, 192))
        return replace_once(kernel, anchor, "  addi t5, a2, 512\n  bgeu t5, t4, .Lskip_hint\n"
                            + hints + "\n.Lskip_hint:\n" + anchor)
    if variant == "split4":
        # Separate two consecutive 64-byte lines into two LSU instructions so their misses can overlap.
        for base in ("a2", "t6"):
            line = f"  vl8re8.v v16, ({base})"
            kernel = replace_once(kernel, line, f"  addi t5, {base}, 64\n  vl4re8.v v16, ({base})\n  vl4re8.v v20, (t5)")
        return kernel
    if variant == "overlap":
        # v24..31 hold the first half of this eight-row tile/group. Fetch the
        # next group into those registers while the current FP reduction runs.
        kernel = replace_once(kernel, "  li t2,", f"  li t4, {tiles*8*k}\n  add t4, a2, t4\n  vl8re8.v v24, (a2)\n  li t2,")
        begin = kernel.index("  vl8re8.v v16, (a2)")
        end = kernel.index("  vsetvli t6, zero, e32, m8", begin)
        if kernel[begin:end].count(".word") != 16:
            raise ValueError("Dot16 group changed")
        ops = ["  addi t6, a2, 128", "  vl8re8.v v16, (t6)"]
        def dot(dest, weight, activation):
            ops.append(f"  .insn r 0x0b, 0, 7, x{dest}, x{weight}, x{activation}")
        for row in range(4):
            dot(4 + row, 16 + 2*row, 14)
        for row in reversed(range(4)):
            dot(20 + row, 17 + 2*row, 15)
        for row in range(4):
            dot(row, 24 + 2*row, 14)
            dot(16 + row, 25 + 2*row, 15)
        ops.extend(("  addi t5, a2, 256", "  bgeu t5, t4, .Llast_weight_group",
                    "  vl8re8.v v24, (t5)", ".Llast_weight_group:"))
        kernel = kernel[:begin] + "\n".join(ops) + "\n" + kernel[end:]
        return replace_once(kernel, "vadd.vv v0, v0, v24", "vadd.vv v0, v0, v16")
    raise ValueError(variant)
