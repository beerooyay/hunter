#!/usr/bin/env python3
"""Matched CPU-hour pair harness. Runs one mechanism/control per separate CPU if possible.
Reserved intervals are disjoint within a fresh run; no claim about other researchers' ranges."""
import argparse,csv,gzip,hashlib,json,math,os,pathlib,random,resource,signal,subprocess,time
ROOT=pathlib.Path.cwd()
THRESHOLDS=(10,15,20,25,29,30,35,40,45,50,55)
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def summarize_mech(path,config):
    s={'screened':0,'deep_screened':0,'tested':0,'complete':0,'search_PRPs':0,'verification_PRPs':0,'best':None,'counts':{str(x):0 for x in THRESHOLDS}}
    totals={}
    with open(str(path)+'.batches') as f:
        for row in csv.DictReader(f):
            for key,field in [('screened','screened'),('deep_screened','deep_screened')]:s[key]+=int(row[field])
            for k in ['shallow_mass','deep_mass','selected_deep_mass','retained_mass']:
                v=[float(n) for n in row[k].split(';')]
                if k not in totals:totals[k]=[0.]*len(v)
                totals[k]=[a+b for a,b in zip(totals[k],v)]
    with open(path) as f:
        for row in csv.DictReader(f):
            if not row.get('status'):continue # incomplete row not counted
            s['tested']+=1;s['search_PRPs']+=int(row['actual_PRPs']);s['verification_PRPs']+=int(row['verification_PRPs'])
            if row['status']!='complete':continue
            s['complete']+=1;merit=float(row['merit'])
            for t in THRESHOLDS:s['counts'][str(t)]+=merit>=t
            if s['best'] is None or merit>s['best']['merit']:
                s['best']={k:int(row[k]) for k in ['P','d','m','left','right','gap']}
                s['best']['merit']=merit
    s['model_masses']=totals;s['targets']=config['targets']
    return s
def summarize_native(path,config):
    x=json.loads((path/'summary.json').read_text())
    row=x['best_row']
    if row:row|={'P':config['P'],'d':config['D']}
    return {'screened_complete_batches':x['screened_complete_batches'],'tested':x['candidates_tested'],'complete':x['completed_gaps'],'search_PRPs':x['PRPs'],'best':row,'counts':x['threshold_counts'],'native_cutoff':config['cutoff'],'failure':x['failure']}
