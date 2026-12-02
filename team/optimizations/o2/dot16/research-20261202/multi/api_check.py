"""Exercise the experimental encoding, alias cases, and pre-write illegal traps."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


LEGAL = """
  void quad(ReferenceState s,unsigned d,unsigned a,unsigned b) {
    auto expected=s.regs_vec;
    auto *bytes=reinterpret_cast<unsigned char *>(&expected)+16*d;
    for(unsigned g=0;g<4;++g) {
      int32_t sum=0;
      for(unsigned k=0;k<4;++k)
        sum+=signed_byte(vec(s)[16*a+4*g+k])*signed_byte(vec(s)[16*b+4*g+k]);
      uint32_t word=uint32_t(sum) ^ uint32_t(negative_oracle && g==3);
      for(unsigned k=0;k<4;++k)bytes[4*g+k]=(word>>(8*k))&255;
    }
    auto after=step(s,0x1200000bu|(d<<7)|(a<<15)|(b<<20),"quad4");
    check(after.pc==before.pc+4 && !after.csr.mcause,"quad-pc",after.pc,before.pc+4);
    check(((after.csr.mstatus>>9)&3)==3,"quad-VS",(after.csr.mstatus>>9)&3,3);
    check(!std::memcmp(&expected,&after.regs_vec,sizeof(expected)),"quad-vector",1,0);
    preserved(after,false);
  }
"""

MAIN = """
int main(int argc,char **argv) {
  if(argc!=3)return 64;
  bool feature=argv[2][0]!='0';
  Probe p(argv[1],argv[2][0]=='X');
  unsigned legal=0,traps=0;
  const uint32_t insn=0x1200000bu|(10u<<7)|(8u<<15)|(9u<<20);
  for(unsigned policy:{0u,64u,128u,192u}) {
    for(unsigned vs:{1u,2u,3u}) {
      auto s=p.state(4,16|policy,vs);
      if(feature) {
        std::memset(vec(s)+8*16,128,16);std::memset(vec(s)+9*16,128,16);
        p.quad(s,10,8,9);++legal;
      } else {p.illegal(s,insn,insn,"feature-disabled");++traps;}
    }
  }
  if(feature) {
    for(unsigned d=0;d<32;++d)for(unsigned a=0;a<32;++a)for(unsigned b=0;b<32;++b) {
      auto s=p.state(4,16|((a^b)&3)*64,1+(d%3));p.quad(s,d,a,b);++legal;
    }
    for(unsigned type:{0u,1u,8u,17u,24u,32u,272u}) {
      auto s=p.state(4,type);p.illegal(s,insn,insn,"illegal-vtype");++traps;
    }
    for(unsigned length:{0u,1u,3u,5u,8u,16u}) {
      auto s=p.state(length,16);p.illegal(s,insn,insn,"illegal-vl");++traps;
    }
    auto s=p.state(4,16,0);p.illegal(s,insn,insn,"vs-off");++traps;
    s=p.state(4,16);s.vcsr.vstart=1;p.illegal(s,insn,insn,"vstart");++traps;
    s=p.state(4,16);s.vcsr.vtype=uint64_t(1)<<63;p.illegal(s,insn,insn,"vill");++traps;
  }
  std::printf("QUAD_API_PASS legal=%u traps=%u\\n",legal,traps);
}
"""


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs",type=Path)
    p.add_argument("baseline",type=Path)
    p.add_argument("candidate",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    src=a.inputs/"reference_api.cpp"
    if hashlib.sha256(src.read_bytes()).hexdigest()!="23056586264f8aacff65ba7ab5ceca6f8e5fddf680da8dd3e731c2a5673a7012":
        raise ValueError("Unexpected API harness")
    text=src.read_text().split("int main(int argc,")[0]
    anchor="  void illegal(ReferenceState s,"
    if text.count(anchor)!=1:raise ValueError(anchor)
    (out/"probe.cpp").write_text(text.replace(anchor,LEGAL+anchor)+MAIN)
    subprocess.run(["g++","-std=c++17","-O2","-I",a.inputs,out/"probe.cpp","-ldl","-o",out/"probe"],check=True)
    cases=[]
    for name,ref,selector in (("candidate",a.candidate,"1"),("old",a.baseline,"0"),("negative",a.candidate,"X")):
        run=subprocess.run([out/"probe",ref,selector],capture_output=True,text=True,timeout=180)
        (out/(name+".log")).write_text(run.stdout+run.stderr)
        good=("quad-vector" in run.stderr and run.returncode!=0 if selector=="X" else
              run.returncode==0 and "QUAD_API_PASS" in run.stdout)
        cases.append(dict(name=name,qualified=good,exit=run.returncode,summary=(run.stdout+run.stderr).splitlines()[-1:]))
    (out/"result.json").write_text(json.dumps(cases,indent=2)+"\n")
    print(cases)
    return 0 if all(x["qualified"] for x in cases) else 1


if __name__=="__main__":raise SystemExit(main())
