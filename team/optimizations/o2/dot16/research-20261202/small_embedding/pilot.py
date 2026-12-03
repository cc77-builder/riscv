"""Check the entire tied embedding table and time the last vocabulary entry on f149."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from small_layout.model_layout import scale_fields, transpose
from small_layout.pilot import LINKER, run
from reference_forward import symbols
from restore_nq import HASHES


def model_check(fixture):
    layout = json.loads((fixture/"matrix-layout.json").read_text())[-1]
    start = layout["first_block"] * 82944
    q = np.memmap(fixture/"packed.bin", dtype="i1", mode="r", offset=start,
                  shape=(4000, 9, 8, 32))
    weights = (fixture/"weights.bin").read_bytes()
    start, rows, groups = next(scale_fields())
    row_scales = weights[start:start + rows*groups*4]
    tile_scales = transpose(row_scales, rows, groups)
    scales = np.frombuffer(tile_scales, dtype="<f4").reshape(4000, 9, 8, 1)
    stored = np.memmap(fixture/"embedding.bin", dtype="<f4", mode="r", shape=(4000, 8, 9, 32))
    # Compare native FP32 representations, including signed zero, a slice at a time.
    for tile in range(0, 4000, 64):
        selection = slice(tile, tile+64)
        decoded = (q[selection].astype("<f4") * scales[selection]).transpose(0, 2, 1, 3)
        if not np.array_equal(decoded.view("<u4"), stored[selection].view("<u4")):
            raise ValueError(f"Embedding mismatch from tile {tile}")
    total = sum((fixture/name).stat().st_size for name in
                ("weights.bin", "embedding.bin", "packed.bin", "tail-scales.bin", "w2-packed.bin"))
    return dict(q_tile=q[-1].tobytes(), s_tile=scales[-1].tobytes(),
                fp_tile=stored[-1].tobytes(), expected=stored[-1,7].tobytes()), total


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("klib", type=Path, help="the frozen benchmark's klib-riscv64-xs.a")
    ap.add_argument("out", type=Path)
    ap.add_argument("--cpu", required=True, type=int)
    args=ap.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    os.sched_setaffinity(0, {args.cpu})
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))
    for name in ("f149", "reference.so", "boot.bin"):
        if sha256((root/"inputs"/name).read_bytes()).hexdigest() != HASHES[name]:
            raise ValueError(name)
    klib = args.klib.resolve()
    pins = json.loads((root/"direct-layout-full-01/input-hashes.json").read_text())
    if sha256(klib.read_bytes()).hexdigest() != pins[str(klib)]:
        raise ValueError("The benchmark C library differs")
    out.mkdir()
    blobs, total = model_check(root/"seed/build-01/fixture")
    source = '.section .rodata,"a"\n'
    for name, data in blobs.items():
        (out/(name+".bin")).write_bytes(data)
        source += f'.balign 64\n.global {name}\n{name}:\n.incbin "{name}.bin"\n'
    (out/"model.S").write_text(source)
    (out/"pilot.ld").write_text(LINKER)
    prefix = "riscv64-linux-gnu-"
    subprocess.run([prefix+"gcc","-march=rv64gcv","-mabi=lp64d","-nostdlib","-static","-no-pie",
                    "-Wl,--gc-sections,--build-id=none,--no-relax,-T,pilot.ld",
                    HERE/"entry.S", HERE/"decode.S","model.S",klib,"-o","pilot.elf"],cwd=out,check=True)
    subprocess.run([prefix+"objcopy","-O","binary","pilot.elf","pilot.bin"],cwd=out,check=True)
    address = symbols(out/"pilot.elf")
    img = (out/"pilot.bin").read_bytes()
    trials = {name: run(root,out/name,img,address,mode,b"")
              for mode,name in enumerate(("table_copy","decode"))}
    bad = run(root,out/"corrupt_gold",img,address,1,b"",negative=True)
    result = dict(token=31999, checked_full_table_words=9216000,
                  frozen_model_input_bytes=total, removable_fp32_bytes=36864000,
                  trials=trials, negative=bad)
    (out/"result.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