def getcpus():
    c=sorted(os.sched_getaffinity(0));chosen=[];keys=set()
    for x in c:
        try:k=tuple(pathlib.Path(f'/sys/devices/system/cpu/cpu{x}/topology/{n}').read_text().strip() for n in ['physical_package_id','core_id'])
        except OSError:k=(x,)
        if k not in keys:chosen.append(x);keys.add(k)
    return chosen if len(chosen)>=2 else c

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--pair',required=True);ap.add_argument('--out',default='results');ap.add_argument('--budget',type=int,default=5400);ap.add_argument('--smoke',action='store_true');a=ap.parse_args()
    pair=json.loads(a.pair);shard=int(pair['shard']);budget=a.budget;assert 0<budget<=15000 and 0<=shard<8
    run=int(os.environ.get('GITHUB_RUN_ID','50586518370'));attempt=int(os.environ.get('GITHUB_RUN_ATTEMPT','1'));assert attempt==1
    out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=False)
    cpus=getcpus();random.Random(run+shard).shuffle(cpus);concurrent=len(cpus)>=2
    jobs=[]
    targets=pair['targets'];P=int(pair['P']);band=pair.get('band','high')
    span=25_000_000_000 if band=='low' else 1_000_000_000_000_000
    namespace=1_000_000_000_000+(run%20)*16*span if band=='low' else 7_000_000_000_000_000_000+(run%100)*16*span
    if a.smoke:namespace=9_000_000_000_000
    for i,which in enumerate(('mech','control')):
        kind='mech' if which=='mech' else pair['control_kind'];D=int(pair['D'] if i==0 else pair['control_D']);phase=str(pair['phase'] if i==0 else pair['control_phase']);policy='tail' if i==0 else pair.get('control_policy','ordinary')
        lane=2*shard+i;m=namespace+lane*span;end=m+span
        assert end<2**64
        seed=run+shard*100 # both arms same seed; disjoint m progression
        name=which;cfg=dict(kind=kind,P=P,D=D,phase=phase,policy=policy,targets=targets,start=m,end=end,budget=budget,cpu=cpus[i%len(cpus)],seed=seed,shard=shard,run_id=run,band=band)
        if kind=='native':
            dest=out/name
            record=str(ROOT/'records.txt');cutoff=float(pair.get('cutoff','.11581'));cfg['cutoff']=cutoff;cfg['record_sha256']=sha(record)
            cmd=['python3','-u','research/mech-v4/baseline_runner.py','--binary',str(ROOT/'hunter'),'--driver','native','--P',str(P),'--D',str(D),'--start',str(m),'--end',str(end),'--budget',str(budget),'--batch',str(20 if not a.smoke else 2),'--sieve',str(1000000000 if not a.smoke else 1000000),'--cutoff',str(cutoff),'--window','25','--records',record,'--out',str(dest)]
        else:
            assert kind=='mech';dest=out/(name+'.csv');batch=int(pair.get('batch',500));batch=8 if a.smoke else batch
            nb=min(100000,(span//D-3)//batch);assert nb>0
            zsh=int(pair.get('zsh',10000));zd=int(pair.get('zd',100000));cfg|={'batch':batch,'batch_cap':nb,'zsh':zsh,'zd':zd}
            cmd=[str(ROOT/'mech'),str(P),str(D),str(m),str(nb if not a.smoke else 1),str(batch),'.125',str(zsh),str(zd),str(dest),str(budget),'.02',targets,policy,str(seed),'512',phase]
        cfg['command']=cmd;jobs.append((name,kind,dest,cfg,cmd))
    (out/'plan.json').write_text(json.dumps({'pair':pair,'cores':cpus,'concurrent':concurrent,'arms':[j[3] for j in jobs]},indent=2))
    active={};finished={}
    def launch(job):
        name,kind,path,cfg,cmd=job;log=(out/(name+'.log')).open('w',buffering=1)
        def setup():os.sched_setaffinity(0,{cfg['cpu']})
        p=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,preexec_fn=setup,start_new_session=True)
        active[p.pid]=(p,job,log,time.monotonic())
        print(f"START {name} {kind} P{P}/D{cfg['D']} CPU={cfg['cpu']} cap={budget}",flush=True)
    # On one-core runners run sequentially. Alternate order by run/shard.
    order=jobs if (run+shard)%2==0 else list(reversed(jobs))
    launch(order[0]);pending=order[1:]
    if concurrent:launch(pending.pop(0))
    try:
        while active:
            for pid,(p,job,log,t0) in list(active.items()):
                got,status,u=os.wait4(pid,os.WNOHANG)
                if not got:continue
                p.returncode=os.waitstatus_to_exitcode(status);log.close();del active[pid]
                name,kind,path,cfg,_=job
                try:s=summarize_native(path,cfg) if kind=='native' else summarize_mech(path,cfg)
                except Exception as e:s={'summary_error':str(e)}
                cpu=u.ru_utime+u.ru_stime
                item={'config':cfg,'returncode':p.returncode,'actual_cpu_s':cpu,'wall_s':time.monotonic()-t0,'results':s}
                (out/(name+'-summary.json')).write_text(json.dumps(item,indent=2))
                finished[name]=item;print('FINISHED',name,'cpu',cpu,'rc',p.returncode,'results',json.dumps(s),flush=True)
            if not active and pending:launch(pending.pop(0))
            if active:time.sleep(.25)
    finally:
        for pid,(p,job,log,t0) in active.items():
            try:os.killpg(pid,signal.SIGTERM)
            except ProcessLookupError:pass
    (out/'paired_summary.json').write_text(json.dumps(finished,indent=2))
    if len(finished)!=2 or any(x['returncode']!=0 or 'summary_error' in x['results'] for x in finished.values()):return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
