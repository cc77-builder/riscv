"""Measure zero-copy offline scales on actual classifier and W2 rows, using f149."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import resource
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from restore_nq import HASHES
from scale_oracle import buffers
from study_forward import class_kernel

BASE = 0x80000000
LINKER = """ENTRY(_start)
SECTIONS {
  . = 0x80000000;
  .text : { *(.text.start) *(.text*) }
  .rodata : ALIGN(64) { *(.rodata*) }
  .data : ALIGN(64) { *(.data*) }
  .bss : ALIGN(64) { *(.bss*) }
}
"""


def digest(data):
    return sha256(data).hexdigest()


def f32(number):
    return struct.unpack("<f", struct.pack("<f", number))[0]


def inputs(root, k, rows):
    fixture = root / "seed/build-01/fixture"
    model = (fixture / "weights.bin").read_bytes()
    start = (2 * 6 * 288 + 288) * 4
    if k == 288:
        n = 32000
        state = (fixture / "host-state-p0.bin").read_bytes()
        x_offset = (3 * 288 + 2 * 768) * 4
        x = state[x_offset:x_offset + k]
        xs = state[x_offset + k:x_offset + k + 36]
        first = json.loads((fixture / "matrix-layout.json").read_text())[-1]["first_block"]
        packed = (fixture / "packed.bin").read_bytes()[first * 82944:][:rows * k]
        table, table_offset = "panel_scales", first * 288 * 36
    else:
        # Skip tied token matrix, four square matrix families and the six W1 layers.
        start += (32000 * 288 + 4 * 6 * 288 * 288 + 6 * 768 * 288) * 9 // 8
        n = 288
        cap = (root / "ref-capture-01-fused-t1/layers.bin").read_bytes()
        assert len(cap) == 6 * 10088
        x, xs = cap[9216:9984], cap[9984:10080]
        packed = (fixture / "w2-packed.bin").read_bytes()[:rows * k]
        table, table_offset = "w2_scales", 0
    groups = k // 32
    weights = memoryview(model)[start:start + rows * k].cast("b")
    scales_start = start + n * k
    raw = model[scales_start:scales_start + rows * groups * 4]
    order = [(tile + lane) * groups + group for tile in range(0, rows, 8)
             for group in range(groups) for lane in range(8)]
    offline = b"".join(raw[i * 4:i * 4 + 4] for i in order)
    restored = bytearray(len(raw))
    for i, destination in enumerate(order):
        restored[destination * 4:destination * 4 + 4] = offline[i * 4:i * 4 + 4]
    assert restored == raw and len(offline) == len(raw)
    assert offline == buffers(fixture)[table][table_offset:table_offset + len(raw)]
    ws = struct.unpack(f"<{rows * groups}f", raw)
    activation = memoryview(x).cast("b")
    activation_scales = struct.unpack(f"<{groups}f", xs)
    result = []
    for row in range(rows):
        value = 0.0
        for group in range(groups):
            offset = 32 * group
            dot = sum(weights[row*k + offset + j] * activation[offset + j] for j in range(32))
            scaled = f32(f32(dot * ws[row*groups + group]) * activation_scales[group])
            value = f32(value + scaled)
        result.append(value)
    gold = struct.pack(f"<{rows}f", *result)
    if k == 288:
        assert gold == state[24480:24480 + len(gold)]
    return dict(weights=packed, activation=x, activation_scales=xs, input_scales=raw, expected=gold), offline


def build(root, out, k, tiles, blobs, variant=None, last_logits=False, batch=False, transform_variant=None,register_pair=False):
    src = root / "seed/build-01/source"
    entry = f"q{k}_dot16_whole8_narrow"
    plain = (src / ("dot16.S" if k == 288 else "w2_np.S")).read_text()
    packed = (HERE.parent.parent / "whole2/packed-ws/packed.S").read_text()
    kernel = ".option norvc\n.option norelax\n.text\n"
    kernel += class_kernel(plain, entry, "ordinary_kernel", tiles)
    kernel += class_kernel(packed, entry + "_packed_ws", "packed_kernel", tiles)
    if batch:
        kernel += class_kernel(packed, entry + "_packed_ws", "chunk_kernel", 4)
    if variant:
        if transform_variant is None:
            from load_schedule import transform as transform_variant
        candidate = class_kernel(packed, entry + "_packed_ws", "variant_kernel", tiles)
        kernel += transform_variant(candidate, variant, k, tiles)
    packer = (HERE.parent / "pack_scales.S").read_text()
    assert packer.count("li t2, 36") == 1
    kernel += packer.replace("li t2, 36", f"li t2, {tiles}")
    (out / "kernels.S").write_text(kernel)
    defs = '.section .rodata,"a"\n'
    for name, data in blobs.items():
        (out / (name + ".bin")).write_bytes(data)
        defs += f'.balign 64\n.global {name}\n{name}:\n.incbin "{name}.bin"\n'
    (out / "model.S").write_text(defs)
    (out / "pilot.ld").write_text(LINKER)
    prefix = "riscv64-linux-gnu-"
    subprocess.run([prefix + "gcc", "-march=rv64gcv", "-mabi=lp64d", "-nostdlib", "-static",
                    "-no-pie", "-Wl,--build-id=none,--no-relax,-T,pilot.ld",
                    f"-DGROUPS={k//32}", f"-DROWS={tiles*8}", *(["-DHAS_VARIANT"] if variant else []),
                    *(["-DLAST_LOGITS_PROBE"] if last_logits else []),
                    *(["-DREGISTER_PAIR",HERE/"register_pair.S"] if register_pair else []),
                    *(["-DBATCH_PROBE","-O2","-ffreestanding","-fno-builtin","-mcmodel=medany",HERE/"batch.c"] if batch else []), HERE / "entry.S",
                    "kernels.S", "model.S", "-o", "pilot.elf"], cwd=out, check=True)
    subprocess.run([prefix + "objcopy", "-O", "binary", "pilot.elf", "pilot.bin"], cwd=out, check=True)
    nm = subprocess.check_output([prefix + "nm", "pilot.elf"], cwd=out, text=True)
    symbols = {name: int(addr, 16) for addr, name in re.findall(r"(?m)^([a-f0-9]+) \w (\w+)$", nm)}
    assert symbols["_start"] == BASE
    return (out / "pilot.bin").read_bytes(), symbols


def run(root, out, base_image, symbols, mode, offline, negative=False, weights=None):
    out.mkdir()
    img = bytearray(base_image)
    struct.pack_into("<I", img, symbols["mode"] - BASE, mode)
    if mode >= 2:
        off = symbols["input_scales"] - BASE
        img[off:off + len(offline)] = offline
    if weights is not None:
        off = symbols["weights"] - BASE
        img[off:off + len(weights)] = weights
    if negative:
        img[symbols["expected"] - BASE] ^= 1
    (out / "trial.bin").write_bytes(img)
    machine = root / "inputs"
    cmd = [machine / "f149", "-i", "trial.bin", f"--flash={machine/'boot.bin'}",
           f"--diff={machine/'reference.so'}", "--ram-size=128MB", "--seed=1",
           "--max-cycles=250000", "--dump-commit-trace", "--log-begin=0", "--log-end=250000"]
    with (out / "trace.log").open("w") as stream, (out / "statistics.log").open("w") as perf:
        proc = subprocess.run(cmd, cwd=out, stdout=stream, stderr=perf, timeout=450)
    log = (out / "trace.log").read_text()
    trap = "BAD" if negative else "GOOD"
    assert "Difftest enabled" in log and log.count(f"HIT {trap} TRAP at pc = 0x{symbols['pilot_trap']:x}") == 1, out
    if not negative:
        proc.check_returncode()
    def read(name):
        line, = re.findall(rf"(?m)^\[\d+\] commit pc 0*{symbols[name]:x} inst [\da-f]+ wen 1 dst 0*5 data ([\da-f]+)", log)
        return int(line, 16)
    return dict(cycles=read("observed_cycles"), fcsr=read("observed_fcsr"),
                trap=trap, image_bytes=len(img), sha256=digest(img))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--cpu", required=True, type=int)
    ap.add_argument("--k", required=True, type=int, choices=[288, 768])
    ap.add_argument("--tiles", type=int, default=1, choices=[1, 2, 4, 12, 36])
    ap.add_argument("--variant", choices=["prefetch2", "split4", "overlap"])
    ap.add_argument("--last-logits", action="store_true", help="compare both classifier calls with last-only for a fixed two-token prompt")
    ap.add_argument("--batch", action="store_true", help="measure two actual inputs, returning both sets of classifier outputs")
    ap.add_argument("--register-pair", action="store_true", help="share each four-row weight load between both complete outputs")
    args = ap.parse_args()
    if args.register_pair and not args.batch:ap.error("--register-pair requires --batch")
    if args.last_logits and (args.k != 288 or args.variant):
        ap.error("--last-logits requires a K288 classifier without extra scheduling variants")
    if args.batch and (args.last_logits or args.variant or args.k != 288 or args.tiles % 4):
        ap.error("--batch needs a K288 multiple of 32 rows and two independent outputs")
    root, out = args.root.resolve(), args.out.resolve()
    os.sched_setaffinity(0, {args.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))
    for name in ("f149", "reference.so", "boot.bin"):
        assert digest((root / "inputs" / name).read_bytes()) == HASHES[name]
    out.mkdir()
    blobs, offline = inputs(root, args.k, args.tiles * 8)
    if args.last_logits or args.batch:
        second = (root/"seed/build-01/fixture/host-state-p1.bin").read_bytes()
        q = (3 * 288 + 2 * 768) * 4
        first_gold = blobs["expected"]
        blobs.update(input_scales=offline, second_activation=second[q:q+288],
                     second_activation_scales=second[q+288:q+324], expected=second[24480:24480+args.tiles*32])
        if args.batch:
            blobs["expected"] = first_gold + blobs["expected"]
    image, symbols = build(root, out, args.k, args.tiles, blobs, args.variant, args.last_logits, args.batch,register_pair=args.register_pair)
    methods = [(0, "row_major"), (1, "runtime_pack"), (2, "direct")] if args.variant is None else [(2, "direct"), (3, args.variant)]
    if args.last_logits:
        methods = [(0,"both_positions"),(1,"last_position")]
    if args.batch:
        methods = [(0,"separate_calls"),(1,"register_pair" if args.register_pair else "blocked_32_rows")]
    trials = {name: run(root, out / name, image, symbols, mode, offline) for mode, name in methods}
    bad = run(root, out / "corrupt_gold", image, symbols, methods[-1][0], offline, negative=True)
    assert len({t["fcsr"] for t in trials.values()}) == 1
    result = dict(k=args.k, rows=args.tiles*8, scale_field_bytes=len(offline),
                  golden_sha256=digest(blobs["expected"]), trials=trials, negative=bad)
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
