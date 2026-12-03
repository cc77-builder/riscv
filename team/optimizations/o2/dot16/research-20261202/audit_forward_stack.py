"""Measure guest stack high-water marks inside existing fenced forward windows."""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from audit_kernel_paths import BASE, SLOTS, build_observer, sha
from reference_forward import symbols
from restore_nq import HASHES
from scale_oracle import FUSED_PACKED, FUSED_PACKED_CLASS

CONSUMERS = {
    0x44313651: "consumer_dot16_quantize_cache",
    0x56465131: "consumer_vector_fused_nq",
    0x4E575331: "consumer_packed_nq",
    FUSED_PACKED: "consumer_packed_vector_fused_nq",
    0x4E434C31: "consumer_class_nq",
    0x43564631: "consumer_class_vector_fused_nq",
    0x57434C31: "consumer_packed_class_nq",
    FUSED_PACKED_CLASS: "consumer_packed_class_vector_fused_nq",
}


def fenced_counters(elf, symbol):
    listing = subprocess.check_output(
        ["riscv64-linux-gnu-objdump", "-d", "--disassemble=" + symbol, elf], text=True)
    lines = listing.splitlines()
    counters = []
    for i, line in enumerate(lines):
        match = re.fullmatch(r"\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+rdcycle\s+\w+", line)
        if match:
            if not all(lines[j].rstrip().endswith("fence") for j in (i - 1, i + 1)):
                raise ValueError("Unexpected unfenced cycle read")
            counters.append(int(match[1], 16))
    if len(counters) != 4:
        raise ValueError(f"Expected two compiler-emitted counter pairs in {symbol}")
    return counters


def describe_stack(words, histogram):
    start, low, finish, pc = words
    if not (BASE < low <= start == finish <= 0x88000000 and (low | start) % 16 == 0):
        raise ValueError(f"Stack pointer range or restoration failed: {words}")
    if start > low and not (BASE <= pc < BASE + SLOTS*2 and histogram[(pc-BASE)//2] > 0):
        raise ValueError("The minimum must occur at a retired instruction in the forward window")
    return dict(start_sp=hex(start), lowest_sp=hex(low), restored_sp=hex(finish),
                peak_bytes=start-low, low_at_pc=hex(pc) if pc else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("adapter", "headers", "build", "reference", "gold", "out"):
        parser.add_argument(name, type=Path)
    parser.add_argument("qualifications", nargs="+", type=Path)
    args = parser.parse_args()
    base = args.build.resolve()
    out = args.out.resolve()
    image = base/"first-forward-w2np.elf"
    build = json.loads((base/"build-result.json").read_text())
    if not build["segments"] or sha(image) != build["elf"] or sha(args.reference) != HASHES["reference.so"]:
        raise ValueError("Expected a qualified segmented guest and the frozen reference")
    names = symbols(image)
    out.mkdir(parents=True, exist_ok=False)
    cases = {}
    for qual in args.qualifications:
        v = json.loads(qual.read_text())
        symbol = CONSUMERS[v["method"]]
        if symbol in cases or v["status"] != "PASS" or v["negative"] or v["tokens"] != 1:
            raise ValueError(f"Unqualified or duplicate positive control at {qual}")
        dest = out/symbol
        dest.mkdir()
        pcs = fenced_counters(image, symbol)
        observer = build_observer(args.adapter, args.headers, names, dest, stack=True, segment_pcs=pcs)
        data = dest/"observed"
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("reference_forward.py")), str(base),
               str(observer), str(args.reference.resolve()), str(args.gold.resolve()), str(data),
               "--method", hex(v["method"])]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        checked = json.loads((data/"validation.json").read_text())
        if checked["status"] != "PASS" or any(checked[k] != v[k] for k in ("image","forward_instret","state_sha256")):
            raise ValueError("Retirement count, image, or state differs from the ordinary run")
        histogram = struct.unpack(f"<{SLOTS}I", (data/"forward-pc.bin").read_bytes())
        full = describe_stack(struct.unpack("<4Q", (data/"stack-window.bin").read_bytes()), histogram)
        windows = []
        for span in struct.iter_unpack("<8Q", (data/"segment-stack.bin").read_bytes()):
            row = describe_stack(span[:4], histogram)
            row.update(from_pc=hex(span[4]), to_pc=hex(span[5]),
                       grouped_quant_calls=span[6], ordinary_quant_calls=span[7])
            windows.append(row)
        boundaries = [(w["from_pc"], w["to_pc"]) for w in windows]
        grouped = symbol.endswith("vector_fused_nq")
        expected = (24, 0) if grouped else (0, 1)
        actual = [(w["grouped_quant_calls"], w["ordinary_quant_calls"]) for w in windows]
        if (len(windows) != 7 or len(set(boundaries[:6])) != 1 or
                {int(p,16) for pair in (boundaries[0],boundaries[-1]) for p in pair} != set(pcs) or
                actual != [expected]*6 + [(0,0)]):
            raise ValueError(f"Unexpected six gated activation windows and classifier: {boundaries}, {actual}")
        cases[symbol] = dict(full_forward=full, layers=windows[:6], classifier=windows[-1],
                             image_sha256=v["image"], state_sha256=v["state_sha256"],
                             histogram_sha256=sha(data/"forward-pc.bin"), observer_sha256=sha(observer))
    result = dict(elf_sha256=build["elf"], reference_sha256=HASHES["reference.so"], cases=cases)
    (out/"stack.json").write_text(json.dumps(result, indent=2)+"\n")
    for name, case in cases.items():
        print(name, case["full_forward"]["peak_bytes"], [s["peak_bytes"] for s in case["layers"]],
              case["classifier"]["peak_bytes"])


if __name__ == "__main__":
    main()
