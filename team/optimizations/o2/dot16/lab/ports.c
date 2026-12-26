/* Same executable for three pairs of interleaved and separated issue streams.
 * Data setup, final stores, byte comparisons and printing are outside the window. */
#include "guest.h"

extern const uint8_t seeds[2][320], expected[2][12][256];
extern void (*const port_functions[12])(void);
extern void port_seed(const uint8_t *);
extern void port_store(uint8_t *);
static uint8_t dst[256] __attribute__((aligned(64)));
static const unsigned counts[12][3]={
    {0,0,0}, {512,0,0}, {0,512,0}, {0,0,512},
    {128,384,0}, {384,128,0},
    {256,256,0}, {256,256,0}, {256,0,256}, {256,0,256}, {0,256,256}, {0,256,256}
};

int session_main(void) {
    if (selector) return 1;
    unsigned seq=0;
    for (unsigned set=0;set<2;set++) {
        for (unsigned i=0;i<12;i++) {
            /* Reverse the order for the second dataset. */
            unsigned method=set?11-i:i;
            void (*fn)(void)=port_functions[method];
            for (unsigned repeat=0;repeat<5;repeat++) {
                port_seed(seeds[set]);
                struct stamp start=begin_window();
                fn();
                struct stamp end=end_window();
                port_store(dst);
                unsigned vl,vtype,vstart,vcsr;
                __asm__ volatile("csrr %0,vl\n\tcsrr %1,vtype\n\tcsrr %2,vstart\n\tcsrr %3,vcsr"
                        :"=r"(vl),"=r"(vtype),"=r"(vstart),"=r"(vcsr)::"memory");
                if (vl!=8 || vtype || vstart || vcsr!=4 || flags()) return 2;
                if (memcmp(dst,expected[set][method],sizeof(dst))) return 3;
                uint64_t row[]={0,seq,0,0,end.c-start.c,end.i-start.i,set,method,repeat,
                                counts[method][0],counts[method][1],counts[method][2]};
                for (unsigned j=0;j<12;j++) report[seq][j]=row[j];
                ++seq;
            }
        }
    }
    publish(seq);
    return 0;
}
