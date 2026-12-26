# Production FU nominal cost result — 2026-11-07

> Latest closed follow-up: the same prefix EMU passed the [fixed K768 complete-call test](signed8/prefix/core/k768/RESULT.md). N packing reduced window cycles by 13.4340%; the faster within-run RVV packedP / custom packedN ratio is 1.500131x, equivalent to 33.33916% fewer cycles, with preparation outside the window. Earlier [K288 samples](signed8/prefix/core/k288/RESULT.md) match the old f149 record and establish only that fixed case's cycle preservation, with no new hardware-cycle gain. [Core-build-02 / smoke-02](signed8/prefix/core/RESULT.md) retain their separate scope; old full-forward results do not transfer.
>
> [Booth2](signed8/prefix/booth/RESULT.md) completed new arithmetic/FU validation and local cost measurement: feature1 area is 17,190.516 versus prefix 17,965.374 library area units (4.313% lower), but I2R slack is −0.254728 versus −0.238006 ns (16.722 ps worse), so it is not adopted. [Booth3 original local-01](signed8/prefix/booth3/failed-local-01/RESULT.md) retains its R19/3 PASS, R20/6 30-second SAT timeout and overall FAILED status; FU/cost did not run. The independent [balanced-Gold02 attempt](signed8/prefix/booth3/balanced-local-02/RESULT.md) preserves the RTL and actual DUT/top SV, completes new R19/R20 proofs and both FU/negative-control stages, but remains FAILED because the old OpenSTA reports five netlist syntax errors. It has no complete cost qualification and feature1 mapping has not run. This candidate is not adopted. The subsequent [one-shot cost continuation](signed8/prefix/booth3/cost-resume-01/RESULT.md), under its independent contract, verifies complete f0 graph preservation through serialization but reaches the fixed 30-second STA limit with only a banner and no timing reports. Feature1 mapping never starts. This round stops the adaptation path without a complete cost point or new timing claim.
>
> The original prefix retains its arithmetic, FU and parent qualification, local feature1 area 17,965.374 library area units, and unmet nominal 1ns timing. Formal performance/application, full-retirement and core PPA qualifications are not extended. Dated sections below retain their original observation times, including earlier pre-core-build statements; this top navigation adds the later closed evidence.
>
> The separate [FA_X1 mapping screen](signed8/prefix/fa/RESULT.md) is closed without adoption. Its original concat-LHS failure and raw-name serialization failure are preserved; an explicit full cell-name bijection established the mapped terminal graph, but the only STA continuation timed out after 30 seconds without setup or five path reports. The mapped area statistic 16,542.806 is not a qualified STA/PPA point. Pgroup and D800 likewise remain unadopted. All source-specific results and failure records retain their own scope; production defaults are unchanged.

**Result: two comparable CommonFuCostTop cost points were recorded.**
Enabling dot16 increases mapped standard-cell area from **17,246.376** to
**24,017.406 library area units**, a delta of **6,771.030 (+39.2606%)**.
Both feature0 and feature1 violate the fixed nominal 1 ns setup constraint.
This is a production-FU-boundary, pre-layout estimate. It does not establish
parent/core area, chip frequency, power, or application performance.

The authoritative result is `raw/nominal-01/result.json` in
production-fu-common-nominal-20261107.zip（[存档](../../../../../docs/历史存档说明.md)）.
Its SHA256 is
`8c9a22771594565bfaa812309f68c84de4e8a213b02b9aba03440373f61e2e51`.
The frozen procedure is [CONTRACT.md](CONTRACT.md); the separate elaboration
procedure is [GENERATION_CONTRACT.md](GENERATION_CONTRACT.md).

## Scope and functional relationship

The new top is the existing O4 generator's `CommonFuCostTop`, which instantiates
the actual `VDotElastic(FuConfig.VDotCfg)` and preserves its complete production
IO. Both mapped points expose exactly **220 named ports / 2,888 port bits**,
with equal names, directions, widths and offsets. All production data slots,
control/metadata and redirect inputs remain independent top-level ports. The
test harness's correlated input wiring and observation outputs are absent.

Both points use the same 433-file production-source identity and compiled
dependencies. O2=1, T14=1, O1 handoff=0 and trace switches=0 remain fixed;
`VDOT_DOT16` alone changes from 0 to 1. Feature0 supports dot8; feature1
supports dot8 and dot16. The relevant datapath takes two 128-bit operands and
produces the 32-bit arithmetic result in its existing production result port.
The existing source uses positive-edge clocking and synchronous reset; its
earlier FU test established the two-cycle no-stall arithmetic pipeline and
one-cycle steady-state acceptance interval.

These are **source/interface facts and earlier functional evidence**, not a
fresh functional simulation of CommonFuCostTop. The new generation and mapping
receipts explicitly retain `functional_qualified=false`.
[The existing FU validation](../VALIDATION_RESULT.md) remains tied to its
original test top and generated bytes. This cost experiment neither transfers
its PASS label to the new top nor changes the production RTL.

## Measured cost

| Measurement | feature0: dot8 | feature1: dot8 + dot16 | Difference |
|---|---:|---:|---:|
| Library cell area | 17,246.376 | 24,017.406 | +6,771.030; +39.2606% |
| Mapped standard cells | 8,929 | 14,161 | +5,232; +58.5956% |
| DFF cells | 1,742 | 1,870 | +128; +7.3479% |
| Named ports / port bits | 220 / 2,888 | 220 / 2,888 | Same interface |
| Nominal 1 ns setup met | No | No | Neither passes |

Area is the sum of the mapped cells' library area attributes and agrees with
Yosys's area report. The library header has no explicit area-unit declaration;
this report therefore retains **library area units**, without asserting a
physical square-micrometre or placed-core-area result. Cell count is not an
alternative area metric because the cell mixes differ.

### Nominal maximum-delay paths

Arrival time and slack are separate quantities. An input-to-register arrival
includes the input-delay assumption; a register path includes clock-to-Q and
its path delays. Do not invert these reported arrivals into a chip frequency.

| Path class | feature0 arrival, ns | feature0 slack, ns | feature1 arrival, ns | feature1 slack, ns |
|---|---:|---:|---:|---:|
| Register → register | 1.170240 | -0.246954 | 1.206332 | -0.280714 |
| Input → register | 1.188235 | **-0.268142** | 1.234132 | **-0.311787** |
| Register → output | 0.603738 | +0.246262 | 0.545810 | +0.304190 |
| Input → output | 0.632496 | +0.217504 | 0.541437 | +0.308563 |
| Output ready → input ready | 0.223799 | +0.626201 | 0.229774 | +0.620226 |

The most negative reported setup class is **input → register in both points**.
Its slack worsens by **43.645 ps** with feature1. The feature0 path starts at
`io_in_bits_data_src_1[49]`; feature1 starts at bit 95 of that input.
The register-to-register paths start at product-register nets
`dut.pProducts_3[1]` and `dut.pProducts_0[0]`, respectively.
Their own class's worst slack worsens by 33.760 ps.

These are independent worst paths after two mappings, not a before/after trace
of one unchanged path. Some output/ready classes improve in the mapped result;
that does not override the negative setup slack. Since feature0 already
violates this constraint, it would be wrong to describe dot16 as the sole cause
of the nominal 1 ns failure.

Both setup-check reports list 119 unconstrained endpoints. Every one was
checked against the mapped graph and proved to be a constant output: the
23 exception-vector bits other than bit 2, plus result bits 32 through 127.
No additional unconstrained endpoint or other setup warning was accepted.
This constant-output treatment follows the frozen helper; it is not a waiver
for an unexamined timing path.

## Fixed environment and comparison assumptions

The identified Nangate45 library is `NangateOpenCellLibrary_typical.lib`,
SHA256
`8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1`.
Its actual header specifies the typical / TypTyp corner, 25 °C and 1.1 V.

Both points use the installed Yosys 0.9, Berkeley ABC and OpenSTA binaries
identified in the contract and raw input manifests. Constraints are identical:

- 1.0 ns clock period; 0.05 ns clock uncertainty and clock transition.
- 0.1 ns maximum input/output delay; 0.05 ns input transition.
- 5 fF output load; `5K_hvratio_1_1` wire-load model.
- ABC delay target 1000 ps, driving cell `BUF_X1`, load 5.0.

These are explicit comparison assumptions. They are not a newly imposed
contest acceptance requirement. There was no physical placement/routing,
extracted interconnect, clock-tree synthesis, activity-based power analysis,
PVT sweep, parent/core synthesis or clock sweep.

Both STA jobs consumed **the original mapped Verilog bytes**. The optional
existing canonical-netlist serializer was available but was not invoked.
No graph-reserialization or equivalence claim is needed for these two actual
STA inputs.

## What was actually executed

### Preserved unsuccessful input route

At 13:00:42Z, a bounded frontend probe tried the original, unchanged feature0
leaf SV using the installed Yosys 0.9. It failed at line 209 on
`automatic` with parser exit 1. The probe's outer exit 0 means the diagnostic
was captured successfully; **the frontend itself failed**.

