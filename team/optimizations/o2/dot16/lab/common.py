"""Build a common image and qualify each selector against the frozen NEMU."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "research-20261202"
sys.path.insert(0, str(SRC))
from restore_nq import HASHES

CC = "riscv64-linux-gnu-"
REF_RUNNER = "567ab9b91e7596c6bf682b56baeb42b36334e307fb54657dfe730eb2e1d98b9d"
REFXS = "61061f2dc6209246423314aeca589ae8c87ea5c3318729a8fc69036dc2f79f78"
REF8 = "baecae61091510c03586a9fbc77eaed30559bc3ef3f720f9aee4105d04b4974d"
GOLD = "041c8acfc7785b6bcabe8040dfb53a306b22d3ae27f95ef035179d61526c2069"


def model_ref(root,identity):
    if identity==REF8:
        return pin(root/"ref8/reference/build/riscv64-nemu-interpreter-so",REF8)
    if identity==REFXS:
        return pin(root/"refxs16/reference.so",REFXS)
    require(identity==HASHES["reference.so"],"Unrecognized NEMU profile")
    return pin(root/"inputs/reference.so",identity)


def known_profile(data):
    if data["reference"]==REF8:
        return data["suite"]=="bos" and data["meta"].get("dot8_only") is True
    return data["reference"]==HASHES["reference.so"] or (
        data["suite"]=="mixed" and data["reference"]==REFXS)


def symbols(path):
    data = subprocess.check_output([CC+"nm", "-g", "--defined-only", path], text=True)
    return {name:int(addr, 16) for addr, _, name in map(str.split, data.splitlines())}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):
            h.update(block)
    return h.hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def pin(p, expected):
    require(digest(p) == expected, f"Different file: {p}")
    return p


def save(p, data):
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(p)


def namespaced(src, dst, prefix, keep=()):
    """Rename only defined globals, leaving the ISA and libc calls untouched."""
    table = subprocess.check_output([CC+"nm", "-g", "--defined-only", src], text=True)
    names = [r.split()[2] for r in table.splitlines() if len(r.split()) == 3]
    renames = dst.with_suffix(".names")
    renames.write_text("".join(f"{s} {prefix}{s}\n" for s in names if s not in keep))
    subprocess.run([CC+"objcopy", "--redefine-syms", renames, src, dst], check=True)


def fixture(out, parts):
    with (out/"fixture.S").open("w") as f:
        f.write('.section .rodata,"a"\n')
        for key, path in parts.items():
            f.write(f'.balign 64\n.global {key},{key}_end\n{key}:\n.incbin "{path}"\n{key}_end:\n')
        f.write('.section .note.GNU-stack,"",@progbits\n')


def link(root, out, inputs, flags=()):
    files = json.loads((root/"base/input-hashes.json").read_text())
    libs = []
    for name in ("am", "klib"):
        p, = [k for k in files if k.endswith(f"/{name}-riscv64-xs.a")]
        libs.append(pin(Path(p), files[p]))
    script = root/"delivery/probe.ld"
    cmd = [CC+"gcc", "-march=rv64gcv", "-mabi=lp64d", "-mcmodel=medany", "-O2",
           "-ffp-contract=off", "-fno-fast-math", "-fno-tree-vectorize", "-ffreestanding",
           "-fno-builtin", "-fno-stack-protector", "-fno-pic", "-nostdlib", "-static", "-no-pie",
           "-Wall", "-Werror", "-Wl,--gc-sections,--build-id=none,--no-relax,-T,"+str(script),
           "-I"+str(SRC/"small_layout"), "-I"+str(SRC/"session_kv"), "-I"+str(root/"base/source"),
           "-I"+str(HERE), *flags, SRC/"session_kv/entry.S", *inputs, *libs,
           "-lm", "-lgcc", "-o", out/"guest.elf"]
    save(out/"command.json", list(map(str, cmd)))
    subprocess.run(cmd, check=True, cwd=out)
    # GCC chooses randomized names for intermediate assembly objects. Remove
    # STT_FILE entries while retaining symbol addresses for the guest audit.
    subprocess.run([CC+"objcopy","--strip-debug",out/"guest.elf"],check=True)
    subprocess.run([CC+"objcopy", "-O", "binary", out/"guest.elf", out/"guest.bin"], check=True)
    nm = symbols(out/"guest.elf")
    require(nm["_start"] == 0x80000000 and nm["report"] < 0x87ffd000, "Guest outside RAM")
    return nm


def run_ref(root, dst, data, nm, rows, expected_bad=None, max_calls=50000000, traps=0,
            reference=HASHES["reference.so"]):
    runner = pin(root/"reference-tools/reference-runner", REF_RUNNER)
    ref = model_ref(root,reference)
    dst.mkdir()
    plan = dst/"plan"
    plan.write_text(f"report.bin {nm['report']:x} {96*rows}\n")
    # One temporary copy per selector. Keep these replayable images out of
    # the WSL virtual disk, especially the common ~100 MiB forward image.
    with tempfile.NamedTemporaryFile(dir="/dev/shm") as image, (dst/"reference.log").open("wb") as log:
        image.write(data)
        image.flush()
        # Intentional exception entry takes one step without a retirement.
        p = subprocess.run([runner, ref, image.name, dst, "builtin", str(max_calls), "240", plan,
                            "2" if traps else "1"],
                           stdout=log, stderr=subprocess.STDOUT, timeout=250)
    result = json.loads((dst/"reference-result.json").read_text())
    reason, rc, code = ("good_trap", 0, 0) if expected_bad is None else ("bad_trap", 2, expected_bad)
    require(p.returncode == rc and result["reason"] == reason and result["halt_ret"] == code
            and result["halt_pc"] == nm["session_trap"], (dst, result))
    if traps:
        require(result["api_calls"]-result["retired"]==traps+1 and result["mcause"]==2,
                (dst,"Unexpected reference exception count",result))
    img_sha = sha(data)
    return dict(image=img_sha, reason=reason, code=code, retired=result["retired"],
                records=list(struct.iter_unpack("<12Q", (dst/"report.bin").read_bytes())))


def qualify(root, out, nm, cases, suite, meta, check, mutations=(), traps=0,
            reference=HASHES["reference.so"],max_calls=50000000):
    image = bytearray((out/"guest.bin").read_bytes())
    sel = nm["selector"] - nm["_start"]
    uart = nm["uart"] - nm["_start"]
    require(sel != uart and image[uart:uart+4] == bytes(4), "UART must be off initially")
    receipt = dict(schema=1, suite=suite, elf=digest(out/"guest.elf"), base=sha(image),
                   trap=nm["session_trap"], selector=sel, uart=uart, reference=reference,
                   runner=REF_RUNNER, meta=meta, cases={}, negatives={})
    for name, (method, rows) in cases.items():
        struct.pack_into("<I", image, sel, method)
        trial = run_ref(root, out/name, image, nm, rows, traps=traps,reference=reference,max_calls=max_calls)
        check(method, trial["records"])
        image[uart] = 1
        trial.update(native=sha(image), method=method, rows=rows)
        image[uart] = 0
        receipt["cases"][name] = trial
        print(name, trial["records"][0], flush=True)
    for label, name, symbol, offset, code in mutations:
        method, rows = cases[name]
        struct.pack_into("<I", image, sel, method)
        index = nm[symbol] - nm["_start"] + offset
        image[index] ^= 1
        result = run_ref(root, out/label, image, nm, rows, code,reference=reference)
        image[index] ^= 1
        result.update(case=name, symbol=symbol, offset=offset)
        receipt["negatives"][label] = result
        print(label, result["reason"], code, flush=True)
    save(out/"cases.json", receipt)
    return receipt
