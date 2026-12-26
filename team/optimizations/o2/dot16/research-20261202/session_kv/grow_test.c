/* Exercise overlapping in-place slab moves and disjoint caller allocations. */
#include "session.h"
#include <stdio.h>
#include <stdlib.h>

static void verify(int ok) {
    if (!ok) { fputs("KV growth invariant failed\n",stderr); exit(1); }
}

static int value(unsigned slab,unsigned word) {return (int)(slab*100000+word+1);}

static void trial(unsigned previous,unsigned used,unsigned capacity,int inplace) {
    size_t old_bytes=session_kv_bytes(previous), new_bytes=session_kv_bytes(capacity);
    unsigned char *old_block=aligned_alloc(16,(inplace ? new_bytes : old_bytes)+32);
    unsigned char *new_block=inplace ? old_block : aligned_alloc(16,new_bytes+32);
    verify(old_block && new_block);
    memset(new_block,0x5a,new_bytes+32);
    if (!inplace) memset(old_block,0xa5,old_bytes+32);
    float *old=(void *)(old_block+16),*next=(void *)(new_block+16);
    for (unsigned slab=0;slab<12;++slab)
        for (unsigned j=0;j<used*288;++j) old[slab*previous*288+j]=(float)value(slab,j);
    struct kv_session s;
    verify(!session_init(&s,&s,old,old_bytes,previous));
    s.used=used;
    verify(session_grow(&s,NULL,next,new_bytes,capacity) &&
           session_grow(&s,&s,old+4,new_bytes,capacity) &&
           session_grow(&s,&s,(float *)old_block,new_bytes,capacity) &&
           session_grow(&s,&s,next,new_bytes-1,capacity) &&
           session_grow(&s,&s,next,new_bytes,257) &&
           session_grow(&s,&s,next,new_bytes,previous));
    verify(s.storage==old && s.capacity==previous && s.used==used);
    verify(!session_grow(&s,&s,next,new_bytes,capacity));
    verify(s.storage==next && s.used==used && s.capacity==capacity && s.model==&s);
    for (unsigned slab=0;slab<12;++slab) {
        for (unsigned j=0;j<used*288;++j) verify(next[slab*capacity*288+j]==(float)value(slab,j));
        if (!inplace) {
            for (unsigned j=0;j<used*288;++j) verify(old[slab*previous*288+j]==(float)value(slab,j));
            unsigned char *tail=(void *)(next+(slab*capacity+used)*288);
            for (size_t j=0;j<(size_t)(capacity-used)*288*sizeof(float);++j) verify(tail[j]==0x5a);
        }
    }
    for (unsigned j=0;j<16;++j) {
        verify(new_block[j]==0x5a && new_block[16+new_bytes+j]==0x5a);
        if (!inplace) verify(old_block[j]==0xa5 && old_block[16+old_bytes+j]==0xa5);
    }
    if (!inplace) free(new_block);
    free(old_block);
}

int main(void) {
    const unsigned pairs[][2]={{1,2},{2,3},{2,4},{7,8},{17,64},{128,256},{255,256}};
    unsigned count=0;
    for (unsigned i=0;i<sizeof(pairs)/sizeof(pairs[0]);++i) {
        unsigned previous=pairs[i][0];
        const unsigned counts[]={0,previous/2,previous};
        for (unsigned j=0;j<3;++j)
            for (int inplace=0;inplace<2;++inplace) {
                trial(previous,counts[j],pairs[i][1],inplace);
                ++count;
            }
    }
    printf("PASS %u growth configurations\n",count);
}
