#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <klib.h>
__thread int errno;
uintptr_t __stack_chk_guard=0x9157a6c2d384ef09ull;
unsigned char team_tls_area[96] __attribute__((aligned(16)));
volatile uint32_t target_control[3] __attribute__((section(".data"),used))={3,0,1};
volatile uint64_t target_report[64];
struct sample {
    float input[768],gate[768],activation[768];
    int8_t quant[768]; float scales[24]; uint32_t initial,final;
};
_Static_assert(sizeof(struct sample)==10088,"capture layout");
extern const struct sample layer_fixture[6];
struct result { float activation[768]; int8_t quant[768]; float scales[24]; };
static struct result result[2] __attribute__((aligned(64)));
static float edge_input[768],edge_gate[768];
extern void research_layer(unsigned,float *,float *,int8_t *,float *);
static uint64_t cycles(void) { uint64_t v; __asm__ volatile("fence iorw,iorw\nrdcycle %0\nfence iorw,iorw":"=r"(v)::"memory");return v; }
static uint64_t retired(void) { uint64_t v; __asm__ volatile("fence iorw,iorw\nrdinstret %0\nfence iorw,iorw":"=r"(v)::"memory");return v; }
static unsigned fp_status(void) { unsigned v; __asm__ volatile("frcsr %0":"=r"(v)::"memory");return v; }
static void set_fp(unsigned v) {__asm__ volatile("fscsr %0"::"r"(v):"memory");}
static void fail(unsigned reason,unsigned n) {
    target_report[0]=reason;target_report[1]=n;
    if(target_control[2])printf("LAYER_REJECT reason=%u row=%u\n",reason,n);
    __asm__ volatile("mv a0,%0\n.word 0x0005006b"::"r"((uintptr_t)reason):"a0","memory");
    for(;;){}
}
void __stack_chk_fail(void) { fail(90,0); }
int team_forward_main(void) {
    unsigned fused=target_control[0]==0x56465131u ? 2u : target_control[0]==0x4e465131u;
    if (!fused && target_control[0]!=0x44313651u) fail(80,0);
    /* The full consumer enters from a vector kernel. Establish its legal VTYPE
     * so the baseline and candidate both take the normal RVV quantize path. */
    __asm__ volatile("vsetivli zero,8,e8,m1,tu,mu\ncsrwi vcsr,7");
    for(unsigned l=0;l<6;++l) {
        const struct sample *s=&layer_fixture[l];
        struct result *r=&result[0];
        memcpy(r->activation,s->input,sizeof(s->input));
        errno=12345;set_fp(s->initial);
        uint64_t c=cycles(),i=retired();
        research_layer(fused,r->activation,(float *)s->gate,r->quant,r->scales);
        uint64_t i1=retired(),c1=cycles();
        unsigned flags=fp_status();
        if(memcmp(r->activation,s->activation,sizeof(s->input)) || memcmp(r->quant,s->quant,sizeof(r->quant))
           || memcmp(r->scales,s->scales,sizeof(r->scales)) || flags!=s->final || errno!=12345) fail(81,l);
        target_report[4+l]=c1-c;target_report[10+l]=i1-i;
        if(target_control[2])printf("LAYER n=%u cycles=%u instret=%u flags=%u\n",l,(unsigned)(c1-c),(unsigned)(i1-i),flags);
    }
    const uint32_t words[]={0x00000000u,0x80000000u,0x00000001u,0x80000001u,
        0x00800000u,0x3f000000u,0x3f800000u,0x7f7fffffu,0x7f800000u,0xff800000u,
        0x7fc12345u,0x7f800001u};
    for(unsigned test=0;test<36;++test) {
        memcpy(edge_input,layer_fixture[0].input,sizeof(edge_input));
        memcpy(edge_gate,layer_fixture[0].gate,sizeof(edge_gate));
        /* Force a special group between ordinary groups, also covering two identical
         * signed-zero groups, sNaN, infinity and subnormal activation producers. */
        for(unsigned j=32;j<64;++j) {
            __builtin_memcpy(&edge_input[j],&words[test%12],4);
            edge_gate[j]=1.0f;
        }
        unsigned flags[2];int errors[2];
        for(unsigned variant=0;variant<2;++variant) {
            struct result *r=&result[variant];
            memcpy(r->activation,edge_input,sizeof(edge_input));
            errno=12345;set_fp(test<12?0:(test<24?8u:32u));
            research_layer(variant?(fused?fused:1):0,r->activation,edge_gate,r->quant,r->scales);
            flags[variant]=fp_status();errors[variant]=errno;
        }
        if(memcmp(&result[0],&result[1],sizeof(struct result)) || flags[0]!=flags[1] || errors[0]!=errors[1]) {
            target_report[48]=flags[0];target_report[49]=flags[1];target_report[50]=errors[0];target_report[51]=errors[1];
            fail(82,test);
        }
    }
    target_report[0]=0x4c415952;target_report[1]=6;target_report[2]=36;target_report[3]=fused;
    if(target_control[2])printf("LAYERS_PASS layers=6 edges=36\n");
    return 0;
}
