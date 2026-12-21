#!/usr/bin/env python3
"""Frozen matched pair; retain compact audited results, not hundreds of MB of raw rows."""
import argparse,csv,hashlib,heapq,json,math,os,subprocess,sys,time
from pathlib import Path
from collections import Counter
from math import prod

def arm(P,D,phase,Q,experiment=False):
    return dict(P=P,D=D,phase=phase,Q=str(Q),expand=512 if experiment else 256,quant_mode=2 if experiment else 0,window_scale=.875 if experiment else 1.25,policy='tailguard',targets='30,40',zverify=3000000,batch=800,proxy_bound=10000)
PAIRS=[
 ('F40-503-Q6-spectral-window',arm(503,210,151,26572407179491409),arm(503,210,151,26572407179491409,True)),
 ('F40-373-Q6-spectral-window',arm(373,210,101,4573820988698999),arm(373,210,101,4573820988698999,True)),
]
def command(a,pair,lane,cpu,output,bindir,max_batches,smoke=False):
    P,D,Q=a['P'],a['D'],int(a['Q']); slot=pair*2+lane
    # Equal-order physical magnitudes, disjoint reservations even at the maximum expanded stride.
    # M normalized to divisor 210, so comparisons with a different release divisor remain same-size.
    scale=(32*10**29 if smoke else 25*10**29)+slot*10**29
    start=(scale*D//210)//Q
    span=(max_batches*a['batch']*a['expand']+2)*D
    assert 1<start<2**64 and start+span<2**64
    assert span*Q*210 < 10**29*D
    a['normalized_multiplier_start']=str(start*Q*210//D)
    phase=(a['phase']*pow(Q,-1,D))%D
    a['reduced_start']=str(start);a['reduced_phase']=phase;a['max_batches']=max_batches
    path=str(Path(bindir).resolve()/'v10')
    return [path,str(P),str(D),str(start),str(max_batches),str(a['batch']),'.125','10000','100000',str(output),str(cpu),'.02',a['targets'],a['policy'],str(26030+slot),'1',str(phase),str(a['zverify']),str(Q),str(a['expand']),str(a['proxy_bound']),str(a['quant_mode'])]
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
    ap=argparse.ArgumentParser();ap.add_argument('pair',type=int);ap.add_argument('--cpu',type=float,default=2700);ap.add_argument('--bin',default='build');ap.add_argument('--out',default='results');ap.add_argument('--max-batches',type=int,default=10000);ap.add_argument('--smoke',action='store_true');args=ap.parse_args()
    name,c,e=PAIRS[args.pair];root=Path(args.out).resolve();root.mkdir(parents=True,exist_ok=True)
    processes=[];fail=False
    for i,a in enumerate([c.copy(),e.copy()]):
        lane=['control','experiment'][i];dest=root/lane;dest.mkdir(exist_ok=True)
        output=dest/'raw.csv';cmd=command(a,args.pair,i,args.cpu,output,args.bin,args.max_batches,args.smoke)
        (dest/'command.json').write_text(json.dumps(cmd));f=open(dest/'run.log','w');print('START',lane,cmd,flush=True)
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,env={**os.environ,'MECH_WINDOW_SCALE':str(a['window_scale'])})
        processes.append((p,f,a,output,dest))
    for p,f,a,output,dest in processes:
        pid,status,usage=os.wait4(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status);f.close()
        try:
            d=summary(a,output,p.returncode,dest,usage.ru_utime+usage.ru_stime);fail|=p.returncode!=0
            output.unlink()
        except Exception as exc:print('SUMMARIZE ERROR',exc,flush=True);fail=True
    return int(fail)
if __name__=='__main__':sys.exit(main())

