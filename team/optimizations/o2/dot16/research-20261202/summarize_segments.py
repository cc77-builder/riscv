"""Report classifier and SwiGLU windows from qualified single-token core runs."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from restore_nq import HASHES


def read(path):
    return json.loads(path.read_text())


def measurements(path, observe=False, hardware="f149"):
    stimulus = path / "stimulus.json"
    run = path / "run" if stimulus.exists() else path
    result_path = run / "result.json"
    final = result_path.is_file()
    if not final and not observe:
        raise SystemExit(f"Awaiting {result_path}")
    result = read(result_path if final else run/"launch.json")
    if (result["status"] != ("PASS" if final else "RUNNING") or result.get("tokens", 1) != 1
            or result["hardware_sha256"] != HASHES[hardware]
            or result["reference_sha256"] != HASHES["reference.so"]
            or result["flash_sha256"] != HASHES["boot.bin"]):
        raise ValueError(f"Unqualified {hardware} first-token run at {run}")
    if stimulus.exists():
        selected = read(stimulus)
        build = read(Path(selected["build"]) / "build-result.json")
        ref = read(Path(selected["reference"]))
        if (selected.get("hardware","f149") != hardware or selected["uart_image_sha256"] != result["image_sha256"]
                or not build["segments"] or ref["status"] != "PASS"
                or ref["negative"] or ref["method"] != result["method"] or ref["tokens"] != 1):
            raise ValueError(f"Stimulus or method mismatch at {run}")
        identity = build["elf"], build["common_bin"], ref["state_sha256"]
    else:
        # Historical profile-only build is a single method. Its selected image
        # identity prevents accidental comparisons with the multi-method ELF.
        identity = (result["image_sha256"],)
    raw = (run / "stdout.log").read_bytes()
    if not final:
        # UART writes one byte at a time. A partial decimal field must never become a sample.
        raw = raw[:raw.rfind(b"\n")+1]
    raw_digest = hashlib.sha256(raw).hexdigest()
    if final and raw_digest != result["stdout_sha256"]:
        raise ValueError(f"Transcript digest mismatch at {run}")
    log = "\n".join(re.sub(r"\x1b\[[\d;]*m", "", raw.decode()).splitlines())
    if ("Difftest enabled" not in log or "CONSUMER_BEGIN token=1 position=0" not in log or
            re.search(r"HIT BAD TRAP|CONSUMER_REJECT|CONSUMER_FAIL",log)):
        raise ValueError(f"Unexpected {hardware} trace at {run}")
    counters = re.findall(r"^CONSUMER_COUNTERS (\d+) ((?:[0-9a-f]{16} ){3}[0-9a-f]{16})$",log,re.M)
    cls = re.findall(r"^PROFILE classifier=(\d+)$", log, re.MULTILINE)
    pairs = re.findall(r"^PROFILE layer=(\d+) swiglu_quant=(\d+)$", log, re.MULTILINE)
    if not final and (not counters or not cls or len(pairs)<6):
        raise SystemExit(f"Awaiting complete forward and profile UART lines at {run}")
    if len(counters)!=1 or int(counters[0][0])!=result["method"]:
        raise ValueError(f"Unexpected method or forward counter at {run}")
    if len(cls) != 1 or [int(i) for i, _ in pairs] != list(range(6)):
        raise ValueError(f"Incomplete profile windows at {run}")
    classifier = int(cls[0])
    layers = [int(c) for _, c in pairs]
    start, _, _, finish = (int(word,16) for word in counters[0][1].split())
    total = (finish-start) % (1<<64)
    if (final and total != result["cycles"]) or min(classifier, *layers) <= 0 or classifier + sum(layers) > total:
        raise ValueError(f"Inconsistent profile counters at {run}")
    return identity, dict(run=str(run), method=hex(result["method"]), forward=total,
                          hardware=hardware, image_sha256=result["image_sha256"],
                          classifier=classifier, classifier_percent=100*classifier/total,
                          layers=layers, six_layers=sum(layers), six_layers_percent=100*sum(layers)/total,
                          state_status="PASS" if final else "PENDING_FULL_STATE_AND_TRAP",
                          stdout_bytes=len(raw),stdout_sha256=raw_digest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("candidates", type=Path, nargs="*")
    p.add_argument("--out", type=Path)
    p.add_argument("--hardware", choices=("f149","prefix"), default="f149", help="baseline core, also the default candidate core")
    p.add_argument("--candidate-hardware", choices=("f149","prefix"), help="compare identical UART images across cores")
    p.add_argument("--observe",action="store_true",help="allow complete UART windows while full-state verification is still running")
    args = p.parse_args()
    candidate_core = args.candidate_hardware or args.hardware
    identity, baseline = measurements(args.baseline,args.observe,args.hardware)
    comparisons = []
    for path in args.candidates:
        other_identity, candidate = measurements(path,args.observe,candidate_core)
        if identity != other_identity:
            raise ValueError(f"Different common guest or golden state at {path}")
        if candidate_core != args.hardware and baseline["image_sha256"] != candidate["image_sha256"]:
            raise ValueError("A cross-core comparison requires the identical method, controls and UART image")
        saved = {k: baseline[k]-candidate[k] for k in ("forward", "classifier", "six_layers")}
        comparisons.append(dict(candidate=candidate, cycles_saved=saved,
                                forward_percent_saved=100*saved["forward"]/baseline["forward"]))
    report = json.dumps(dict(identity=identity, baseline=baseline, comparisons=comparisons), indent=2) + "\n"
    if args.out:
        args.out.write_text(report)
    print(report, end="")


if __name__ == "__main__":
    main()
