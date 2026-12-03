"""Report actual EMU processes, last complete UART record, and both disk capacities."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("--save",type=Path)
    args=parser.parse_args()
    root=args.run.resolve(strict=True)
    jobs=[]
    for launch in sorted(root.glob("**/launch.json")):
        r=json.loads(launch.read_text())
        argv=r.get("argv",r.get("cmd",[]))
        if not argv or Path(argv[0]).name not in ("prefix","f149"):continue
        dest=launch.parent
        terminal=next((x for x in (dest/"result.json",dest/"validation.json") if x.is_file()),None)
        pid=r["pid"]
        process=Path("/proc")/str(pid)
        active=False
        paused=False
        try:
            active=(process/"cwd").resolve(strict=True)==dest and Path(os.readlink(process/"exe"))==Path(argv[0]).resolve()
            if active:
                paused=(process/"stat").read_text().rsplit(")",1)[1].split()[0] in ("T","t")
        except (FileNotFoundError,PermissionError):
            pass
        log=dest/"stdout.log"
        marker=None
        if log.exists():
            with log.open("rb") as f:
                f.seek(max(0,log.stat().st_size-16000))
                data=f.read()
            lines=data.split(b"\n")[:-1]
            marker=next((l.decode(errors="replace").strip() for l in reversed(lines)
                         if re.match(rb"^(?:CONSUMER_|LAYER|SHAPE |REPACK |WARM |PROFILE |PACK[ _]|PACKING_|BIND |EXPAND[ _]|SCHEDULE_|STREAM[ _]|PWS_|CLASS_)",l)),None)
        status=json.loads(terminal.read_text())["status"] if terminal else ("RUNNING" if active else "CHECK_SUPERVISOR")
        if paused and not terminal:
            status="PAUSED"
        jobs.append(dict(run=str(dest.relative_to(root)),pid=pid,status=status,active=active and not paused,
                         latest_uart=marker,launch=str(launch)))
    summary=dict(unix=time.time(),host_free_bytes=shutil.disk_usage("/mnt/d").free,
                 guest_free_bytes=shutil.disk_usage(root).free,jobs=jobs)
    if args.save:args.save.write_text(json.dumps(summary,indent=2)+"\n")
    for j in jobs:print(j["status"],j["run"],j["pid"],j["latest_uart"])


if __name__=="__main__":main()
