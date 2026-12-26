// Exact 128-bit oracle, including the 512/32 case whose sum can exceed 64 bits.
#include "VColumnsLab.h"
#include "verilated_vcd_c.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>

using I = __int128_t;
using U = __uint128_t;

static void check(bool ok, const char *what, unsigned step, unsigned lane = 0) {
    if (!ok) {
        std::fprintf(stderr, "%s cycle=%u lane=%u\n", what, step, lane);
        std::exit(1);
    }
}

struct Expect {
    bool valid = false;
    unsigned mode = 0, count = 0;
    uint64_t prod[64]{};
    U result[3]{};
};

static int64_t signed_lane(uint32_t v, unsigned w) {
    const int64_t s = INT64_C(1) << (w-1);
    return int64_t(v ^ s) - s;
}

static unsigned bits(unsigned mode) {
    return mode < 2 ? 8 : (mode == 2 ? 16 : 32);
}

static Expect drive(VColumnsLab &dut, unsigned i, std::mt19937_64 &rng) {
    const bool directed = i < 64;
    dut.mode = directed ? i % 4 : rng() % 4;
    dut.reset = i < 2 || (i > 64 && (i % 3001 == 0));
    dut.fire = !dut.reset && (directed || (rng() % 8 != 0));
    dut.other = rng();
    const unsigned w = bits(dut.mode);
    const uint64_t mask = (UINT64_C(1) << w) - 1;
    const uint64_t sign = UINT64_C(1) << (w-1);
    const std::array<uint64_t, 8> extreme{0, sign, sign, sign-1, sign-1, mask, 1, 0};
    const std::array<uint64_t, 8> rhs{mask, sign, sign-1, sign-1, sign, mask, sign, 1};
    for (unsigned j=0;j<16;++j) dut.a[j]=dut.b[j]=0;
    Expect q;
    q.mode = dut.mode;
    q.valid = dut.fire;
    q.count = 512/w;
    I acc[3]{};
    for (unsigned j=0;j<q.count;++j) {
        unsigned pair = (i/4 + (i>=32 ? j : 0)) % extreme.size();
        uint32_t x = directed ? extreme[pair] : (rng() & mask);
        uint32_t y = directed ? rhs[pair] : (rng() & mask);
        if (i>=48 && i<64 && j<8) { x=1; y=1; }
        const unsigned at = j*w;
        dut.a[at/32] |= x << (at%32);
        dut.b[at/32] |= y << (at%32);
        const I p = I(signed_lane(x,w))*I(signed_lane(y,w));
        q.prod[j]=uint64_t(p)&uint64_t((U(1)<<(2*w))-1);
        for (unsigned k=0;k<3;++k)
            if (j<(dut.mode==0 ? 8u : (128u<<k)/w)) acc[k]+=p;
    }
    const U kept = w==32 ? ~U(0) : (U(1)<<(4*w))-1;
    for (unsigned k=0;k<3;++k) q.result[k]=U(acc[k])&kept;
    return q;
}

int main(int argc, char **argv) {
    VerilatedContext ctx;
    ctx.commandArgs(argc,argv);
    ctx.threads(1);
    ctx.traceEverOn(true);
    VColumnsLab dut{&ctx};
    VerilatedVcdC wave;
    dut.trace(&wave,1);
    wave.open("columns.vcd");
    std::mt19937_64 rng(0x4be116d7u);
    constexpr unsigned cycles=32768;
    unsigned counts[4]{}, products=0, resets=0, bubbles=0, back=0, switches=0, cancelled=0;
    bool previous=false;
    unsigned prevMode=0;
    Expect old;
    for (unsigned i=0;i<=cycles;++i) {
        Expect now=drive(dut,i,rng);
        if (i==cycles) {dut.reset=0; dut.fire=0; now.valid=false;}
        if (dut.reset) {
            ++resets;
            cancelled+=old.valid;
            old.valid=false;
        } else if (!dut.fire) ++bubbles;
        for (int high=0;high<2;++high) {
            dut.clock=high;
            dut.eval();
            if (i<64) wave.dump(ctx.time());
            ctx.timeInc(2000); // 1 ps trace precision, 4 ns period.
        }
        check(dut.valid==old.valid,"pipeline valid",i);
        if (old.valid) {
            check(dut.result_mode==old.mode,"mode alignment",i);
            ++counts[old.mode];
            if (previous) {++back; switches+=old.mode!=prevMode;}
            prevMode=old.mode;
            const unsigned pw=2*bits(old.mode);
            for (unsigned j=0;j<old.count;++j) {
                unsigned at=j*pw, t=at/32;
                uint64_t actual=dut.products[t]>>(at%32);
                if (pw==64) actual|=uint64_t(dut.products[t+1])<<32;
                if (pw==16) actual&=0xffff;
                check(actual==old.prod[j],"pre-narrowing product",i,j);
                ++products;
            }
            for (unsigned k=0;k<3;++k) {
                const auto &out = k==0 ? dut.result128 : (k==1 ? dut.result256 : dut.result512);
                for (unsigned z=0;z<4;++z)
                    check(out[z]==uint32_t(old.result[k]>>(z*32)),"reduction",i,4*k+z);
            }
        }
        previous=old.valid;
        old=now;
    }
    // Give the final valid transaction its falling-edge implementation check.
    dut.clock=0;
    dut.eval();
    wave.close();
    dut.final();
    for (auto c:counts) check(c>6500,"insufficient mode count",cycles);
    check(back>20000 && switches>15000 && cancelled>0,"insufficient interleaving",cycles);
    std::printf("PASS e8_low=%u e8_full=%u e16=%u e32=%u products=%u back=%u switches=%u resets=%u bubbles=%u cancelled=%u\n",
                counts[0],counts[1],counts[2],counts[3],products,back,switches,resets,bubbles,cancelled);
}
