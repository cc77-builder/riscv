"""Generate scheduling candidates from the frozen assembly. No changed arithmetic."""
from common import require


def ahead(code, distance, demand=False, scale=False):
    """Hint d 256-byte rows ahead. No access crosses the last eight-row tile."""
    require(distance in range(1, 8), "12-bit signed immediate")
    first = "  vl2re8.v v14, (a1)"
    require(code.count(first)==1 and "  li t2, 36" in code or
            code.count(first)==1 and "  ld t2, 48(a0)" in code, "Loop geometry")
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


def transform(code, variant):
    if variant == "packed":
        return code
    if variant.startswith(("hint","both","load")):
        return ahead(code,int(variant[4:]),variant.startswith("load"),variant.startswith("both"))
    raise ValueError(variant)
