"""Check identical UART images in the reference and calibrate rdinstret on both DUTs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from reference_forward import symbols
from restore_nq import HASHES


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def command(argv, log, cwd, err=subprocess.STDOUT):
    with log.open("wb") as output:
        subprocess.run(argv, cwd=cwd, stdout=output, stderr=err, check=True, timeout=100)


def counter_control(root, out):
    asm = Path(__file__).with_name("native_counter_check.S")
    out.mkdir()
    obj, elf, image = (out / name for name in ("micro.o", "micro.elf", "micro.bin"))
    subprocess.run(["riscv64-linux-gnu-as", "-march=rv64gc", "-o", obj, asm], check=True)
    subprocess.run(["riscv64-linux-gnu-ld", "--no-relax", "-Ttext", "0x80000000", "-o", elf, obj], check=True)
    subprocess.run(["riscv64-linux-gnu-objcopy", "-O", "binary", elf, image], check=True)
    plan = out / "plan"
    plan.write_text(f"report.bin {symbols(elf)['report']:x} 16\n")
    inp = root / "inputs"
    command([root / "reference-tools/reference-runner", inp / "reference.so", image, out, "builtin",
             "10000", "15", plan, "1"], out / "ref.log", out)
    expected = [393, 193]  # One opening CSR plus 4 x 98 instructions or 96 x 2 instructions.
    if list(struct.unpack("<2Q", (out / "report.bin").read_bytes())) != expected:
        raise ValueError("Unexpected reference instruction count")
    observed = {}
    for hw in ("prefix", "f149"):
        log = out / (hw + ".log")
        with (out / (hw + ".perf")).open("wb") as err:
            command([inp / hw, "-i", image, f"--flash={inp}/boot.bin", "--ram-size=128MB",
                     f"--diff={inp}/reference.so", "--max-cycles=10000", "--seed=1",
                     "--dump-commit-trace", "--log-begin=0", "--log-end=10000"], log, out, err)
        raw = log.read_text()
        matches = re.findall(r"commit pc [0-9a-f]+ inst c02[0-9a-f]+ wen 1 dst (\d+) data ([0-9a-f]+)", raw)
        if [int(rd) for rd, _ in matches] != [18, 19, 21, 22] or raw.count("HIT GOOD TRAP") != 1 or "Difftest enabled" not in raw:
            raise ValueError(f"Invalid {hw} commit trace")
        a, b, c, d = (int(value, 16) for _, value in matches)
        observed[hw] = [b - a, d - c]
    return dict(reference=expected, hardware=observed, source_sha256=digest(asm), image_sha256=digest(image))


def audit_runner(root, headers, scratch):
    source = root / "reference-tools/reference_runner.c"
    if digest(source) != "6ea9a43ddfa4420f00c7e62f101035e1e7fbf85610e607c4d7762b96c803bd2b":
        raise ValueError("Unexpected base NEMU adapter")
    # Stop at anchor_print before the first MMIO operation. Read only its ABI arguments.
    hook = """
        if (current.pc == stop_pc) {
            require(current.gpr[11]._64 == 11, "eleven fields at UART function entry");
            uint64_t addr = current.gpr[10]._64, fields[11];
            require(addr >= 0x80000000 && addr <= 0x88000000 - sizeof(fields), "fields in RAM");
            copy_memory(addr, fields, sizeof(fields), false);
            save_bytes(argv[3], "uart-fields.bin", fields, sizeof(fields));
            reason = "uart_entry";
            break;
        }
"""
    src = source.read_text().replace("require(argc==9,", "require(argc==10,")
    src = src.replace("while(calls<max_calls) {", "uint64_t stop_pc=number(argv[9]);\n    while(calls<max_calls) {")
    src = src.replace("if(state->state==NEMU_END) {reason", hook + "\n        if(state->state==NEMU_END) {reason")
    src = src.replace('return !strcmp(reason,"good_trap")?0:2;', 'return !strcmp(reason,"uart_entry")?0:2;')
    cfile = scratch / "audit.c"
    cfile.write_text(src)
    exe = scratch / "audit"
    subprocess.run(["gcc", "-O2", "-DMODE_SYSTEM", "-D__ISA_riscv64__", "-I" + str(headers / "include"),
                    "-I" + str(headers / "src/isa/riscv64/include"), cfile, "-ldl", "-o", exe], check=True)
    return exe


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "headers", "out"):
        ap.add_argument(key, type=Path)
    ap.add_argument("runs", nargs="+", type=Path)
    args = ap.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    for name in ("f149", "prefix", "reference.so", "boot.bin"):
        if digest(root / "inputs" / name) != HASHES[name]:
            raise ValueError(name)
    out.mkdir()
    control = counter_control(root, out / "control")
    images = {}
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        exe = audit_runner(root, args.headers.resolve(), Path(tmp))
        for run in args.runs:
            launch = json.loads((run / "run/launch.json").read_bytes())
            image = Path(launch["argv"][2])
            key = digest(image)
            if key != launch["image_sha256"]:
                raise ValueError("Input image mismatch")
            if key in images:
                continue
            ref_path = Path(launch["reference_result"])
            source = json.loads(ref_path.read_bytes())
            trial = source["trials"][launch["method"]]
            elf = ref_path.parent / "session.elf"
            if digest(elf) != source["elf"] or key != trial["native_uart_image_sha256"]:
                raise ValueError("Unqualified guest")
            sy = symbols(elf)
            d = out / launch["method"]
            d.mkdir()
            command([exe, root / "inputs/reference.so", image, d, "builtin", "10000000", "60", "none", "1",
                     hex(sy["anchor_print"])], d / "run.log", d)
            fields = list(struct.unpack("<11Q", (d / "uart-fields.bin").read_bytes()))
            mode = {"first_dense": 0, "first_all": 1, "first_bound": 2, "first_logits_base": 4}[launch["method"]]
            expected = [mode, 0, trial["bind"], trial["forward"][0], trial["flags"][0], trial["winner"][0],
                        trial["score_bits"][0], trial["scored_rows"][0], trial["compared_stream"]]
            if [fields[i] for i in (0, 1, 3, 5, 6, 7, 8, 9, 10)] != expected:
                raise ValueError("Exact UART image differs from qualified reference")
            images[key] = dict(method=launch["method"], elf=source["elf"], reference_fields=fields,
                               print_pc=sy["anchor_print"], trap_pc=sy["session_trap"])
    (out / "result.json").write_text(json.dumps(dict(control=control, images=images), indent=2) + "\n")


if __name__ == "__main__":
    main()
