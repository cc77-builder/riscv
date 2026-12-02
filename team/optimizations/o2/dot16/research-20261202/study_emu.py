"""Run an unaltered study workload on f149 after matching a checked NEMU stimulus."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

from reference_forward import symbols


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("build", type=Path)
    parser.add_argument("validation", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--cpu", type=int, required=True)
    parser.add_argument("--scalar-pack", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    v = json.loads(args.validation.read_text())
    if v["status"] != "PASS" or v["negative"]:
        raise ValueError("Require successful full-state positive controls")
    names = symbols(args.build/"first-forward-w2np.elf")
    data = bytearray((args.build/"first-forward-w2np.bin").read_bytes())
    for name, words in (("target_control",(v["method"],0,0)),("research_tokens",(v["tokens"],)),
                        ("research_vector_pack",(int(not args.scalar_pack),))):
        struct.pack_into("<"+"I"*len(words),data,names[name]-names["_start"],*words)
    if hashlib.sha256(data).hexdigest() != v["image"]:
        raise ValueError("Reference image mismatch")
    struct.pack_into("<I",data,names["target_control"]-names["_start"]+8,1)
    image = out / "target.bin"
    image.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    del data
    cmd = [sys.executable,"-B",str(Path(__file__).with_name("run_nq.py")),str(args.inputs),"f149",str(out/"run"),
           "--image",str(image),"--image-sha256",digest,"--cpu",str(args.cpu),
           "--method",str(v["method"]),"--tokens",str(v["tokens"])]
    (out/"stimulus.json").write_text(json.dumps(dict(reference=str(args.validation.resolve()),argv=cmd,
          uart_image_sha256=digest,build=str(args.build.resolve())),indent=2)+"\n")
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
