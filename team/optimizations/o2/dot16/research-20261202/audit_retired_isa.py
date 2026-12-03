"""Decode the ELF bytes at every PC observed in a qualified first-forward retirement histogram."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct
import zipfile

from audit_kernel_paths import BASE, SLOTS


def executable_segments(image):
    if image[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", image, 18)[0] != 243:
        raise ValueError("Expected an RV64 little-endian ELF")
    offset, = struct.unpack_from("<Q", image, 32)
    size, count = struct.unpack_from("<HH", image, 54)
    segments = []
    for i in range(count):
        kind, flags, start, address, _, length, _, _ = struct.unpack_from("<IIQQQQQQ", image, offset+i*size)
        if kind == 1 and flags & 1:
            if start+length > len(image):
                raise ValueError("Truncated executable segment")
            segments.append((address, address+length, start))
    return segments


def classify(word):
    if word & 3 != 3:
        return "compressed"
    if word & 31 == 31:
        raise ValueError("Unexpected instruction wider than 32 bits")
    opcode = word & 0x7f
    if opcode in (0x0b, 0x2b, 0x5b, 0x7b):
        return "dot16" if word & 0xfe00707f == 0x0e00000b else "other_custom"
    if opcode == 0x57:
        return "vector_config" if word >> 12 & 7 == 7 else "vector_arithmetic"
    if opcode in (0x07, 0x27) and word >> 12 & 7 in (0, 5, 6, 7):
        addressing = ("unit", "indexed_unordered", "strided", "indexed_ordered")[word >> 26 & 3]
        return ("vector_load_" if opcode == 0x07 else "vector_store_") + addressing
    return "other_standard"


def counts(image, segments, data):
    totals = Counter()
    static = Counter()
    for slot, (count,) in enumerate(struct.iter_unpack("<I", data)):
        if not count:
            continue
        pc = BASE + 2*slot
        lo, hi, start = next(s for s in segments if s[0] <= pc < s[1])
        offset = start + pc-lo
        half, = struct.unpack_from("<H", image, offset)
        if half & 3 == 3 and pc+4 > hi:
            raise ValueError(f"Instruction outside executable segment at {pc:#x}")
        word = struct.unpack_from("<I", image, offset)[0] if half & 3 == 3 else half
        category = classify(word)
        totals[category] += count
        static[category] += 1
    return totals, static


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("elf", type=Path)
    p.add_argument("paths", type=Path, help="qualified kernel-paths.json with histogram identities")
    p.add_argument("out", type=Path)
    p.add_argument("--archive", type=Path, help="use checked ZIP members for histograms already pruned locally")
    args = p.parse_args()
    image = args.elf.read_bytes()
    paths = json.loads(args.paths.read_text())
    if paths["status"] != "PASS" or paths["elf_sha256"] != sha256(image).hexdigest():
        raise ValueError("ELF differs from the kernel trace")
    root = args.paths.parent
    segments = executable_segments(image)
    cases = {}
    for method, row in paths["cases"].items():
        hist = root/method/"forward-pc.bin"
        if hist.is_file():
            data = hist.read_bytes()
        else:
            if not args.archive:
                raise FileNotFoundError(hist)
            with zipfile.ZipFile(args.archive) as z:
                data = z.read(str(hist.relative_to(root.parent).as_posix()))
        if len(data) != SLOTS*4 or sha256(data).hexdigest() != row["histogram_sha256"]:
            raise ValueError(f"Unqualified histogram at {hist}")
        totals, static = counts(image, segments, data)
        # For a K by 288 panel, each of its 288 output rows uses K/16 dot operations.
        expected = 0
        for k in (288, 768):
            for tail in ("", "_packed_ws"):
                expected += row["entries"][f"q{k}_dot16_whole8_narrow{tail}"]*288*k//16
        for key in ("q288_classifier_contiguous", "q288_classifier_packed_contiguous"):
            expected += row["entries"][key]*32000*288//16
        if totals["dot16"] != expected or totals["other_custom"] or sum(totals.values()) != row["observed_retirements"]:
            raise ValueError(f"Unexpected custom instructions or incomplete window for {method}")
        cases[method] = dict(dynamic=dict(totals), static=dict(static), distinct_pcs=sum(static.values()),
                             expected_dot16_from_kernel_geometry=expected, histogram_sha256=row["histogram_sha256"])
    result = dict(status="PASS", elf=paths["elf_sha256"], trace=sha256(args.paths.read_bytes()).hexdigest(), cases=cases)
    args.out.write_text(json.dumps(result, indent=2)+"\n")
    for method, row in cases.items():
        v = row["dynamic"]
        print(method, "dot16", v.get("dot16",0), "strided loads", v.get("vector_load_strided",0))


if __name__ == "__main__":
    main()
