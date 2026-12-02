"""Run the same two-stage transaction scoreboard on selectable and fixed arithmetic blocks."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verilator",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    src=Path(__file__).resolve().parent
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    results=[]
    for mode in (0,1,2):
        d=out/str(mode);d.mkdir()
        build=[str(args.verilator.resolve()),"--cc","--exe","--build","-j","2","--Mdir",str(d/"obj"),
               "--top-module","GroupDot",f"-GFOUR_RESULTS={mode}",str(src/"GroupDot.sv"),str(src/"group_dot_test.cpp")]
        with (d/"build.log").open("w") as log:
            subprocess.run(build,cwd=d,stdout=log,stderr=subprocess.STDOUT,check=True)
        run=subprocess.run([d/"obj/VGroupDot",str(mode)],text=True,capture_output=True,check=True)
        (d/"test.log").write_text(run.stdout+run.stderr)
        if not run.stdout.startswith(f"PASS mode={mode} "):raise ValueError("Missing scoreboard receipt")
        results.append(run.stdout.strip())
    (out/"result.json").write_text(json.dumps(results,indent=2)+"\n")
    print("\n".join(results))


if __name__=="__main__":main()