The raw parser log, source, command receipt and result remain under
`raw/frontend-check-01/`. The two `proposals/direct-leaf-*` files are the
unexecuted v1 mapping/controller proposal. They did not produce the nominal
results and have not been relabelled as successful. The failure is a frontend
syntax compatibility observation, not an RTL functional counterexample.

### New generation

Original operation:
`49cbde030e5643f0cccfca5cec8a79c1.f9876b54ca0c803afd552f20601c40ed`,
started **13:19:16.2932855Z**, outer duration **83.295 s**.

The finite driver reused the existing compatible classpath read-only. It first
reproduced all four old feature1 SV files byte for byte, then independently
compiled the unchanged O4 generator into the new external output. The generator
already contained `disallowLocalVariables,disallowPackedArrays`; those existing
lowering options generated new complete production-IO cost inputs that the
fixed frontend could parse.

All eight commands exited 0, were reaped and had absent process groups.
The complete compiled classpath and the 433-file source map were checked before
and after; no Mill invocation, resident/cache write or production-source change
occurred. Generation result:
`TWO_COST_INPUTS_GENERATED_AND_PARSED`, SHA256
`7b45921ee1b5ff564113daa61403c4e52ecb598305aad6c093f4ab5768fe0a09`.

Both new top SVs have SHA256
`60fea45c63aa9d172a3e26d091ba13ac24241888792a50cc9b9ccbb5eb48e943`.
The new feature0/1 leaf SVs have SHA256:

- feature0:
  `c597e1bef4e06478d459c5c6a3ab727fe135816195011c59773b879a4839e7e4`.
- feature1:
  `18dc26ef821c0f2561214f66e09f8a373675b584a8f7246f38e9c56c3e937087`.

### Two-point mapping and STA

Original operation:
`49cbde030e5643f0cccfca5cec8a79c1.bdd67661a8e524ab357b327815025095`,
started **13:28:33.2551256Z**, outer duration **83.598 s**.
The inner receipt records completion at **13:29:56.670571Z**.

The actual sequence was feature0 synthesis, feature0 STA, feature1 synthesis,
feature1 STA. All four commands exited 0, were reaped and had absent process
groups. Both outer operations independently returned exit 0,
`cleanup_complete=true`, with no timeout or cancellation.
Only one command was active at a time on CPU1 at nice 5, within the existing
four-CPU budget. No retry, parent run, full-core build or new simulation occurred.

The two mapped Verilog SHAs are:

- feature0:
  `f8cedf8fa3e5610766dd45ca9832c8c3a2d73c00dca2eea6d27b3e2b43d9cbe4`.
- feature1:
  `d53e3a0a10610a9f6353e153e7c5340105f239107707f66f701d454c65ca2245`.

The aggregate label `TWO_COMMON_FU_COSTS_RECORDED` means the finite cost
measurement completed with unchanged inputs and the same interface.
It does **not** mean nominal timing PASS. Both `nominal_setup_met` fields remain
false, as do new-top functional, parent/core, power and application qualifiers.

## Evidence and reproducibility

Archive: **3,319,395 bytes**, SHA256
`ee8c4edb5f67a6d0124e025203b5d8258d738e67b71ed6907e0418077022d108`.

It contains **102 members**, including 97 exact raw files totalling
29,585,711 bytes, the unexecuted v1 proposal, operation-status receipts,
an explanatory README and a per-member SHA256/length manifest.
Archive creation checked ZIP CRC, every member's SHA and length, and equality
with every original raw source file after writing. A separate native file-info
readback confirmed the final archive's length and SHA.

Raw source remains in:

```text
/home/lizufan/riscv-lab/r5-firstdot-20261026-0056/runs/
  dot16-production-cost-20261107-main/
    frontend-check-01/
    generation-01/
    nominal-01/
```

The archive includes generated RTL, generator source/classes, source and
dependency identities, original replay bytes, map/STA scripts, mapped netlists
and JSON, complete synthesis/timing logs and all five path-class reports.
It does not duplicate the full compiler/dependency cache or third-party
Liberty file; their exact identities and original locations are recorded.

For a fresh reproduction, follow the generation contract with the matched
source/dependency snapshot and a new external output. Review its new complete
receipt identity before supplying it to `run.py --generation-sha256`, then use
the same identified library/tools and a new mapping output. Existing frozen
directories are evidence, not reusable scratch output. Do not silently pass the
old generation receipt SHA to a changed generation or mix a new point with an
old denominator.

## Engineering decision

This closes the missing **production-FU nominal cost comparison** with a
reviewable, repeatable entry point. The +39.26% area result is material at this
FU boundary and should accompany future claims about dot16's benefit. It does
not quantify the percentage area increase of an entire XiangShan core.

The current whole8/narrow software candidate does not change this hardware;
its application benefit still depends on its own frozen full-core correctness
and performance evidence. This cost branch therefore ends at these two
nominal points. Further RTL restructuring or constraint sweeps require a
separate, justified experiment; neither is necessary to interpret this result.


## 2026-11-07 read-only path interpretation

This section interprets the existing two-point result and archived netlists.
No RTL was changed, no new elaboration/synthesis/STA or simulation was run,
and none of the qualification flags above changed.

Feature1 adds the upper eight signed-int8 products (`highProducts`),
eight 16-bit P-stage product registers `pProducts_8..15`, an upper-group
reduction, and a 20-bit combination of the lower and upper sums.
The mapped DFF count rises by exactly 128; non-DFF cells rise from
7,187 to 12,291, a difference of 5,104. These observations are consistent
with that added structure. The existing report does not provide a module-level
area attribution, so the +6,771.030 library area units cannot be allocated
exactly among multiplication, reduction, enables and buffers.

The original feature1 `mapped.v` has SHA
`d53e3a0a10610a9f6353e153e7c5340105f239107707f66f701d454c65ca2245`;
`mapped.json` has SHA
`f4c9aeb459027122c0293e398dda0c6ed6f19eeb08b7dac7cc359b056b55ec16`.
STA's automatic Verilog instance names are not the JSON cell keys.
Reading the actual mapped Verilog ties the reported endpoints to these
RTL registers:

| Existing path | Actual endpoint mapping | Interpretation |
| --- | --- | --- |
| i2r: `io_in_bits_data_src_1[95]` to `_26643_/D` | `DFF_X1 _26643_`: D=`_11247_`, Q=`dut.pProducts_11[15]` | Sign bit of the product for byte lane 11 (zero-based, the twelfth byte), in the upper-half multiply/P-capture stage |
| r2r: `dut.pProducts_0[0]` to `_27731_/D` | `DFF_X1 _27731_`: D=`_12268_`, Q=`dut.rPacket_res_data[20]` | Product-register to reduction/result-capture path; output bit 20 extends `sum20[19]` |

The i2r arrival of 1.234132 ns includes the declared 0.100000 ns external
input delay; its slack is -0.311787 ns. Its multiplication/capture endpoint
precedes the final sixteen-product reduction, so that later reduction does
not explain this i2r path. The r2r arrival/slack is
1.206332/-0.280714 ns and traverses the reduction logic. The ready path
retains +0.620226 ns slack under this same nominal setup.
Both feature0 and feature1 fail this nominal period; this evidence supports
neither a claim that dot16 caused all timing failure nor a core-frequency
estimate obtained by inverting one arrival time.

The source used here is the new common-top generation:
`generation-01/feature1/rtl/VDotElastic.sv`, SHA
`18dc26ef821c0f2561214f66e09f8a373675b584a8f7246f38e9c56c3e937087`,
and `VDotProducts.sv`, SHA
`0c1e566dd820f80382c64b98a74882ff400e5cb63cd511bcd19831759597178a`.
All these files, the full `i2r.rpt` and `r2r.rpt`, and the mapped
netlists are already in the unchanged evidence archive above.

Two bounded ideas are retained for later investigation:

1. **Product sign generation.** An exact signed-int8 product ranges from
   -16,256 to +16,384, so its 16-bit sign can be expressed as
   `(a[7] XOR b[7]) AND (a != 0) AND (b != 0)`.
   A candidate could retain the existing lower 15 product bits and all
   mode masking/enables while expressing this one sign bit directly.
   This is a mathematical candidate, not an implemented or measured
   improvement. The critical path may move to another bit, and synthesis
   may reconstruct the logic. The current sign-extended multiply expression
   alone does not prove that the mapped multiplier has redundant width.
2. **Carry-save reduction.** The current source already uses pairwise
   reduction trees. A distinct candidate would compress the signed
   products without carry propagation at every level, followed by one
   final 20-bit adder within the same P-to-R register boundary.
   This targets r2r and would not by itself remove the existing i2r failure.

**Defer both RTL changes until the fixed full-forward comparison informs
the value of the hardware cost.** Any future candidate needs a distinct
identity and its applicable equivalence, functional and cost validation;
that future work is not an added acceptance gate for the already qualified
N software or the running four-arm experiment.

## 2026-11-07 follow-up: exact arithmetic expression screens

The human update at 14:49/14:53 UTC requested continued optimization toward
more than 50% improvement over the current LaTeX metrics, with a library-area
preference of 20,000 and a possible exception for substantial benefit. For this
screen the working area boundary is the complete independent FU. This changed the investigation priority after the earlier defer note;
it did not change the frozen four-arm full-forward experiment or its acceptance.

