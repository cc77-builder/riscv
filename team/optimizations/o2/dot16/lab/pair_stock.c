/* Same-model 0f-only application. Two independent requests, no dot16.
 * The 5-step sequence is identical to the existing external probe.
 * Verify all live bytes after each step, outside bind/forward timers. */
#include "guest.h"
#include "consumer_w2.h"
#include "vdot_final.h"
extern const unsigned char weights[],embedding[],packed[],tails[],w2[],model[],model_end[],gold[];
extern int ta_r2_w2_init(const void *,size_t,const void *,size_t,const void *,size_t,
                         const void *,size_t,const void *,size_t);
extern float *ta_r2_w2_forward(struct r2_consumer_state *,enum r2_consumer_method,int,int);
#define CANARY UINT64_C(0xc655b7c3a98d1962)
#define GUARDED(T) struct { uint64_t l[2]; T data; uint64_t r[2]; } __attribute__((aligned(64)))
#define GUARD(g) do { for(unsigned j=0;j<2;j++) (g).l[j]=(g).r[j]=CANARY; } while(0)
#define OK(g) ((g).l[0]==CANARY && (g).r[0]==CANARY && (g).l[1]==CANARY && (g).r[1]==CANARY)
static GUARDED(struct r2_consumer_state) original[2];
static GUARDED(struct session_work) scratch;
typedef float kv2[12*288*2];
typedef float kv3[12*288*3];
static GUARDED(kv2) a;
static GUARDED(kv3) b;
static struct kv_session s[2];

static int equal(const void *lhs,const void *rhs,size_t bytes) {
    unsigned different;
    __asm__ volatile(
        "li %[bad],0\n\t"
        "1: vsetvli t0,%[n],e8,m4,ta,ma\n\t"
        "vle8.v v4,(%[a])\n\tvle8.v v8,(%[b])\n\tvmsne.vv v0,v4,v8\n\t"
        "vcpop.m t1,v0\n\tor %[bad],%[bad],t1\n\t"
        "add %[a],%[a],t0\n\tadd %[b],%[b],t0\n\tsub %[n],%[n],t0\n\tbnez %[n],1b"
        :[a]"+&r"(lhs),[b]"+&r"(rhs),[n]"+&r"(bytes),[bad]"=&r"(different)
        ::"t0","t1","memory");
    return !different;
}

__attribute__((noinline,noclone)) static int setup(unsigned m) {
    if (m<2) return ta_r2_w2_init(weights,R2_CONSUMER_WEIGHT_BYTES,embedding,R2_CONSUMER_EMBEDDING_BYTES,
                                    packed,R2_CONSUMER_PACKED_BYTES,tails,R2_CONSUMER_TAIL_SCALE_BYTES,
                                    w2,R2_W2_PACKED_BYTES);
    if (vdot_bind(model,model_end-model)) return 1;
    return session_init(s,model,a.data,sizeof a.data,2) || session_init(s+1,model,b.data,sizeof b.data,3);
}
__attribute__((noinline,noclone)) static int step(unsigned m,unsigned id,int token,unsigned pos) {
    if (m==2) return vdot_step(&scratch.data,s+id,token,pos,VDOT_LOGITS,NULL);
    struct r2_consumer_state *w=&original[id].data;
    float *scores=ta_r2_w2_forward(w,m?R2_FR_CACHE:R2_TA_CACHE,token,pos);
    return scores!=w->logits;
}

static unsigned verify(unsigned m,unsigned id,unsigned count,const unsigned char *truth) {
    const struct r2_consumer_state *w=&original[id].data;
    const struct session_work *u=&scratch.data;
    unsigned off=0;
    if (!OK(original[0])||!OK(original[1])||!OK(a)||!OK(b)||!OK(scratch)) return 10;
#define BYTES(p,n) do { if (!equal((p),truth+off,(n))) return 11; off+=(n); } while(0)
    if (m==2) {
        if (s[id].used!=count) return 12;
        BYTES(u,offsetof(struct session_work,att));
    } else {
        BYTES(w,offsetof(struct r2_consumer_state,xs));
        BYTES(w->xs,9*4);
        BYTES(w->hq,768);
        BYTES(w->hs,24*4);
        BYTES(w->q,3*288*4);
    }
    if (off!=14244) return 13;
    BYTES(m==2?u->logits:w->logits,32000*4);
    const float *key=m==2?s[id].storage:w->key;
    const float *value=m==2?s[id].storage+6*s[id].capacity*288:w->value;
    unsigned stride=m==2?s[id].capacity:256;
    for (unsigned h=0;h<6;h++) {
        BYTES(m==2?u->att+h*stride:w->att+h*256,count*4);
        BYTES(key+h*stride*288,count*288*4);
        BYTES(value+h*stride*288,count*288*4);
    }
#undef BYTES
    return off==142244+count*13848?0:14;
}

int session_main(void) {
    const unsigned method=selector;
    if (method>5) return 1;
    const unsigned m=method%3,n=method<3?1:5;
    const unsigned order[]={0,1,0,1,1},token[]={1,31999,9038,1,7},pos[]={0,0,1,1,2};
    GUARD(original[0]); GUARD(original[1]); GUARD(a); GUARD(b); GUARD(scratch);
    struct stamp t=begin_window();
    unsigned rc=setup(m);
    struct stamp u=end_window();
    if (rc) return 2;
    unsigned off=0;
    for (unsigned i=0;i<n;i++) {
        __asm__ volatile("csrwi fcsr,0":::"memory");
        struct stamp x=begin_window();
        rc=step(m,order[i],token[i],pos[i]);
        struct stamp y=end_window();
        unsigned f=flags();
        if (rc || f!=1) return 3;
        rc=verify(m,order[i],pos[i]+1,gold+off);
        if (rc) return rc;
        unsigned size=156092+pos[i]*13848;
        const float *logits=m==2?scratch.data.logits:original[order[i]].data.logits;
        unsigned best=0,bits;
        for (unsigned r=1;r<32000;r++) if (logits[r]>logits[best]) best=r;
        memcpy(&bits,logits+best,4);
        const uint64_t row[]={method,i,i?0:u.c-t.c,i?0:u.i-t.i,y.c-x.c,y.i-x.i,
                              f,best,bits,32000,size,1};
        for (unsigned k=0;k<12;k++) report[i][k]=row[k];
        off+=size;
    }
    if (off!=(n==5?835852:156092)) return 15;
    publish(n);
    return 0;
}
