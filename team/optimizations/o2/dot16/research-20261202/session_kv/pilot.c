/* Compare two interleaved sessions against two independently persistent upstream states. */
#define main unused_observer_main
#include "observe.c"
#undef main
#include "bind.inc"

static struct session_work work __attribute__((aligned(16)));
struct guard2 { uint64_t lo[2];float kv[2*6*2*288];uint64_t hi[2]; };
struct guard3 { uint64_t lo[2];float kv[2*6*3*288];uint64_t hi[2]; };
static const uint64_t guard=UINT64_C(0xb5e9c13f6a0742d8);

static int same(const void *a,const void *b,size_t bytes) { return memcmp(a,b,bytes)==0; }
static void emit_gold(FILE *file,const RunState *state,unsigned used) {
    unsigned capacity=256;
#define FIELD(address,bytes) require(fwrite(address,1,bytes,file)==(bytes),"golden active field")
#include "live_fields.inc"
#undef FIELD
}
static int same_state(const RunState *a,const RunState *b,unsigned used,unsigned cap) {
    if (!same(a->x,b->x,288*4) || !same(a->xb,b->xb,288*4) || !same(a->xb2,b->xb2,288*4) ||
        !same(a->hb,b->hb,768*4) || !same(a->hb2,b->hb2,768*4) ||
        !same(a->xq.q,b->xq.q,288) || !same(a->xq.s,b->xq.s,9*4) ||
        !same(a->hq.q,b->hq.q,768) || !same(a->hq.s,b->hq.s,24*4) ||
        !same(a->q,b->q,288*4) || !same(a->k,b->k,288*4) || !same(a->v,b->v,288*4) ||
        !same(a->logits,b->logits,32000*4)) return 0;
    for (unsigned j=0;j<6;++j) {
        if (!same(a->att+j*256,b->att+j*cap,used*4) ||
            !same(a->key_cache+j*256*288,b->key_cache+j*cap*288,used*288*4) ||
            !same(a->value_cache+j*256*288,b->value_cache+j*cap*288,used*288*4)) return 0;
    }
    return 1;
}

int main(int argc,char **argv) {
    require((argc==2 || argc==3) && fesetround(FE_TONEAREST)==0,"checkpoint and round-to-nearest");
    FILE *gold=argc==3 ? fopen(argv[2],"wb") : NULL;
    require(argc==2 || gold,"open golden active-field stream");
    Transformer original[2]={0};
    build_transformer(original,argv[1]);
    original[1].config=original[0].config;original[1].weights=original[0].weights;
    malloc_run_state(&original[1].state,&original[1].config);
    struct guard2 a __attribute__((aligned(16)));
    struct guard3 b __attribute__((aligned(16)));
    memset(&a,0xa5,sizeof(a));memset(&b,0x5a,sizeof(b));memset(&work,0x3c,sizeof(work));
    a.lo[0]=a.lo[1]=a.hi[0]=a.hi[1]=b.lo[0]=b.lo[1]=b.hi[0]=b.hi[1]=guard;
    struct kv_session sessions[2];
    void *model=original[0].data;
    require(session_init(sessions,model,a.kv,sizeof(a.kv),2)==0 &&
            session_init(sessions+1,model,b.kv,sizeof(b.kv),3)==0,"two exact-capacity private buffers");
    const unsigned order[]={0,1,0,1,1},tokens[]={1,31999,9038,1,7};
    for(unsigned step=0;step<5;++step) {
        unsigned id=order[step];struct kv_session *k=sessions+id;unsigned pos=k->used;
        require(session_ready(k,model,pos) && !session_ready(k,model,pos+1) &&
                !session_ready(k,&work,pos),"causal position and model");
        Transformer shorter={0};shorter.config=original[id].config;shorter.config.seq_len=(int)k->capacity;
        shorter.weights=original[id].weights;
        session_bind(&shorter.state,&work,k);
        feclearexcept(FE_ALL_EXCEPT);
        forward(original+id,tokens[step],pos);
        int flags=fetestexcept(FE_ALL_EXCEPT);
        feclearexcept(FE_ALL_EXCEPT);
        require(forward(&shorter,tokens[step],pos)==work.logits && fetestexcept(FE_ALL_EXCEPT)==flags,"matching flags");
        k->used++;
        require(same_state(&original[id].state,&shorter.state,k->used,k->capacity),"all live state and logits");
        if (gold) emit_gold(gold,&original[id].state,k->used);
        printf("STEP %u %u %u %u %d\n",id,pos,tokens[step],sample_argmax(work.logits,32000),flags);
    }
    require(!session_ready(sessions,model,2) && !session_ready(sessions+1,model,3),"capacity rejection");
    for(unsigned i=0;i<2;++i) require(a.lo[i]==guard && a.hi[i]==guard && b.lo[i]==guard && b.hi[i]==guard,"outer guards");
    struct kv_session prior=sessions[0];
    require(session_init(sessions,model,a.kv,sizeof(a.kv)-1,2)!=0 && session_init(sessions,model,a.kv,sizeof(a.kv),0)!=0 &&
            sessions[0].used==prior.used && sessions[0].storage==prior.storage,"invalid init preserves previous session");
    ((unsigned char *)sessions[0].storage)[0]^=1;
    RunState damaged={0};session_bind(&damaged,&work,sessions);
    require(!same(original[0].state.key_cache,damaged.key_cache,288*4),"damaged key rejected");
    printf("BYTES %zu %zu %zu %zu\n",sizeof(work),sizeof(struct kv_session),sizeof(a.kv),sizeof(b.kv));
    free_run_state(&original[1].state);free_transformer(original);
    if (gold) require(fclose(gold)==0,"close golden stream");
    return 0;
}
