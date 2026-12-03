"""Check a first-forward ELF against the archived NEMU and independent p0 state."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from scale_oracle import TABLE_BYTES, expected_scale_bytes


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
    parser.add_argument("--tokens", type=int, default=1)
    parser.add_argument("--scalar-pack", action="store_true")
    parser.add_argument("--experimental-reference", type=Path, help="identity.json from the private group-dot build")
    parser.add_argument("--audit-scales",type=Path,help="independently reconstruct both packed scale tables from the fixture")
    args = parser.parse_args()
    build, out = args.build.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    elf = build / "first-forward-w2np.elf"
    names = symbols(elf)
    data = bytearray((build / "first-forward-w2np.bin").read_bytes())
    if "research_scale_format" in names:
        from small_layout.model_layout import select_format
        pins = json.loads((build/"build-result.json").read_text())["direct_scale_inputs"]
        select_format(data, names, args.method, pins)
    offset = names["target_control"] - names["_start"]
    if data[offset:offset+12] != struct.pack("<III", 3, 0, 1):
        raise ValueError("Unexpected control layout")
    struct.pack_into("<III", data, offset, args.method, int(args.negative), 0)
    for symbol, value in (("research_tokens", args.tokens), ("research_vector_pack", int(not args.scalar_pack))):
        if symbol in names:
            slot = names[symbol] - names["_start"]
            if data[slot:slot+4] != struct.pack("<I", 1):
                raise ValueError(f"Unexpected initial value for {symbol}")
            struct.pack_into("<I", data, slot, value)
        elif value != 1:
            raise ValueError(f"Missing control {symbol}")
    ref_sha = "cc768488944941d59442727a96e0a19206e24872dcefed0052cf6cb3694a3fae"
    if args.experimental_reference:
        identity = json.loads(args.experimental_reference.read_text())
        if args.reference.resolve() != Path(identity["binary"]).resolve(strict=True):
            raise ValueError("Experimental reference path mismatch")
        ref_sha = identity["sha256"]
    if hashlib.sha256(args.reference.read_bytes()).hexdigest() != ref_sha:
        raise ValueError("Unexpected reference")
    expected = args.gold.read_bytes()
    gold_hashes = ("7cc7fb1135fa9107ad4aeaa2dabf2551c00c49a489452df7afe41e93ea92eee3",
                   "d7b029d0da85b9d55e4095615d04c4cb86cb181b55cbd0dfb82cc59f330eef5c",
                   "1c2b3ff1c04fda9deb3a2a02aee820c4bbfe46a8f187186c6f7945ff8d8d0674")
    extended = "research_warm" in names
    checkpoint = json.loads((build/"build-result.json").read_text())["attention_state"] if "research_previous_state" in names else None
    fork = None
    if "fixture_prefix" in names:
        from prefix_cache.guest import REQUESTS
        if args.method in REQUESTS:
            fork=json.loads((build/"build-result.json").read_text())["prefix_fork"]
    if fork:
        suffix,mode=REQUESTS[args.method]
        if args.tokens!=1:raise ValueError("One counter covers the entire three-token request")
        expected_hash=fork["branch_sha256"][str(suffix)]
    elif checkpoint:
        if args.tokens != 1:
            raise ValueError("The warmed-state guest executes one reached position")
        expected_hash = checkpoint["final_sha256"]
    elif extended:
        rows = json.loads((build/"reuse-oracle.json").read_text())["positions"]
        if args.tokens not in (1, len(rows)):
            raise ValueError("Token count differs from the oracle embedded in this build")
        expected_hash = rows[args.tokens-1]["sha256"]
    else:
        if not 1 <= args.tokens <= len(gold_hashes):
            raise ValueError("Standard image supports one to three frozen positions")
        expected_hash = gold_hashes[args.tokens-1]
    if hashlib.sha256(expected).hexdigest() != expected_hash:
        raise ValueError("Unexpected gold fixture")
    greedy=None
    if "greedy_tile_norms" in names:
        from greedy_bound.guest import FULL,CERTIFIED,public_state
        methods=json.loads((build/"build-result.json").read_text())["greedy"]
        if args.method in methods["methods"]:
            greedy=methods
            expected=public_state(expected)
            if hashlib.sha256(expected).hexdigest()!=greedy["oracle"][args.tokens-1]["public_sha256"]:
                raise ValueError("Greedy-only public state mismatch")
    plan = out / "dump-plan.txt"
    lines = [f"report.bin {names['target_report']:x} 512",
             f"guarded-state.bin {names['target_guarded']:x} {len(expected)+32}"]
    if "research_layers" in names:
        lines.append(f"layers.bin {names['research_layers']:x} {6*10088}")
    if extended and args.tokens > 1:
        lines.append(f"warm.bin {names['research_warm']:x} {24*(args.tokens-1)}")
    if args.audit_scales:
        audit_tables=tuple(TABLE_BYTES)
        if json.loads((build/"build-result.json").read_text()).get("w2_scale_reuse"):
            audit_tables=("w2_scales",)
        for symbol in audit_tables:
            size=TABLE_BYTES[symbol]
            lines.append(f"{symbol}.bin {names[symbol]:x} {size}")
    plan.write_text("\n".join(lines)+"\n")
    with tempfile.NamedTemporaryFile(dir=out) as image:
        image.write(data)
        image.flush()
        argv = [str(args.runner), str(args.reference), image.name, str(out), "builtin",
                str(max(100000000, 8000000*args.tokens)), "600", str(plan), "1"]
        with (out / "run.log").open("wb") as log:
            executed = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=620)
    run = json.loads((out / "reference-result.json").read_text())
    report = struct.unpack("<64Q", (out / "report.bin").read_bytes())
    observed = (out / "guarded-state.bin").read_bytes()
    guard = struct.pack("<QQ", *([0xb5e9c13f6a0742d8]*2))
    checks = dict(guard=observed[:16] == observed[-16:] == guard, method=report[2]==args.method)
    if fork:
        checks["prefix_request"] = report[40:45]==(2,suffix,mode,fork["entry_bytes"] if mode else 0,0 if mode==2 else 2)
    if checkpoint:
        checks["replay_position"] = (report[47],report[48])==(checkpoint["token"],checkpoint["position"])
        checks["attention_phases"] = report[40]==36 and all(report[41:47]) and sum(report[44:47]) < report[18]-report[17]
    quad = args.method in (0x51443431, 0x51443432)
    if "research_tokens" in names:
        checks["pack_extent"] = report[23] == expected_scale_bytes(args.method)
        if extended and args.tokens > 1:
            warm = list(struct.iter_unpack("<QQQ", (out/"warm.bin").read_bytes()))
            checks["warm_flags"] = len(warm)==args.tokens-1 and all(c and i and f==1 for c,i,f in warm)
        else:
            checks["warm_flags"] = all(report[26+3*i]==1 for i in range(args.tokens-1))
        checks["weight_repack_extent"] = report[31] == (15593472 if quad else 0)
    if greedy:
        picks=[dict(id=report[40+i*3],score_bits=report[41+i*3],skipped=report[42+i*3]) for i in range(args.tokens)]
        checks["decisions"]=all(
            p["id"]==g["id"] and (p["score_bits"]^int(args.negative and i+1==args.tokens))==g["score_bits"]
            and (p["skipped"]==0 if args.method==FULL else p["skipped"]<=4000)
            for i,(p,g) in enumerate(zip(picks,greedy["oracle"])))
    if args.negative and greedy:
        checks.update(expected_rejection=run["reason"]=="bad_trap" and report[3]==97 and report[9]==args.tokens-1,
                      public_state=observed[16:-16]==expected)
    elif args.negative:
        changed = bytearray(expected)
        # State layout is frozen by the seed ELF. The injected byte is the low byte
        # of logits[31999], reported by the guest's first-difference scanner.
        idx = report[9]
        if idx < len(changed):
            changed[idx] ^= 1
        # Only key and value (each 6*256*288 FP32s) follow the last logit.
        expected_index = len(expected) - 2*6*256*288*4 - 4
        checks.update(expected_rejection=run["reason"]=="bad_trap" and report[3]==94,
                      single_changed_byte=idx==expected_index and observed[16:-16]==changed)
    else:
        checks.update(exit_zero=executed.returncode==0, trap=run["reason"]=="good_trap"
                      and run["halt_pc"]==names["full_success_trap"], state=observed[16:-16]==expected,
                      report=report[3]==0 and report[8]==len(expected), flags=report[20]==1)
    scale_bytes = {}
    if args.audit_scales:
        from scale_oracle import compare
        scale_bytes = compare(out,args.audit_scales,audit_tables)
        checks["all_scale_bytes"] = all(table["match"] for table in scale_bytes.values())
    result = dict(status="PASS" if all(checks.values()) else "FAIL", checks=checks,scale_buffers=scale_bytes,
                  image=hashlib.sha256(data).hexdigest(), reference_retired=run["retired"],
                  state_sha256=hashlib.sha256(observed[16:-16]).hexdigest(),
                  method=args.method, negative=args.negative, pack_bytes=report[23], tokens=args.tokens,
                  reference_sha256=ref_sha, forward_instret=report[18]-report[17], scale_pack_instret=report[32],
                  weight_repack_instret=report[33], weight_repack_bytes=report[31])
    if checkpoint:
        result["checkpoint"] = checkpoint
        result["attention_instructions"] = dict(zip(("scores","softmax","values"),report[44:47]))
    if fork:
        result["prefix_request"] = dict(prefix=fork["prefix"],suffix=suffix,mode=mode,
                                        cache_bytes=report[43],prefix_positions_computed=report[44])
    if greedy:
        result["greedy"]=dict(decisions=picks,upstream_full_state=expected_hash,public_logits="untouched")
        if args.method==CERTIFIED:
            flags=list(report[50:50+args.tokens])
            checks["certificate_trace"]=all(v in (0,1) and (not v or (p["skipped"]==0 and p["id"]==token))
                                            for v,p,token in zip(flags,picks,(1,7,19)))
            result["greedy"]["seed_certified"]=flags
            result["status"]="PASS" if all(checks.values()) else "FAIL"
    (out / "validation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
