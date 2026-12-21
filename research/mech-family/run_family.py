#!/usr/bin/env python3
"""Frozen matched pair; retain compact audited results, not hundreds of MB of raw rows."""
import argparse,csv,hashlib,heapq,json,math,os,subprocess,sys,time
from pathlib import Path
from collections import Counter
from math import prod

def arm(P,D,phase,M,policy='tailguard'):
    # M: approximate multiplier start; all lanes use Q=1, no proxy expansion, deep/verify sieve 1e7.
    return dict(P=P,D=D,phase=phase,Q='1',expand=1,policy=policy,targets='30,40',zdeep=10000000,zverify=10000000,batch=800,proxy_bound=10000,M=M)
# family study: does the k*1439#/2310 family (11 of the 15 merit-40+ records) beat our 503/210 engine per CPU,
# and does an untapped sister family do as well? Phases are the model-best phase_scan phases (scan 1300-1800).
PAIRS=[
 ('F40-1439-family-vs-untapped-1447-sister',arm(1439,2310,317,20*10**12),arm(1447,2310,169,20*10**12)),
 ('F40-model-best-1301-vs-503-control',arm(1301,2310,523,20*10**12),arm(503,210,151,60*10**12)),
]
def command(a,pair,lane,cpu,output,bindir,max_batches,smoke=False):
    P,D=a['P'],a['D']; slot=pair*2+lane
    span=(max_batches*a['batch']+2)*D
    start=a['M']+slot*10**12+(7*10**12 if smoke else 0)
    assert 1<start and start+span<2**64
    a['reduced_start']=str(start);a['reduced_phase']=a['phase'];a['max_batches']=max_batches
    path=str(Path(bindir).resolve()/'family')
    return [path,str(P),str(D),str(start),str(max_batches),str(a['batch']),'.125','10000',str(a['zdeep']),str(output),str(cpu),'.02',a['targets'],a['policy'],str(27100+slot),'1',str(a['phase']),str(a['zverify']),'1','1',str(a['proxy_bound'])]
def summary(a,output,rc,dest,elapsed_cpu):
    p=Path(output); counts=Counter(); statuses=Counter(); proxy_screen=screen=deep=tested=complete=prp=verify=0; cpu=0.; masses={};best=[]; fields=None; serial=0
    edges=[10,15,20,25,28,29,30,35,40,45,50,55]; high=[]
    with open(p.with_suffix('.csv.batches')) as f:
        for r in csv.DictReader(f):
            proxy_screen+=int(r['proxy_screened']);screen+=int(r['screened']);deep+=int(r['deep_screened']);tested+=int(r['tested']);complete+=int(r['completed']);prp+=int(r['prp']);verify+=int(r['verify_prp']);cpu+=float(r['cpu_s'])
            for key in ['shallow_mass','deep_mass','selected_deep_mass','retained_mass']:
                x=[float(v) for v in r[key].split(';')];masses[key]=[u+v for u,v in zip(masses.get(key,[0.]*len(x)),x)]
    with open(p) as f,open(dest/'sample.csv','w') as samples:
        rd=csv.DictReader(f);fields=rd.fieldnames;wr=csv.DictWriter(samples,fieldnames=fields);wr.writeheader()
        for r in rd:
            serial+=1;statuses[r['status']]+=1
            merit=float(r['merit'])
            if serial%200==0 or merit>=20:wr.writerow(r)
            if r['status']!='complete':continue
            for edge in edges:
                if merit>=edge:counts[str(edge)]+=1
            if merit>=25:high.append(r)
            item=(merit,serial,r)
            if len(best)<30:heapq.heappush(best,item)
            elif merit>best[0][0]:heapq.heapreplace(best,item)
    top=[r for _,_,r in sorted(best,reverse=True)]
    assert statuses['complete']==complete,(statuses['complete'],complete)
    pr=Path(str(p)+'.progress')
    last=pr.read_text().splitlines()[-1]
    actual=float(last.rsplit(' ',1)[-1]) if last.startswith('STOP') else None
    data=dict(configuration=a,returncode=rc,cpu_seconds=elapsed_cpu,engine_cpu_seconds=actual,batch_cpu_seconds=cpu,proxy_screened=proxy_screen,screened=screen,deep_screened=deep,tested=tested,completed=complete,search_PRPs=prp,verification_PRPs=verify,counts={str(e):counts[str(e)] for e in edges},statuses=statuses,model_masses=masses,best=top[0] if top else None,top=top,all_25_plus=high,notes='raw rows summarized; sample every 200th tested row and all merit>=20; exact top 30 and all >=25 retained; full PRP verification is probable-prime, not formal certificate')
    (dest/'summary.json').write_text(json.dumps(data,indent=2))
    if fields:
        with open(dest/'top.csv','w') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(top)
    print('FINISHED',json.dumps({k:v for k,v in data.items() if k not in ['top','all_25_plus']}),flush=True)
    # Retain batch and progression logs but avoid large GitHub artifacts, and no raw rows in artifact.
    return data
def main():
    ap=argparse.ArgumentParser();ap.add_argument('pair',type=int);ap.add_argument('--cpu',type=float,default=2700);ap.add_argument('--bin',default='build');ap.add_argument('--out',default='results');ap.add_argument('--max-batches',type=int,default=20000);ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    name,c,e=PAIRS[args.pair];root=Path(args.out).resolve();root.mkdir(parents=True,exist_ok=True)
    processes=[];fail=False
    for i,a in enumerate([c.copy(),e.copy()]):
        lane=['control','experiment'][i];dest=root/lane;dest.mkdir(exist_ok=True)
        output=dest/'raw.csv';cmd=command(a,args.pair,i,args.cpu,output,args.bin,args.max_batches,args.smoke)
        (dest/'command.json').write_text(json.dumps(cmd));f=open(dest/'run.log','w');print('START',lane,cmd,flush=True)
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT)
        processes.append((p,f,a,output,dest))
    for p,f,a,output,dest in processes:
        pid,status,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status);f.close()
        try:
            d=summary(a,output,p.returncode,dest,usage.ru_utime+usage.ru_stime);fail|=p.returncode!=0
            output.unlink()
        except Exception as exc:print('SUMMARIZE ERROR',exc,flush=True);fail=True
    return int(fail)
if __name__=='__main__':sys.exit(main())

