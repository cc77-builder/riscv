/* Exact classifier on a trusted model packed by segment_model.py.
 * For each dense row w there is an offline witness t in [0,1] such that
 * ||w-((1-t)*a+t*b)|| <= r. The score of the center never exceeds the
 * larger endpoint score. Each template bank uses t=0. */
static int segment_endpoint(struct anchor_query *query,const struct shared_model *m,
                            const struct session_work *w,unsigned id) {
    const unsigned physical=m->inverse[id],lane=physical%8;
    unsigned tile=physical/8;
    if (physical>=m->dense) {
        unsigned bank=0;
        while (physical>=m->ends[bank]) ++bank;
        tile=m->dense/8+bank;
    }
    return anchor_query_init(query,model.wcls->q+(size_t)tile*2304+lane*32,
                              model.wcls->s+(size_t)(physical/8)*72+lane,w->xq,w->xs,m->largest);
}

static void final_top1(struct session_work *w,const struct shared_model *m,struct anchor_pick *pick) {
    struct anchor_query a,b;
    if (!segment_endpoint(&a,m,w,m->anchor) || !segment_endpoint(&b,m,w,m->other)) {
        shared_logits(w,m);final_argmax(w,pick);return;
    }
    const unsigned use_b=b.score>a.score || (b.score==a.score && m->other<m->anchor);
    const struct anchor_query *dense_query=use_b?&b:&a;
    float best=dense_query->score,block[288] __attribute__((aligned(16)));
    pick->id=use_b?m->other:m->anchor;pick->rows=0;
    const int8_t *weights=model.wcls->q;
    const float *scales=model.wcls->s;
    struct packed_ws_slot slots[8];
    struct shared_args c={weights,w->xq,scales,w->xs,block,slots,0};
    unsigned first=0,index=0;
    for (unsigned bank=0;bank<=m->templates;++bank) {
        const struct anchor_query *query=bank?&a:dense_query;
        unsigned end=bank?m->ends[bank-1]:m->dense;
        float dots[9];
        for (unsigned row=first;row<end;row+=288) {
            if (anchor_cannot_win(query,m->radii[index+(row-first)/288],best)) break;
            unsigned count=end-row<288?end-row:288;
            if (!bank) {
                c.q=weights+(size_t)row*288;c.scales=scales+(size_t)row*9;c.tiles=count/8;
                shared_dense_kernel(&c);
            } else {
                if (row==first) {
                    const int8_t *q=weights+(size_t)m->dense*288+(bank-1)*2304;
                    for (unsigned g=0;g<9;++g) {
                        int dot=0;
                        for (unsigned j=0;j<32;++j) dot+=q[g*256+j]*(int)w->xq[g*32+j];
                        dots[g]=(float)dot;
                    }
                }
                shared_group_scores(dots,w->xs,scales+(size_t)row*9,block,count/8);
            }
            float top=shared_panel_max(block,count);
            if (top>=best) {
                /* Preserve the winner's exact bit pattern, including signed zero. */
                unsigned chosen=top>best?32000:pick->id;
                for (unsigned i=0;i<count;++i)
                    if (block[i]==top && m->ids[row+i]<chosen) {
                        chosen=m->ids[row+i];best=block[i];
                    }
                pick->id=chosen;
            }
            pick->rows+=count;
        }
        index+=(end-first+287)/288;first=end;
    }
    memcpy(&pick->bits,&best,4);
}
