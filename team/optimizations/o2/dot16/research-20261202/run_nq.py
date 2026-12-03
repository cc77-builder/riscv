"""Replay the signed-off NQ guest on one recovered hardware image."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import time

from restore_nq import HASHES
from scale_oracle import expected_scale_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("hardware", choices=("prefix", "f149"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--image-sha256")
    parser.add_argument("--method", type=lambda value: int(value, 0), default=0x44313651)
    parser.add_argument("--first-position",type=int,default=0,choices=range(256),metavar="0..255")
    parser.add_argument("--first-token",type=int,default=1,choices=range(32000),metavar="0..31999")
    parser.add_argument("--tokens", type=int, choices=range(1,257), metavar="1..256", default=1)
    parser.add_argument("--prefix-request",nargs=2,type=int,metavar=("SUFFIX","MODE"),help="verify a complete three-token cache request")
    parser.add_argument("--greedy-pick",action="append",default=[],metavar="ID/SCOREBITS/SKIPPED",help="expected greedy result for the next position")
    parser.add_argument("--seed-certified",type=int,action="append",choices=(0,1),help="expected seed certificate flag for the next position")
    parser.add_argument("--wall-seconds", type=int, help="optional host watchdog, in addition to the guest cycle limit")
    args = parser.parse_args()
    if args.wall_seconds is not None and args.wall_seconds <= 0:
        parser.error("--wall-seconds must be positive")
    inputs = args.inputs.resolve(strict=True)
    if (args.image is None) != (args.image_sha256 is None):
        parser.error("specify both --image and --image-sha256")
    image = args.image.resolve(strict=True) if args.image else inputs / "nq.bin"
    image_digest = args.image_sha256 or HASHES["nq.bin"]
    if hashlib.sha256(image.read_bytes()).hexdigest() != image_digest:
        raise ValueError("guest image identity mismatch")
    for name in (args.hardware, "boot.bin", "reference.so"):
        if hashlib.sha256((inputs / name).read_bytes()).hexdigest() != HASHES[name]:
            raise ValueError(name)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    os.sched_setaffinity(0, {args.cpu})
    os.nice(5)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (16 << 20, 16 << 20))
    limit = 60000000 if args.first_position else 40000000*args.tokens
    cmd = [str(inputs / args.hardware), "-i", str(image),
           f"--flash={inputs / 'boot.bin'}", "--ram-size=128MB",
           f"--diff={inputs / 'reference.so'}", f"--max-cycles={limit}", "--seed=1", "--log-end=0"]
    env = dict(os.environ, OMP_NUM_THREADS="1", EMU_THREADS="1")
    env.pop("XS_NEGATIVE_VECTOR_TARGET", None)
    start = time.monotonic()
    record = dict(argv=cmd, hardware_sha256=HASHES[args.hardware], reference_sha256=HASHES["reference.so"],
                  flash_sha256=HASHES["boot.bin"], image_sha256=image_digest, method=args.method,
                  cpu=args.cpu, tokens=args.tokens, wall_seconds=args.wall_seconds, started_unix=time.time())
    if args.first_position:
        record.update(first_position=args.first_position, first_token=args.first_token)
    with (out / "stdout.log").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
        with subprocess.Popen(cmd, stdout=stdout, stderr=stderr, cwd=out, env=env) as emu:
            record.update(pid=emu.pid, supervisor=os.getpid(), status="RUNNING")
            (out / "launch.json").write_text(json.dumps(record, indent=2))
            try:
                code = emu.wait(timeout=args.wall_seconds)
            except subprocess.TimeoutExpired:
                emu.kill()
                code = emu.wait()
                record["timeout"] = True
    raw = (out / "stdout.log").read_bytes()
    lines = re.sub(rb"\x1b\[[\d;]*m", b"", raw).decode().splitlines()
    markers = [line for line in lines if line.startswith("CONSUMER_")]
    counter = re.fullmatch("CONSUMER_COUNTERS " + str(args.method) + r" ((?:[0-9a-f]{16} ){3}[0-9a-f]{16})",
                           markers[1]) if len(markers) == 3 else None
    good = (code == 0 and not (out / "stderr.log").stat().st_size and counter
            and markers[0] == f"CONSUMER_BEGIN token={args.first_token} position={args.first_position}"
            and markers[-1] == "CONSUMER_PASS bytes=3691424 flags=1"
            and any("Difftest enabled" in line for line in lines)
            and sum("HIT GOOD TRAP at pc = 0x8000013c" in line for line in lines) == 1)
    if good:
        first, i0, i1, last = (int(x, 16) for x in counter[1].split())
        record.update(cycles=(last-first) % (1<<64), instret=(i1-i0) % (1<<64))
        warm = [tuple(map(int, match.groups())) for line in lines
                if (match := re.fullmatch(r"WARM pos=(\d+) cycles=(\d+) instret=(\d+) flags=(\d+)", line))]
        good = [row[0] for row in warm] == list(range(1,args.tokens)) and all(
            cycles > 0 and inst > 0 and flags==1 for _,cycles,inst,flags in warm)
        record["warm"] = [dict(position=p,cycles=c,instret=i,flags=f) for p,c,i,f in warm]
        packs = [tuple(map(int,match.groups())) for line in lines
                 if (match := re.fullmatch(r"PACK cycles=(\d+) bytes=(\d+)", line))]
        pack_bytes=expected_scale_bytes(args.method)
        if pack_bytes:
            good = good and len(packs)==1 and packs[0][0]>0 and packs[0][1]==pack_bytes
        else:
            good = good and not packs
        record["pack"] = [dict(cycles=c,bytes=n) for c,n in packs]
        if args.greedy_pick:
            picks=[]
            for line in lines:
                if line.startswith("GREEDY "):
                    match=re.fullmatch(r"GREEDY pos=(\d+) id=(\d+) score=([0-9a-f]{8}) skipped=(\d+)",line)
                    if not match or int(match[1])!=len(picks):
                        good=False
                        break
                    picks.append(dict(id=int(match[2]),score_bits=int(match[3],16),skipped=int(match[4])))
            good=good and len(picks)==args.tokens and [
                f"{v['id']}/{v['score_bits']:08x}/{v['skipped']}" for v in picks]==args.greedy_pick
            record["greedy_decisions"]=picks
        if args.seed_certified:
            expected=[f"SEED_CERT pos={i} pass={v}" for i,v in enumerate(args.seed_certified)]
            good=good and len(expected)==args.tokens and [s for s in lines if s.startswith("SEED_CERT ")]==expected
            record["seed_certified"]=args.seed_certified
        if args.prefix_request:
            suffix,mode=args.prefix_request
            size=27672 if mode else 0
            computed=0 if mode==2 else 2
            expected=f"PREFIX_REQUEST prefix=2 suffix={suffix} mode={mode} bytes={size} computed={computed}"
            good=good and [line for line in lines if line.startswith("PREFIX_REQUEST ")]==[expected]
            record["prefix_request"]=dict(prefix=[1,7],suffix=suffix,mode=mode,cache_bytes=size,prefix_positions_computed=computed)
        if args.first_position:
            att=[m.groups() for line in lines if (m:=re.fullmatch(
                r"ATTENTION heads=(\d+) qk=(\d+) softmax=(\d+) values=(\d+) qki=(\d+) softmaxi=(\d+) valuesi=(\d+)",line))]
            good=good and len(att)==1
            if len(att)==1:
                heads,*phase=map(int,att[0])
                good=good and heads==36 and all(phase) and sum(phase[:3])<record["cycles"] and sum(phase[3:])<record["instret"]
                record["attention"]=dict(heads=heads,cycles=phase[:3],instret=phase[3:])
    record.update(status="PASS" if good else "FAIL", exit_code=code,
                  seconds=time.monotonic()-start, transcript=markers,
                  stdout_sha256=hashlib.sha256(raw).hexdigest())
    (out / "result.json").write_text(json.dumps(record, indent=2) + "\n")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
