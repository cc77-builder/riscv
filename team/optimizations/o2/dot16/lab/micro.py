"""Replay untouched submission images. Enable original T13 checks on observed hardware."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import time
from common import digest, pin, require, save
from run import prepare
from budget import admission, SIM_LIMIT
from observer import active,micro_trace


def parse(check, manifest, text):
    # The serial output can contain CRLF. A zip member is read as bytes
    # while Path.read_text applies universal newline conversion.
    text=text.replace("\r\n","\n")
    text = re.sub(r"\x1b\[[\d;]*m", "", text)
    require("Difftest enabled" in text and text.count("HIT GOOD TRAP") == 1, "No DiffTest or good trap")
    events = re.findall(r"^T13_P seq=(\d+) c=(\d+) i=(\d+)$", text, re.M)
    result = []
    for entry, event in zip(manifest["plan"], events, strict=True):
        seq, cycles, inst = map(int, event)
        require(seq == len(result) == entry["seq"] and 0 < cycles < 2000000 and 0 < inst < 2000000,
                "Sequence or counters")
        row = manifest["rows"][entry["index"]]
        result.append(dict(seq=seq, cycles=cycles, instructions=inst, dataset=manifest["dataset"],
                           stage=manifest["suite"], phase=entry["phase"], repeat=entry["repeat"],
                           **{k:row[k] for k in ("scenario", "method", "n", "dots", "id")}))
    check.check_uart(text, manifest, result)
    return result


def main(root, hw, out):
    sys.path.insert(0, str(root/"dot8/team/workloads/unified-vdot"))
    import check
    import retest
    images = root/"micro"
    data = retest.load_images(images)
    require(data["mode"]=="full" and data["source"]=="c0d0a892a8315d34812810445b8d17e32d6050bf", "Release")
    emu,ref = prepare(root, hw)
    traced=active(root,hw)
    require(len(os.sched_getaffinity(0))<=SIM_LIMIT,"Excess simulation CPUs")
    flash = pin(images/"boot-flash.bin", data["flash_sha256"])
    out.mkdir()
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.nice(6)
    samples = []
    frozen = {p:digest(p) for p in (emu,ref,flash)}
    for row in data["images"]:
        name = row["name"]
        dst = out/name
        dst.mkdir()
        build = images/name
        manifest = json.loads((build/"data/manifest.json").read_text())
        image = build/"vdot-perf.bin"
        frozen[image] = json.loads((build/"build.json").read_text())["artifacts"][image.name]
        pin(image,frozen[image])
        cmd = list(map(str,[emu,"-i",image,f"--flash={flash}","--ram-size=128MB",f"--diff={ref}",
                            "--max-cycles=2000000","--seed=1","--no-snapshot","--log-end=0"]))
        info = dict(started=time.time(), image=digest(image), hardware=frozen[emu], reference=frozen[ref],
                    flash=frozen[flash], name=name, argv=cmd, status="RUNNING")
        try:
            with (dst/"stdout.log").open("wb") as log, (dst/"stderr.log").open("wb") as err:
                with admission(root,emu):
                    info.update(started=time.time())
                    save(dst/"launch.json", info)
                    p = subprocess.Popen(cmd, cwd=dst, stdout=log, stderr=err)
                with p:
                    p.wait()
            info.update(exit_code=p.returncode, finished=time.time(), stdout=digest(dst/"stdout.log"),
                        stderr=digest(dst/"stderr.log"))
            require(p.returncode==0 and (traced or not (dst/"stderr.log").stat().st_size), (name,p.returncode))
            rows = parse(check, manifest, (dst/"stdout.log").read_text())
            if traced:
                info["observer"]=micro_trace(check,manifest,build/"vdot-perf.elf",rows,(dst/"stderr.log").read_text())
            samples.extend(rows)
            info.update(status="UART_PASS", samples=rows)
        except BaseException as e:
            info.update(status="FAIL", error=str(e))
            raise
        finally:
            save(dst/"result.json", info)
        print(hw, name, len(rows), flush=True)
    for p,h in frozen.items():
        pin(p,h)
    summary = retest.summarize(samples)
    save(out/"result.json", dict(hardware=hw, summary=summary, trace_qualified=traced, source=data["source"],
                                samples=samples, status="UART_PASS"))
    print(summary)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("hw",help="prefix, f149 or a qualified build below root")
    ap.add_argument("out",type=Path)
    a=ap.parse_args()
    main(a.root.resolve(),a.hw,a.out.resolve())
