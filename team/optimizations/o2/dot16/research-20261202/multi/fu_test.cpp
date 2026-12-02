#include "VCommonFuCostTop.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <random>

struct Response {
    unsigned rob, dest;
    bool vector_write, illegal;
    std::array<uint32_t,4> bits;
};

static int signed_byte(uint32_t x, unsigned offset) {
    int v=(x>>(8*offset))&255;
    return v>=128?v-256:v;
}

int main() {
    VCommonFuCostTop dut;
    std::mt19937 rand(0x5144554f);
    std::deque<Response> queue;
    unsigned rob=62, accepts=0,retires=0,squashes=0,stalls=0,illegal_count=0,classes[3]={};
    for(unsigned t=0;t<16020;++t) {
        bool drain=t>=16000;
        dut.clock=0;
        dut.reset=(t==0 || t==8311);
        dut.io_flush_valid=!drain && t>12 && rand()%41==0;
        unsigned pivot=(rob+128-1-rand()%3)%128;
        dut.io_flush_bits_robIdx_value=pivot%64;dut.io_flush_bits_robIdx_flag=pivot/64;
        dut.io_flush_bits_level=rand()%2;
        dut.io_in_valid=!drain && rand()%5!=0;
        dut.io_out_ready=drain || rand()%3!=0;

        unsigned op=t<12?t%3:rand()%3;
        unsigned sew=(op==2)?2:0, vl=op==2?4:(op==1?16:8), lmul=0, start=0;
        bool vm=true,vill=false;
        unsigned fault=(t<12?0:rand()%18);
        switch(fault) {
            case 1: op=3;break;
            case 2: sew^=1;break;
            case 3: vl++;break;
            case 4: lmul=1;break;
            case 5: vm=false;break;
            case 6: start=1;break;
            case 7: vill=true;break;
        }
        bool bad=(op>2 || sew!=(op==2?2u:0u) || vl!=(op==2?4u:(op==1?16u:8u)) || lmul || !vm || start || vill);
        bool vec=(rand()%2)==0;
        unsigned dest=rand()%256;
        dut.io_in_bits_ctrl_fuOpType=op;
        dut.io_in_bits_ctrl_vecWen=vec;dut.io_in_bits_ctrl_v0Wen=!vec;
        dut.io_in_bits_ctrl_robIdx_flag=rob/64;dut.io_in_bits_ctrl_robIdx_value=rob%64;
        dut.io_in_bits_ctrl_pdest=dest;dut.io_in_bits_ctrl_vpu_vsew=sew;
        dut.io_in_bits_ctrl_vpu_vlmul=lmul;dut.io_in_bits_ctrl_vpu_vm=vm;
        dut.io_in_bits_ctrl_vpu_vstart=start;dut.io_in_bits_ctrl_vpu_vill=vill;
        dut.io_in_bits_data_src_4=vl;
        Response next{rob,dest,vec,bad,{}};
        for(unsigned g=0;g<4;++g){
            uint32_t a=t<8?0x80808080u:rand(), b=t<8?(g&1?0x7f7f7f7fu:0x80808080u):rand();
            dut.io_in_bits_data_src_0[g]=a;dut.io_in_bits_data_src_1[g]=b;
            int sum=0;
            for(unsigned j=0;j<4;++j)sum+=signed_byte(a,j)*signed_byte(b,j);
            if(!bad && (op!=0 || g<2))next.bits[op==2?g:0]+=static_cast<uint32_t>(sum);
        }
        dut.eval();
        if(dut.reset) {squashes+=queue.size();queue.clear();}
        else if(dut.io_flush_valid) {
            auto killed=[&](const Response& q) {
                unsigned age=(q.rob+128-pivot)%128;
                return (age>0 && age<64) || (age==0 && dut.io_flush_bits_level);
            };
            size_t n=queue.size();
            queue.erase(std::remove_if(queue.begin(),queue.end(),killed),queue.end());
            squashes+=n-queue.size();
        }
        if((dut.io_flush_valid || dut.reset) && dut.io_in_ready) return 2;
        if(dut.io_out_valid) {
            if(queue.empty())return 3;
            const auto& q=queue.front();
            unsigned observed=dut.io_out_bits_ctrl_robIdx_value + 64*dut.io_out_bits_ctrl_robIdx_flag;
            if(observed!=q.rob || dut.io_out_bits_ctrl_pdest!=q.dest ||
                bool(dut.io_out_bits_ctrl_exceptionVec_2)!=q.illegal ||
                bool(dut.io_out_bits_ctrl_vecWen)!=(q.vector_write && !q.illegal) ||
                bool(dut.io_out_bits_ctrl_v0Wen)!=(!q.vector_write && !q.illegal))return 4;
            for(unsigned g=0;g<4;++g) if(dut.io_out_bits_res_data[g]!=q.bits[g])return 5;
            if(dut.io_out_ready){queue.pop_front();++retires;}else ++stalls;
        }
        if(dut.io_in_valid && dut.io_in_ready) {
            queue.push_back(next);rob=(rob+1)%128;++accepts;
            if(bad)++illegal_count;else ++classes[op];
        }
        if(queue.size()>2)return 6;
        dut.clock=1;dut.eval();
    }
    dut.final();
    if(!queue.empty() || accepts!=retires+squashes || illegal_count<500 || stalls<500 ||
        *std::min_element(classes,classes+3)<500 || squashes<100)return 7;
    std::printf("FU_PASS accepted=%u retired=%u squashed=%u stalls=%u illegal=%u dot8=%u dot16=%u quad=%u\n",
                accepts,retires,squashes,stalls,illegal_count,classes[0],classes[1],classes[2]);
}
