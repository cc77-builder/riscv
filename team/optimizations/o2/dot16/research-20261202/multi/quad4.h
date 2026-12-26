/* Private group-dot experiment, under the archived CUSTOM_VDOT16 configuration. */
def_EHelper(vquad4) {
  if (!vp_enable() || vtype->vill || vtype->pad || vtype->vsew != 2 ||
      vtype->vlmul != 0 || vl->val != 4 || vstart->val != 0) {
    longjmp_exception(EX_II);
  }
  const uint32_t insn = s->isa.instr.val;
  const unsigned x = (insn >> 15) & 31, y = (insn >> 20) & 31, dst = (insn >> 7) & 31;
  uint32_t result[4];
  for (unsigned group=0; group<4; ++group) {
    uint32_t a = cpu.vr[x]._32[group], b = cpu.vr[y]._32[group];
    int32_t sum=0;
    for (unsigned k=0; k<4; ++k) {
      unsigned ua=(a>>(8*k)) & 255, ub=(b>>(8*k)) & 255;
      int32_t va=ua<128 ? (int32_t)ua : (int32_t)ua-256;
      int32_t vb=ub<128 ? (int32_t)ub : (int32_t)ub-256;
      sum+=va*vb;
    }
    result[group]=(uint32_t)sum;
  }
  for (unsigned group=0; group<4; ++group) cpu.vr[dst]._32[group]=result[group];
  vp_set_dirty();
}
