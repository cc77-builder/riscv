"""路径、配置和小工具。只依赖 Python 3.10 标准库。"""
import hashlib
import json
import os
from pathlib import Path
import subprocess

FLOW = Path(__file__).resolve().parents[1]
ROOT = FLOW.parent
WORK = Path(os.environ.get("VDOT_WORK", ROOT / "work")).resolve()


class Failure(Exception):
    """预期内的错误：直接向用户说明原因，不打印调用栈。"""


def tidy(path):
    """显示用路径：仓库内写相对路径，其余用 ~ 代替个人目录。"""
    path = Path(path).resolve()
    if path.is_relative_to(ROOT):
        return str(path.relative_to(ROOT))
    return "~/" + str(path.relative_to(Path.home())) if path.is_relative_to(Path.home()) else str(path)


def need(ok, message):
    if not ok:
        raise Failure(message)


def config():
    return json.loads((FLOW / "config.json").read_text(encoding="utf-8"))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def git(*args, cwd=ROOT):
    p = subprocess.run(["git", *map(str, args)], cwd=cwd, text=True, capture_output=True)
    need(p.returncode == 0, f"git {' '.join(map(str, args))}\n{p.stderr.strip()}")
    return p.stdout.strip()


def logged(cmd, log, cwd=None, env=None, title=None):
    """执行命令并把输出写入日志；失败时显示日志末尾。"""
    log = Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"  {title or ' '.join(map(str, cmd))[:100]}  (日志 {log})", flush=True)
    with log.open("ab") as f:
        f.write(("\n$ " + " ".join(map(str, cmd)) + "\n").encode())
        f.flush()
        code = subprocess.run(list(map(str, cmd)), cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    if code:
        tail = log.read_text(errors="replace").splitlines()[-25:]
        raise Failure(f"命令返回 {code}，日志末尾：\n" + "\n".join(tail))


# 默认最多使用本机 80% 的 CPU 和内存，可用环境变量 VDOT_SHARE 调整（0.1–1.0）。
SHARE = min(1.0, max(0.1, float(os.environ.get("VDOT_SHARE", "0.8"))))


def memory_gb():
    """物理内存总量。"""
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30


def memory_budget():
    """当前还能放心使用的内存：不让总占用超过 SHARE。"""
    info = dict(l.split(":") for l in Path("/proc/meminfo").read_text().splitlines())
    free = int(info["MemAvailable"].split()[0]) / 2**20
    return max(1.0, free - memory_gb() * (1 - SHARE))


def cpus():
    """允许使用的线程数。"""
    return max(1, int(len(os.sched_getaffinity(0)) * SHARE))


def polite():
    """以低优先级运行，前台程序始终优先。"""
    if os.nice(0) < 10:
        os.nice(10 - os.nice(0))
