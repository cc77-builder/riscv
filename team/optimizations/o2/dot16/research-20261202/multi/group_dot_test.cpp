#include "VGroupDot.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <random>

using Word = std::array<uint32_t,4>;

static int byte(uint32_t x, unsigned lane) {
    int v = (x >> (lane*8)) & 255;
    return v < 128 ? v : v-256;
}

static Word dot(const Word& a, const Word& b, bool four) {
    Word r{};
    for (unsigned lane=0; lane<4; ++lane) {
        int sum = 0;
        for (unsigned k=0; k<4; ++k) sum += byte(a[lane],k)*byte(b[lane],k);
        r[four ? lane : 0] += static_cast<uint32_t>(sum);
    }
    return r;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const int mode = std::atoi(argv[1]);
    if (mode<0 || mode>2) return 2;
    VGroupDot dut;
    std::mt19937 random(0x4d344434);
    std::deque<Word> expected;
    unsigned accepted=0, retired=0, killed=0, stalled=0, flushes=0;
    Word held{};
    bool holding=false;
    for (unsigned t=0; t<24020; ++t) {
        bool drain=t>=24000;
        dut.clock=0; dut.reset=(t==0 || t==13007); dut.flush=!drain && t>8 && random()%83==0;
        dut.in_valid=!drain && (t<64 || random()%7!=0);
        dut.in_four=((t^(t>>3))&1)!=0;
        dut.out_ready=drain || (t<64 ? t%8!=3 : random()%3!=0);
        Word a{},b{};
        const uint32_t edges[] = {0x80808080u,0x7f7f7f7fu,0xffffffffu,0u,0x807f01ffu};
        for (unsigned lane=0; lane<4; ++lane) {
            a[lane]=t<32 ? edges[(t+lane)%5] : random();
            b[lane]=t<32 ? edges[(t/5+lane)%5] : random();
            dut.lhs[lane]=a[lane]; dut.rhs[lane]=b[lane];
        }
        dut.eval();
        if ((t==1 || t==2) && dut.out_valid) return 8;
        if (t==3 && !dut.out_valid) return 9;
        if (dut.reset || dut.flush) {
            if (dut.out_valid || dut.in_ready) return 3;
            killed+=expected.size(); expected.clear(); holding=false; ++flushes;
        } else {
            Word observed{};
            for (unsigned lane=0;lane<4;++lane) observed[lane]=dut.result[lane];
            if (holding && (!dut.out_valid || observed!=held)) return 4;
            if (dut.out_valid) {
                if (expected.empty() || observed!=expected.front()) return 5;
                if (dut.out_ready) { expected.pop_front(); ++retired; }
                else ++stalled;
            }
            holding=dut.out_valid && !dut.out_ready;
            held=observed;
            if (dut.in_valid && dut.in_ready) {expected.push_back(dot(a,b,mode==2 ? dut.in_four : mode==1));++accepted;}
            if (expected.size()>2) return 6;
        }
        dut.clock=1; dut.eval();
    }
    dut.final();
    if (!expected.empty() || accepted!=retired+killed || retired<10000 || !stalled || !killed) return 7;
    std::printf("PASS mode=%d accepted=%u retired=%u killed=%u stalled=%u resets_or_flushes=%u\n",
                mode,accepted,retired,killed,stalled,flushes);
    return 0;
}
