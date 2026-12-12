/* Release stream input, full register and CSR postconditions. Each selector
 * runs one first, one warm-up and four measured windows per dataset.
 * Saving any additional scratch registers is charged inside the window. */
#include "guest.h"
struct result {
    uint64_t begin,end,ib,ie,iters,vtype,vl,start,vxrm,sat,vcsr,inhibit,pad[4];
    uint64_t vec[64];
};
typedef void (*func)(const void*,void*,const void*,void*);
#define DECL(n) extern void t13_kernel_##n(const void*,void*,const void*,void*)
DECL(0);DECL(1);DECL(2);DECL(3);DECL(4);DECL(5);
static const func methods[]={t13_kernel_0,t13_kernel_1,t13_kernel_2,t13_kernel_3,t13_kernel_4,t13_kernel_5};
extern const uint64_t before[3][64],after[3][64],pairs[3][256],copy_pairs[3][256],expected[3][128];
static struct { uint64_t l[8],data[128],r[8]; } dst __attribute__((aligned(64)));
static struct result record __attribute__((aligned(64)));
static int different(const uint64_t *a,const uint64_t *b,int count) {
    uint64_t diff=0;
    for (int i=0;i<count;i+=4)
        diff|=(a[i]^b[i])|(a[i+1]^b[i+1])|(a[i+2]^b[i+2])|(a[i+3]^b[i+3]);
    return diff!=0;
}
int session_main(void) {
    unsigned method=selector;
    if (method>=sizeof(methods)/sizeof(*methods)) return 1;
    func fn=methods[method];
    for (unsigned d=0;d<3;d++) {
        for (unsigned i=0;i<6;i++) {
            unsigned seq=d*6+i;
            for (int j=0;j<8;j++) dst.l[j]=dst.r[j]=0xa8aa9238u+seq;
            // Poison before every run. Every expected 128-bit result has
            // zero in its top 96 bits, so a missing store cannot hide.
            for (int j=0;j<128;j++) dst.data[j]=~(uint64_t)seq;
            fn(before[d],&record,pairs[d],dst.data);
            struct result *p=&record;
            if (p->iters!=64 || p->vtype || p->vl!=8 || p->start || p->vxrm!=3 || p->sat!=1 ||
                p->vcsr!=7 || (p->inhibit&5) || flags()) return 2;
            if (different(dst.data,expected[d],128)) return 3;
            if (different(p->vec,after[d],4) ||
                (method!=1 && different(p->vec+4,after[d]+4,4)) ||
                different(p->vec+8,after[d]+8,56)) return 4;
            for (int j=0;j<8;j++)
                if (dst.l[j]!=0xa8aa9238u+seq || dst.r[j]!=dst.l[j]) return 5;
            uint64_t fields[]={method,seq,0,0,p->end-p->begin,p->ie-p->ib,d,i,64,p->vl,p->vcsr,1024};
            for (int j=0;j<12;j++) report[seq][j]=fields[j];
        }
        if (different(pairs[d],copy_pairs[d],256)) return 6;
    }
    publish(18);
    return 0;
}
