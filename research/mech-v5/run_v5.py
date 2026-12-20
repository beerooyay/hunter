#!/usr/bin/env python3
"""Frozen matched pair; retain compact audited results, not hundreds of MB of raw rows."""
import argparse,csv,hashlib,heapq,json,math,os,subprocess,sys,time
from pathlib import Path
from collections import Counter
from math import prod

def anchors(P,items):
    Q=prod(items)
    assert all(p>P for p in items)
    assert len(set(items))==len(items)
    return Q

P337=[367,379,397,383];P503=[547,593,509,571];P709=[761,787,719,887]
P503K20=[547,593,509,571,521,541,563,599,619,641,613,607,617,577,757,661,647,643,587,653]
def arm(P,D,phase,extra=(),policy='tail',targets='20,40',zverify=100000,engine='v5',batch=500,shift=0.0):
    return dict(P=P,D=D,phase=phase,Q=str(anchors(P,extra)),extra=list(extra),policy=policy,targets=targets,zverify=zverify,engine=engine,batch=batch,shift=shift)
PAIRS=[
 ('F40-337-sparse',arm(337,210,151),arm(337,210,151,P337)),
 ('F40-503-sparse',arm(503,210,151),arm(503,210,151,P503)),
 ('F40-503-anchor-scale',arm(503,210,151,P503),arm(503,210,151,P503K20)),
 ('F50-709-sparse',arm(709,2310,2033,targets='20,50'),arm(709,2310,2033,P709,targets='20,50')),
 ('F40-503-tempered',arm(503,210,151,P503),arm(503,210,151,P503,policy='tempered')),
 ('F50-1009-speed',arm(1009,2310,1289,targets='20,50',engine='v4'),arm(1009,2310,1289,targets='20,50',zverify=1000000)),
 ('F50-503-tempered',arm(503,210,59,P503,targets='20,50'),arm(503,210,59,P503,targets='20,50',policy='tempered')),
 ('F40-503-virtual-center',arm(503,210,151,engine='shift'),arm(503,210,151,engine='shift',shift=.25)),
]
def command(a,pair,lane,cpu,output,bindir,max_batches):
    P,D,Q=a['P'],a['D'],int(a['Q']); slot=pair*2+lane
    # Disjoint, deliberately fresh reservations. Anchored families use reduced n; actual m=nQ.
    start=8250000010000000000+slot*100000000000000 if Q==1 else 1010100000000+slot*200000000000
    phase=(a['phase']*pow(Q,-1,D))%D
    a['reduced_start']=str(start);a['reduced_phase']=phase;a['max_batches']=max_batches
    path=str(Path(bindir).resolve()/a['engine'])
    cmd=[path,str(P),str(D),str(start),str(max_batches),str(a['batch']),'.125','10000','100000',str(output),str(cpu),'.02',a['targets'],a['policy'],str(11207+slot),'1',str(phase)]
    if a['engine']=='v5':cmd.extend([str(a['zverify']),str(Q)])
    if a['engine']=='shift':cmd.extend([str(a['zverify']),str(a['shift'])])
    return cmd
def summary(a,output,rc,dest,elapsed_cpu):
    p=Path(output); counts=Counter(); statuses=Counter(); screen=deep=tested=complete=prp=verify=0; cpu=0.; masses={};best=[]; fields=None; serial=0
    edges=[10,15,20,25,29,30,35,40,45,50,55]; high=[]
    with open(p.with_suffix('.csv.batches')) as f:
        for r in csv.DictReader(f):
            screen+=int(r['screened']);deep+=int(r['deep_screened']);tested+=int(r['tested']);complete+=int(r['completed']);prp+=int(r['prp']);verify+=int(r['verify_prp']);cpu+=float(r['cpu_s'])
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
    data=dict(configuration=a,returncode=rc,cpu_seconds=elapsed_cpu,engine_cpu_seconds=actual,batch_cpu_seconds=cpu,screened=screen,deep_screened=deep,tested=tested,completed=complete,search_PRPs=prp,verification_PRPs=verify,counts={str(e):counts[str(e)] for e in edges},statuses=statuses,model_masses=masses,best=top[0] if top else None,top=top,all_25_plus=high,notes='raw rows summarized; sample every 200th tested row and all merit>=20; exact top 30 and all >=25 retained; full PRP verification is probable-prime, not formal certificate')
    (dest/'summary.json').write_text(json.dumps(data,indent=2))
    if fields:
        with open(dest/'top.csv','w') as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(top)
    print('FINISHED',json.dumps({k:v for k,v in data.items() if k not in ['top','all_25_plus']}),flush=True)
    # Retain batch and progression logs but avoid large GitHub artifacts, and no raw rows in artifact.
    return data
def main():
    ap=argparse.ArgumentParser();ap.add_argument('pair',type=int);ap.add_argument('--cpu',type=float,default=5400);ap.add_argument('--bin',default='build');ap.add_argument('--out',default='results');ap.add_argument('--max-batches',type=int,default=50000);args=ap.parse_args()
    name,c,e=PAIRS[args.pair];root=Path(args.out).resolve();root.mkdir(parents=True,exist_ok=True)
    processes=[];fail=False
    for i,a in enumerate([c.copy(),e.copy()]):
        lane=['control','experiment'][i];dest=root/lane;dest.mkdir(exist_ok=True)
        output=dest/'raw.csv';cmd=command(a,args.pair,i,args.cpu,output,args.bin,args.max_batches)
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