Three separately identified, bounded screens changed only team-generated
arithmetic expressions. The comparator remains the feature1 common-top point
24,017.406 above, with the same complete CommonFuCostTop, library, tools,
constraints and mapping/STA scripts. The mapping and STA scripts differ only by reversible path relocation. Each screen retained all 220 ports / 2,888 port bits and
1,870 functional DFFs. No production Scala, authoritative program, guest,
clock/reset/flush rule, response pipeline, or public interface was modified.

### Measured results and selection

Areas are library units; arrivals/slacks are ns at the same nominal 1 ns period.
These are independent-FU synthesis/STA screens, not placed core cost or operating
frequency results.

| Expression | Area | Cells | r2r arrival / slack | i2r arrival / slack | Decision |
|---|---:|---:|---:|---:|---|
| Original common feature1 | 24017.406 | 14161 | 1.206332 / -0.280714 | 1.234132 / -0.311787 | Comparator |
| Direct signed8 product | 20990.060 | 11874 | 1.207203 / -0.281585 | 1.220549 / -0.298209 | Retain as arithmetic candidate |
| signed low15 + explicit sign | 21170.674 | 11935 | 1.204557 / -0.282828 | 1.185067 / -0.263741 | Not selected for the area objective |
| signed8 + flat signed19 reducer | 20879.670 | 12035 | 1.404662 / -0.483700 | 1.332073 / -0.408483 | Reject this timing/area tradeoff |

Direct signed8 saves 3,027.346 area units (12.604800%) against the matched
feature1 comparator. It is still 990.060 above 20,000: 4.950300% of the budget,
or a further 4.716804% reduction from this candidate. No area-budget PASS is
claimed. The flat reducer saves only another 110.390 (0.525916%) but raises
r2r arrival by 16.356735%; its small area saving does not justify that timing
cost here. All four points fail the nominal period.

| Expression | r2o arrival / slack | i2o arrival / slack | ready arrival / slack |
|---|---:|---:|---:|
| Original | 0.545810 / +0.304190 | 0.541437 / +0.308563 | 0.229774 / +0.620226 |
| signed8 | 0.616472 / +0.233528 | 0.619019 / +0.230981 | 0.229774 / +0.620226 |
| sign15 | 0.610531 / +0.239469 | 0.623721 / +0.226279 | 0.239169 / +0.610831 |
| signed8 + flat19 | 0.560924 / +0.289076 | 0.585440 / +0.264560 | 0.229774 / +0.620226 |

The current signed8 i2r path ends at `dut.pProducts_9[14]`, from
`src1[73]`; its mapped endpoint is `_22036_/D`. The r2r path is
`pProducts_0[2]` to `rPacket_res_data[20]`. Thus the original nominal
bit15 endpoint is no longer the current worst i2r path. In particular, the
sign15 idea cannot be described as directly removing the selected candidate's
worst endpoint.

### What was proved, and what remains unqualified

The original product is a modulo-16-bit multiplication of sign-extended
bytes. signed8 expresses the same eight full 16-bit outputs as
`$signed(byte_a) * $signed(byte_b)`. sign15 retains the signed product's
low 15 bits and sets bit15 to
`(a[7] XOR b[7]) AND (a != 0) AND (b != 0)`.
Unconstrained Yosys SAT miters compare the actual original and each edited
expression over every input and every output bit; they do not compare a
candidate with itself. The product proof returned SUCCESS before mapping in all three runs.

flat19 sums eight signed16 values in signed19, whose exact arbitrary-input
range is [-262144,262136]. Its separate unconstrained miter compares all 128
reducer output bits, including input combinations unreachable from int8
multiplication. That proof also returned SUCCESS. Exact inverse edits recover
each original SV source, and the other generated files are byte-identical.

| Run | UTC start–finish (outer tool) | SAT work | Tool receipt / closure |
|---|---|---|---|
| signed8-01 | 15:09:01–15:09:45 | product: 21829 variables / 64303 clauses | `.2a94c098e68c5827ab9088f13a227065`; exit0, cleanup true |
| sign15-01 | 15:16:54–15:17:49 | product: 22013 / 64887 | `.bbb61e65b1a08650154d77784a5e09ac`; exit0, cleanup true |
| flat19-01 | 15:21:18–15:23:04 | product plus reducer: 3229 / 8808 for reducer | `.8ed4c89ffcb67fe3cefa702fe5c63e94`; exit0, cleanup true |

All receipt suffixes share prefix
`49cbde030e5643f0cccfca5cec8a79c1`.
Independent terminal audits confirmed all input pins unchanged and all
screen child process groups absent. The 15:25:36 UTC audit also observed the
same four original full-forward EMUs, one thread each on CPUs0–3. Screen subprocesses used CPU1 / nice5 / one worker.

The untouched state and register boundaries structurally retain earliest E2
response and unstalled II1. This is not a new sequential-equivalence or
full-core runtime qualification. Every screen explicitly leaves
`functional_runtime_qualified`, `application_performance_qualified`, and
`core_cost_qualified` false, with zero new elaborations/core simulations.
The existing Scala datapath already multiplies 8-bit SInt operands; adding
another Scala `asSInt` alone is not established to reproduce the improved
generated SV. Production adoption needs an explicit, reproducible generation
route and its applicable validation. No existing runtime PASS is transferred.

A future feature0/feature1 incremental-cost claim also requires the same
arithmetic treatment on both sides. Comparing this optimized feature1 with
the old unoptimized feature0 is not a fair new feature-cost estimate.

### Reproduction and preserved evidence

`arithmetic_probe.py` and `ARITHMETIC_CONTRACT.md` are the v3 reusable
controller/contract. From the directory containing those two files, a fresh
signed8 reproduction after restoring the existing common-cost inputs at their
recorded paths is:

```sh
python3 -B arithmetic_probe.py \
  --repo /home/lizufan/riscv-lab/r5-firstdot-20261026-0056/checkout/source \
  --cost-root /home/lizufan/riscv-lab/r5-firstdot-20261026-0056/runs/dot16-production-cost-20261107-main \
  --output /absolute/fresh/output-directory \
  --expression signed8 --reduction unchanged --cpu 1 --budget-seconds 540
```

Use `--expression sign15 --reduction unchanged` or
`--expression signed8 --reduction flat19` only to reproduce the recorded
alternatives. Fresh outputs must not overlap either frozen input tree.
The controller verifies source/tool identities, inverse edits, complete ports,
DFF count, all five path classes and constant-only setup warnings.

The actual selected signed8 result used preserved v1; sign15 used v2;
flat19 used v3. v1 did not install a soft-signal cleanup handler; v2 raised from its
handler, leaving Popen/cleanup interruption windows. Those limitations do not
invalidate their observed normal closures, and the original receipts/scripts
are retained. v3 fixes the
controller by latching TERM/INT and entering cleanup at bounded safe points
after Popen returns, without asynchronous exceptions during cleanup.
The selected signed8 experiment has not been rerun with v3.

`arithmetic-screen-20261107.zip` is 1,749,369 bytes, SHA256
`c60ea8a815533f56a9070a1d9b895b5fe45ef250cc7d8d0191a3267793ae3b28`.
Its 88 members contain 87 raw files / 32,168,643 raw bytes, all three full
screen outputs, original controller snapshots, proof/mapping/STA logs and
netlists, terminal audits, tool receipts and a manifest. Every member's CRC,
SHA and source-byte identity was checked after creation. The manifest points
to the unchanged common-cost archive above for the original generation and
nominal inputs.

| Result | result.json SHA256 |
|---|---|
| signed8-01 | `c340169387915cb9d2cda0d0757292e94abad1262bfd3e61c3facb6d142b6654` |
| sign15-01 | `24bb9bc901be7c7a9d552d1b5dfda6217a28a982492fad70ff3bd50b7e781952` |
| flat19-01 | `7bbaa1540283993d3b04f589fcf1bc5f78a79a5d60dcdc1fe3c2e1bdcaa42725` |

Stop expanding this arithmetic screen matrix. Keep signed8 as the measured
candidate; defer II2 multiplier reuse and perf-register clock gating because
their protocol/test-enable changes need separate decisions and validation.
Prioritize software and complete-forward evidence before trading throughput
for the remaining small area gap. The human's possible area exception is retained. This round does not yet
invoke it: the local Q288 and isolated cost results do not adequately establish
an advantageous application/area tradeoff. This is an engineering selection
decision, not an additional human-imposed acceptance condition.

The current main-worktree LaTeX stage3 (29,191 bytes, SHA256
`6b2bfc3d343b2b41639b9b3cee7db095bdc92d964205f551354a1546aae51dc3`)
records its latest P forward at 17,382,632 cycles, G at 19,996,570 and FR at
22,244,288 in that historical common ELF. A 1.5x throughput planning threshold
relative to P is at most 11,588,421 cycles; a 50% cycle reduction is the
different, stricter threshold 8,691,316. These are planning anchors only.
The report itself leaves performance qualification false. New results must
compare matching application/ELF/hardware/windows and retain the faster
qualified RVV baseline; this screen establishes neither threshold.

