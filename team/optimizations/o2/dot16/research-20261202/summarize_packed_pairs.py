"""Compare signed eight-window panel measurements from the original and prefix cores."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

from restore_nq import BASE, HASHES, ROOT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def frozen(git_dir, k, hardware):
    if k == 288 and hardware == "f149":
        name, run, pre = "whole2/packed-ws/target-raw.zip", "wsl/target-k288-01", "wsl/preflight-k288-01"
    else:
        name, run, pre = f"rtl-integration/cost/signed8/prefix/core/k{k}/raw.zip", "target-01", "preflight-01"
    obj = f"{BASE}:{ROOT}{name}"
    blob = subprocess.check_output(["git", f"--git-dir={git_dir}", "show", obj])
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        status = json.loads(z.read(run+"/status.json"))
        checks = z.read(run+"/checks.json")
        prof = z.read(pre+"/profile.json")
        if not (status["status"] == "PACKED_WS_EIGHT_WINDOW_TARGET_PASS" and status["exit_code"] == 0
                and status["input_identities_unchanged"] and status["target_runtime_qualified"]
                and sha(checks) == status["checks_sha256"] and sha(prof) == status["profile_sha256"]):
            raise ValueError(f"Unqualified frozen result {obj}")
        for log in ("stdout.log", "stderr.log"):
            data = z.read(run+"/"+log)
            if len(data) != status["raw_logs"][log]["bytes"] or sha(data) != status["raw_logs"][log]["sha256"]:
                raise ValueError(f"Frozen transcript changed: {obj} {log}")
    profile = json.loads(prof)
    pins = profile["pins"]
    if (profile["k"] != k or pins[profile["image"]] != profile["image_sha256"]
            or pins[profile["emu"]] != HASHES[hardware] or pins[profile["reference"]] != HASHES["reference.so"]
            or pins[profile["flash"]] != HASHES["boot.bin"]):
        raise ValueError(f"Domain or identity changed: {obj}")
    source = dict(git=obj, zip_sha256=sha(blob), members=[pre+"/profile.json", run+"/status.json", run+"/checks.json"],
                  checks_sha256=sha(checks), logs=status["raw_logs"])
    return json.loads(checks), profile["image_sha256"], source


def paired(k, a, b):
    rows = []
    for item in (a, b):
        if (item["k"] != k or not item["complete_guest_sequence"] or item["outputs_checked"] != 4608
                or not item["guest_all_slots_guards_csrs_checked"] or not item["prepared_all_bytes_checked_by_guest"]
                or not item["reference_window_instret_matched"] or item["prepare_inside_measurement"]):
            raise ValueError(f"K={k} incomplete guest check")
        if [s["method"] for s in item["samples"]] != [1, 2, 3, 4, 4, 3, 2, 1]:
            raise ValueError(f"K={k} incomplete paired windows")
    for i, (x, y) in enumerate(zip(a["samples"], b["samples"])):
        if x["index"] != i or {n:x[n] for n in x if n!="cycles"} != {n:y[n] for n in y if n!="cycles"}:
            raise ValueError(f"K={k} window {i} differs in method, state or retired instructions")
        rows.append(dict(index=i, method=x["method"], instret=x["instructions"], flags=x["flags"], fnv=x["golden_fnv"],
                         f149=x["cycles"], prefix=y["cycles"], prefix_minus_f149=y["cycles"]-x["cycles"]))
    means = {}
    for hw in ("f149", "prefix"):
        m = [sum(row[hw] for row in rows if row["method"]==i)/2 for i in (1,2,3,4)]
        means[hw] = dict(zip(("P","N","packed_P","packed_N"), m))
        means[hw].update(packed_P_cycle_saving_pct=100*(m[0]-m[2])/m[0], packed_N_cycle_saving_pct=100*(m[1]-m[3])/m[1])
    return dict(samples=rows, mean=means, max_abs_cycle_difference=max(abs(row["prefix_minus_f149"]) for row in rows))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("git_dir",type=Path)
    p.add_argument("replay",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    k288a, image, src_a = frozen(args.git_dir,288,"f149")
    k288b, other, src_b = frozen(args.git_dir,288,"prefix")
    if other != image:
        raise ValueError("K=288 guest mismatch")
    k768b, image768, src_c = frozen(args.git_dir,768,"prefix")
    path=args.replay/"result.json"
    if not path.is_file():
        raise SystemExit(f"Awaiting {path}")
    run=json.loads(path.read_text())
    if (run["status"] != "PASS" or run["exit_code"] != 0 or run["guest_sha256"] != image768
            or run["prefix"] != k768b or run["hardware_sha256"] != HASHES["f149"]
            or run["prefix_hardware_sha256"] != HASHES["prefix"] or run["reference_sha256"] != HASHES["reference.so"]
            or run["flash_sha256"] != HASHES["boot.bin"]):
        raise ValueError("Unqualified K=768 replay or incompatible target")
    replay_logs = {}
    for log in ("stdout","stderr"):
        replay_logs[log] = sha((args.replay/(log+".log")).read_bytes())
        if replay_logs[log] != run[log+"_sha256"]:
            raise ValueError("Replay transcript changed")
    report=dict(hardware={n:HASHES[n] for n in ("f149","prefix","reference.so","boot.bin")},
                k288=dict(guest=image, f149_source=src_a, prefix_source=src_b, **paired(288,k288a,k288b)),
                k768=dict(guest=image768, f149_source=dict(raw=str(args.replay),result_sha256=sha(path.read_bytes()),
                                                          logs=replay_logs), prefix_source=src_c, **paired(768,run["f149"],k768b)),
                qualification="Fixed 288-row complete-call panel windows, excluding preparation and full forward.")
    data=json.dumps(report,indent=2)+"\n"
    if args.out:
        args.out.write_text(data)
    print(data,end="")


if __name__ == "__main__":
    main()
