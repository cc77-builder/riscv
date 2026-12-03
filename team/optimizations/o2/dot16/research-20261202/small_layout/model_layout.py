"""Replace scale words in the existing fixed model and padded tails, with no sidecar."""
from hashlib import sha256
import struct

DIRECT_NQ = 0x44495331
DIRECT_PQ = 0x44495332
FORMAT_V1 = 0x57530801
MODEL_BYTES = 17101440
TAIL_BYTES = 13 * 288 * 9 * 4


def scale_fields():
    offset = (2 * 6 * 288 + 288) * 4
    shapes = [(32000, 288)] + [(288 if kind < 4 or kind == 5 else 768,
                                768 if kind == 5 else 288)
                               for kind in range(7) for layer in range(6)]
    for rows, k in shapes:
        offset += rows * k
        groups = k // 32
        yield offset, rows, groups
        offset += rows * groups * 4
    if offset != MODEL_BYTES:
        raise ValueError("Unexpected model extent")


def transpose(field, rows, groups, inverse=False):
    if rows % 8 or len(field) != rows * groups * 4:
        raise ValueError("Expected full eight-row tiles")
    src = memoryview(field).cast("I")
    result = bytearray(len(field))
    dst = memoryview(result).cast("I")
    for start in range(0, len(src), 8 * groups):
        for group in range(groups):
            row = slice(start + group, start + 8 * groups, groups)
            tile = slice(start + group * 8, start + group * 8 + 8)
            if inverse:
                dst[row] = src[tile]
            else:
                dst[tile] = src[row]
    return result


def convert(model, tails, inverse=False):
    if len(model) != MODEL_BYTES or len(tails) != TAIL_BYTES:
        raise ValueError("Model or tail field is truncated")
    out = bytearray(model)
    for begin, rows, groups in scale_fields():
        end = begin + rows * groups * 4
        out[begin:end] = transpose(memoryview(model)[begin:end], rows, groups, inverse)
    return out, transpose(tails, 13 * 288, 9, inverse)


def select_format(image, symbols, method, pins):
    if method not in (DIRECT_NQ, DIRECT_PQ):
        return
    start = symbols["_start"]
    spans = [slice(symbols[name]-start, symbols[name+"_end"]-start)
             for name in ("fixture_weights", "fixture_tail_scales")]
    original = [memoryview(image)[span] for span in spans]
    if any(sha256(data).hexdigest() != expected for data, expected in zip(original, pins, strict=True)):
        raise ValueError("Embedded inputs disagree with the qualified row-major files")
    for span, data in zip(spans, convert(*original), strict=True):
        image[span] = data
    tag = symbols["research_scale_format"] - start
    if struct.unpack_from("<I", image, tag)[0] != 0x57530000:
        raise ValueError("Unexpected model format tag")
    struct.pack_into("<I", image, tag, FORMAT_V1)


def main():
    import argparse
    from pathlib import Path
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="directory containing weights.bin and tail-scales.bin")
    ap.add_argument("out", type=Path, help="new directory for the converted fields")
    ap.add_argument("--inverse", action="store_true")
    args = ap.parse_args()
    files = ("weights.bin", "tail-scales.bin")
    raw = [(args.source/name).read_bytes() for name in files]
    converted = convert(*raw, inverse=args.inverse)
    args.out.mkdir()
    for name, data in zip(files, converted, strict=True):
        (args.out/name).write_bytes(data)
        print(f"{name}  {len(data)} bytes  {sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
