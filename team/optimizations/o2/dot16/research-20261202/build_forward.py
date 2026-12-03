"""Build a relocated first-forward guest using archived fixture bytes and objects."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Expected one occurrence of {before!r}")
    return text.replace(before, after)


def profile(source):
    include = source / "consumer.inc"
    text = include.read_text()
    anchor = "__attribute__((noinline)) static float* consumer_dot16_quantize_cache("
    older, target = text.split(anchor)
    target = replace_once(target, "// SwiGLU non-linearity",
                          "uint64_t start_swiglu = research_cycles();\n        // SwiGLU non-linearity")
    target = replace_once(target, "route_dot16(s->xb, &s->hq, w->w2",
                          "research_swiglu[l] = research_cycles() - start_swiglu;\n        route_dot16(s->xb, &s->hq, w->w2")
    call = "route_dot16(s->logits, &s->xq, w->wcls, dim, p->vocab_size);"
    target = replace_once(target, call, "uint64_t start_classifier = research_cycles();\n    " + call
                          + "\n    research_classifier = research_cycles() - start_classifier;")
    support = ('uint64_t research_swiglu[6], research_classifier;\n'
               'static inline uint64_t research_cycles(void) {\n'
               '    uint64_t t; __asm__ volatile("fence iorw,iorw\\nrdcycle %0\\nfence iorw,iorw"'
               ' : "=r"(t) :: "memory"); return t;\n}\n')
    include.write_text(older + support + anchor + target)
    main = source / "main.c"
    text = main.read_text()
    output = ('extern uint64_t research_swiglu[6], research_classifier;\n'
              '    if (uart) {\n'
              '        printf("PROFILE classifier=%u\\n",(unsigned)research_classifier);\n'
              '        for (unsigned l=0;l<6;++l) printf("PROFILE layer=%u swiglu_quant=%u\\n",'
              'l,(unsigned)research_swiglu[l]);\n    }\n    ')
    main.write_text(replace_once(text, "complete_compare();", output + "complete_compare();"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path)
    parser.add_argument("am", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--study", action="store_true")
    parser.add_argument("--direct-scales", action="store_true", help="borrow offline scale fields in the original model extents")
    parser.add_argument("--compact-model", type=Path, help="link only the packed tensors and reconstruct embeddings on demand")
    parser.add_argument("--prompt-prefill", action="store_true", help="add a last-logits method for known prompt tokens")
    parser.add_argument("--prompt-kv-only",action="store_true",help="finish intermediate known prompt positions after writing all layer keys and values")
    parser.add_argument("--fast-attention", action="store_true", help="include uninstrumented compact decode and last-logits paths with ordered RVV attention")
    parser.add_argument("--prefix-fork", type=Path, help="add uncached, cache-miss and cache-hit three-token requests using the qualified two-branch oracle")
    parser.add_argument("--greedy",action="store_true",help="include exact dense and bounded argmax consumers for temperature-zero decode")
    parser.add_argument("--seed-bounds",type=Path,help="use a verified offline projection table in the greedy consumer")
    parser.add_argument("--attention-state", type=Path, help="replay the final position in an oracle with a saved previous state")
    parser.add_argument("--ordered-softmax",action="store_true",help="add ordered RVV softmax to checkpoint or continuous attention methods")
    parser.add_argument("--fusion-combinations", action="store_true",
                        help="include grouped activation on packed and continuous-classifier routes")
    parser.add_argument("--w2-scale-reuse",action="store_true",help="pack only the six K=768 W2 tables in a common NQ/PQ reuse guest")
    parser.add_argument("--quad", action="store_true", help="also compile the private group-dot opcode")
    parser.add_argument("--capture", action="store_true", help="copy each layer's activation and GS32 outputs")
    parser.add_argument("--segments", action="store_true", help="measure each SwiGLU+Q and classifier interval")
    parser.add_argument("--layer-fixture",type=Path,help="build a small target for the six captured layers")
    parser.add_argument("--schedule-probe",action="store_true",help="time the group-dot schedule with a restricted exact fixture")
    parser.add_argument("--stream-probe",action="store_true",help="time the classifier schedule across sixteen distinct panels")
    parser.add_argument("--pack-only",action="store_true",help="separately measure model binding and both scale transforms")
    parser.add_argument("--classifier-probe",action="store_true",help="measure panel, tail-only and contiguous classifiers on the upstream position-0 activation")
    parser.add_argument("--reuse-oracle", type=Path, help="longer common-ELF plain study using an upstream oracle result.json")
    args = parser.parse_args()
    if args.seed_bounds and not args.greedy:
        parser.error("--seed-bounds requires --greedy")
    if args.ordered_softmax and not (args.attention_state or args.fast_attention):
        parser.error("--ordered-softmax requires --attention-state or --fast-attention")
    if args.prompt_kv_only and not args.fast_attention:
        parser.error("--prompt-kv-only requires the compact --fast-attention prompt entry")
    if (args.prompt_prefill or args.fast_attention) and not args.compact_model:
        parser.error("compact prompt and attention paths require --compact-model")
    if args.prefix_fork and (not args.fast_attention or args.reuse_oracle or args.attention_state):
        parser.error("--prefix-fork requires --fast-attention with the standard compact fixture")
    if args.greedy and (not args.fast_attention or args.reuse_oracle or args.attention_state or args.prefix_fork):
        parser.error("--greedy uses the standard compact --fast-attention fixture")
    if args.attention_state and (not args.compact_model or args.prompt_prefill or args.fast_attention or args.reuse_oracle):
        parser.error("--attention-state requires a compact guest for one explicit position")
    direct_layout = args.direct_scales or args.compact_model is not None
    if args.direct_scales and args.compact_model:
        parser.error("choose one serialized model format")
    if direct_layout and (not args.study or any((args.profile, args.quad, args.capture, args.segments, args.layer_fixture,
            args.schedule_probe, args.stream_probe, args.pack_only, args.classifier_probe, args.direct_scales and args.reuse_oracle,
            args.fusion_combinations, args.w2_scale_reuse))):
        parser.error("the serialized model requires a plain --study guest")
    if args.fusion_combinations and (not args.study or any((args.quad, args.w2_scale_reuse, args.layer_fixture,
                                                            args.pack_only, args.schedule_probe, args.classifier_probe))):
        parser.error("--fusion-combinations requires a full forward study")
    if args.w2_scale_reuse and (not args.study or any((args.quad,args.capture,args.segments,args.layer_fixture,
                                                        args.pack_only,args.schedule_probe,args.classifier_probe))):
        parser.error("--w2-scale-reuse requires a plain --study reuse guest")
    seed, am, out = (p.resolve() for p in (args.seed, args.am, args.out))
    if digest(seed / "first-forward-w2np.elf") != "62a73b9d16cea43ad03eec3ec09b27edfab7da90ce895d33baa72bf9d84723c4":
        raise ValueError("Unexpected seed ELF")
    out.mkdir(parents=True, exist_ok=False)
    source = out / "source"
    shutil.copytree(seed / "source", source)
    old_root = "/home/lizufan/riscv-lab/r5-firstdot-20261026-0056/runs/dot16-w2-forward-20261107-main/build-01"
    old_am = "/home/lizufan/riscv-lab/t17-clean-20261024-0854/clean-02/xs-env/nexus-am"
    fixture = source / "fixture.S"
    fixture.write_text(fixture.read_text().replace(old_root + "/fixture/", str(seed / "fixture") + "/"))
    if args.profile and args.study:
        parser.error("use standalone --profile or --study")
    if args.reuse_oracle and (not args.study or args.quad or args.capture or args.segments or args.layer_fixture or args.pack_only or args.schedule_probe or args.classifier_probe):
        parser.error("--reuse-oracle requires plain --study")
    if args.classifier_probe and (not args.study or args.quad or args.capture or args.segments or args.layer_fixture or args.pack_only or args.schedule_probe):
        parser.error("--classifier-probe requires plain --study")
    if args.schedule_probe and (not args.quad or args.layer_fixture):
        parser.error("--schedule-probe requires --study --quad")
    if args.stream_probe and not args.schedule_probe:
        parser.error("--stream-probe requires --study --quad --schedule-probe")
    if args.pack_only and (not args.study or args.quad or args.layer_fixture or args.capture or args.segments):
        parser.error("--pack-only requires plain --study")
    if args.quad and not args.study:
        parser.error("--quad requires --study")
    if (args.capture or args.segments) and (not args.study or (args.capture and args.segments)):
        parser.error("choose one of --study --capture and --study --segments")
    if args.study:
        from study_forward import prepare
        prepare(source, args.quad, args.w2_scale_reuse, args.fusion_combinations, direct_layout)
        from token_sequence import prepare as prepare_tokens
        prepare_tokens(source, args.reuse_oracle,explicit_prompt=args.prompt_kv_only)
        if direct_layout:
            from small_layout.direct_guest import prepare_guest
            prepare_guest(source)
        if args.compact_model:
            from small_embedding.compact_guest import prepare as prepare_compact
            compact_receipt = prepare_compact(source, args.compact_model, seed/"fixture")
            if args.prompt_prefill or args.fast_attention:
                from small_embedding.prefill_guest import prepare as prepare_prefill
                prepare_prefill(source,fast_attention=args.fast_attention,kv_only_prompt=args.prompt_kv_only,ordered_softmax=args.ordered_softmax)
            if args.prefix_fork:
                from prefix_cache.guest import prepare as prepare_prefix
                fork = prepare_prefix(source,seed/"fixture",args.prefix_fork)
            if args.greedy:
                from greedy_bound.guest import prepare as prepare_greedy
                greedy=prepare_greedy(source,seed/"fixture",args.seed_bounds)
            if args.attention_state:
                from attention.checkpoint import prepare as prepare_attention
                checkpoint = prepare_attention(source,args.attention_state,args.ordered_softmax)
        if args.reuse_oracle:
            shutil.copyfile(args.reuse_oracle, out/"reuse-oracle.json")
        if args.capture or args.segments:
            from observe_forward import prepare as observe
            observe(source, args.capture, args.fusion_combinations)
        if args.layer_fixture:
            from layer_guest import prepare as layers
            layers(source,args.layer_fixture)
        if args.schedule_probe:
            import sys
            sys.path.insert(0,str(Path(__file__).resolve().parent/"multi"))
            from schedule_guest import prepare as schedule
            schedule(source, stream=args.stream_probe)
        if args.pack_only:
            from pack_guest import prepare as packing
            packing(source,seed/"fixture")
        if args.classifier_probe:
            from classifier_guest import prepare as classifier
            classifier(source,seed/"fixture")
    if args.profile:
        profile(source)
    pins = {}
    for p in [*sorted((seed / "fixture").glob("*.bin")), *sorted(source.rglob("*")),
              am / "am/build/am-riscv64-xs.a", am / "libs/klib/build/klib-riscv64-xs.a",
              Path("/usr/riscv64-linux-gnu/lib/libm.a")]:
        if p.is_file():
            pins[str(p)] = digest(p)
    (out / "input-hashes.json").write_text(json.dumps(pins, indent=2) + "\n")
    for name in ("gs32.o", "quantize.o", "paired16.o", "dot16.o", "w2_np.o"):
        (out / name).symlink_to(seed / name)
    commands = []
    for stage in ("consumer-compile", "consumer-combine", "target-build"):
        original = json.loads((seed / (stage + ".command.json")).read_text())["argv"]
        cmd = [arg.replace(old_root, str(out)).replace(old_am, str(am)) for arg in original]
        commands.append(cmd)
        (out / "commands.json").write_text(json.dumps(commands, indent=2) + "\n")
        with (out / (stage + ".log")).open("wb") as log:
            subprocess.run(cmd, cwd=out, stdout=log, stderr=subprocess.STDOUT, check=True)
        if stage == "consumer-combine":
            shutil.copyfile(out / "consumer-first-forward-w2np.o", source / "consumer-first-forward-w2np.o")
    binary, elf = out / "first-forward-w2np.bin", out / "first-forward-w2np.elf"
    symbols = {}
    for line in subprocess.check_output(["riscv64-linux-gnu-nm", "-n", elf], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3:
            symbols[fields[2]] = int(fields[0], 16)
    offset = symbols["target_control"] - symbols["_start"]
    image = bytearray(binary.read_bytes())
    if image[offset:offset+12] != bytes.fromhex("030000000000000001000000"):
        raise ValueError("Unexpected method/control identity")
    if args.reuse_oracle:
        from token_sequence import load_oracle
        final, count = load_oracle(args.reuse_oracle)
        gold_offset = symbols["fixture_gold_last"] - symbols["_start"]
        if (image[gold_offset:gold_offset+final.stat().st_size] != final.read_bytes() or
                len(image) > 128*1024**2 or symbols["_heap_start"] >= 0x88000000):
            raise ValueError("Embedded last state or guest memory bounds mismatch")
    if args.compact_model:
        from small_embedding.compact_guest import COMPACT_NQ
        image[offset:offset+4] = COMPACT_NQ.to_bytes(4,"little")
    else:
        image[offset:offset+4] = (0x44313651).to_bytes(4, "little")
    selected = out / "nq.bin"
    selected.write_bytes(image)
    result = dict(elf=digest(elf), common_bin=digest(binary), nq=digest(selected),
                  profile=args.profile, study=args.study, quad=args.quad, capture=args.capture,
                  segments=args.segments, pack_only=args.pack_only, schedule_probe=args.schedule_probe, stream_probe=args.stream_probe,
                  layer_fixture=bool(args.layer_fixture), trap=hex(symbols["full_success_trap"]), method_offset=offset)
    if args.reuse_oracle:
        result.update(reuse_tokens=count, oracle_sha256=digest(out/"reuse-oracle.json"), final_state_sha256=digest(final))
        if args.prompt_kv_only:
            ids=[v["token"] for v in json.loads((out/"reuse-oracle.json").read_bytes())["positions"]]
            start=symbols["token_ids"]-symbols["_start"]
            if image[start:start+count*4]!=b"".join(v.to_bytes(4,"little") for v in ids):
                raise ValueError("Linked prompt differs from the upstream token sequence")
            result["prompt_table_tokens"]=count
    if args.direct_scales:
        from small_layout.model_layout import scale_fields
        if ("panel_scales" in symbols or "w2_scales" in symbols or
                symbols["fixture_tail_scales"] % 64 or
                any((symbols["fixture_weights"] + field[0]) % 64 for field in scale_fields())):
            raise ValueError("Expected aligned, immutable model fields and no runtime scale caches")
        result["direct_scale_inputs"] = [digest(seed / "fixture" / name) for name in ("weights.bin", "tail-scales.bin")]
    if args.compact_model:
        if (symbols["compact_model"] % 64 or symbols["compact_end"]-symbols["compact_model"] != compact_receipt["model_bytes"] or
                any(name in symbols for name in ("fixture_weights","fixture_embedding","fixture_packed","fixture_tail_scales",
                    "fixture_w2_packed","panel_scales","w2_scales","research_scale_format"))):
            raise ValueError("Linked program retains redundant model storage or has a misaligned compact file")
        result["compact_model"] = compact_receipt
        if args.prompt_prefill or args.fast_attention:
            result["prompt_prefill"] = True
        if args.prompt_kv_only:result["known_prompt_last_layer_kv"]=True
        if args.fast_attention:
            from attention.live import SCORES_MIN_CONTEXT
            result["fast_attention"] = dict(scores_min_context=SCORES_MIN_CONTEXT, values_min_context=1)
        if args.prefix_fork:
            head = symbols["fixture_prefix"] - symbols["_start"]
            if (symbols["fixture_prefix_end"]-symbols["fixture_prefix"]!=fork["entry_bytes"] or
                    int.from_bytes(image[head:head+8],"little")!=symbols["compact_model"] or
                    digest(source/"prefix-kv.bin")!=hashlib.sha256(image[head+24:head+fork["entry_bytes"]]).hexdigest()):
                raise ValueError("Linked KV entry differs from the qualified two-token prefix")
            result["prefix_fork"] = fork
        if args.greedy:
            start=symbols["greedy_tile_norms"]-symbols["_start"]
            if hashlib.sha256(image[start:start+greedy["norm_bytes"]]).hexdigest()!=greedy["norm_sha256"]:
                raise ValueError("Linked classifier bounds differ from the immutable model")
            result["greedy"]=greedy
            if args.seed_bounds:
                start=symbols["greedy_seed_table"]-symbols["_start"]
                receipt=greedy["seed_table"]
                if hashlib.sha256(image[start:start+receipt["table_bytes"]]).hexdigest()!=receipt["table_sha256"]:
                    raise ValueError("Linked competitor table differs from verified offline bounds")
        if args.attention_state:
            for symbol, key in (("research_previous_state","previous_sha256"),("fixture_gold","final_sha256")):
                loc = symbols[symbol] - symbols["_start"]
                if hashlib.sha256(image[loc:loc+3691424]).hexdigest()!=checkpoint[key]:
                    raise ValueError("Linked replay state differs from upstream")
            result["attention_state"] = checkpoint
        if args.ordered_softmax:
            if digest(Path("/usr/riscv64-linux-gnu/lib/libm.a"))!="fab30dd1171318d09d987f7f84a9542e2b0504b27bca4170ddc22454c6b8041b":
                raise ValueError("Ordered softmax requires the qualified RISC-V expf table and fused polynomial")
            result["ordered_softmax"]=True
    if args.classifier_probe:
        result.update(classifier_probe=True, classifier_fixture=digest(out/"classifier-fixture.json"))
    if args.fusion_combinations:
        result["fusion_combinations"] = True
    if args.w2_scale_reuse:
        if "panel_scales" in symbols or "w2_scales" not in symbols:
            raise ValueError("Expected only the six W2 scale tables in the linked guest")
        result.update(w2_scale_reuse=True)
    (out / "build-result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
