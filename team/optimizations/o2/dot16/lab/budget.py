"""Bound previously launched and new EMU jobs in a single WSL experiment root."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import time

SIM_LIMIT=12


def host(root):
    # A WSL UNC writer may have opened the file but not yet supplied all fields.
    # Retry a torn read briefly. Never fall back to a stale healthy value.
    for attempt in range(5):
        try:
            stamp, free, wsl, _ = map(int, (root/"host.memory").read_text().split())
            if -3 <= time.time() - stamp < 16 and free>0 and wsl>0:
                return free,wsl
        except (ValueError,OSError):
            pass
        if attempt<4:
            time.sleep(0.08)
    return 0,0


def decisions(free, wsl, running):
    # MiB, with hysteresis. A stale or unavailable host feed always pauses.
    if not free or not wsl or free < 6144 or wsl > 7168:
        return False
    return running or (free >= 7680 and wsl <= 6400)


def can_launch(free,wsl,workers_now,age):
    """A newly loaded BOS image can touch over 400 MiB before the next poll."""
    return (decisions(free,wsl,False) and
            (workers_now<4 or (free>=8192 and wsl<=5888 and age>=9)))


def workers(root, config):
    engines = {(root/s).resolve() for s in config["engines"]}
    if not all(p.is_relative_to(root) for p in engines):
        raise ValueError("Engine path outside lab")
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if (p/"exe").readlink() not in engines:
                continue
            folder = (p/"cwd").readlink()
            if not folder.is_relative_to(root) or folder==root:
                continue
            if b"RUN="+os.fsencode(root) not in (p/"environ").read_bytes().split(b"\0"):
                continue
            job = folder.relative_to(root).parts[0]
            state = (p/"stat").read_text().rsplit(")",1)[1].split()[0]
            yield job, int(p.name), state
        except (PermissionError,FileNotFoundError,ProcessLookupError):
            pass


@contextmanager
def gate(root):
    with (root/"startup.lock").open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield


@contextmanager
def admission(root,engine):
    """Take the same lock as the builder just until Popen has executed.

    Only launch into a live controller's available slots. Waiting Python
    drivers never consume an EMU's guest RAM or fail on a build boundary.
    """
    while True:
        with gate(root):
            if (root/"host.stop").exists():
                raise RuntimeError("Resource monitor stopped")
            config=json.loads((root/"budget.json").read_text())
            state=json.loads((root/"budget.state").read_text())
            if (not os.sched_getaffinity(0) <= set(config["cpus"]) or
                not 1<=len(config["cpus"])<=SIM_LIMIT or os.getenv("RUN")!=str(root) or
                engine.resolve() not in {(root/name).resolve() for name in config["engines"]}):
                raise RuntimeError("Unmanaged engine or CPU mask")
            if abs(time.time()-state["time"])>20:
                raise RuntimeError("Resource controller stale")
            live=len(list(workers(root,config)))
            last=root/"last-admission"
            age=time.time()-last.stat().st_mtime if last.exists() else float("inf")
            if (not (root/"exclusive").exists() and not state["exclusive"] and
                state["allowed"] and can_launch(*host(root),live,age) and
                live < min(len(config["cpus"]),config["slots"])):
                try:
                    yield
                finally:
                    last.touch()
                return
        time.sleep(3)


def regulate(root, config, run):
    cpus = set(config["cpus"])
    if not 1 <= len(cpus) <= SIM_LIMIT or not cpus <= os.sched_getaffinity(0):
        raise ValueError("Run controller inside the selected CPU mask")
    order = config["priority"]
    procs=sorted(workers(root, config), key=lambda x: (order.index(x[0]) if x[0] in order else len(order), x[1]))
    slots=min(len(cpus),max(0,int(config["slots"]))) if run else 0
    enabled=[]
    for n,(job,pid,state) in enumerate(procs):
        try:
            # Include worker threads created before a lighter budget was chosen.
            for t in Path(f"/proc/{pid}/task").iterdir():
                tid=int(t.name)
                if not os.sched_getaffinity(tid) <= cpus:
                    os.sched_setaffinity(tid,cpus)
            active=n<slots and job not in config.get("hold",[])
            if active:
                enabled.append(f"{job}/{pid}")
            if active and state=="T":
                os.kill(pid,signal.SIGCONT)
            elif not active and state not in ("T","t","Z"):
                os.kill(pid,signal.SIGSTOP)
        except (FileNotFoundError,ProcessLookupError):
            pass
    return dict(active=enabled,workers=len(procs))


def main(root):
    with (root/"budget.lock").open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        lock.seek(0)
        lock.truncate()
        lock.write(str(os.getpid()))
        lock.flush()
        signal.signal(signal.SIGTERM,lambda *_: exit(0))
        allowed=False
        last=None
        config=None
        try:
            while not (root/"host.stop").exists():
                config=json.loads((root/"budget.json").read_text())
                free,wsl=host(root)
                allowed=decisions(free,wsl,allowed)
                exclusive=(root/"exclusive").exists()
                s=regulate(root,config,allowed and not exclusive)
                key=(s["active"],s["workers"],allowed,exclusive)
                state=dict(**s,allowed=allowed,exclusive=exclusive,free=free,wsl=wsl,time=int(time.time()))
                if key!=last:
                    print(json.dumps(state),flush=True)
                    last=key
                tmp=root/"budget.tmp"
                tmp.write_text(json.dumps(state)+"\n")
                tmp.replace(root/"budget.state")
                time.sleep(3)
        finally:
            if config:
                regulate(root,config,False)


def init(root,slots,engines):
    cpus=sorted(os.sched_getaffinity(0))
    if not 1<=slots<=len(cpus)<=SIM_LIMIT:
        raise ValueError("Choose one to twelve logical CPUs first")
    if not engines or not all((root/e).resolve().is_relative_to(root) for e in engines):
        raise ValueError("All simulation paths must be inside this lab")
    (root/"jobs").mkdir(exist_ok=True)
    with (root/"budget.json").open("x") as f:
        json.dump(dict(cpus=cpus,slots=slots,priority=[],engines=engines),f)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("--init",type=int,metavar="SLOTS",help="Create configuration for a fresh lab and exit")
    ap.add_argument("--engine",action="append",default=[])
    config=ap.parse_args()
    if config.init is not None:
        init(config.root.resolve(),config.init,["inputs/prefix","inputs/f149",*config.engine])
    else:
        main(config.root.resolve())
