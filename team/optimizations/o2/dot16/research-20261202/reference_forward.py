"""Check a first-forward ELF against the archived NEMU and independent p0 state."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile


def symbols(elf):
    output = subprocess.check_output(["riscv64-linux-gnu-nm", "-n", elf], text=True)
    table = {}
    for row in output.splitlines():
        parts = row.split()
        if len(parts) == 3:
            table[parts[2]] = int(parts[0], 16)
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("runner", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("gold", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--method", type=lambda s: int(s, 0), default=0x44313651)
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    build, out = args.build.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    elf = build / "first-forward-w2np.elf"
    names = symbols(elf)
    data = bytearray((build / "first-forward-w2np.bin").read_bytes())
    offset = names["target_control"] - names["_start"]
    if data[offset:offset+12] != struct.pack("<III", 3, 0, 1):
        raise ValueError("Unexpected control layout")
    struct.pack_into("<III", data, offset, args.method, int(args.negative), 0)
    if hashlib.sha256(args.reference.read_bytes()).hexdigest() != "cc768488944941d59442727a96e0a19206e24872dcefed0052cf6cb3694a3fae":
        raise ValueError("Unexpected reference")
    expected = args.gold.read_bytes()
    if hashlib.sha256(expected).hexdigest() != "7cc7fb1135fa9107ad4aeaa2dabf2551c00c49a489452df7afe41e93ea92eee3":
        raise ValueError("Unexpected gold fixture")
    plan = out / "dump-plan.txt"
    plan.write_text(f"report.bin {names['target_report']:x} 512\n"
                    f"guarded-state.bin {names['target_guarded']:x} {len(expected)+32}\n")
    with tempfile.NamedTemporaryFile(dir=out) as image:
        image.write(data)
        image.flush()
        argv = [str(args.runner), str(args.reference), image.name, str(out), "builtin",
                "40000000", "600", str(plan), "1"]
        with (out / "run.log").open("wb") as log:
            executed = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=620)
    run = json.loads((out / "reference-result.json").read_text())
    report = struct.unpack("<64Q", (out / "report.bin").read_bytes())
    observed = (out / "guarded-state.bin").read_bytes()
    guard = struct.pack("<QQ", *([0xb5e9c13f6a0742d8]*2))
    checks = dict(guard=observed[:16] == observed[-16:] == guard, method=report[2]==args.method)
    if args.negative:
        checks.update(expected_rejection=run["reason"]=="bad_trap" and report[3]==94,
                      changed_state=observed[16:-16]!=expected)
    else:
        checks.update(exit_zero=executed.returncode==0, trap=run["reason"]=="good_trap"
                      and run["halt_pc"]==names["full_success_trap"], state=observed[16:-16]==expected,
                      report=report[3]==0 and report[8]==len(expected), flags=report[20]==1)
    result = dict(status="PASS" if all(checks.values()) else "FAIL", checks=checks,
                  image=hashlib.sha256(data).hexdigest(), reference_retired=run["retired"],
                  state_sha256=hashlib.sha256(observed[16:-16]).hexdigest(),
                  method=args.method, negative=args.negative)
    (out / "validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
