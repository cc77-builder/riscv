"""Offline adversarial checks against an actual C8 guest and three completed runs."""
from pathlib import Path
import copy
import json
import re
import time
import tempfile
import unittest
import zipfile
from audit import check_ref,image_hashes
from bundle import verify
import area
import alu_review
import wide_review
import kit_review
import decode_review
import stock_check
import model_kit
from exclusive import MAX, headroom
from common import HERE,digest,symbols
from core import java_heap
from budget import decisions, host
from run import decode,materialize
from report import delta,grouped,matched,segment,trial
from rtl.pathcheck import absent
from rtl.logic_cut import normalized


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root=Path(cls.tmp.name)
        with zipfile.ZipFile(HERE/"evidence/c8-prefix.zip") as z:
            z.extractall(cls.root)
        cls.build=cls.root/"c8-02"
        cls.data=json.loads((cls.build/"cases.json").read_text())
        cls.good=(cls.root/"c8b-prefix-dot16/stdout.log").read_text()
        cls.row=re.search(r"^LAB .*",cls.good,re.M)[0]
        cls.ref=cls.data["cases"]["dot16"]
        cls.trap=cls.data["trap"]

    def test_paired_cycles(self):
        self.assertEqual(len(check_ref(self.build,self.data)),4)
        for name,total in (("dot8",38325),("dot16",22346),("rvv",43685)):
            log=(self.root/("c8b-prefix-"+name)/"stdout.log").read_text()
            result=decode(log,0,0,self.data["cases"][name],self.trap)
            self.assertEqual(result["status"],"PASS")
            self.assertEqual(sum(r["cycles"] for r in result["records"][1:]),total)

    def test_host_rejects_corrupt_evidence(self):
        for mutate in (lambda d:d["negatives"].clear(),lambda d:d["cases"]["dot16"].update(native="0"*64),
                       lambda d:d["cases"]["rvv"]["records"][0].__setitem__(5,42),
                       lambda d:d.update(uart=d["selector"])):
            bad=copy.deepcopy(self.data)
            mutate(bad)
            with self.assertRaises(ValueError):
                check_ref(self.build,bad)

    def test_bad_logs(self):
        for bad in (self.good.replace("Difftest enabled","Difftest disabled"),
                    self.good.replace("0x80000028","0x800000280"),self.good+"\nHIT BAD TRAP\n",
                    self.good.replace(self.row,"",1),self.good.replace(self.row,self.row+"\n"+self.row,1),
                    self.good.replace(self.row,self.row[:-2]+"00",1),self.good+"\nLAB junk\n"):
            with self.assertRaises(ValueError):
                decode(bad,0,0,self.ref,self.trap)
        for code,stderr in ((1,0),(0,1)):
            with self.assertRaises(ValueError):
                decode(self.good,code,stderr,self.ref,self.trap)

    def test_bounded_images(self):
        nm=symbols(self.build/"guest.elf")
        source=self.build/"guest.bin"
        image_hashes(source,self.data,nm)
        for name,case in self.data["cases"].items():
            target=self.root/("measured-"+name+".bin")
            materialize(source,target,self.data,case,nm)
            self.assertEqual(digest(target),case["native"])
            with self.assertRaises(FileExistsError):
                materialize(source,target,self.data,case,nm)
        self.assertEqual(digest(source),self.data["base"])
        negative=next(iter(self.data["negatives"]))
        for change in (dict(offset=-1<<32),dict(symbol="uart",offset=2),
                       dict(symbol="selector",offset=0),dict(image="f"*64)):
            d=copy.deepcopy(self.data)
            d["negatives"][negative].update(change)
            with self.assertRaises(ValueError):
                image_hashes(source,d,nm)
        with self.assertRaises(ValueError):
            materialize(source,self.root/"overlap.bin",self.data,self.ref,dict(nm,uart=nm["selector"]+1))
        with self.assertRaises(ValueError):
            materialize(source,self.root/"bad.bin",self.data,dict(self.ref,image="f"*64),nm)

    def test_retirement_mismatch_is_distinct(self):
        r=self.row.split()
        r[6]=f"{int(r[6],16)+1:x}"
        evidence=self.good.replace(self.row," ".join(r),1)
        result=decode(evidence,0,0,self.ref,self.trap)
        self.assertEqual(result["status"],"COUNTER_MISMATCH")
        self.assertEqual(result["records"][0]["instret_diff"],1)

    def test_host_pressure(self):
        from budget import can_launch
        self.assertTrue(can_launch(8200,5888,4,9))
        self.assertFalse(can_launch(8191,5120,4,12))
        self.assertFalse(can_launch(9500,5800,9,8))
        self.assertFalse(can_launch(10500,6100,5,14))
        self.assertTrue(can_launch(7800,6300,2,4))
        for n in (4096,4480,5120,5760,6144):
            flags=java_heap(n)
            cap,=[int(x[4:-1]) for x in flags if x.startswith("-Xmx")]
            self.assertLessEqual(cap,n-384)
            self.assertFalse(any("AllocateHeapAt" in x for x in flags))
        for n in (2048,6400):
            with self.assertRaises(ValueError):
                java_heap(n)
        self.assertFalse(headroom(7168+MAX-1,1650))
        self.assertFalse(headroom(7168+MAX,0))
        self.assertFalse(headroom(7168+MAX,4700))
        self.assertTrue(headroom(7168+MAX,1650))
        self.assertFalse(decisions(5890,4300,True))
        self.assertFalse(decisions(11000,7400,True))
        self.assertFalse(decisions(6500,4500,False))
        self.assertTrue(decisions(6500,4500,True))
        self.assertTrue(decisions(7900,5200,False))
        (self.root/"host.memory").write_text(f"{int(time.time())-60} 12000 2000 1")
        self.assertEqual(host(self.root),(0,0))
        self.assertFalse(decisions(*host(self.root),True))

    def test_stream_identities_and_full_replay(self):
        data=verify(HERE/"evidence/stream-prefix")
        cases={t["name"]:t for t in data["trials"].values()}
        self.assertEqual(set(cases),{"dot8","pair","quad","oct","rvv","rvv4"})
        self.assertEqual(sum(cases["dot8"]["windows"]),13512)
        self.assertEqual(sum(cases["oct"]["windows"]),5795)
        self.assertEqual(cases["rvv4"]["instret"],[356])
        self.assertEqual(cases["oct"]["instret"],[156])
        self.assertEqual(len(data["rejected"]),4)

    def test_scope_and_denominator(self):
        base=dict(name="ta288",method="ta",build="gemv-02",key="K=288",core="base01",hw="hw0",
                  unit="周期",sample=1,index="id0",elf="rom",retired=200,value=250)
        alt=dict(base,core="share01",hw="hw1",value=210)
        software=dict(alt,name="packed288",method="packed",retired=120,value=180)
        pairs=grouped([alt,software,base])
        self.assertEqual({p["kind"] for p in pairs},{"software","hardware","combined"})
        self.assertAlmostEqual(delta(base,alt,"hardware")["saved"],.16)
        pair,=matched([alt,software,base])
        self.assertEqual((pair["core"],pair["reference"],pair["candidate"]),("share01","ta","packed"))
        self.assertAlmostEqual(pair["speedup"],210/180)
        self.assertEqual(matched([base,software]),[])
        with self.assertRaises(ValueError):
            matched([alt,dict(software,index="changed")])
        with self.assertRaises(ValueError):
            matched([alt,software,software])
        for a,b,scope in ((base,alt,"software"),(base,software,"hardware"),
                          (base,dict(alt,retired=201),"hardware"),(base,dict(alt,key="K=768"),"hardware"),
                          (alt,dict(software,elf="rebuilt"),"software"),(base,alt,"combined"),
                          (base,dict(software,index="other"),"combined"),
                          (base,dict(alt,value=0),"hardware")):
            with self.assertRaises(ValueError):
                delta(a,b,scope)
        with self.assertRaises(ValueError):
            grouped([base,dict(alt,elf="second")])
        self.assertEqual(segment(HERE/"evidence",[])["rows"]["after"],38592)

    def test_missing_setup_paths_require_structural_proof(self):
        def port(b,d="input"):
            return dict(bits=[b],direction=d)
        def cell(kind,a,b,c):
            return dict(type=kind,port_directions={"A":"input","B":"input","Y":"output"},
                        connections={"A":[a],"B":[b],"Y":[c]})
        m=dict(ports=dict(clock=port(2),io_out_ready=port(3),io_in_ready=port(4,"output"),data=port(5)),
               cells=dict(q=cell("DFF_X1",2,3,6),gate=cell("AOI21_X1",6,5,4)))
        self.assertEqual(absent(m,"ready")["register_boundaries"],1)
        with self.assertRaises(ValueError):
            absent(m,"i2o")
        with self.assertRaises(ValueError):
            absent(m,"global")
        for invalid in (cell("OR2_X1",6,3,4),cell("MYSTERY",6,5,4),
                        cell("AND2_X1",6,4,4),cell("AND2_X1",6,"x",4)):
            m["cells"]["gate"]=invalid
            with self.assertRaises(ValueError):
                absent(m,"ready")

    def test_checkpoint_exact_except_attribute_order(self):
        target=self.root/"probe.il"
        a,b="attribute \\src a\n","attribute \\top 1\n"
        x,y="wire \\a\n","wire \\b\n"
        def read(text):
            target.write_text(text)
            return normalized(target)
        h=read(a+b+x+y)
        self.assertEqual(h,read(b+a+x+y))
        for bad in (a+b+y+x,a+x+b+y,a+b+x,a+b+x+x,b+x+y):
            self.assertNotEqual(h,read(bad))
        for bad in (a+a+x+y,a+b+x+y+a):
            with self.assertRaises(ValueError):
                read(bad)

    def test_archive_area_reconstruction(self):
        stem=HERE/"evidence/area-lineage"
        result,table=area.verify(stem)
        self.assertEqual(len(table),135)
        self.assertEqual(result["observations"]["fu"]["prefix"]["dff"],1288)
        with zipfile.ZipFile(stem.with_suffix(".zip")) as z:
            raw={k:z.read(k) for k in z.namelist()}
        for field,old,new in (("parent/prefix/timing.tcl",b"-period 4.0",b"-period 4.1"),
                              ("fu/f149/global.rpt",b"2.538885",b"2.548885"),
                              ("fu/release/result.json",b"14646.492",b"14646.493")):
            changed=raw[field].replace(old,new)
            self.assertNotEqual(changed,raw[field])
            with self.assertRaises(ValueError):
                area.review({**raw,field:changed}.__getitem__,table)
        bad=dict(table)
        bad["DFF_X1"]="1.00"
        with self.assertRaises(ValueError):
            area.review(raw.__getitem__,bad)

    def test_model_windows(self):
        totals=[]
        for source,field,caption in (("bos-full-next","bind","绑定加前向"),
                                     ("bos-stock8-new","setup","初始化加前向"),
                                     ("bos-stock8-old","setup","初始化加前向")):
            p=HERE/"evidence"/(source+".json")
            doc=json.loads(p.read_text())
            build=doc["bundle"]["build"]
            for t in doc["trials"].values():
                single,both=trial(build,p.name,doc,t)
                self.assertTrue(both["key"].endswith("，"+caption))
                self.assertEqual(single["value"]+t["overhead"],both["value"])
                for row in (single,both):
                    self.assertEqual({"bind","setup"} & row.keys(),{field})
                    self.assertEqual(row[field],t["overhead"])
                totals.append(both)
                bad=copy.deepcopy(t)
                bad["fields"][3]-=1
                with self.assertRaises(ValueError):
                    trial(build,p.name,doc,bad)
                with self.assertRaises(ValueError):
                    trial(build,p.name,doc,dict(t,total=t["total"]+1))
        with self.assertRaises(ValueError):
            delta(totals[0],totals[1],"software")

    def test_0f_model(self):
        archive=HERE/"evidence"
        result=stock_check.review(archive)
        self.assertLess(result["stock8"]["including_setup"],result["ta"]["including_setup"])
        with zipfile.ZipFile(archive/"stock8-paired.zip") as z:
            data=json.loads(z.read("bos-05/cases.json"))
        proof=json.loads((archive/"stock8.json").read_text())
        oracle=json.loads((archive/"segment-check.json").read_text())
        for path in [("meta","code","dot16"),("meta","tokens",3),
                     ("cases","stock8_five","records",4,7),
                     ("cases","fr_five","records",1,10),
                     ("cases","ta_five","records",2,5)]:
            clone=copy.deepcopy(data)
            node=clone
            for key in path[:-1]: node=node[key]
            node[path[-1]]+=1
            with self.assertRaises(ValueError):
                stock_check.check_records(clone,proof,oracle)
        with self.assertRaises(ValueError):
            stock_check.dot_words(bytes.fromhex("01000b00000e"))
        self.assertEqual(stock_check.dot_words(bytes.fromhex("01000b000002")),[(2,0x0200000b)])

    def test_all_carries(self):
        archive=HERE/"evidence"
        a=area.byte_proof(archive,"")
        b=area.byte_proof(archive,"8")
        self.assertEqual(a["source"]["new"]["VDotByteAdder.sv"],b["source"]["new"]["VDotByteAdder.sv"])
        (self.root/"byte-proof.zip").write_bytes((archive/"byte-proof.zip").read_bytes())
        for k in ("whole_alu_bad","all_links_bad"):
            corrupt=copy.deepcopy(a)
            corrupt["checks"][k]["exit"]=0
            (self.root/"byte-proof.json").write_text(json.dumps(corrupt))
            with self.assertRaisesRegex(ValueError,"Wrong SAT result"):
                area.byte_proof(self.root,"")

    def test_alu_frontier(self):
        folder=HERE/"evidence"
        _,cells=area.verify(folder/"area-lineage")
        winner=alu_review.review(folder,cells,integrated=True)
        self.assertEqual(winner["mode"],4)
        d=json.loads((folder/"alu-screen.json").read_text())
        best=d["results"]["m4"]
        self.assertNotEqual(alu_review.pick(d["results"],best["area"]-0.01),"m4")
        with self.assertRaises(ValueError):
            alu_review.integration(folder,4,b"module VDotByteAdder(fault)")

    def test_decode(self):
        folder=HERE/"evidence"
        proof,files=alu_review.open_archive(folder,"decode")
        result=decode_review.validate(folder,proof,files)
        self.assertEqual(result["8"]["rejected_wide"],131072)
        self.assertEqual(result["16"]["legal_tuples"],262144)
        corrupt=dict(files)
        corrupt["8/DecodeUnit.sv"]=files["16/DecodeUnit.sv"]
        with self.assertRaisesRegex(ValueError,"Decoder files"):
            decode_review.validate(folder,proof,corrupt)
        corrupt=copy.deepcopy(proof)
        corrupt["tests"]["8"]["rejected_wide"]="0"
        with self.assertRaisesRegex(ValueError,"Decoder summary"):
            decode_review.validate(folder,corrupt,files)

    def test_hardware_package(self):
        folder=HERE/"evidence"
        kit,sources=alu_review.open_archive(folder,"hardware-kit")
        trial,payload=alu_review.open_archive(folder,"kit-check")
        result=kit_review.validate(folder,kit,sources,trial,payload)
        self.assertEqual(result["issued"],313433)
        bad=dict(sources)
        bad["yunsuan.patch"]+=b"\n"
        with self.assertRaisesRegex(ValueError,"Source kit"):
            kit_review.validate(folder,kit,bad,trial,payload)
        clone=copy.deepcopy(trial)
        clone["units"][0]["rtl"]["ExeUnit.sv"]="bad"
        with self.assertRaisesRegex(ValueError,"Unit receipt"):
            kit_review.validate(folder,kit,sources,clone,payload)
        bad=dict(payload)
        bad["exukit/check.log"]=bad["exukit8/check.log"]
        with self.assertRaisesRegex(ValueError,"Installation test"):
            kit_review.validate(folder,kit,sources,trial,bad)

    def test_ports(self):
        from ports import check_image,summarize
        from report import trial
        stem=HERE/"evidence"/"ports-reference"
        verify(stem)
        with zipfile.ZipFile(stem.with_suffix(".zip")) as z:
            elf=self.root/"issue.elf"
            elf.write_bytes(z.read("ports-01/guest.elf"))
            image=self.root/"issue.bin"
            clean=z.read("ports-01/guest.bin")
            doc=json.loads(z.read("ports-01/cases.json"))
        nm=symbols(elf)
        image.write_bytes(clean)
        self.assertEqual(check_image(image,nm)["arithmetic"],5632)
        for label,offset in (("ports_dm",0),("ports_dm_split",4),("ports_ma",6),
                             ("port_functions",8),("expected",6143)):
            data=bytearray(clean)
            data[nm[label]-nm["_start"]+offset]^=1
            image.write_bytes(data)
            with self.assertRaises(ValueError):
                check_image(image,nm)
        src=doc["cases"]["issue"]["records"]
        rows=[dict(fields=r,cycles=r[4],instret=r[5]) for r in src]
        metrics=summarize(rows)
        self.assertEqual(len(metrics["mixes"]),12)
        doc.update(index="sample")
        t=dict(name="issue",core="prefix",hardware="unused",**metrics)
        expanded=trial("ports-01","ports-reference.json",doc,t)
        self.assertEqual(len(expanded),12)
        self.assertEqual(matched(expanded),[])
        self.assertEqual(grouped(expanded),[])
        for attr in ("instret","fields"):
            bad=copy.deepcopy(rows)
            if attr=="instret":
                bad[-1][attr]+=1
            else:
                bad[31][attr][7]=7
            with self.assertRaises(ValueError):
                summarize(bad)

    def test_access(self):
        from one_read_audit import inspect
        folder=HERE/"evidence"
        stem=folder/"one-read-reference"
        summary=verify(stem)
        with zipfile.ZipFile(stem.with_suffix(".zip")) as z:
            elf=self.root/"access.elf"
            elf.write_bytes(z.read("gemv-04/guest.elf"))
            image=z.read("gemv-04/guest.bin")
        nm=symbols(elf)
        access=inspect(image,nm)
        self.assertEqual(access,summary["meta"]["access"])
        for name in ("seg64288","segbyte768","shift8288"):
            entry=access[name]
            self.assertEqual(entry["requested"],dict(x=32,w=256))
            clone=bytearray(image)
            start=entry["offset"]
            first=next(j for j in range(start,start+4*entry["insns"],4) if clone[j]&127==11)
            clone[first+2]^=16   # select another activation quarter
            with self.assertRaisesRegex(ValueError,"Partial sum"):
                inspect(clone,nm)

    def test_wide_adder(self):
        folder=HERE/"evidence"
        variants,stats=wide_review.review(folder)
        self.assertEqual(variants["8"]["classes"],variants["16"]["classes"])
        self.assertEqual(int(stats["enabled"]),178358)
        proof,z=alu_review.open_archive(folder,"wide-proof")
        run,r=alu_review.open_archive(folder,"wide-fp")
        for key,old,new,message in [
                ("new.sv",b".b (_U_CSA3to2_io_out_car)",b".b (_U_CSA3to2_io_out_sum)","FMA wiring"),
                ("new.sv",b"_wideSum_z[",b"_wideSum_q[","Other FMA edits"),
                ("bad.log",b"proof did fail",b"pass","Wide SAT result"),
                ("all.ys",b"-prove different 0",b"-prove different 1","solver script")]:
            bad=dict(z)
            bad[key]=bad[key].replace(old,new,1)
            self.assertNotEqual(z[key],bad[key])
            with self.assertRaisesRegex(ValueError,message):
                wide_review.arithmetic(proof,bad)
        for key,old,new,message in [
                ("Pair.sv",b"io_fflags(newFlags)",b"io_fflags(oldFlags)","FP comparison wiring"),
                ("check.log",b"178358",b"178359","FP trace mismatch")]:
            bad=dict(r)
            bad[key]=bad[key].replace(old,new,1)
            self.assertNotEqual(r[key],bad[key])
            with self.assertRaisesRegex(ValueError,message):
                wide_review.regression(folder,proof,z,run,bad)

    def test_linked_kit(self):
        folder=HERE/"evidence"
        data=json.loads((folder/"model-kit.json").read_text())
        model_kit.review(folder,data)
        for path in (("tests","dot8","report",2),("tests","dot16","compared"),
                     ("tests","dot16","outputs","kv"),("files","dot8/libvdot.a")):
            clone=copy.deepcopy(data)
            node=clone
            for key in path[:-1]:
                node=node[key]
            node[path[-1]]=0
            with self.assertRaises(ValueError):
                model_kit.review(folder,clone)

    def test_bundle_tampering(self):
        src=HERE/"evidence/c8-expanded"
        data=verify(src)
        tmp=self.root/"alternate"
        blob=src.with_suffix(".zip").read_bytes()
        tmp.with_suffix(".zip").write_bytes(blob)
        wrong=copy.deepcopy(data)
        wrong["trials"]["c8c-prefix-offset"]["warm_total"]-=1
        tmp.with_suffix(".json").write_text(json.dumps(wrong))
        with self.assertRaisesRegex(ValueError,"Published metrics"):
            verify(tmp)
        tmp.with_suffix(".json").write_text(json.dumps(data))
        tmp.with_suffix(".zip").write_bytes(blob[:-1])
        with self.assertRaisesRegex(ValueError,"Bundle checksum"):
            verify(tmp)


if __name__=="__main__":
    unittest.main()
