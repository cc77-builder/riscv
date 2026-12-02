"""Extend the archived f149 FU at its native ready/valid and redirect boundary."""
import hashlib
import re
from pathlib import Path


def apply(rtl):
    path=Path(rtl)/"VDotElastic.sv"
    if hashlib.sha256(path.read_bytes()).hexdigest()!="18dc26ef821c0f2561214f66e09f8a373675b584a8f7246f38e9c56c3e937087":
        raise ValueError("Unexpected f149 functional unit")
    text=path.read_text()
    def once(a,b):
        nonlocal text
        if text.count(a)!=1:raise ValueError(a)
        text=text.replace(a,b)
    once("reg  [31:0]  rPacket_res_data;","reg  [127:0] rPacket_res_data;\n  reg pQuad;")
    lo=text.index("  wire         illegalInput =")
    hi=text.index("  wire [19:0]  dot16Result32_sum20",lo)
    text=text[:lo]+"""  wire         isQuad = io_in_bits_ctrl_fuOpType == 9'h2;
  wire         illegalInput = io_in_bits_ctrl_vpu_vill | (|io_in_bits_ctrl_vpu_vlmul)
    | ~io_in_bits_ctrl_vpu_vm | (|io_in_bits_ctrl_vpu_vstart)
    | (io_in_bits_ctrl_vpu_vsew != (isQuad ? 2'd2 : 2'd0))
    | (io_in_bits_data_src_4 != (isQuad ? 8'd4 : isDot16 ? 8'd16 : 8'd8))
    | (io_in_bits_ctrl_fuOpType > 9'd2);
"""+text[hi:]
    once("      pProducts_0 <=","      pQuad <= isQuad;\n      pProducts_0 <=")
    if text.count("<= isDot16 ? _highProducts")!=8:raise ValueError("Expected eight high products")
    text=text.replace("<= isDot16 ? _highProducts","<= (isDot16 | isQuad) ? _highProducts")
    decl=[]
    for g in range(4):
        for k in (0,1):
            j=g*4+k*2
            decl.append(f"  wire signed [16:0] qpair{g}_{k} = $signed(pProducts_{j}) + $signed(pProducts_{j+1});")
        decl.append(f"  wire signed [17:0] qsum{g} = qpair{g}_0 + qpair{g}_1;")
        decl.append("  wire [31:0] qword%d = {{14{qsum%d[17]}},qsum%d};"%(g,g,g))
    once("  wire         move =", "\n".join(decl)+"\n  wire         move =")
    once("? 32'h0\n          : {{12{dot16Result32_sum20[19]}}, dot16Result32_sum20};",
         "? 128'h0\n          : pQuad ? {qword3,qword2,qword1,qword0}\n"
         "                  : {96'h0,{12{dot16Result32_sum20[19]}},dot16Result32_sum20};")
    text,count=re.subn(r"(?m)^([ ]*)96'h0,\n[ ]*rPacket_res_data,",r"\1rPacket_res_data,",text)
    if count!=2:raise ValueError("Expected two stalled-response assertions")
    once("assign io_out_bits_res_data = {96'h0, rPacket_res_data};","assign io_out_bits_res_data = rPacket_res_data;")
    path.write_text(text)