## 2026-11-07 real signed8 source candidate: local validation and matched costs

**Candidate result: 21,147.798 library area units for feature1, down 11.9480%
from the original 24,017.406 under the same full-FU boundary and constraints.**
This is the result of the actual Scala candidate and generated inline resource.
It supersedes the earlier 20,990.060 direct-SV screen as the cost of this source
candidate. Production `src/main` remains unchanged. The candidate is published
separately in [signed8/](signed8/) with its frozen procedure and evidence.

The authoritative successful receipt is `raw/local-03/result.json` in
signed8/raw.zip（[存档](../../../../../docs/历史存档说明.md)）, SHA256
`19f90c867022ba2259b83fb2600bb56ef7066eda54023cead03c6e35bf23b7d7`.
Its status is `INLINE_SIGNED8_GENERATED_EQUIVALENT_FU_AND_COST_COMPLETE`.
This grants the local-v3 arithmetic/FU/cost qualifications below. It grants
no new real-parent, full-core, application-performance or core-cost qualification.

### Implementation and actual generation

[VDotDatapath.scala](signed8/VDotDatapath.scala) adds a pure combinational
`VDotSignedByteProduct` inline module. Its two 8-bit operands are interpreted
as signed values and multiplied into the complete 16-bit result. Each actual
`VDotProducts` contains eight such instances. There are no new clocks, resets,
state elements or protocol signals. Existing positive-edge/synchronous-reset
P/R registers, 128-bit operand interface, result sign extension, redirect and
backpressure behavior remain in the unchanged surrounding modules. Both feature
modes retain the existing two-cycle unstalled response and one-cycle acceptance
interval in the actual FU tests.

The finite controller compiles the candidate outside the resident source/cache
and places the complete new class overlay first on the verified classpath.
Four independent elaborations cover cost/FU times feature0/feature1. All four
emit the same Products and inline bytes; their Elastic, Reduce and Top modules
are byte-identical to the corresponding original generated consumers. Exact
filelists and resource manifests include the implementation. The extra
`extern_modules.sv` is checked as the exact comment-only CIRCT artifact.

The unconstrained SAT miter reads the actual original and candidate Products
modules plus the actual inline implementation, flattens the implementation,
and compares **all eight complete 16-bit outputs**. It passes for all binary
inputs. This is a combinational arithmetic equivalence proof, not a sequential
formal proof of the entire FU or an uninterpreted-blackbox comparison.

### Actual FU evidence

Both original FU suites execute against freshly compiled candidate test tops.
Their existing checkers and all four observation-fault controls are unchanged.
The controls test checker rejection; they are not RTL mutation experiments.

| Actual test result | feature0 | feature1 |
|---|---:|---:|
| Base arithmetic vectors | 10022 | 10022 |
| Accepted transactions | 23327 | 43699 |
| Responses | 22476 | 42736 |
| Canceled | 739 | 835 |
| Reset-discarded | 112 | 128 |
| Simulated cycles | 31595 | 53205 |

The transaction totals close in both modes. Feature0 records 10021 II1
intervals and its latency2 probe. Feature1 additionally records 20124 legal
comparisons, 40 illegal comparisons, 20043 mixed II1 intervals, first latency2,
96 mixed cancellation pairs and 16 additional reset cases. All eight
observation-fault executions return the expected exit1 and their corresponding
unchanged checker accepts the exact rejection evidence.

### Same arithmetic treatment on both cost points

Both new points apply the candidate multiplication. The complete 220 named
ports / 2888 bits, existing tool/library identities and all nominal constraints
above are preserved; mapped DFF counts are unchanged from their matched
originals. Thus a fair new feature increment is 5413.100 library area units
(+34.4023% from candidate feature0), rather than mixing the optimized feature1
with the old feature0.

| Point | Area | Cells | DFF | Area change from matched original |
|---|---:|---:|---:|---:|
| Original feature0 | 17246.376 | 8929 | 1742 | — |
| Candidate feature0 | 15734.698 | 7743 | 1742 | -1511.678 / -8.7652% |
| Original feature1 | 24017.406 | 14161 | 1870 | — |
| Candidate feature1 | **21147.798** | 11938 | 1870 | **-2869.608 / -11.9480%** |

Feature1 is still 1147.798 above 20000 (5.7390% of that target).
It would need a further 5.4275% reduction from its current area to reach 20000.
The human's possible exception for substantial benefit has not been invoked:
these local results do not establish the necessary application benefit.

| Path class | Candidate feature0 arrival / slack, ns | Candidate feature1 arrival / slack, ns |
|---|---:|---:|
| Register → register | 1.140952 / -0.217666 | 1.191679 / -0.269956 |
| Input → register | 1.173625 / -0.252393 | 1.226397 / -0.302071 |
| Register → output | 0.611266 / +0.238734 | 0.545695 / +0.304305 |
| Input → output | 0.638092 / +0.211908 | 0.568890 / +0.281110 |
| Output ready → input ready | 0.223799 / +0.626201 | 0.229774 / +0.620226 |

**Neither candidate point meets the fixed nominal 1 ns setup constraint.**
The feature1 r2r endpoint is `pProducts_1[2]` to `rPacket_res_data[18]`;
i2r runs from `src0[86]` to `pProducts_10[15]`. The 119 unconstrained
endpoints in each point are individually mapped to the same constant outputs
as the original contract; there are no unexamined dynamic endpoints.
No new clock-frequency, power, parent/core-area or application claim follows.

### Execution, preserved failures and source identity

| Attempt | Actual scope and result | Outer UTC interval / closure |
|---|---|---|
| local-01 | Candidate compile and cost0 generation passed; controller incorrectly required only five SV files and rejected the comment-only extra artifact. No SAT/FU/cost qualification. | 16:11:18.941–16:11:59.053; exit1, cleanup true |
| local-02 | Four generations and SAT passed; first FU C++ build failed because g++ was paired with installed Clang-specific Verilator flags. No FU/cost qualification. | 16:14:20.522–16:15:19.332; exit1, cleanup true |
| local-03 | Exact manifest handling and actual installed Clang binding; all required local checks and two matched cost points completed. Same candidate and unchanged tests. | 16:17:18.459–16:20:03.915; exit0, cleanup true |

Successful operation:
`49cbde030e5643f0cccfca5cec8a79c1.7db5a56744694244fa097e0476778197`.
Its 32 commands all close and are reaped: eight intentional fault executions
return exit1, the remaining commands return exit0. The controller uses CPU1,
nice5, one worker and a 1200-second total budget. The actual outer duration is
165.381 seconds. No production-source/cache write, parent build, full-core
simulation or official-program modification occurs.

| Published input | Bytes | SHA256 |
|---|---:|---|
| `signed8/VDotDatapath.scala` | 2925 | `50522c0cd2700f7f852872049533bc31f79ce811ad2ed53da2c1d333cece45e2` |
| `signed8/inline_signed8.py` | 22421 | `301d49f50f07c6f8bc208040fa60df64fc5eb965a329c3c7a4fc46ce97631bae` |
| `signed8/INLINE_CONTRACT.md` | 4982 | `a72c5251eda5bf7f5d7428b6831620e4bc848af3a014ea72517355bc5f5abad2` |
| Generated Products (four copies) | — | `408856505a97565531f567d25840ed4d02ec54b5d53b8b2bbb01e00dab9406a5` |
| Generated inline SV (four copies) | 207 | `98f3972c5d5fe0d638cf7ac45940e1556138e14877dbc2a5817b48f0c2682c5a` |

The independently audited source archive is **4708945 bytes**, SHA256
`e35fb3b60eb9a15bf3d5ec0c8cfa4119394a91162111f75273a785482d27369c`.
Its 241 members contain 240 raw files / 29919281 raw bytes plus a manifest,
including all three attempts, source snapshots, compiled overlays, generated
SV/resources, SAT logs, FU binaries/checker logs, mapped netlists and STA.
Archive creation checks every CRC, member length/SHA and original source bytes,
then rechecks all 627 original/snapshot pins across the attempts and absence
of all 42 child process groups. Audit SHA256:
`425a9408b05396b055b2cf0b4c6b0a23595aaf2ae969e8951d17fe31a5a14e66`.
Reproducible object intermediates and temporary directories are omitted from
the ZIP; their original run directories remain untouched.

Follow [INLINE_CONTRACT.md](signed8/INLINE_CONTRACT.md) and
`inline_signed8.py --help` for reproduction using fresh isolated outputs and
the recorded original cost/FU/source/classpath inputs. Do not replace the
successful receipt with a new run's identity, relabel either failed attempt,
or transfer old parent/full-core PASS to this candidate.

**Adoption decision:** retain this separately published, locally qualified
source candidate. The repository requires real-parent and affected full-core
validation before adopting RTL in production. Those are the remaining adoption
steps, not missing prerequisites for publishing this bounded candidate evidence.
The source change alone does not establish the requested 50% application gain.

## 2026-11-07 follow-up: signed8 candidate passes the real parent

