import json, math, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import sprint as s

class TestMechs(unittest.TestCase):
    def test_fleet(self):
        self.assertEqual(len(s.PLAN),19)
        self.assertEqual(sum(t[0]=='new' for t in s.PLAN),8)
        self.assertEqual(sum(t[0]=='merit' for t in s.PLAN),11)
        self.assertEqual(sum(t[1]==16001 for t in s.PLAN),8)
        self.assertEqual(sum(t[1]==1439 for t in s.PLAN),5)
        self.assertEqual(s.SECONDS,7200)

    def test_reservations(self):
        ranges=[]
        for n in [1,2,99999]:
            for shard in range(19):
                for core in range(4):
                    a=s.lane(shard,core,n)
                    self.assertEqual(math.gcd(a['phase'],a['d']),1)
                    self.assertLess(a["stop"],2**64)
                    if a['role']=='merit':
                        self.assertEqual(a['phase'],a['anchor']%a['d'])
                        self.assertGreater(a['start'],a['anchor'])
                    ranges.append((a['p'],a['d'],a['phase'],a['start'],a['stop']))
                    cmd=s.command(a,s.SECONDS,4,"test.csv")
                    if cmd[0]=="./tail":
                        self.assertLess((int(cmd[4])*int(cmd[5])*int(cmd[19])+1)*int(cmd[2]),a['stop']-a['start'])
        ranges.sort()
        for left,right in zip(ranges,ranges[1:]):
            if left[:3]==right[:3]:self.assertLessEqual(left[4],right[3])
        with self.assertRaises(ValueError):s.lane(19,0,1)

    def test_two_hour_budget(self):
        # Discovery 1,3,4,5 ran out of multipliers at 20M; shard 8 exhausted 100k batches.
        for i in range(8):
            a=s.lane(i,0,26)
            self.assertEqual(a["stop"]-a["start"],200_000_000)
            self.assertGreater(a["start"],1_000_000_000_000)
            self.assertGreater((a["stop"]-a["start"])//a["d"],6000)
            self.assertEqual(float(s.command(a,s.SECONDS,4,"x.csv")[6]),7200)
        for c in range(4):
            a=s.lane(8,c,26)
            cmd=s.command(a,s.SECONDS,4,"x.csv")
            self.assertGreaterEqual(int(cmd[4]),280000)
            self.assertEqual(float(cmd[10]),7200)

    def test_table_guard(self):
        with self.assertRaises(ValueError):s.read_table(b'2 1.2\n')
        with self.assertRaises(ValueError):s.read_table(b'2 1.2\n2 1.3\n')

    def test_verifier(self):
        hit=dict(p=503,d=210,m=8251500010435838041,left=4778,right=10402,merit=29.24940852987985)
        s.verify(hit,2,35)
        self.assertEqual(hit['status'],'verified')
        bad=dict(hit,left=4779,status='pending')
        s.verify(bad,2,35)
        self.assertEqual(bad['status'],'failed')

    def test_held_results_and_deduplication(self):
        def hit(g,m,status="verified",old=0):
            return dict(gap=g,merit=m,old=old,status=status)
        ready,pending,ties,high=s.reconcile([
            hit(500,31),hit(500,30),hit(600,24),hit(700,21,"pending"),hit(800,25,"failed"),
            hit(900,21.00002),hit(1000,19,old=22)],{600:25,900:21})
        self.assertEqual([h["merit"] for h in ready],[31])
        self.assertEqual([len(pending),len(ties),len(high)],[2,1,2])

    def test_full_aggregate(self):
        cwd=Path.cwd()
        with tempfile.TemporaryDirectory() as td:
            try:
                os.chdir(td)
                cfg=dict(run="42",files={"records.txt":"abc"})
                for i in range(19):
                    dest=Path("shards")/str(i)
                    dest.mkdir(parents=True)
                    lanes=[s.lane(i,0,2)]
                    hits=[] if i!=0 else [dict(gap=110000,merit=26.,expression="test",old=20.,
                                              status="verified",p=16001,d=30030)]
                    s.dump(dest/"report.json",dict(shard=i,epoch=1,seconds=s.SECONDS,cores=4,run="42",
                        finished=True,snapshot="abc",lanes=lanes,hits=hits))
                with patch("sprint.fetch",return_value={110000:20}):
                    s.collect(cfg,1)
                self.assertEqual(Path("aggregate/READY.txt").read_text(),"110000 26.0000 test\n")
                self.assertFalse(Path("aggregate/NEW_GAPS.txt").read_text())
            finally:os.chdir(cwd)
if __name__=="__main__":unittest.main()
