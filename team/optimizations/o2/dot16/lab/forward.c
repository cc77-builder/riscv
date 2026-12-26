/* One program, one measured request, separate boots. Every method consumes
 * BOS=1 at p=0. Compare the intersection of live fields, including every logit
 * for full-output APIs. The classifier lookup runs outside the measured call. */
#include "guest.h"
#include "consumer_w2.h"
#include "vdot_final.h"

extern const unsigned char weights[], embedding[], packed[], tails[], w2[], model[], model_end[], gold[];
extern int ta_r2_w2_init(const void *,size_t,const void *,size_t,const void *,size_t,
                         const void *,size_t,const void *,size_t);
extern float *ta_r2_w2_forward(struct r2_consumer_state *,enum r2_consumer_method,int,int);
extern float *r2_w2_dot16_quantize_forward(struct r2_consumer_state *,int,int);
extern float *r2_w2_paired16_quantize_forward(struct r2_consumer_state *,int,int);
#ifdef CANDIDATE
extern int next_vdot_bind(const void *,size_t);
extern int next_vdot_step(struct session_work *,struct kv_session *,int,unsigned,
                          enum vdot_output,struct vdot_pick *);
extern const unsigned char next_model[],next_model_end[];
#endif
#define CANARY UINT64_C(0xe19c6d581acc375f)
#define GUARDED(T) struct { uint64_t left[2]; T data; uint64_t right[2]; } __attribute__((aligned(64)))
#define GUARD(p) do { for(unsigned k=0;k<2;k++) (p).left[k]=(p).right[k]=CANARY; } while(0)
#define SAFE(p) ((p).left[0]==CANARY && (p).left[1]==CANARY && (p).right[0]==CANARY && (p).right[1]==CANARY)
typedef float kv_storage[12*288*2];
static GUARDED(struct r2_consumer_state) old;
static GUARDED(struct session_work) work;
static GUARDED(kv_storage) kv;
static struct kv_session session;
static struct vdot_pick pick;

static int bind(unsigned m) {
    if (m<4) {
        return (m<2 ? ta_r2_w2_init : r2_w2_init)
            (weights,R2_CONSUMER_WEIGHT_BYTES,embedding,R2_CONSUMER_EMBEDDING_BYTES,
             packed,R2_CONSUMER_PACKED_BYTES,tails,R2_CONSUMER_TAIL_SCALE_BYTES,w2,R2_W2_PACKED_BYTES);
    }
#ifdef CANDIDATE
    if (m>=6) return next_vdot_bind(next_model,next_model_end-next_model);
#endif
    return vdot_bind(model,model_end-model);
}

__attribute__((noinline,noclone)) static int forward_request(unsigned m) {
    float *out;
    switch(m) {
    case 0: case 1:
        out=ta_r2_w2_forward(&old.data,m==0?R2_TA_CACHE:R2_FR_CACHE,1,0);
        break;
    case 2: out=r2_w2_dot16_quantize_forward(&old.data,1,0); break;
    case 3: out=r2_w2_paired16_quantize_forward(&old.data,1,0); break;
    case 4: case 5:
        return vdot_step(&work.data,&session,1,0,m==4?VDOT_LOGITS:VDOT_GREEDY,m==4?NULL:&pick);
#ifdef CANDIDATE
    case 6: case 7:
        return next_vdot_step(&work.data,&session,1,0,m==6?VDOT_LOGITS:VDOT_GREEDY,m==6?NULL:&pick);
#endif
    default: return -1;
    }
    return out!=old.data.logits;
}

static int equal_words(const void *lhs,const void *rhs,size_t bytes) {
    /* Keep verification short even on RTL. Compare all bits, including signed zero. */
    unsigned different;
    __asm__ volatile(
        "li %[bad],0\n\t"
        "1: vsetvli t0,%[n],e8,m4,ta,ma\n\t"
        "vle8.v v4,(%[a])\n\tvle8.v v8,(%[b])\n\tvmsne.vv v0,v4,v8\n\t"
        "vcpop.m t1,v0\n\tor %[bad],%[bad],t1\n\t"
        "add %[a],%[a],t0\n\tadd %[b],%[b],t0\n\tsub %[n],%[n],t0\n\tbnez %[n],1b"
        :[a]"+&r"(lhs),[b]"+&r"(rhs),[n]"+&r"(bytes),[bad]"=&r"(different)
        ::"t0","t1","memory");
    return different==0;
}
static int verify(unsigned m) {
    unsigned at=0;
    int greedy=(m==5 || m==7);
    if (!SAFE(work)||!SAFE(kv)||!SAFE(old)||(m>=4 && session.used!=1)) return 10;
#define TEST(p,n) do { if (!equal_words((p),gold+at,(n))) return 11; at+=(n); } while(0)
    if (m<4) {
        TEST(&old.data,offsetof(struct r2_consumer_state,xs));
        TEST(old.data.xs,9*4);
        TEST(old.data.hq,768);
        TEST(old.data.hs,24*4);
        TEST(old.data.q,3*288*4);
    } else TEST(&work.data,offsetof(struct session_work,att));
    if (at!=14244) return 12;
    if (greedy) {
        if (pick.id!=EXPECTED_ID || pick.bits!=EXPECTED_SCORE || !pick.rows || pick.rows>32000) return 13;
        at+=128000;
    } else TEST(m<4 ? old.data.logits : work.data.logits,128000);
    for(unsigned h=0;h<6;h++) {
        TEST(m<4 ? old.data.att+h*256 : work.data.att+h*2,4);
        TEST(m<4 ? old.data.key+h*256*288 : kv.data+h*2*288,288*4);
        TEST(m<4 ? old.data.value+h*256*288 : kv.data+(h+6)*2*288,288*4);
    }
#undef TEST
    return at==156092 ? 0 : 14;
}
int session_main(void) {
    unsigned m=selector;
    GUARD(old); GUARD(work); GUARD(kv);
    struct stamp t0=begin_window();
    int status=bind(m);
    struct stamp t1=end_window();
    uint64_t bi=t1.i-t0.i,bc=t1.c-t0.c;
    if (status) return 1;
    const void *identity=model;
#ifdef CANDIDATE
    if (m>=6) identity=next_model;
#endif
    if (session_init(&session,identity,kv.data,sizeof(kv.data),2)) return 2;
    __asm__ volatile("csrwi fcsr,0":::"memory");
    t0=begin_window();
    status=forward_request(m);
    t1=end_window();
    uint64_t fi=t1.i-t0.i,fc=t1.c-t0.c;
    unsigned f=flags();
    if (status || f!=1) return 3;
    status=verify(m);
    if (status) return status;
    int greedy=m==5||m==7;
    uint64_t row[]={m,0,bc,bi,fc,fi,f,greedy?pick.id:EXPECTED_ID,greedy?pick.bits:EXPECTED_SCORE,
                    greedy?pick.rows:32000,greedy?28092:156092,1};
    for(unsigned j=0;j<12;j++) report[0][j]=row[j];
    publish(1);
    return 0;
}