The same actual Scala candidate `50522c0cd2700f7f852872049533bc31f79ce811ad2ed53da2c1d333cece45e2` now passes the real VFEX4/ClockGate/VDot/DIV/FPDIV parent with feature0 and feature1. The independent FU cost above is unchanged. This result adds parent functional qualification; it does not qualify decode, full-core execution, application speed, parent/core area, or operating frequency. Production `src/main` and the resident frozen core inputs were not replaced.

Reproduction entry: inline_parent.py（[存档](../../../../../docs/历史存档说明.md)） and [PARENT_CONTRACT.md](signed8/parent/PARENT_CONTRACT.md), contract `dot16-inline-signed8-real-parent-v3`. Actual original outputs remain under WSL `runs/dot16-inline-signed8-20261107-main/parent-{01,02,03}`; each Windows `parent-source-*` version is retained.

| Attempt | Actual outcome | Original result SHA256 |
| --- | --- | --- |
| parent-01 / v1 | FAILED after three successful commands; diagnostic object-label bytes differed | `a675857fc8a6e0ae354e6d9243b7ae8a7c90a8882f670857ae3760a0ade95295` |
| parent-02 / v2 | FAILED after three successful commands; the three independent diagnostic blocks also changed order | `42d39383cfca7b4005fa6afb342b289635e2534e2a03bc457c78bd9caf24c01d` |
| parent-03 / v3 | `INLINE_SIGNED8_REAL_PARENT_PASS`; 96 completed child commands | `a122603c7979c66d44dd79ba7a9f11c1cf5538231797d887c743986e136b124f` |

The successful host operation is `49cbde030e5643f0cccfca5cec8a79c1.fa72a5671a2746cf324188a86c330a45`, 2026-11-07T17:29:26.5447096Z–17:33:09.6629969Z, 222.982 s, exit0 and cleanup complete. CPU1 / absolute nice5 / one worker and the original finite 1200 s campaign budget were used. All 96 child process groups closed: 56 commands exited0, and the 40 expected observation injections exited1. Their 40 original classifiers exited0. The two earlier failed outputs were not rewritten or retroactively qualified.

### Actual generated boundary and checks

Both feature settings regenerate the actual complete parent. Of the old 56 SV/V files, 53 remain byte-identical, including ClockGate, ExeUnit, VDotElastic and divider logic. The new complete set has 57 SV/V files. Products adds only the exact unused 255-byte PRINTF header outside the module to the already proved implementation; its body and eight inline instances are identical to local-03. The signed product module and sole external-module declaration are explicitly bound.

`LogPerfEndpoint.sv` differs in the JVM object labels and the order of exactly three adjacent four-line diagnostic print blocks. v3 requires each known block exactly once; after only its object-label normalization, the full condition/file descriptor/format/arguments/whitespace must match its original block. Prefix and suffix outside the three-block region must remain byte-identical. Only the six permutations are accepted. Actual generated RTL is never rewritten. Simultaneous error messages may print in a different order, and that visible diagnostic difference is recorded rather than described as byte identity. Twelve bounded helper checks covered both observed failures, all six permutations, and rejection of semantic/outside/duplicate/insertion changes.

| Actual parent coverage | feature0 | feature1 |
| --- | ---: | ---: |
| Cycles | 38,602 | 39,100 |
| Accepted / responses | 14,781 / 14,292 | 14,931 / 14,414 |
| Cancelled / reset-dropped | 426 / 63 | 446 / 71 |
| Metadata output observations | 17,567 | 17,815 |
| Metadata walking-one / walking-zero | 577 / 577 | 577 / 577 |
| Original observation-negative classes | 20 | 20 |

The original 59 checker tests, generated C++ byte identity, lint/build, complete positive trace, transaction replay, 577-bit metadata audit and added coverage all pass. feature1 retains 166 added accepts = 138 responses + 20 cancellations + 8 reset drops, 63 mixed II1 intervals at latency2, and eight additional reset-state cases. These are parent stimulus/coverage counts, not application timing or RTL-fault coverage. Independent review checked the actual traces, all 21 source snapshots, 179 final artifacts, 13 candidate overlay classes, both generated boundaries and original negative classifications.

### Preserved evidence

raw.zip（[存档](../../../../../docs/历史存档说明.md)）: **10,482,736 B**, SHA256 `05f9ba6062f3bb61e2e18021330ca9f4c4affcc26fdc9d12e52a0f2d058bd303`. Its 467 members include all three original results and tool receipts, source/contract versions, generated RTL/resources, raw positive and negative logs, metadata, class manifests, actual parent binaries and an archive manifest. Only 102 reproducible Verilator object-cache files are omitted; their original files remain in place. The archive verifies 242 local snapshot/final-output pins, every member CRC/SHA and retained source bytes before/after packaging. External tool/classpath dependencies remain referenced by the original manifests; the package is not a standalone toolchain.

Archive operation `.3803508ee874c2f3985c93c3604ffef5` (same host prefix) exited0 with cleanup complete at 17:56:34 UTC. It ran no checker, build or guest. The new qualification does not change the measured feature1 FU area **21,147.798**, the **1,147.798** gap above 20,000, or the failing nominal 1 ns timing result. Actual full-core validation of this signed8 source remains pending.

## 2026-11-07：R19/R20 结果存储候选完成局部源码、FU 与成本验证

隔离实验 `dot16-signed8-result-width-local-v1` 已于 **18:40:48.397–18:43:28.828 UTC** 完成，终态为 `SIGNED8_RESULT_WIDTH_GENERATED_FU_AND_COST_COMPLETE`。实际 `local-01/result.json` 为 **193,611 B**，SHA256 `f42f7285ff8a357877c546d433251b1dc8c8eef66ee9218c9e3b2c002ca0a261`。

候选只改变 VDotElastic 的 R 级结果表示：feature0 保存19位、feature1保存20位有符号和，输出时重建原32位低字，高96位仍为零。原时钟/复位、两槽 ready/valid、redirect/kill、完整控制和 perf 身份保持原设计；本轮未改变生产默认或当前应用实验的冻结硬件。候选 wrapper SHA 为 `70dcc27381d3e7226eeff333c943d35b982ec1fdd37b75b680060a13aaf94e2a`，复用的 signed8 datapath SHA 为 `50522c0cd2700f7f852872049533bc31f79ce811ad2ed53da2c1d333cece45e2`。

**本轮实际完成的资格：**外部 Scala overlay 编译，cost/FU × feature0/1 四套真实生成，两态原完整 FU 正例与 identity/wen/high/cancel 负控，以及同 common-FU 边界、同 Nangate45 库/ABC 约束/名义1ns模板的 mapping/STA。31条命令全部结束并回收，其中8次注入返回预期 rc=1，原检查器均通过。四套实际 Products、SignedByteProduct、Reduce 与已合格 signed8 local-03逐字节一致后，才复用其 product SAT；本轮没有重新运行该 SAT，也没有宣称完成全 FU 顺序形式化证明。输入、快照、overlay classes、生成物及原 classpath 的终态检查通过。

| 特性 | signed8 local-03 库面积 | R19/R20 库面积 | 面积变化 | DFF数变化 | r2r arrival / slack（ns） | i2r arrival / slack（ns） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| feature0：dot16关闭 | 15,734.698 | **15,609.678** | −125.020（−0.795%） | 1742→1729（−13） | 1.115933 / −0.194639 | 1.160761 / −0.239520 |
| feature1：dot16开启 | 21,147.798 | **21,040.866** | −106.932（−0.506%） | 1870→1858（−12） | 1.189326 / −0.267167 | 1.209418 / −0.287918 |

面积按同库映射口径保留3位小数；比较基线为真实 signed8 local-03，原 result SHA `19f90c867022ba2259b83fb2600bb56ef7066eda54023cead03c6e35bf23b7d7`。**两态名义1ns均未满足；feature1面积仍比20,000高1,040.866（5.204%）。**五类时序路径和失败 slack 的完整原始报告均保留。该候选取得了小幅实测面积改善，尚未达到面积与时序目标。

**资格边界：**本候选有新的实际源码生成/FU证据和独立 FU 成本记录；尚未做该 R19/R20 候选的真实 parent、整核回归或完整应用测量，既有 signed8 parent PASS 不自动迁移。整核/应用性能和 core PPA 资格保持未授予，也未新增整核构建或运行。

### 证据保全

原始运行目录为 `/home/lizufan/riscv-lab/r5-firstdot-20261026-0056/runs/dot16-rwidth-20261107-main/local-01`。同名 Windows 运行根的 `archive-01/raw.zip` 已于 **19:02:09.042–19:02:16.030 UTC** 完成运输核验，原 host operation 尾号 `888c5d39ff6f0dcc3a199d8547ce8862`，exit=0、cleanup=true。

- ZIP **2,531,093 B**，SHA256 `56eaf882818a8e4dfbc8dd47b2411aaf32ec47b3a4155dab926d974e20397a10`。
- 169份文件、25个目录及1份 manifest，共195个成员；70个已记录 pin 通过，完整成员 CRC/SHA、原件前后 SHA及库存一致性检查通过。
- 源码、生成 SV、映射/STA、原始日志、清单、overlay classes和两份完整 FU binary 均保留；仅10份可重建 `.o/.a` 未重复装入运输包，原件仍在。
- 六份 source-01 文件中，五份与原执行输入及快照对应；`controller-derivation.json` 完整保存，但它未被原执行器 pin/快照，仅作为补充来源文档。外部 baseline/工具链仍通过原输入清单定位，未重新打包或授予资格。

