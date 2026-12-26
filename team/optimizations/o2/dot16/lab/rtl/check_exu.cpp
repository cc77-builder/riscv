// Drive the unmodified VFEX0 clock gate, real dispatch and writeback mux.
// Fixed-latency issue reserves a port two clocks later (out_ready is high).
#include "VLabUnit.h"
#include "verilated.h"
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>

using Words=std::array<uint32_t,4>;
enum Op {MUL=0x60,MULH=0x61,MACC=0x72,NMSAC=0x73,SMUL=0x66,DOT8=0x160,DOT16=0x1e0};
struct Ticket {
    int op=0, tag=0, dst=0;
    bool valid=false, v0=false, bad=false, sat=false;
    Words data{};
};
struct Score {
    unsigned t=0, issued=0, killed=0, ret=0, ex=0, wr0=0, sat=0, d8=0, d16=0, mac=0, wraps=0;
    unsigned legal8=0, legal16=0, flushed8=0, flushed16=0;
    uint64_t signature=0;
} s;
std::mt19937 rng(0x51a64c8);
static Ticket prev;
static int mode;
static void check(bool cond, const char *label, const Ticket &u, unsigned got=0, unsigned want=0) {
    if (!cond) {
        fprintf(stderr,"FAIL t=%u op=%x rob=%d valid=%d bad=%d %s got=%x want=%x\n",
                s.t,u.op,u.tag,u.valid,u.bad,label,got,want);
        std::exit(1);
    }
}
static void check_out(const VLabUnit &d, const Ticket &u) {
    check(d.io_out_valid==u.valid,"valid",u,d.io_out_valid,u.valid);
    if (!u.valid) return;
    ++s.ret;
    check(d.io_out_bits_pdest==u.dst,"pdest",u,d.io_out_bits_pdest,u.dst);
    check(d.io_out_bits_robIdx_value+48*d.io_out_bits_robIdx_flag==u.tag,"rob",u);
    check(d.io_out_bits_exceptionVec_2==u.bad,"illegal",u,d.io_out_bits_exceptionVec_2,u.bad);
    check(d.io_out_bits_vecWen==(!u.v0&&!u.bad),"vecWen",u);
    check(d.io_out_bits_v0Wen==(u.v0&&!u.bad),"v0Wen",u);
    check(d.io_out_bits_vxsat==u.sat,"vxsat",u,d.io_out_bits_vxsat,u.sat);
    check(!d.io_out_bits_wflags&&!d.io_out_bits_fflags,"FP flag",u);
    for (int i=0;i<4;i++) {
        for (auto got:{d.io_out_bits_data_0[i],d.io_out_bits_data_1[i],d.io_out_bits_data_2[i]})
            check(got==u.data[i],"data",u,got,u.data[i]);
        s.signature=s.signature*65599+d.io_out_bits_data_0[i];
    }
    s.ex+=u.bad; s.wr0+=u.v0&&!u.bad; s.sat+=u.sat;
    if (u.op==DOT16) {s.d16++;s.legal16+=!u.bad;}
    else if (u.op==DOT8) {s.d8++;s.legal8+=!u.bad;}
    else s.mac++;
}
// Use chronological distance in a twice-ROB-size ring, independent of
// XiangShan's flag/XOR comparator. Flush distances here never exceed 3.
static void kill(Ticket &u,int at,bool inclusive) {
    if (!u.valid) return;
    int delta=(u.tag+96-at)%96;
    if (delta==0?inclusive:delta<48) {
        u.valid=false;
        s.killed++;
        s.flushed8+=u.op==DOT8;
        s.flushed16+=u.op==DOT16;
        s.wraps+=(u.tag/48!=at/48);
    }
}
static int floor_div(int x,int d) { return x>=0?x/d:-((-x+d-1)/d); }
static int sx(int x) { return x<128?x:x-256; }
static void step(VLabUnit &d,int op,int config=0,int redirect=-1,int pair=-1) {
    Ticket u;
    int n=op==DOT8?8:16;
    int vl=n;
    bool dot=op==DOT8||op==DOT16;
    u.op=op; u.tag=s.t%96; u.dst=(s.t*17)%192;
    u.valid=op!=0; u.v0=(s.t%7==0); u.bad=config!=0;
    d.clock=0;
    d.io_in_valid=u.valid;
    d.io_in_bits_fuType=d.macType;
    d.io_in_bits_fuOpType=op;
    d.io_in_bits_robIdx_flag=u.tag/48;
    d.io_in_bits_robIdx_value=u.tag%48;
    d.io_in_bits_pdest=u.dst;
    d.io_in_bits_vecWen=!u.v0;
    d.io_in_bits_v0Wen=u.v0;
    d.io_in_bits_vpu_vill=config==4;
    d.io_in_bits_vpu_vm=config!=5;
    d.io_in_bits_vpu_vstart=config==6?1+(rng()%255):0;
    d.io_in_bits_vpu_vsew=config==7?1+rng()%3:0;
    d.io_in_bits_vpu_vlmul=config==8?1+rng()%7:0;
    d.io_in_bits_vpu_vma=dot&&(s.t&1);
    d.io_in_bits_vpu_vta=dot&&(s.t&2);
    d.io_in_bits_vpu_lastUop=1;
    if (config==1) vl=0;
    if (config==2) vl=n-1;
    if (config==3) vl=(n==8?16:8);
    if (config==9) vl=17+rng()%239;
    d.io_vxrm=d.io_in_bits_vpu_vxrm=2;
    d.io_in_bits_vpu_vl=vl;
    for (int i=0;i<4;i++) {
        d.io_in_bits_src_0[i]=d.io_in_bits_src_1[i]=d.io_in_bits_src_2[i]=0;
        d.io_in_bits_src_3[i]=d.io_in_bits_vpu_vmask[i]=~0u;
        d.io_in_bits_src_4[i]=i?0:vl;
    }
    int sum=0;
    for (int i=0;i<16;i++) {
        uint32_t a=rng()&255,b=rng()&255,c=rng()&255;
        if (pair>=0 && i<n) {a=pair>>8; b=pair&255;}
        if (pair<0 && op==SMUL && i==0 && (s.t&1)) a=b=128;
        int j=i/4,k=8*(i%4);
        d.io_in_bits_src_0[j]|=a<<k;
        d.io_in_bits_src_1[j]|=b<<k;
        d.io_in_bits_src_2[j]|=c<<k;
        int prod=sx(a)*sx(b);
        if (dot) {
            if (i<n) sum+=prod;
        } else {
            int v=prod;
            if (op==MACC) v+=sx(c);
            if (op==NMSAC) v=sx(c)-v;
            if (op==MULH) v=floor_div(v,256);
            if (op==SMUL) {
                v=floor_div(v,128);
                if (v>127) { v=127;u.sat=true; }
            }
            u.data[j]|=uint32_t(v&255)<<k;
        }
    }
    if (dot&&!u.bad) u.data[0]=uint32_t(sum);
    d.io_flush_valid=redirect>=0;
    s.issued+=u.valid;
    if (redirect>=0) {
        int at=(u.tag+96-(redirect/2))%96;
        bool incl=redirect&1;
        d.io_flush_bits_level=incl;
        d.io_flush_bits_robIdx_flag=at/48;
        d.io_flush_bits_robIdx_value=at%48;
        kill(prev,at,incl);
        kill(u,at,incl);
    }
    d.eval();
    check(!d.io_in_valid||d.io_in_ready,"not ready",u);
    d.clock=1;
    d.eval();
    check_out(d,prev);
    prev=u;
    ++s.t;
}
int main(int argc,char** argv) {
    if (argc!=2) return 2;
    mode=std::atoi(argv[1]);
    if (mode!=0&&mode!=8&&mode!=16) return 2;
    VerilatedContext ctx;
    ctx.threads(1);
    ctx.randReset(0);
    VLabUnit d(&ctx);
    d.clock=0;d.testEnable=0;d.io_out_ready=1;
    d.io_in_valid=0;d.io_flush_valid=0;
    d.reset=1;
    for(int i=0;i<6;i++){d.clock=0;d.eval();d.clock=1;d.eval();}
    d.reset=0;
    check(d.macType==0x200000,"MAC routing",prev);
    for(int i=0;i<8;i++) step(d,0);
    if (mode) {
        // All 65,536 ordered signed-byte pairs in all active lanes. For
        // DOT8 the unused high half remains independently random.
        for(int p=0;p<65536;p++) {
            step(d,DOT8,0,-1,p);
            if (mode==16) step(d,DOT16,0,-1,p);
        }
        for(int i=1;i<=9;i++)for(int j=0;j<14;j++) {
            step(d,DOT8,i);
            if (mode==16) step(d,DOT16,i);
        }
    }
    const int ops[]={MUL,MULH,MACC,NMSAC,SMUL};
    for(int i=0;i<65536;i++) {
        int op=ops[rng()%5];
        if (mode && (rng()&1)) op=mode==16 && (rng()&1)?DOT16:DOT8;
        if (rng()%9==0) op=0;
        int config=(op==DOT8||op==DOT16)&&rng()%7==0?1+rng()%9:0;
        int redir=rng()%11==0?int(rng()%8):-1;
        step(d,op,config,redir);
        if (i%997==0) for(int j=0;j<9;j++) step(d,0);
    }
    for(int i=0;i<10;i++)step(d,0);
    check(s.issued==s.ret+s.killed&&s.mac>10000&&s.wraps>0&&s.sat>0&&s.wr0>0,"coverage",prev);
    if (mode) check(s.legal8>65536&&s.flushed8&&s.ex>0,"dot8 coverage",prev);
    if (mode==16) check(s.legal16>65536&&s.flushed16,"dot16 coverage",prev);
    d.final();
    printf("PASS mode=%d clocks=%u issued=%u killed=%u wrap_kills=%u retired_at_exu=%u "
           "mac=%u dot8=%u dot16=%u illegal=%u v0=%u sat=%u fingerprint=%016llx\n",
           mode,s.t,s.issued,s.killed,s.wraps,s.ret,s.mac,s.d8,s.d16,s.ex,s.wr0,s.sat,
           (unsigned long long)s.signature);
}
