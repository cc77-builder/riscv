/* Compare the original and replacement VectorFloatFMA, including all packed fflags.
 * This is a regression against the baseline. The SAT proof covers the edited cone. */
#include "VPair.h"
#include "verilated.h"
#include <cinttypes>
#include <cstdio>
#include <cstdlib>

static uint64_t state=UINT64_C(0x23f0e99bba7c9174);
static uint64_t sample() {
    state ^= state<<13;
    state ^= state>>7;
    state ^= state<<17;
    return state;
}

static uint64_t operand(unsigned width, unsigned index) {
    const unsigned frac = width==64 ? 52 : width==32 ? 23 : 10;
    const uint64_t sign = UINT64_C(1)<<(width-1);
    const uint64_t top = ((sign-1)>>frac)<<frac;
    const uint64_t one = top/2 - (UINT64_C(1)<<(frac-1));
    const uint64_t examples[] = {0,sign,one,one|sign,1,sign|1,(UINT64_C(1)<<frac)-1,UINT64_C(1)<<frac,
                                top-1,sign|(top-1),top,sign|top,top|1,top|(UINT64_C(1)<<(frac-1)),one+1,one-1};
    uint64_t v=0;
    for (unsigned j=0;j<64/width;j++) v|=examples[(index+5*j)&15]<<(j*width);
    return v;
}

int main(int argc,char **argv) {
    Verilated::commandArgs(argc,argv);
    VPair pair;
    uint64_t hash=UINT64_C(0xcbf29ce484222325);
    unsigned edges=0, issued=0, nonzero=0, activeFlags=0, flagUnion=0;
    auto edge = [&](int high) {
        pair.clock=high;
        pair.eval();
        if (pair.oldResult!=pair.newResult || pair.oldFlags!=pair.newFlags) {
            std::fprintf(stderr,"Different VFMA edge %u phase %d\n",edges,high);
            std::exit(2);
        }
        if (high) {
            hash^=pair.oldResult;
            hash*=UINT64_C(0x100000001b3);
            hash^=pair.oldFlags;
            hash*=UINT64_C(0x100000001b3);
            nonzero+=pair.oldResult!=0;
            activeFlags+=pair.oldFlags!=0;
            flagUnion|=pair.oldFlags;
            edges++;
        }
    };
    auto tick=[&]() { edge(0); edge(1); };
    pair.reset=1;
    pair.io_fire=0;
    for (int j=0;j<5;j++) tick();
    pair.reset=0;
    for (unsigned format=1;format<=3;format++)
      for (unsigned op=0;op<16;op++)
       for (unsigned round=0;round<8;round++)
        for (unsigned variant=0;variant<4;variant++)
         for (unsigned j=0;j<128;j++) {
            // Include raw combinations that an architectural decoder would never request.
            pair.io_op_code=op;
            pair.io_fp_format=format;
            pair.io_round_mode=round;
            pair.io_uop_idx=variant&1;
            pair.io_res_widening=variant>>1;
            pair.io_fire=(j<32 || (sample()&7)!=0);
            unsigned width=8<<format;
            pair.io_fp_a=j<32 ? operand(width,j) : sample();
            pair.io_fp_b=j<32 ? operand(width,3*j+op) : sample();
            pair.io_fp_c=j<32 ? operand(width,5*j+round) : sample();
            pair.io_widen_a=j<32 ? operand(width>16?width/2:16,j+2) : sample();
            pair.io_widen_b=j<32 ? operand(width>16?width/2:16,j+9) : sample();
            issued+=pair.io_fire;
            tick();
         }
    pair.io_fire=0;
    for (int j=0;j<8;j++) tick();
    pair.final();
    if (nonzero<10000 || activeFlags<5000 || edges!=196621 || issued<=150000 || issued>=196608) return 3;
    std::printf("PASS clocks=%u requests=%u enabled=%u nonzero=%u flagged=%u flag_mask=%05x fingerprint=%016" PRIx64 "\n",
                edges,196608,issued,nonzero,activeFlags,flagUnion,hash);
    return 0;
}