归档终态 `RWIDTH_RAW_ARCHIVE_VERIFIED` 证明运输完整性，不增加功能、父模块、整核或 PPA 资格。

复现源码与合同见 rwidth.py（[存档](../../../../../docs/历史存档说明.md)）、[RWIDTH_CONTRACT.md](signed8/rwidth/RWIDTH_CONTRACT.md)；同目录保留实际两份Scala和精确来源变换。归档发布为 raw.zip（[存档](../../../../../docs/历史存档说明.md)）。原执行host operation为 `49cbde030e5643f0cccfca5cec8a79c1.926cd84ea8935f7415fe78984c8987b8`，18:40:39.029003–18:43:29.133862 UTC、exit0/cleanuptrue。保持原源码作为可回退局部候选，面积收益不足以单独触发生产采用。

## 2026-11-07：CSA 与后 P 前缀候选完成局部算术、FU 和匹配成本验证

**保留 prefix 作为后续接入验证的局部候选。** feature1 的完整独立 FU 库面积为 **17,965.374**，低于 20,000 目标 2,034.626；相对直接 CSA 增加 0.5778%，换得更低的最坏 r2r arrival。两种 feature 的名义 1ns 约束仍未满足。这里没有真实 parent、整核、应用性能或 core PPA 的新资格，前文 signed8 的 parent PASS 不迁移到这两项候选。

### 修改与证明边界

CSA 把每个八项 signed8 half 的部分积压缩到两行 19bit，在原 P 边沿保存这 38bit，替代八个 16bit 乘积；R 继续采用前述 19/20bit 表示。实际固定树包含 512 个部分积、477 个 FA 和 17 个 HA。独立结构检查完整解析生成模块，核对符号取反、校正常数、DAG、每位权重和唯一消费，并逐单元验证布尔恒等，证明该模块全部 (2^{128}) 个二态输入的组合算术。实际还核实无高 carry 舍弃、row0[18]=1、row1[18]=0，支撑 P 后将各行有符号扩展后直接求和。它不是随机 FU 测试，也没有声称 X/Z 或全 FU 顺序等价。

prefix 保留完整 CSA 源码及四套实际 `VDotCarrySaveRows.sv` 字节，只改后 P 的收尾加法：19bit 两行直接做前缀加法；20bit 四行先经过两次 3:2 压缩，再经距离 1/2/4/8/16 的固定前缀网络求模和。实际生成的 `VDotPrefixFinish19/20` 分别与普通模加法进行无约束 SAT，**两个明确 PASS 的范围分别是任意 2×19bit、4×20bit 输入的组合模和**。这不意味着旧乘法 miter 也已通过：后者仍为 **`UNKNOWN_EXTERNAL_TIMEOUT`**，没有反例结论、没有 solver 等价结论，也未重试或延长预算。

两候选都保留原128bit架构输入/输出、低32bit结果扩展及高96bit零、上升沿与同步高有效 valid reset、P/R 两槽、ready/valid、redirect/kill 和完整 control/perf。dot8 在接受时将高 half 两行捕获为零，非法结果由保存的异常状态置零。实际四消费者绑定检查和新 FU 运行核实原 E0 接收、E1 转移、E2 最早响应及无阻塞 II=1；未增加流水级，数据与 metadata 未增复位。

两轮均分别重新构建并运行原完整 feature0/1 FU 套件，计数一致，未转用旧 binary 的 PASS：

| 每轮的实际覆盖 | feature0 | feature1 |
| --- | ---: | ---: |
| 基础算术向量 / 仿真周期 | 10,022 / 31,595 | 10,022 / 53,205 |
| 接受 / 响应 | 23,327 / 22,476 | 43,699 / 42,736 |
| 取消 / reset 丢弃 | 739 / 112 | 835 / 128 |

feature1 另有 20,124 次合法比较、40 次非法比较和 20,043 个混合 II1 区间，首次响应为2周期。每轮两态各执行 identity/wen/high/cancel 四类观察负控：8次预期 exit1 均被原分类器接受。它们验证观察检查器能拒绝错误，不是 RTL 变异覆盖率。

### 同一边界下的实测面积与时序

以下均为完整 `CommonFuCostTop`，220 个命名端口 / 2,888 port bits，使用前文相同 Nangate45 库、工具、ABC 驱动/负载和名义1ns五类 STA 约束。面积单位仍为 **library area units**，arrival/slack 单位为 ns；未做布局布线、功耗或整核综合。

| 候选 | feature | 库面积 | DFF | r2r arrival / slack | i2r arrival / slack |
| --- | --- | ---: | ---: | ---: | ---: |
| CSA local-03 | 0：dot8 | 14,151.998 | 1,639 | 0.902189 / +0.019135 | 1.169631 / −0.243977 |
| CSA local-03 | 1：dot8+dot16 | 17,862.166 | 1,678 | 1.148367 / −0.224108 | 1.246406 / −0.324680 |
| prefix local-01 | 0：dot8 | 14,171.948 | 1,639 | 0.862744 / +0.061775 | 1.172514 / −0.251286 |
| prefix local-01 | 1：dot8+dot16 | 17,965.374 | 1,678 | 1.079437 / −0.156976 | 1.163662 / −0.238006 |

CSA 相对真实 R19/R20 基线的面积分别减少 **1,457.680（9.3383%）**、**3,178.700（15.1073%）**。prefix 相对 CSA 增加 **19.950（0.1410%）**、**103.208（0.5778%）**，DFF 数不变；feature1 的最坏 r2r/i2r arrival 分别下降 68.930ps / 82.744ps。相对本文件原始同 `CommonFuCostTop` 的 feature1 基线 **24,017.406**，prefix feature1 面积累计减少 **6,052.032（25.1985%）**。prefix feature0 的 i2r arrival 反而增加 2.883ps。其余 r2o/i2o/ready 类在这四点均有正 slack，完整五类报告和119个已核恒定端点保留在原证据中；所有 `nominal_setup_met` 仍为 false。

**这些是各次映射后最坏路径类别的比较。** prefix feature0 的最坏 r2r 已迁到控制链：实际 mapped.v 的 `_12323_` / `_12838_` 分别为 `rPacket_ctrl_robIdx_value[4]` / `pPerf_renameTime[0]`，直接摘录与原文件SHA见 endpoint-map.json（[存档](../../../../../docs/历史存档说明.md)）。不能把 0.862744ns 当作原加法路径的新延迟。前 P 源码未变，i2r 最坏起点却从 feature0 src0[19] 迁到 src0[4]、feature1 src1[73] 迁到 src1[75]；综合映射和端点变化不能表述为同一前 P 算法路径获得等量加速。arrival 也不能直接取倒数作为芯片频率。

### 真实执行、失败保留与证据入口

CSA `local-01` 因结构 parser 不接受唯一 firtool 文件头而失败；`local-02` 在编译、四次生成和结构证明通过后，独立乘法 miter 达到外部120s期限，保持 FAILED/UNKNOWN。两个原 result、完整日志和输入均保留，未追认 PASS。固定 v4 `local-03` 原样复用已闭合的六步生成/结构证据，只执行尚未开始的26条 FU/cost 命令（18个 exit0、8个预期注错 exit1），没有重跑生成或乘法 SAT。

- CSA 成功控制器区间为 **19:48:23.106–19:53:41.367 UTC**，终态 `CSA_REUSED_GENERATION_ARITHMETIC_FU_AND_COST_COMPLETE`。原 `local-03/result.json` 109,822B，SHA256 `21510c330817f12c03426ac0ca262331c4ff088d90e33b2be1fefae0c605707a`。
- prefix 控制器区间为 **20:47:37.822–20:51:24.035 UTC**，终态 `PREFIX_GENERATED_ARITHMETIC_FU_AND_COST_COMPLETE`。33条实际命令（25个 exit0、8个预期注错 exit1）包含新的编译、四次生成和两个加法 SAT。原 `local-01/result.json` 205,865B，SHA256 `a0c4dd60fddc001f368b71ec283327f2d7fe0874080ac35304e3debe783116d0`。

两次均使用 CPU1、absolute nice5、单 worker 和1200s总预算；所有子进程均回收、进程组消失，源/工具/classpath/生成物终态身份核对通过。上述时间是内层控制器区间。

| 原始证据包 | 字节数 | 成员 / 已核本地 pin | SHA256 |
| --- | ---: | ---: | --- |
| CSA raw.zip（[存档](../../../../../docs/历史存档说明.md)） | 33,360,816 | 429 / 203 | `448c21c5ab692ade045ac21d0c15d5e4a3738a1aa9701b62360f80b1d33bcaa0` |
| prefix raw.zip（[存档](../../../../../docs/历史存档说明.md)） | 30,765,219 | 242 / 96 | `a711b159fdc6e92805f8c4760ee7d72fd1382691c8c797809382b8572391b0ab` |

