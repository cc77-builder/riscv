/* DecodeUnit and DecodeUnitComp, without imitating the decode or providing expected control wires. */
#include "VLabDecode.h"
#include "verilated.h"
#include <cstdio>
#include <cstdlib>
#include <cstdint>

struct Vector {
    uint32_t inst;
    unsigned cfg=0, start=0, vsOff=0, prior=0;
    unsigned tag() const { return (inst >> 25)==1 ? 0x160 : 0x1e0; }
    bool bad() const { return (cfg&0x9f) || start || vsOff || prior; }
};

static unsigned ticks,seen,trapped,bubbles,blocked,flushed,controls,disabled,encoding,standard,vmuls;
static VLabDecode *d;
static bool pending;
static Vector last{0};

static void check(bool ok,const char *where) {
    if (ok) return;
    std::fprintf(stderr,"%s tick=%u now=%08x prev=%08x cfg=%u start=%u off=%u pre=%u decoder=%u/%u/%u/%u/%x "
                 "ready=%u allow=%u out=%u/%u issued=%08x mac=%u tag=%x src=%x/%u/%u dst=%u vl=%u "
                 "overwrite=%u first=%u illegal=%u flush=%u vstart=%u\n",
                 where,ticks,d->inst,last.inst,last.cfg,last.start,last.vsOff,last.prior,d->illegal,
                 d->isComplexOp,d->uops,d->writes,d->tag,d->canTake,d->allow,d->nout,d->take,d->bitFields,
                 d->targetMac,d->op,d->sources,d->srcA,d->srcB,d->dest,d->vlSource,d->fullWrite,d->first,
                 d->invalid,d->flush,d->vstartOut);
    std::exit(2);
}

static void drive(Vector v) {
    d->inst=v.inst;
    d->specBits=v.cfg;
    d->start=v.start;
    d->vsOff=v.vsOff;
    d->fetchIllegal=v.prior;
    d->clock=0;
    d->eval();
}

static void rise() {
    d->clock=1;
    d->eval();
    ticks++;
}

static void step(Vector v,bool valid,bool ready=true,bool redirect=false) {
    d->allow=ready;
    d->validIn=valid;
    d->redirect=redirect;
    drive(v);
    if (valid) {
        check(d->isComplexOp && d->route && d->tag==v.tag(),"MAC steering");
        check(d->uops==1 && d->writes==1 && !d->part && !d->oldDest,"Single full write");
    }
    check(d->canTake==(!pending || ready),"Input backpressure");
    check(d->nout==(pending && ready) && d->take==d->nout,"Output validity");
    if (pending && ready && !redirect) {
        check(d->bitFields==last.inst && d->op==last.tag() && d->targetMac,"Latched instruction");
        check(d->srcA==((last.inst>>15)&31) && d->srcB==((last.inst>>20)&31) &&
              d->dest==((last.inst>>7)&31),"Operand index");
        check(d->sources==0x40044 && d->vlSource && d->fullWrite && d->first,"Source kinds");
        check(d->invalid==last.bad() && d->vstartOut==last.start && !d->flush,"Illegal vector config");
        seen++;
        trapped+=d->invalid;
    }
    if (pending && !ready && !redirect) blocked++;
    if (redirect) {
        flushed+=pending;
        pending=false;
    } else if (d->canTake) {
        pending=valid;
        if (valid) last=v;
    }
    if (!valid) bubbles++;
    rise();
}

static uint32_t dot(unsigned width,unsigned a,unsigned b,unsigned c) {
    return (width==8?0x0200000bu:0x0e00000bu)|(a<<15)|(b<<20)|(c<<7);
}

int main(int argc,char **argv) {
    Verilated::commandArgs(argc,argv);
    if (argc!=2) return 1;
    bool dual=std::atoi(argv[1])==16;
    VLabDecode model;
    d=&model;
    d->reset=1;
    d->validIn=0;
    d->allow=1;
    d->redirect=0;
    for (unsigned j=0;j<4;j++) { drive({0x13});rise(); }
    d->reset=0;
    for (unsigned major=0;major<2;major++)
      for (unsigned high=0;high<128;high++)
       for (unsigned f=0;f<8;f++)
        for (unsigned addr=0;addr<8;addr++) {
            unsigned base=(major?0x57u:0x0bu)|(high<<25)|(f<<12);
            unsigned a=(addr&1)?31:0,b=(addr&2)?31:0,c=(addr&4)?31:0;
            drive({base|(a<<15)|(b<<20)|(c<<7)});
            bool enabled=!major && f==0 && (high==1 || (dual && high==7));
            bool custom=!d->illegal && d->route && (d->tag==0x160 || d->tag==0x1e0);
            check(custom==enabled,"Opcode alias");
            if (!major) {
                encoding++;
                if (!f && (high==0 || high==6 || (high==7 && !dual)))
                    check(d->illegal,"Disabled or masked encoding");
            } else {
                standard++;
                if (base==0x96002057u) {
                    check(!d->illegal && d->route && d->tag==0x60,"Ordinary VMUL");
                    vmuls++;
                }
            }
        }
    for (unsigned wide=0;wide<2;wide++) {
        for (unsigned p=0;p<4;p++)
         for (unsigned r=0;r<32768;r++) {
            Vector v{dot(wide?16:8,r&31,(r>>5)&31,(r>>10)&31),p<<5};
            if (wide && !dual) {
                drive(v);
                check(d->illegal,"dot16 in narrow mode");
                disabled++;
            } else {
                if (r%61==7) step(v,true,false);
                if (r%113==5) step({0x13},false);
                step(v,true);
                controls++;
            }
         }
        step({0x13},false);
        if (wide && !dual) continue;
        for (unsigned j=0;j<256;j++)
         for (unsigned k=0;k<256;k++)
            step({dot(wide?16:8,k%32,(j+3)%32,(k+j+3)%32),j,k},true);
        for (unsigned j=1;j<4;j++)
            step({dot(wide?16:8,9,10,11),0,0,j&1,j>>1},true);
        step({0x13},false);
    }
    for (unsigned j=0;j<4096;j++) {
        auto a=dot(dual && (j&1)?16:8,j&31,(j>>3)&31,(j>>6)&31);
        step({a,(j%4)<<5,(j%11)==7},true,j%19!=0,j%17==3);
    }
    step({0x13},false);
    step({0x13},false);
    d->final();
    check(!pending && seen>=196611*(dual?2:1) && trapped>=65535 && vmuls==8 &&
          flushed>100 && blocked>1000 && bubbles>1000 && controls+disabled==262144,"Coverage");
    std::printf("PASS width=%u clocks=%u legal_tuples=%u rejected_wide=%u out=%u exceptions=%u "
                "stalls=%u discarded=%u bubbles=%u custom_fields=%u opv_fields=%u vmuls=%u\n",
                dual?16:8,ticks,controls,disabled,seen,trapped,blocked,flushed,bubbles,encoding,standard,vmuls);
    return 0;
}
