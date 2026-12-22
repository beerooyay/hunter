import tempfile,pathlib,time,unittest,json
from telemetry import Tail,snapshot
class Test(unittest.TestCase):
    def test_incremental_and_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp)/'0.csv'
            p.write_text('P,d,m,left,right,gap,merit,actual_PRPs,status,targets\n337,210,7000,5,7,12,40,3,complete,20;38.1\n337,210,8')
            t=Tail();t.poll(p,time.monotonic()+1);self.assertEqual(t.tested,1);self.assertEqual(t.high,1)
            with p.open('a') as f:f.write('000,5,7,12,29,4,complete,20;38.1\n')
            t.poll(p,time.monotonic()+1);self.assertEqual(t.tested,2);self.assertEqual(t.prps,7);self.assertEqual(t.best,40);self.assertEqual(t.target,38.1)
            t.poll(p,time.monotonic()+1);self.assertEqual(t.tested,2)
    def test_verified_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);h=dict(p=337,d=210,m=12345678901234567890,left=1,right=1,gap=2,merit=3,status='verified')
            (root/'report.json').write_text(json.dumps({'hits':[h,{**h,'status':'pending'}]}))
            s=snapshot(root,{},time.monotonic(),'0',1,False)
            self.assertEqual(len(s['verified']),1);self.assertEqual(s['verified'][0]['m'],str(h['m']))
if __name__=='__main__':unittest.main()
