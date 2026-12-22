import json, math, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import sprint as s

class TestMechs(unittest.TestCase):
    def test_fleet(self):
        self.assertEqual(len(s.PLAN),19)
        self.assertEqual(sum(t[0]=='new' for t in s.PLAN),4)
        self.assertEqual(sum(t[0]=='merit' for t in s.PLAN),2)
        self.assertEqual(sum(t[1]==20011 for t in s.PLAN),3)
        self.assertEqual(s.SECONDS,600)

    def test_reservations(self):
        ranges=[]
        for n in [1,2,99999]:
            for shard in range(19):
                for core in range(4):
                    a=s.lane(shard,core,n)
                    self.assertEqual(math.gcd(a['phase'],a['d']),1)
                    self.assertLess(a["stop"],2**64)
                    if a['p']==1439:
                        p=math.prod(k for k in range(2,1440) if all(k%j for j in range(2,math.isqrt(k)+1)))
                        self.assertEqual(a['phase']*(p//2310)%2310,643)
                    ranges.append((a['start'],a['stop']))
                    cmd=s.command(a,600,4,"test.csv")
                    if cmd[0]=="./tail":
                        self.assertLess((int(cmd[4])*int(cmd[5])*int(cmd[19])+2)*int(cmd[2]),s.WIDTH)
        ranges.sort()
        for left,right in zip(ranges,ranges[1:]):self.assertLessEqual(left[1],right[0])
        with self.assertRaises(ValueError):s.lane(19,0,1)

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
                                              status="verified",p=3853,d=210)]
                    s.dump(dest/"report.json",dict(shard=i,epoch=1,seconds=600,cores=4,run="42",
                        finished=True,snapshot="abc",lanes=lanes,hits=hits))
                with patch("sprint.fetch",return_value={110000:20}):
                    s.collect(cfg,1)
                self.assertEqual(Path("aggregate/READY.txt").read_text(),"110000 26.0000 test\n")
                self.assertFalse(Path("aggregate/NEW_GAPS.txt").read_text())
            finally:os.chdir(cwd)
if __name__=="__main__":unittest.main()
