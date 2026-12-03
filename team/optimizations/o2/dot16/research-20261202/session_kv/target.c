#include "session.h"
#include <string.h>
extern const unsigned char compact_model[],compact_end[],session_gold[],session_gold_end[];
extern int research_compact_init(const unsigned char *,size_t);
extern int research_session_step(struct session_work *,struct kv_session *,int,unsigned,int,float **);
extern int check_active_fields(struct session_work *,const struct kv_session *,const unsigned char **,const unsigned char *);
__thread int errno;
uintptr_t __stack_chk_guard=UINT64_C(0x9157a6c2d384ef09);
__attribute__((noreturn)) void __stack_chk_fail(void) {
    __asm__ volatile("li a0,90\n\tj session_trap":::"a0","memory");
    __builtin_unreachable();
}

struct session_work session_worker __attribute__((aligned(16)));
struct kv_session private_sessions[2];
struct {uint64_t lo[2];float kv[2*6*2*288];uint64_t hi[2];} small_storage __attribute__((aligned(16)));
struct {uint64_t lo[2];float kv[2*6*3*288];uint64_t hi[2];} large_storage __attribute__((aligned(16)));
#ifdef SESSION_GROW_TEST
static struct {uint64_t lo[2];float kv[2*6*288];uint64_t hi[2];} first_page __attribute__((aligned(16)));
#endif
volatile uint64_t session_report[16];
static const uint64_t canary=UINT64_C(0xb5e9c13f6a0742d8);

int session_main(void) {
    if (research_compact_init(compact_model,(size_t)(compact_end-compact_model))) return 1;
#ifdef SESSION_GROW_TEST
    if (session_init(private_sessions,compact_model,small_storage.kv,sizeof(small_storage.kv),1) ||
        session_init(private_sessions+1,compact_model,first_page.kv,sizeof(first_page.kv),1)) return 2;
    memset(first_page.kv,0xc3,sizeof(first_page.kv));
    first_page.lo[0]=first_page.lo[1]=first_page.hi[0]=first_page.hi[1]=canary;
#else
    if (session_init(private_sessions,compact_model,small_storage.kv,sizeof(small_storage.kv),2) ||
        session_init(private_sessions+1,compact_model,large_storage.kv,sizeof(large_storage.kv),3)) return 2;
#endif
    memset(small_storage.kv,0xa5,sizeof(small_storage.kv));
    memset(large_storage.kv,0x5a,sizeof(large_storage.kv));
    memset(&session_worker,0x3c,sizeof(session_worker));
    for(unsigned j=0;j<2;++j) small_storage.lo[j]=small_storage.hi[j]=large_storage.lo[j]=large_storage.hi[j]=canary;
    const unsigned ids[]={0,1,0,1,1},tokens[]={1,31999,9038,1,7};
    const unsigned char *next=session_gold;
    for(unsigned i=0;i<5;++i) {
        struct kv_session *session=private_sessions+ids[i];
        float *logits=NULL;
        unsigned pos=session->used;
#ifdef SESSION_GROW_TEST
        if (session->used==session->capacity) {
            unsigned next_capacity=pos+1;
            float *dest=ids[i] ? large_storage.kv : small_storage.kv;
            size_t extent=ids[i] ? sizeof(large_storage.kv) : sizeof(small_storage.kv);
            struct kv_session prior=*session;
            if (!session_grow(session,&session_worker,dest,extent,next_capacity) ||
                !session_grow(session,compact_model,dest,session_kv_bytes(next_capacity)-1,next_capacity) ||
                !session_grow(session,compact_model,session->storage+4,extent,next_capacity) ||
                session->storage!=prior.storage || session->capacity!=prior.capacity || session->used!=prior.used) return 9;
            uint64_t before,after;
            __asm__ volatile("rdinstret %0":"=r"(before)::"memory");
            int grew=session_grow(session,compact_model,dest,extent,next_capacity);
            __asm__ volatile("rdinstret %0":"=r"(after)::"memory");
            if (grew || session->used!=pos || session->capacity!=next_capacity) return 10;
            session_report[11+i]=after-before;
        }
#endif
        if (!session_ready(session,compact_model,pos) ||
            !research_session_step(&session_worker,session,(int)tokens[i],pos+1,1,&logits) || logits) return 3;
        __asm__ volatile("csrwi fcsr,0":::"memory");
        uint64_t begin,finish,flags;
        __asm__ volatile("rdinstret %0":"=r"(begin)::"memory");
        int rc=research_session_step(&session_worker,session,(int)tokens[i],pos,1,&logits);
        __asm__ volatile("rdinstret %0":"=r"(finish)::"memory");
        __asm__ volatile("frcsr %0":"=r"(flags)::"memory");
        session_report[1+i]=finish-begin;
        session_report[6+i]=flags;
        if (rc || logits!=session_worker.logits || session->used!=pos+1 || flags!=1) return 4;
        if (!check_active_fields(&session_worker,session,&next,session_gold_end)) return 5;
        session_report[0]=i+1;
    }
    for(unsigned j=0;j<2;++j) {
        if(small_storage.lo[j]!=canary || small_storage.hi[j]!=canary ||
           large_storage.lo[j]!=canary || large_storage.hi[j]!=canary) return 6;
    }
    float *logits=NULL;
#ifdef SESSION_GROW_TEST
    for (unsigned j=0;j<2;++j) if (first_page.lo[j]!=canary || first_page.hi[j]!=canary) return 11;
#endif
    if (!research_session_step(&session_worker,private_sessions,1,2,1,&logits) || logits) return 7;
    session_report[11]=sizeof(session_worker)+sizeof(private_sessions)+sizeof(small_storage.kv)+sizeof(large_storage.kv);
    session_report[12]=(uintptr_t)(next-session_gold);
    return next==session_gold_end ? 0 : 8;
}
