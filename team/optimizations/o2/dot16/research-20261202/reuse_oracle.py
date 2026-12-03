"""Produce one final full RunState and per-position hashes for a longer reuse sequence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

REVISION = "102402089ca063fd2e4b59d374505236e78dca08"
CALLER = Path("team/optimizations/o2/r2-config-reuse/caller")
Q = Path("runq-q288")
F = Q / "forward-host"
INPUTS = (F/"observe.c", F/"upstream/runq.c", F/"stages/full/state_layout.h",
          Q/"acc8/q288.c", Q/"q288.h", Path("split/split.h"), Path("caller.h"))
FROZEN = {
    "weights.bin": (17101440, "fa35f4bc1046fbce2b9f3d43391c5a225827ea508a01dd80ab03b295cd0c11e7"),
    "embedding.bin": (36864000, "cc005ce4bb3aa2bf848ec540965b486997d24dcea982935e632d37543c8f626a"),
    "host-state-p0.bin": (3691424, "7cc7fb1135fa9107ad4aeaa2dabf2551c00c49a489452df7afe41e93ea92eee3"),
    "host-state-p1.bin": (3691424, "d7b029d0da85b9d55e4095615d04c4cb86cb181b55cbd0dfb82cc59f330eef5c"),
    "host-state-p2.bin": (3691424, "1c2b3ff1c04fda9deb3a2a02aee820c4bbfe46a8f187186c6f7945ff8d8d0674"),
}
FLAGS = ["-std=gnu11","-O2","-fno-builtin","-ffp-contract=off","-fno-fast-math",
         "-fno-lto","-fno-tree-vectorize","-fno-tree-slp-vectorize"]


def read_record(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError(f"Host export stopped after {len(data)} of {size} expected bytes")
    return data


def check_frozen(name, data, fixture):
    size, expected = FROZEN[name]
    if len(data) != size or sha256(data).hexdigest() != expected or data != (fixture/name).read_bytes():
        raise ValueError(f"Frozen reference mismatch: {name}")


def compile_upstream(git_dir, root, wrapper):
    pins = {}
    for rel in INPUTS:
        data = subprocess.check_output(["git","--git-dir",git_dir,"show",f"{REVISION}:{CALLER/rel}"])
        dest = root/rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        pins[str(CALLER/rel)] = sha256(data).hexdigest()
    includes = [root/F,root/F/"stages/full",root/Q,root/"split",root]
    binary = root/"oracle"
    subprocess.run(["gcc",*FLAGS,wrapper,root/Q/"acc8/q288.c",
                    *["-I"+str(p) for p in includes],"-lm","-o",binary], check=True)
    return binary, pins


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("git_dir", type=Path)
    ap.add_argument("fixture", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--tokens", type=int, required=True)
    ap.add_argument("--keep-previous", action="store_true", help="retain the prior reachable state for a single-position replay")
    args = ap.parse_args()
    if not 3 <= args.tokens <= 256:
        ap.error("choose 3..256 tokens")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    wrapper = Path(__file__).with_suffix(".c").resolve()
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        root = Path(scratch)
        binary, pins = compile_upstream(args.git_dir, root, wrapper)
        records = []
        tokens = (1,7,19)
        with subprocess.Popen([binary,str(args.tokens)], stdout=subprocess.PIPE) as proc:
            try:
                for name in ("weights.bin","embedding.bin"):
                    check_frozen(name, read_record(proc.stdout, FROZEN[name][0]), args.fixture)
                for pos in range(args.tokens):
                    state = read_record(proc.stdout, FROZEN["host-state-p0.bin"][0])
                    if pos < 3:
                        check_frozen(f"host-state-p{pos}.bin", state, args.fixture)
                    records.append(dict(position=pos,token=tokens[pos%3],sha256=sha256(state).hexdigest()))
                    if args.keep_previous and pos == args.tokens-2:
                        previous = out/f"host-state-p{pos}.bin"
                        previous.write_bytes(state)
                        if sha256(previous.read_bytes()).hexdigest() != records[-1]["sha256"]:
                            raise ValueError("Saved previous state failed readback")
                if proc.stdout.read(1) or proc.wait():
                    raise ValueError("Unexpected bytes or failed upstream forward export")
            finally:
                if proc.poll() is None:
                    proc.kill()
        final = out/f"host-state-p{args.tokens-1}.bin"
        final.write_bytes(state)
        if sha256(final.read_bytes()).hexdigest() != records[-1]["sha256"]:
            raise ValueError("Written final state failed readback")
    receipt = dict(status="PASS",kind="upstream_host_reference",revision=REVISION,
                   compiler=subprocess.check_output(["gcc","--version"],text=True).splitlines()[0],
                   cflags=FLAGS,source_sha256=pins,wrapper_sha256=sha256(wrapper.read_bytes()).hexdigest(),
                   frozen_byte_comparisons=list(FROZEN),state_bytes=len(state),positions=records,final_file=final.name)
    if args.keep_previous:
        receipt["previous_file"] = previous.name
    (out/"result.json").write_text(json.dumps(receipt,indent=2)+"\n")
    print(f"REUSE_ORACLE_PASS positions={args.tokens} state_bytes={len(state)} final={records[-1]['sha256']}")


if __name__ == "__main__":
    main()
