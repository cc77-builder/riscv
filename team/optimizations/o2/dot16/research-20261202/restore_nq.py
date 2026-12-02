"""Recover the original NQ comparison inputs from the local, immutable Git snapshot."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

BASE = "102402089ca063fd2e4b59d374505236e78dca08"
ROOT = "team/optimizations/o2/dot16/"
HASHES = {
    "f149": "f14918658fcd2f19c9fb6c1d493025d98f727ac985ea73129edc58270fa6977d",
    "prefix": "6387d998c3f715a9ced1f44c4410f0f29f76780a96ec15c1830c8828ded6f887",
    "reference.so": "cc768488944941d59442727a96e0a19206e24872dcefed0052cf6cb3694a3fae",
    "boot.bin": "a3360212cf7bb784119c1719c9258362f8567803601b2359aee2c104864fa994",
    "nq.bin": "405029c6cbb4303c06f631bb63d8c42528c85256fae7cd4bd9a1e28f90e7b9a2",
}


def save_verified(source, destination):
    with tempfile.NamedTemporaryFile(dir=destination.parent) as tmp:
        shutil.copyfileobj(source, tmp)
        tmp.flush()
        actual = sha256(Path(tmp.name).read_bytes()).hexdigest()
        if actual != HASHES[destination.name]:
            raise ValueError(f"Identity mismatch for {destination.name}: {actual}")
        if destination.exists() and sha256(destination.read_bytes()).hexdigest() != actual:
            raise FileExistsError(destination)
        if not destination.exists():
            shutil.copyfile(tmp.name, destination)
        destination.chmod(0o555 if destination.name in ("prefix", "f149") else 0o444)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("git_dir", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    out = args.destination
    out.mkdir(parents=True, exist_ok=True)
    bundles = {
        "rtl-integration/fullcore/evidence-v1/raw.zip": {
            "/source/build/emu": "f149", "/boot-flash.bin": "boot.bin",
            "/riscv64-nemu-interpreter-so": "reference.so"},
        "rtl-integration/cost/signed8/prefix/core/build-02/raw.zip": {
            "cwd/build/emu": "prefix"},
        "first-forward/w2-np/target-20261108/raw.tar.zst": {
            "target-01/dot16_quantize/image.bin": "nq.bin"},
    }
    for archive, members in bundles.items():
        with tempfile.NamedTemporaryFile(dir=out) as bundle:
            subprocess.run(["git", f"--git-dir={args.git_dir}", "show", f"{BASE}:{ROOT}{archive}"],
                           stdout=bundle, check=True)
            bundle.flush()
            if archive.endswith(".zip"):
                with zipfile.ZipFile(bundle.name) as z:
                    for suffix, dest in members.items():
                        member, = [n for n in z.namelist() if n.endswith(suffix)]
                        with z.open(member) as f:
                            save_verified(f, out / dest)
            else:
                with subprocess.Popen(["zstd", "-dc", "--long=29", bundle.name],
                                      stdout=subprocess.PIPE) as decompress:
                    with tarfile.open(fileobj=decompress.stdout, mode="r|") as tar:
                        for item in tar:
                            if item.isfile() and item.name.endswith(next(iter(members))):
                                with tar.extractfile(item) as f:
                                    save_verified(f, out / "nq.bin")
                    while decompress.stdout.read(1 << 20):
                        pass
                    if decompress.wait():
                        raise ValueError("zstd failed")
    for name, digest in HASHES.items():
        if sha256((out / name).read_bytes()).hexdigest() != digest:
            raise ValueError(name)
    print(json.dumps(HASHES, indent=2))


if __name__ == "__main__":
    main()
