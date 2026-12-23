import contextlib
import csv
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import sprint as s
import study
import usage


class TestStudy(unittest.TestCase):
    def test_accounting(self):
        before=s.cpu()
        lanes=[{},{}]
        kids=[subprocess.Popen([sys.executable,"-c",code]) for code in
              ["sum(range(300000))","import time; time.sleep(12)"]]
        usage.reap(kids[0],lanes[0],0)
        usage.stop(kids,lanes,1)
        self.assertEqual(kids[0].returncode,0)
        self.assertLess(kids[1].returncode,0)
        self.assertAlmostEqual(sum(a["usage"]["cpu_s"] for a in lanes),s.cpu()-before,places=4)

    def test_raw_rows(self):
        a=s.lane(0,0,22)
        m=a["start"]+(a["phase"]-a["start"])%a["d"]
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"0.csv"
            path.write_text("P,d,m,left,right,gap,merit,status,actual_PRPs,rate,elapsed_ms\n"
                            f"{a['p']},{a['d']},{m},-1,-1,-1,-1,partial,2,0.02,1\n"
                            f"{a['p']},{a['d']},{m+a['d']},40000,70000,110000,29.7,complete,5,0.01,5\n"
                            f"{a['p']},{a['d']},{m+2*a['d']},-1,-1,-1,-1,interrupted,8,0.01,608000\n")
            metrics,hits=s.read_results(path,a,{})
            self.assertEqual((metrics["tested"],metrics["completed"],metrics["prps"]),(3,1,15))
            self.assertEqual((len(hits),hits[0]["core"],hits[0]["row"]),(1,0,2))
            self.assertEqual(metrics["outcomes"],dict(partial=1,complete=1,interrupted=1))

    def test_compressed_raw(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"0.csv"
            row="m,status\n100,complete\n"
            with gzip.open(str(path)+".gz","wt") as f:
                f.write(row)
            with study.open_raw(path) as f:
                self.assertEqual(f.read(),row)

    def test_frozen_dedup(self):
        def hit(g,m,status="verified"):
            h=dict(gap=g,merit=m,status=status)
            return dict(h,frozen_result=study.classify(h,{600:22,800:30}))
        hits=[hit(500,29),hit(500,31),hit(600,23),hit(700,21,"pending"),hit(800,30.00001),
              hit(900,30,"failed"),hit(600,20)]
        lanes=[dict(cpu_s=1800,verify_cpu_s=180,allocated_s=1900,shard=1,
                    tested=4,completed=2,prps=20)]*2
        stats=study.rates(lanes,hits)
        for k in ("pending","failed","ties","improved_sizes","new_sizes","search_cpu_h"):
            self.assertEqual(stats[k],1)
        self.assertEqual(stats["records_per_search_cpu_h"],2)
        self.assertAlmostEqual(stats["records_per_search_and_verify_cpu_h"],2/1.1)
        self.assertIsNone(study.rates([],[])["new_per_search_cpu_h"])

    def test_offline_export(self):
        with tempfile.TemporaryDirectory() as td, contextlib.chdir(td):
            table={2:1.8205,4:2.0556}
            for name in ("public-start.txt","records.txt"):
                s.write_table(name,table)
            digest=s.sha("records.txt")
            cfg=dict(schema=1,revision="rev",run="111",number=23,seconds=s.SECONDS,
                     files={"records.txt":digest})
            s.dump("manifest.json",cfg)
            for i,(role,*_) in enumerate(s.PLAN):
                folder=Path("shards")/str(i)
                folder.mkdir(parents=True)
                lanes=[]
                for c in range(1 if role=="new" else 4):
                    a=s.lane(i,c,23)
                    a["command"]=s.command(a,599,4,str(c)+".csv")
                    a["usage"]=dict(cpu_s=1.5,exit_code=0)
                    a["metrics"]=dict(tested=0,completed=0,best=0,prps=0,endpoint_prps=0,
                                       tails=dict.fromkeys(["20","25","29","30","40"],0),outcomes={})
                    (folder/f"{c}.csv").write_text("m,status\n")
                    if a["command"][0]=="./mechs":
                        cursor=a["start"]+(a["phase"]-a["start"])%a["d"]+56*a["d"]
                        (folder/f"{c}.log").write_text(f"prescreen_cursor {cursor} decisions 0 tests 0\n")
                    else:
                        (folder/f"{c}.csv.batches").write_text("screened,deep_screened,tested,prp,verify_prp,proxy_screened\n8,0,0,0,0,8\n")
                    lanes.append(a)
                s.dump(folder/"report.json",dict(run="111",shard=i,epoch=10,start=10,stop=10+s.SECONDS,
                       drained=11+s.SECONDS,snapshot=digest,seconds=s.SECONDS,cores=4,lanes=lanes,hits=[],
                       codes=[0]*len(lanes),search_cpu_seconds=len(lanes)*1.5,
                       verification_cpu_seconds=0,finished=True,host=dict(cpu="test")))
            with patch("sprint.read_table",return_value=table):
                study.export(10)
                self.assertFalse(json.loads(Path("paper/pilot.json").read_text())["live_comparison"])
                with open("paper/lanes.csv") as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),52)
                with open("paper/audit-sample.csv") as f:
                    sample=list(csv.DictReader(f))
                self.assertEqual(len(sample),8*32+44*8)
                self.assertEqual(len(set(x["m"] for x in sample)),len(sample))
                self.assertTrue(all(0<float(x["inclusion"])<=1 for x in sample))
                self.assertEqual(sum(float(x["allocated_s"]) for x in rows),19*4*s.SECONDS)
                self.assertEqual(len(set(x["family"] for x in rows)),len(set(f"{a[0]} {a[1]}#/{a[2]}" for a in s.PLAN)))
                self.assertEqual(sum(int(x["tested"]) for x in rows),0)
                path=Path("shards/0/report.json")
                path.write_text(path.read_text().replace(digest,"foreign"))
                with self.assertRaises(RuntimeError):
                    study.export(10)
                info=json.loads(Path("paper/pilot.json").read_text())
                self.assertFalse(info["complete"])
                self.assertEqual(info["excluded_or_missing"],[0])
                Path("records.txt").write_text("changed")
                with self.assertRaises(ValueError):
                    study.export(10)

if __name__=="__main__":
    unittest.main()
