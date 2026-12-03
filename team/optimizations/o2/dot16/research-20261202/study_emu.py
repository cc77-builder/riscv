"""Run a checked study workload on one recovered dot16 core."""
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
    parser.add_argument("--hardware", choices=("f149", "prefix"), default="f149")
    parser.add_argument("--reuse-image", type=Path, help="hard-link an existing byte-identical UART image on the same volume")
    parser.add_argument("--scalar-pack", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    v = json.loads(args.validation.read_text())
    if v["status"] != "PASS" or v["negative"]:
        raise ValueError("Require successful full-state positive controls")
    names = symbols(args.build/"first-forward-w2np.elf")
    data = bytearray((args.build/"first-forward-w2np.bin").read_bytes())
    if "research_scale_format" in names:
        from small_layout.model_layout import select_format
        pins = json.loads((args.build/"build-result.json").read_text())["direct_scale_inputs"]
        select_format(data, names, v["method"], pins)
    for name, words in (("target_control",(v["method"],0,0)),("research_tokens",(v["tokens"],)),
                        ("research_vector_pack",(int(not args.scalar_pack),))):
        struct.pack_into("<"+"I"*len(words),data,names[name]-names["_start"],*words)
    if hashlib.sha256(data).hexdigest() != v["image"]:
        raise ValueError("Reference image mismatch")
    struct.pack_into("<I",data,names["target_control"]-names["_start"]+8,1)
    image = out / "target.bin"
    if args.reuse_image:
        existing = args.reuse_image.resolve(strict=True)
        if existing.read_bytes() != data:
            raise ValueError("Existing image differs from the qualified UART selection")
        image.hardlink_to(existing)
    else:
        image.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    del data
    cmd = [sys.executable,"-B",str(Path(__file__).with_name("run_nq.py")),str(args.inputs),args.hardware,str(out/"run"),
           "--image",str(image),"--image-sha256",digest,"--cpu",str(args.cpu),
           "--method",str(v["method"]),"--tokens",str(v["tokens"])]
    if "checkpoint" in v:
        cmd.extend(("--first-position",str(v["checkpoint"]["position"]),"--first-token",str(v["checkpoint"]["token"])))
    if "prefix_request" in v:
        request=v["prefix_request"]
        cmd.extend(("--prefix-request",str(request["suffix"]),str(request["mode"])))
    (out/"stimulus.json").write_text(json.dumps(dict(reference=str(args.validation.resolve()),argv=cmd,
          uart_image_sha256=digest,build=str(args.build.resolve()),hardware=args.hardware),indent=2)+"\n")
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
