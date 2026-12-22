"""Low-priority read-only sidecar. No search process waits for telemetry."""
import argparse,csv,json,math,os,pathlib,time,urllib.request,sys
from collections import defaultdict

class Tail:
    def __init__(self,records=None):
        self.offset=0;self.header=None;self.tested=0;self.completed=0;self.prps=0;self.best=None;self.high=0;self.bestrow=None;self.mass=0.;self.cpu=0.;self.screened=0;self.target=None;self.records=records or {};self.pending=[]
    def poll(self,path,deadline):
        try:
            with path.open('rb') as f:
                f.seek(self.offset); start=self.offset
                while f.tell()-start<16_000_000 and time.monotonic()<deadline:
                    line=f.readline(65536)
                    if not line or not line.endswith(b'\n'):break
                    try:
                        fields=next(csv.reader([line.decode('utf-8')]))
                        if self.header is None:self.header=fields
                        elif len(fields)==len(self.header):self.row(dict(zip(self.header,fields)))
                    except (ValueError,KeyError,UnicodeError,OverflowError):pass
                    self.offset=f.tell()
        except FileNotFoundError:pass
    def row(self,r):
        if 'batch' in r:
            self.screened+=int(r['screened']);self.cpu+=float(r['cpu_s']);self.mass+=float(r['retained_mass'].split(';')[-1]);return
        self.tested+=1;self.prps+=int(r['actual_PRPs'])
        if self.target is None and r.get("targets"):self.target=float(r["targets"].split(";")[-1])
        if r['status']!='complete':return
        m=float(r['merit'])
        if not math.isfinite(m) or m<=0:return
        self.completed+=1;self.high+=m>=38.1
        g=int(r['gap'])
        if (m>=29 or (self.records and m>=self.records.get(g,0)-.00005)) and len(self.pending)<5000:
            self.pending.append(dict(p=int(r['P']),d=int(r['d']),m=r['m'],left=int(r['left']),right=int(r['right']),gap=g,merit=m,status='pending'))
        if self.best is None or m>self.best:
            self.best=m;self.bestrow={k:r[k] for k in ('P','d','m','left','right','gap','merit')}

def snapshot(root,tails,started,shard,seq,final,records=None):
    try:rep=json.loads((root/'report.json').read_text())
    except (FileNotFoundError,ValueError):rep={}
    meta={str(x['core']):x for x in rep.get('lanes',[])}
    lanes=[]
    for p in sorted(root.glob('*.csv')):
        t=tails.setdefault(str(p),Tail(records));t.poll(p,time.monotonic()+(4 if final else .3))
        batch=pathlib.Path(str(p)+'.batches');b=tails.setdefault(str(batch),Tail());b.poll(batch,time.monotonic()+(2 if final else .15))
        a=meta.get(p.stem,{})
        metrics=a.get('metrics',{})
        lag=max(0,p.stat().st_size-t.offset)
        lanes.append(dict(lane=p.stem,p=a.get('p'),d=a.get('d'),role=a.get('role'),tested=metrics.get("tested",t.tested),completed=metrics.get("completed",t.completed),prps=metrics.get("prps",t.prps),best=metrics.get("best",t.best) or None,lag_bytes=lag,high38=t.high,screened=b.screened if b.header else None,cpu_s=b.cpu if b.header else a.get("usage",{}).get("cpu_s"),modeled_mass=b.mass if b.header else None,model_target=t.target if b.header else None))
    hits=[]
    for h in rep.get('hits',[]):
        if h.get('status')=='verified':hits.append({k:str(h[k]) if k=='m' else h[k] for k in ('p','d','m','left','right','gap','merit','status')})
    pending=[h for t in tails.values() for h in t.pending][:1000]
    return dict(pending=pending,run_id=os.environ.get('GITHUB_RUN_ID','local'),attempt=os.environ.get('GITHUB_RUN_ATTEMPT','1'),shard=shard,seq=seq,elapsed_s=round(time.monotonic()-started,2),phase=('finished' if rep.get('finished') else 'stopped') if final else 'search',finished=final,lanes=lanes,verified=hits)

def send(payload,url):
    # Use a short-lived, audience-bound Actions identity; no repository secret needed.
    request_url=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience=mech-telemetry'
    token=urllib.request.Request(request_url,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urllib.request.urlopen(token,timeout=3) as r:jwt=json.load(r)['value']
    req=urllib.request.Request(url,data=json.dumps(payload,allow_nan=False).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+jwt},method='POST')
    with urllib.request.urlopen(req,timeout=3) as r:
        if r.status not in (200,201,204):raise RuntimeError('ingest rejected')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',default='results');ap.add_argument('--shard',required=True);ap.add_argument('--url',default=os.environ.get('MECH_TELEMETRY_URL',''));ap.add_argument('--interval',type=int,default=60);ap.add_argument('--stop-file',default='.telemetry-stop');ap.add_argument('--dry-run',action='store_true');args=ap.parse_args()
    if not args.url and not args.dry_run:return
    root=pathlib.Path(args.root);tails={};started=time.monotonic();seq=0
    records={}
    try:
        with open('records.txt') as f:
            for line in f:
                g,m,*_=line.split();records[int(g)]=float(m)
    except (OSError,ValueError):records={}
    while True:
        final=pathlib.Path(args.stop_file).exists();data=snapshot(root,tails,started,args.shard,seq,final,records)
        try:
            if args.dry_run:print(json.dumps(data),flush=True)
            else:
                send(data,args.url)
                sent={(h["p"],h["d"],h["m"],h["left"],h["right"]) for h in data["pending"]}
                for t in tails.values():t.pending=[h for h in t.pending if (h["p"],h["d"],h["m"],h["left"],h["right"]) not in sent]
        except Exception as e:print('telemetry unavailable: '+type(e).__name__,file=sys.stderr,flush=True)
        if final:break
        seq+=1
        end=time.monotonic()+max(10,args.interval)
        while time.monotonic()<end and not pathlib.Path(args.stop_file).exists():time.sleep(1)
if __name__=='__main__':main()
