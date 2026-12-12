"""Generate scheduling candidates from the frozen assembly. No changed arithmetic."""
from common import require


def ahead(code, distance, demand=False, scale=False):
    """Hint d 256-byte rows ahead. No access crosses the last eight-row tile."""
    require(distance in range(1, 8), "12-bit signed immediate")
    first = "  vl2re8.v v14, (a1)"
    require(code.count(first)==1 and ("  li t2, 36" in code or
            "  ld t2, 48(a0)" in code), "Loop geometry")
    # At least one other complete tile remains. Both K=288 and K=768 have
    # >=9 steps/tile. The final tile never prefetches, even on short panels.
    hints = ["  li t4,1", "  beq t2,t4,9f"]
    def request(base, offset):
        require(offset%32==0 and 0<=offset<=2016, "Hint immediate")
        return (f"  ld zero,{offset}({base})" if demand else f"  ori zero,{base},{offset+1}")
    hints.extend(request("a2",256*distance+j) for j in (0,64,128,192))
    if scale:
        hints.append(request("a4",32*distance))
    hints.extend(["9:",first])
    return code.replace(first,"\n".join(hints))


def one_kernel(packed, k, name, variant):
    src = f"q{k}_dot16_whole8_narrow_packed_ws"
    start = packed.index(".global "+src+"\n")
    end = packed.index("\n",packed.index(".size "+src,start))
    code = packed[start:end].replace(src,name).replace(".L",".L"+name+"_")
    code = ".balign 64\n"+code+"\n"
    return transform(code, variant)


def unroll(code, copies, chain=False):
    """Reuse the register file through renaming. Preserve group reduction order."""
    lines=code.splitlines()
    i,=[j for j,s in enumerate(lines) if s.strip().startswith("li t1, ")]
    groups=int(lines[i].split(",")[-1])
    require(groups in (9,24) and groups%copies==0,"Unroll factor must divide K/32")
    label=lines[i+1]
    require(label.startswith(".L") and label.endswith(":"),"Group label")
    end=lines.index("  addi t1, t1, -1")
    require(lines[end+1]=="  bnez t1, "+label[:-1],"Control flow")
    body=lines[i+2:end]
    require(body.count("  addi a2, a2, 256")==1 and
            body.count("  vfadd.vv v8, v8, v10")==1,"Unexpected dot kernel")
    chunks=[]
    for c in range(copies):
        b=body.copy()
        if chain:
            # Set the base once per unrolled trip, including all input,
            # weight, activation-scale and weight-scale stream addresses.
            for reg,step,temp in (("a2",256,"t4"),("a1",32,"t5"),("a4",32,"t3")):
                b.remove(f"  addi {reg}, {reg}, {step}")
                if c:
                    b=[s.replace("("+reg+")","("+temp+")") for s in b]
                    b.insert(0,f"  addi {temp}, {reg}, {step*c}")
            b[b.index("  addi t6, a2, 128")]=f"  addi t6, a2, {256*c+128}"
            b[b.index("  flw ft0, 0(a5)")]=f"  flw ft0, {4*c}(a5)"
            b.remove("  addi a5, a5, 4")
        chunks.extend(b)
    if chain:
        require(copies<=7,"12-bit offsets")
        chunks.extend(f"  addi {reg}, {reg}, {step*copies}" for reg,step in
                      (("a1",32),("a2",256),("a4",32),("a5",4)))
    lines[i]=f"  li t1, {groups//copies}"
    return "\n".join(lines[:i+2]+chunks+lines[end:])+"\n"


def transform(code, variant):
    if variant in ("seg64","segbyte","shift8"):
        from one_read import retarget
        return retarget(code,variant)
    if variant=="stock8":
        from stock8 import retarget
        return retarget(code)
    if variant == "packed":
        return code
    if variant.startswith(("hint","both","load")):
        return ahead(code,int(variant[4:]),variant.startswith("load"),variant.startswith("both"))
    if variant=="unroll3":
        return unroll(code,3)
    if variant=="addr3":
        return unroll(code,3,True)
    raise ValueError(variant)
