"""Run one build under a separate transient user cgroup with all simulations suspended."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from budget import gate, host, workers

MAX=int(os.getenv("LAB_BUILD_MIB","3456"))
# Small combinational certificates run in a 128 MiB no-swap cgroup.
# Never lower the host reserve when assigning a smaller build limit.
if not 128<=MAX<=6144:
    raise ValueError("Invalid build budget")
HIGH=MAX
SWAP=0 if MAX<1024 else 768
WSL_MAX=7168 if MAX<=4608 else 8192
WRITE_CAP=4096


def disk_writes():
    # WSL root and swap are on virtual block devices. Account the whole VM
    # conservatively, never claiming this counter measures physical SSD writes.
    disks=[]
    for line in Path("/proc/diskstats").read_text().splitlines():
        cols=line.split()
        if cols[2].startswith("sd") and cols[2].isalpha():
            disks.append(int(cols[9]))
    if not disks:
        raise RuntimeError("No WSL disk counters")
    return sum(disks)//2048


def stop(unit):
    subprocess.run(["systemctl","--user","stop",unit],check=False,timeout=40)


def limits(root):
    config=json.loads((root/"budget.json").read_text())
    cpus=sorted(set(config.get("build_cpus",config["cpus"][:4])))
    if (not 1<=len(cpus)<=4 or not set(cpus)<=set(config["cpus"]) or
            not set(cpus) <= os.sched_getaffinity(0)):
        raise RuntimeError("Need a restricted CPU mask")
    return config,cpus


def suspended(root,config):
    try:
        gate=json.loads((root/"budget.state").read_text())
        return (time.time()-gate["time"] < 12 and gate["exclusive"] and not gate["active"]
                and all(state=="T" for _,_,state in workers(root,config)))
    except (ValueError,OSError,KeyError):
        return False


def headroom(free,wsl):
    max_idle=min(4480,WSL_MAX-MAX-512) if MAX<=3072 else 3072
    return free>=MAX+7168 and 0<wsl<=max_idle


def preflight(root):
    # Do not even pause the simulations for a build if the Windows user is
    # actively consuming RAM. Each sample is at least one host feed apart.
    samples=1 if MAX<1024 else 4 if MAX<=3072 else 7
    for i in range(samples):
        if i:
            time.sleep(4.2)
        free,wsl=host(root)
        if not headroom(free,wsl) or (root/"host.stop").exists() or (root/"exclusive").exists():
            raise RuntimeError(f"Build not admitted at sample {i+1}: {free}/{wsl} MiB")


def execute(root,cmd):
    config,cpus=limits(root)
    preflight(root)
    marker=root/"exclusive"
    unit=f"vdot-{os.getpid()}-{int(time.time())}.service"
    with gate(root),marker.open("x") as f:
        f.write(unit+"\n")
    proc=None
    try:
        for _ in range(15):
            if suspended(root,config):
                break
            time.sleep(1)
        if not suspended(root,config):
            raise RuntimeError("Controller has not confirmed suspension")
        free,wsl=host(root)
        # For small isolated jobs reserve their entire cgroup limit plus
        # another 512 MiB within the WSL ceiling. Large builds start cold.
        if not headroom(free,wsl):
            raise RuntimeError(f"Not enough headroom for a full build: {free}/{wsl} MiB")
        before=disk_writes()
        command=["systemd-run","--user","--collect","--pipe","--wait","--unit",unit,
                 "--working-directory",str(root),"-p","CPUAffinity="+" ".join(map(str,cpus)),
                 "-p","Nice=14","-p","LimitCORE=0","-p",f"MemoryHigh={HIGH}M","-p",f"MemoryMax={MAX}M",
                 "-p",f"MemorySwapMax={SWAP}M","-p","OOMPolicy=kill","-p","TimeoutStopSec=4s",
                 "--setenv",f"LAB_BUILD_MIB={MAX}"]
        for key in ("RUN","WIN","LAB","SRC","GITDB","OLD","CK","AM_HOME","NEMU_SRC","PATH","JAVA_HOME",
                    "CHISEL_FIRTOOL_PATH","NANGATE45_LIB","JAVA_OPTS"):
            if key in os.environ:
                command.extend(["--setenv",key+"="+os.environ[key]])
        # Ensure both the CPU mask and memory controllers are effective before any build.
        command.extend(["--",sys.executable,"-B",str(Path(__file__).resolve()),"--child",*cmd])
        print(f"{unit} available={free} WSL={wsl} CPUs={cpus} cmd={cmd}",flush=True)
        proc=subprocess.Popen(command)
        last=0
        while proc.poll() is None:
            free,wsl=host(root)
            written=disk_writes()-before
            if not 0<=written<WRITE_CAP:
                raise RuntimeError(f"WSL disk write guard: {written} MiB")
            if not free or not wsl or 6144<=free<6656:
                # Pause before the hard stop. This also handles temporary
                # delays to the Windows host feed during guest I/O.
                subprocess.run(["systemctl","--user","freeze",unit],check=True,timeout=10)
                print(f"{time.ctime()} frozen free={free} wsl={wsl}",flush=True)
                for _ in range(45):
                    free,wsl=host(root)
                    if free and wsl and (free>=7168 or free<6144 or wsl>WSL_MAX):
                        break
                    if (root/"host.stop").exists() or not suspended(root,config):
                        break
                    time.sleep(2)
                if free>=7168 and 0<wsl<=WSL_MAX and suspended(root,config):
                    subprocess.run(["systemctl","--user","thaw",unit],check=True,timeout=10)
                else:
                    raise RuntimeError(f"Insufficient headroom to resume: {free}/{wsl} MiB")
            if time.monotonic()-last>45:
                print(f"{time.ctime()} free={free} wsl={wsl} written={written} MiB",flush=True)
                last=time.monotonic()
            if (free<6144 or not 0<wsl<=WSL_MAX or (root/"host.stop").exists()
                    or not suspended(root,config)):
                raise RuntimeError(f"Build halted by resource guard: {free}/{wsl} MiB")
            time.sleep(2)
        proof=root/(unit+".done")
        print(f"{time.ctime()} WSL writes={disk_writes()-before} MiB",flush=True)
        if proc.returncode==0 and not proof.exists():
            raise RuntimeError("Service stopped before the child succeeded")
        return proc.returncode
    finally:
        if proc and proc.poll() is None:
            stop(unit)
            proc.wait(timeout=60)
        marker.unlink()


def child(root,cmd):
    _,cpus=limits(root)
    group=Path("/sys/fs/cgroup")/Path(Path("/proc/self/cgroup").read_text().strip().split("::")[1]).relative_to("/")
    for k,mib in (("memory.max",MAX),("memory.high",HIGH),("memory.swap.max",SWAP)):
        if int((group/k).read_text())!=mib*1024**2:
            raise RuntimeError("Missing memory controller")
    if os.sched_getaffinity(0)!=set(cpus):
        raise RuntimeError("CPU affinity not inherited")
    rc=subprocess.run(cmd,env=dict(os.environ,LAB_ISOLATED=group.name,OMP_NUM_THREADS="1",
                                   OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1")).returncode
    if rc==0:
        usage={name:int((group/name).read_text()) for name in
               ("memory.peak","memory.swap.peak","memory.max","memory.swap.max") if (group/name).exists()}
        facts=dict(finished=time.time(),cpus=cpus,bytes=usage)
        (root/(group.name+".done")).write_text(json.dumps(facts)+"\n")
        print("BUILD_CGROUP",json.dumps(facts),flush=True)
    return rc


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--child",action="store_true")
    ap.add_argument("cmd",nargs=argparse.REMAINDER)
    a=ap.parse_args()
    if not a.cmd:
        ap.error("missing command")
    raise SystemExit((child if a.child else execute)(Path.cwd(),a.cmd))
