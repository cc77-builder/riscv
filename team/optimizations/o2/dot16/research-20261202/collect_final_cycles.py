"""Collect hardware cycle windows and functional checks separately from cross-model CSR agreement."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from restore_nq import HASHES

MODES = {"first_dense": 0, "first_all": 1, "first_bound": 2, "first_logits_base": 4}
CASES = {
    "original_f149_greedy": ("f149", "first_dense"),
    "original_prefix_greedy": ("prefix", "first_dense"),
    "original_prefix_logits": ("prefix", "first_logits_base"),
    "final_f149_greedy": ("f149", "first_bound"),
    "final_prefix_greedy": ("prefix", "first_bound"),
    "final_prefix_logits": ("prefix", "first_all"),
}


def read_run(path, key, audit):
    d = path / "run"
    data = json.loads((d / "result.json").read_bytes())
    launch = json.loads((d / "launch.json").read_bytes())
    if any(data.get(k) != v for k, v in launch.items() if k != "status"):
        raise ValueError(f"{key}: launch differs")
    hw, method = CASES[key]
    source = json.loads(Path(data["reference_result"]).read_bytes())
    ref = source["trials"][method]
    signed = audit["images"][data["image_sha256"]]
    if (data["method"] != method or data["hardware_sha256"] != HASHES[hw] or
            data["reference_sha256"] != HASHES["reference.so"] or data["flash_sha256"] != HASHES["boot.bin"] or
            data["image_sha256"] != ref["native_uart_image_sha256"] or data["reference_image_sha256"] != ref["image_sha256"] or
            data["elf"] != source["elf"] or signed["elf"] != data["elf"] or signed["method"] != method or
            data["gold"] != source["gold_sha256"] or ref["trap"] != "good_trap"):
        raise ValueError(f"{key}: guest, hardware or oracle identity")
    raw = (d / "stdout.log").read_bytes()
    if data["exit_code"] or (d / "stderr.log").stat().st_size or sha256(raw).hexdigest() != data["stdout_sha256"]:
        raise ValueError(f"{key}: abnormal exit or changed output")
    lines = re.sub(rb"\x1b\[[\d;]*m", b"", raw).decode().splitlines()
    markers = [line for line in lines if line.startswith("ANCHOR_WINDOW ")]
    trap = f"Core 0: HIT GOOD TRAP at pc = 0x{signed['trap_pc']:x}"
    if (markers != data["markers"] or len(markers) != 1 or lines.count(trap) != 1 or
            sum("Difftest enabled" in line for line in lines) != 1 or
            not re.fullmatch(r"ANCHOR_WINDOW(?: [0-9a-f]{16}){11}", markers[0])):
        raise ValueError(f"{key}: incomplete DUT log")
    fields = [int(v, 16) for v in markers[0].split()[1:]]
    names = ("bind_cycles", "bind_instret", "forward_cycles", "forward_instret", "flags", "winner",
             "score_bits", "scored_rows", "checked_oracle_bytes")
    if fields[2:] != [data[name] for name in names]:
        raise ValueError(f"{key}: receipt differs from raw fields")
    reference = signed["reference_fields"]
    expected = [MODES[method], 0, ref["flags"][0], ref["winner"][0], ref["score_bits"][0],
                ref["scored_rows"][0], ref["compared_stream"]]
    comparable = (0, 1, 6, 7, 8, 9, 10)
    if ([fields[i] for i in comparable] != expected or [reference[i] for i in comparable] != expected or
            [reference[i] for i in (3, 5)] != [ref["bind"], ref["forward"][0]] or
            fields[6:9] != [1, 9038, 0x414486f4] or fields[10] != 156092):
        raise ValueError(f"{key}: incorrect model result or reference counter")
    total = [line for line in lines if line.startswith("Core-0 instrCnt = ")]
    if len(total) != 1:
        raise ValueError(f"{key}: missing DUT totals")
    counts = re.fullmatch(r"Core-0 instrCnt = (\d+), cycleCnt = (\d+), IPC = [\d.]+", total[0])
    if not counts:
        raise ValueError(f"{key}: malformed DUT totals")
    retired, cycles = map(int, counts.groups())
    if (min(fields[2:6]) <= 0 or fields[2] + fields[4] != data["bind_plus_forward_cycles"] or
            fields[2] + fields[4] > cycles or fields[3] + fields[5] > retired):
        raise ValueError(f"{key}: impossible window")
    delta = {"bind": fields[3] - reference[3], "forward": fields[5] - reference[5]}
    agree = all(v == 0 for v in delta.values())
    if data["status"] != ("PASS" if agree else "FAIL"):
        raise ValueError(f"{key}: unexplained original verdict")
    if key.startswith("final") and not source.get("lib"):
        raise ValueError(f"{key}: published library required")
    return dict(result=data, public_library=source.get("lib"), functional_check="PASS",
                hardware_cycle_window="PASS", native_vs_reference_instret="MATCH" if agree else "DIFFERENT",
                dut_minus_reference_instret=delta, forward_ipc=fields[5] / fields[4],
                core_total_instructions=retired, core_total_cycles=cycles)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--counter-audit", type=Path, required=True)
    ap.add_argument("out", type=Path)
    ap.add_argument("runs", nargs="+", help="measurement=run-directory")
    args = ap.parse_args()
    audit = json.loads(args.counter_audit.read_bytes())
    paths = dict(pair.split("=", 1) for pair in args.runs)
    if set(paths) != set(CASES) or len(paths) != len(args.runs):
        raise ValueError("Missing or duplicate case")
    runs = {k: read_run(Path(v), k, audit) for k, v in paths.items()}
    if len({r["result"]["gold"] for r in runs.values()}) != 1:
        raise ValueError("Independent upstream oracle differs")
    for kind in ("original", "final"):
        lhs = runs[kind + "_f149_greedy"]["result"]
        rhs = runs[kind + "_prefix_greedy"]["result"]
        if any(lhs[f] != rhs[f] for f in ("image_sha256", "elf", "bind_instret", "forward_instret", "scored_rows")):
            raise ValueError("Paired cores differ in input or retired instruction counts")
    library_ids = {(r["public_library"]["sha256"], r["public_library"]["bytes"])
                   for k, r in runs.items() if k.startswith("final")}
    if library_ids != {("9cbea03faabedeba7b7ae9eff71e79d897365825cdb36ef36cb3825395264db3", 113296)}:
        raise ValueError("Final cells linked different libraries")
    result = dict(contract="Resident TinyStories 15M, BOS 1 at position 0. Separate bind and forward windows.",
                  counter_control=audit["control"], runs=runs)
    with args.out.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
