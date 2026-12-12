"""Offline adversarial checks against an actual C8 guest and three completed runs."""
from pathlib import Path
import copy
import json
import re
import time
import tempfile
import unittest
import zipfile
from audit import check_ref
from common import HERE
from budget import decisions, host
from run import decode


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

    def test_retirement_mismatch_is_distinct(self):
        r=self.row.split()
        r[6]=f"{int(r[6],16)+1:x}"
        evidence=self.good.replace(self.row," ".join(r),1)
        result=decode(evidence,0,0,self.ref,self.trap)
        self.assertEqual(result["status"],"COUNTER_MISMATCH")
        self.assertEqual(result["records"][0]["instret_diff"],1)

    def test_host_pressure(self):
        self.assertFalse(decisions(5890,4300,True))
        self.assertFalse(decisions(11000,7400,True))
        self.assertFalse(decisions(6500,4500,False))
        self.assertTrue(decisions(6500,4500,True))
        self.assertTrue(decisions(7900,5200,False))
        (self.root/"host.memory").write_text(f"{int(time.time())-60} 12000 2000 1")
        self.assertEqual(host(self.root),(0,0))
        self.assertFalse(decisions(*host(self.root),True))


if __name__=="__main__":
    unittest.main()