两包均完成完整成员 CRC/SHA、原件前后 SHA 与库存一致性核验；各18份可重建 `.o/.a` 未重复入包，原件仍保留。CSA 包含 local-01/02 两次失败及 local-03 固定续接；prefix 保留原乘法 UNKNOWN 日志并指向对应 CSA 包。归档证明运输完整性，不增加功能或 PPA 资格；外部工具链和库依赖由固定清单定位，不宣称包可脱离环境独立运行。

复现入口位于 [CSA](signed8/csa/) 的 `csa.py` / `CSA_CONTRACT.md`（固定续接使用 `--previous-local`）及 prefix.py（[存档](../../../../../docs/历史存档说明.md)） / [PREFIX_CONTRACT.md](signed8/prefix/controller/PREFIX_CONTRACT.md)（使用 `--csa-local`，保留 `controller/../source/` 布局）；恢复包内对应 source/controller 布局、匹配原依赖，并选择全新隔离输出。详细源逆变换保存在原包中：prefix 可恢复完整 CSA 父源码，CSA 可恢复 R19/R20 父源码。回退须恢复匹配的完整源码组合和输入身份，不把某一候选的 PASS 移给另一候选。

**当前选择：**保留 prefix 的局部结果及其较低的 feature1 最坏 r2r arrival，同时保留面积更小的 CSA 回退点；生产默认和原应用实验硬件保持原版本。本轮暂不追加 EDA 或新 parent，工程重心回到 packed-Ws 的真实 EMU 验证。这些库面积与时序结果尚不证明完整应用的50%改善。

## 2026-11-07 23:41 UTC：同一 prefix 候选通过真实父级有限功能验证

**prefix 已取得本次真实 VFEX4 父级已解码请求边界的功能资格。** 这补充前节22:11发布时“尚无新parent”的历史快照，不改写原冻结结果，也不向CSA或其他源码迁移资格。生产默认和应用测量使用的旧f149 EMU均未切换；当前仍无prefix整核、完整应用或父级/core PPA结果。

原host operation `0250d6044ba18f5fd71831ae3131d2ce.e40fda7c58fb6656b3580c4529f40a2f` 的回执 `started_at` / `updated_at` 为 **23:27:06.503066 / 23:41:18.6873119 UTC**，记录执行耗时852.131秒，exit0、cleanup=true、未超时或取消。内层实际记录为23:27:08.814020—23:41:17.676913 UTC，共848.862893秒，小于1200秒预算。使用唯一辅助worker（CPU1、absolute nice5、j1），与原CPU1长跑共享CPU资源；该验证耗时不是应用速度或硬件时延。

原 `parent-01/result.json` **160,379B**，SHA256 `03eb17ce008ab0be25b9d46ddf53a237daa2ee912c817be801ba8a80c6deaa8d`；终态为 `PREFIX_REAL_PARENT_PASS`。`parent_qualified=true`，而 `fullcore_qualified`、`application_performance_qualified`、本次 `cost_qualified` / `core_cost_qualified` / `performance_measured` 均为false。resident、原cache和生产默认未改，新增整核构建及运行均为0。原乘法miter的 `UNKNOWN_EXTERNAL_TIMEOUT` 保持原义。

### 受测实现与父级边界

实际复用前节已完成prefix局部结果的完整23类overlay：datapath `1d02d8a34772e7d9b9947f997f32465f3e946f4b24cacc66159eef7ee10ab3bb`、wrapper `912c1a038ef8e9a1ac56cfa349161ae1c582d763acfce5352b08ebde2a227f92`，候选源码未重编或替换。只在外部目录重新编译原父级harness，再生成和构建本次两份父级binary。

保留上升沿驱动、同步高有效valid复位、128bit接口、原ClockGate/DIV及三路写回、两弹性槽和无阻塞E2/II1；P每半区两条19bit row，R为19/20bit，dot8高半置零、低32bit符号扩展及高96bit零保持。输入为已解码请求，本测试不覆盖整核译码、Rename、RF和ROB退休。

两态各56个实际SV/V，与固定旧父级比较：各51件保留文件大小/SHA不变，包括ClockGate、DIV和其余父级；恰好删除Products/Reduce、增加CSA及对应Finish19/20，其字节与已验证局部模块一致。既有变化仅为VDotElastic、LogPerf和extern。wrapper公开接口、102项有序非数据更新右值及941bit shadow的有限比较通过；feature1实际生成记录包含唯一 `fuOpType==9'h1` 条件、四条P row和正确20bit行扩展。此静态比较不覆盖全部if/clock guard，不称为完整顺序形式化等价。

extern仅增加两个精确模块注释；LogPerf沿用原v3三独立完整块比较规则，只允许对象标签和三块排列，区域外字节不变。同一时刻多条错误的日志先后可能改变，不声称诊断文本完全逐字相同。两态新生成清单各58项，含56个SV/V、资源表和filelist，原控制器已经核对完整资源身份。

### 本次实际覆盖

| 覆盖 | feature0：dot8 | feature1：dot8+dot16 |
| --- | ---: | ---: |
| 原套件周期 / 分组 | 38,602 / 14 | 39,100 / 14 |
| 接受 | 14,781 | 14,931 |
| 响应 / 取消 / reset丢弃 | 14,292 / 426 / 63 | 14,414 / 446 / 71 |
| metadata输入 / 输出观察 | 14,781 / 17,567 | 14,931 / 17,815 |
| metadata walking-one / zero | 577 / 577 | 577 / 577 |
| 新增接受 / 响应 / 取消 / reset丢弃 | 16 / 16 / 0 / 0 | 166 / 138 / 20 / 8 |
| 原观察负控类别 | 20 | 20 |

两态总账和三个FU各自的接受/终止账均闭合。feature1新增64个混合stream逐例记录2周期响应、63个相邻接受间隔为1，并有8个新增reset状态case；不外推为任意stall下固定两周期。

共96条实际命令，56个exit0和40个观察注错exit1；两态各20类负控均由紧随的原分类checker成功返回0来确认。注错命令记录的 `expected_exit` 实为null，不能写成runner直接设置expected_exit=1。这些是观察检查器的负控，不是20种RTL变异覆盖。原59项checker自测（14个NegativeGateTests、45个TraceTests）、两态lint/build、完整positive、事务replay、577bit audit及新增coverage均通过。

96个子命令均记录reaped/group_absent=true；输入、生成物、基础classpath、完整overlay终态核对通过。`inputs.json`实际记录893个originals及22个snapshot，`final-artifact-pins.json`记录177项本次输出。独立复核直接核对原result、两态boundary/清单/metadata/coverage和checker自测日志，未把源码准备阶段的结论代替真实执行。

### 原件与复现入口

复现入口为 prefix_parent.py（[存档](../../../../../docs/历史存档说明.md)）、parent_binding.py（[存档](../../../../../docs/历史存档说明.md)） 和冻结的 [PARENT_CONTRACT.md](signed8/prefix/parent/PARENT_CONTRACT.md)。合同仍保留运行前的准备状态；本节记录其实际执行结果。调用时沿合同提供既有repo/cost/parent根、对应prefix local-01和固定result SHA，输出必须为全新隔离目录；不能覆盖当前已闭合parent-01。

完整 parent/raw.zip（[存档](../../../../../docs/历史存档说明.md)） 为 **43,659,939B**，SHA256 `b114b7eb83f4f08b855eb5cac0b0f16103b2620e04dc2cdb5df1c6534daeb2e4`；audit.json（[存档](../../../../../docs/历史存档说明.md)） 为6,061B，SHA256 `9a9c08805178e98795394e19e7a4063f74eb0f8d12b416aeeb505ce2bf5dc74a`。400份文件、33个目录及1份manifest共434成员，保留192,505,681B原始内容，**零省略、原件零删除**。两份完整binary、生成RTL/C++、harness/classes/checker源、正常和全部观察失败日志、metadata、输入清单、原host回执、合同及审查均保留，`.o/.a`亦未省略。

214个去重本地pin、231项完整长度、全成员CRC/SHA/readback及原树前后内容和库存一致性均核验通过。893项originals中3项是包内执行源，另890项外部依赖只保留原路径/SHA；基础classpath等清单原文完整入包，不重新展开缓存或外部工具链。该包不声明脱离原环境即可独立重建。

运输原host为 `0250d6044ba18f5fd71831ae3131d2ce.5853103d914a7bda5ec67c622c8534f3`；回执started_at / updated_at为11-07 23:59:44.4142115 / 11-08 00:00:48.3071855 UTC，记录耗时63.811秒，exit0/cleanup=true。内层为23:59:47.180682—00:00:46.760867 UTC，终态 `PREFIX_PARENT_RAW_ARCHIVE_VERIFIED`。这只证明运输完整性，没有重跑checker、构建、guest或EDA，不增加功能/性能资格。audit中沿用的`source_evidence.host_finished`字段明确取原父级host的`updated_at`，不是另一次进程停止时刻测量。

### 当前取舍

前节feature1 FU库面积 **17,965.374** 及r2r/i2r arrival **1.079437 / 1.163662ns**仍是相同prefix的局部结果；本次父级PASS增加采用依据，但不改变名义1ns负slack，也不把局部库面积与旧EMU应用周期拼成已测组合。

当前未启动新prefix整核：现有build入口会写resident的build/out及根目录元数据，旧resume又绑定原FAILED、生成物和原初态；单独覆盖BUILD_DIR尚不能证明完整隔离。复用原classpath/overlay、在外部cwd生成SimTop再接原后处理与Clang链，是可研究的窄路线，目前未实测。11-07 23:59 UTC依据人工补充授权，仅安排独立目录中的薄适配入口准备，未把它视为已经可靠的一次执行命令，也未启动新生成或整核任务；后续依据实际实现和资源另作判断，不阻塞当前交付。即便新六例smoke通过，也不自动取得完整随机/非法/退休、应用性能或时序资格。保留当前已闭合证据及CSA回退点，优先完成原四臂forward和人工要求的代码/指标整理。

## 2026-11-08 02:52 UTC：Pgroup 与唯一 D800 对照闭合，保留原 prefix

**不替换原 prefix，不继续 P 层排序或 ABC 目标扫描。** Pgroup 的新算术/FU证据成立，但目标 feature1 的最差输入路径和面积均退步；D800 的同RTL对照只改善1.757ps输入路径slack，不能抵偿新增库面积，也没有解决1ns约束。两项原件保留为可追溯的未采用试验，不能把“不采用”改写成算术或FU失败。

### Pgroup 的实现与真实验证

Pgroup 只调整原 CSA 压缩树的列内分组顺序：以压缩深度、门深度及稳定次序排序，将最晚输入置于全加器的第三输入。仍是每半区512个部分积、477个FA、17个HA及原Baugh–Wooley符号修正；P的两条19bit row、R19/R20、128bit架构接口、原上升沿/同步有效位复位、两弹性槽、E2最早响应与无阻塞II1保持。后P前缀源码及wrapper不变。源级最长压缩链10→9、单位门深30→22是结构统计，不是映射时延或应用收益。

候选 datapath SHA256 `1f9a4c807b30b8aa769e65595ce6b54619b190a5f2b5af1d531413de9970b90c`；实际新CSA SV SHA256 `889066a85ec8c169dca78c4532c5e3cc6a1b458decbad3e2d452b2355e052213`。结构检查完整解析新生成模块、验证逐单元布尔恒等、权重、唯一消费及DAG，覆盖全部2^128个二态输入；核实无高carry舍弃及row0[18]=1、row1[18]=0。两个实际Finish19/20模块与原prefix已证明字节相同，严格复用其无约束组合加法SAT；新乘法miter未运行，旧 `UNKNOWN_EXTERNAL_TIMEOUT` 仍保留，未转写为PASS。

本次实际重新编译overlay，生成cost/FU × feature0/1，运行两态原完整FU套件与8个观察注错，并完成两态mapping/STA。32个子命令中24个exit0、8个注错exit1，原分类器均接受；全部reaped/group_absent，输入、生成物和原classpath未变。两态各10,022条基础算术向量，feature1额外20,124次合法和40次非法比较；不把观察注错数量当作RTL变异覆盖率。没有新的parent、整核、应用或core PPA资格。

原host operation `0250d6044ba18f5fd71831ae3131d2ce.b4ac282ef8b9fff93694e3a5263d0bb5` 于02:31:53.7487—02:32:43.804 UTC结束，exit0/cleanup=true，未超时或取消。内层02:31:55.595912—02:32:44.022702 UTC；CPU affinity[2]为**单核**、nice5。原 `local-01/result.json` 为208,017B，SHA256 `0502f877c833cc4d25ab955ed4273f3e54b3b48ed9acbc57677bfdc0ffabc026`，状态 `PGROUP_GENERATED_ARITHMETIC_FU_AND_COST_COMPLETE`。

### 同边界映射/STA的选择依据

仍使用完整CommonFuCostTop的220端口/2,888bit，原Nangate45典型库、工具身份、驱动/负载和1ns五类setup模板。**面积单位为library area units，不能自行标为μm²。** 到达时间和slack单位为ns，未做布局布线、功耗或整核综合。

| 实际候选 / 映射目标 | feature | 库面积 | DFF | r2r arrival / slack | i2r arrival / slack |
| --- | --- | ---: | ---: | ---: | ---: |
| 原prefix / D1000 | 0 | 14,171.948 | 1,639 | 0.862744 / +0.061775 | 1.172514 / −0.251286 |
| Pgroup / D1000 | 0 | 14,171.682 | 1,639 | 0.886941 / +0.035033 | 1.167782 / −0.247012 |
| 原prefix / D1000 | 1 | 17,965.374 | 1,678 | 1.079437 / −0.156976 | 1.163662 / −0.238006 |
| Pgroup / D1000 | 1 | 18,006.338 | 1,678 | 1.039090 / −0.113918 | 1.167922 / −0.247152 |
| 原prefix / D800 | 1 | 18,036.928 | 1,678 | 1.079437 / −0.156976 | 1.161906 / −0.236249 |

Pgroup feature1库面积增加40.964（约0.2280%），r2r slack改善43.058ps，但更差的i2r slack恶化9.146ps。feature0存在小幅面积及i2r改善、r2r退步，不能笼统写成所有指标都变差。Pgroup最坏i2r起点换成src0[30]；虽然单元输出弧数22→19，路径仍出现连续8个XOR/XNOR，合计0.499031ns，单元弧总delay反增4.269ps，端点setup要求也更严。R源码及实际Finish模块未变，r2r差异包括后续映射和最坏路径选择，不能归因为新的R算法加速。两态仍未满足名义1ns。

唯一D800试验严格复用原prefix feature1四份RTL，工具、库和STA约束不变，仅把ABC `-D 1000` 改为 `-D 800` 并使用隔离输出。它的两条map/STA命令均exit0并回收，原输入未变。库面积增加71.554（约0.3983%），i2r slack只改善1.757ps，仍差236.249ps；r2r仍差156.976ps，另外三类路径均与D1000相同。最坏i2r起点变为src0[83]，不能称为同一输入路径提速。ABC目标是映射参数，不替代包含I/O delay、uncertainty及setup的OpenSTA判断。

D800原host operation `0250d6044ba18f5fd71831ae3131d2ce.f29e7345c762e39ad12bf4facf976aca` 于02:52:13.3950894—02:52:22.4671668 UTC结束，9.013秒、exit0/cleanup=true，CPU affinity[2]单核nice5；两条实际子命令均reaped/group_absent。原 `local-01/result.json` 为69,083B，SHA256 `ccf63f790256bdc37f74550012d0fe037490523e8dd35d42064dc0f2ad271735`，状态 `PREFIX_FEATURE1_MAP800_COST_COMPLETE`。`mapped_netlist_equivalence_tested=false`明确保持：原RTL功能证据不转授为新映射网表等价PASS；没有新RTL编译、FU、EMU或应用测量。

### 证据与复现身份

| 完整原始包 | 字节数 | 原始文件 / 原始字节 | SHA256 |
| --- | ---: | ---: | --- |
| Pgroup raw.zip（[存档](../../../../../docs/历史存档说明.md)） | 32,287,296 | 244 / 79,632,916 | `a68751a9a188a2d3cdfc084b09a11470a2b75cbc9522370c7ef8cbc3bf267919` |
| D800 raw.zip（[存档](../../../../../docs/历史存档说明.md)） | 651,174 | 34 / 9,462,839 | `6cc26a67697aa5ac02c2c99110e3850592a615e5f362d8e862c0fdb27c663892` |

两包均零省略、原件零删除；逐成员长度/SHA/CRC及原树前后库存和内容核验通过，记录的全部进程组不存在。Pgroup归档operation尾号 `.97eebcc1efc08d580921c5c4130e0b07`，D800为 `.fc1b60fde2ae4c8c92734d00cc62d581`，均exit0/cleanup=true，未重跑EDA或guest。归档只证明运输完整性，不增加功能资格。

原件分别保存在resident的 `runs/dot16-prefix-pgroup-20261108-main/{input-01,local-01}` 与 `runs/dot16-prefix-map800-20261108-main/{input-01,local-01}`，Windows对应runs根保存archive、原host回执、启动/归档脚本和审查。Pgroup复现入口见 pgroup.py（[存档](../../../../../docs/历史存档说明.md)） 与 [PGROUP_CONTRACT.md](signed8/prefix/pgroup/controller/PGROUP_CONTRACT.md)，保留controller/../source布局；D800见 map800.py（[存档](../../../../../docs/历史存档说明.md)） 与 [CONTRACT.md](signed8/prefix/map800/CONTRACT.md)。脚本保留实际执行时的固定身份和路径；再现必须使用新隔离输出及对应的新实验身份，不覆盖既有输出、不自动重放已经闭合的控制器。外部baseline、库、工具链和classpath仍由原清单绑定，不宣称脱离原环境独立重建。

原prefix源码、已取得的局部算术/FU/真实parent资格及CSA回退点保持。当前整核主线为单独的core-build-02；本节没有为在途构建或后继六用例预先赋予PASS，也不改变稳定生产默认或已交付的NQ/f149软件结果。
