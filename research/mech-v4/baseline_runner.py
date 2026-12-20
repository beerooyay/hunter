#!/usr/bin/env python3
"""Run the unmodified record-first Hunter engine under a counted one-core CPU budget.
No scheduler learning, record submission or repository/network mutations.
The native driver invokes ./hunter hunt; legacy uses the C fallback's identical CLI.
"""
import argparse, json, os, pathlib, resource, subprocess, time, math, signal, hashlib, sys

def cpuchild():
    u=resource.getrusage(resource.RUSAGE_CHILDREN)
    return u.ru_utime+u.ru_stime

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--binary',required=True)
    p.add_argument('--driver',choices=['native','legacy'],required=True)
    p.add_argument('--P',type=int,required=True); p.add_argument('--D',type=int,required=True)
    p.add_argument('--start',type=int,required=True); p.add_argument('--end',type=int,required=True)
    p.add_argument('--budget',type=float,required=True); p.add_argument('--batch',type=int,default=20)
    p.add_argument('--sieve',type=int,default=1000000000);p.add_argument('--cutoff',type=float,default=.11581)
    p.add_argument('--window',type=float,default=25);p.add_argument('--records',required=True)
    p.add_argument('--out',required=True); p.add_argument('--cpu',type=int,default=None)
    a=p.parse_args(); assert 2<=a.P<=32003 and 0<a.D and a.sieve>=a.P
    assert 0<a.start<a.end<2**64 and 0<a.budget<=15000 and 0<a.batch<=200000 and 1<=a.window<=100
    if a.cpu is not None: os.sched_setaffinity(0,{a.cpu})
    out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=False)
    rec=pathlib.Path(a.records).resolve()
    assert rec.stat().st_size>=1000000
    binary=str(pathlib.Path(a.binary).resolve()); assert pathlib.Path(binary).exists()
    cfg=vars(a)|{'records_sha256':hashlib.sha256(rec.read_bytes()).hexdigest(),'binary_sha256':hashlib.sha256(pathlib.Path(binary).read_bytes()).hexdigest()}
    (out/'config.json').write_text(json.dumps(cfg,indent=2))
    # exact ln(P#) for sieve window sizing (requires only small primes)
    prime=bytearray(b'\1')*(a.P+1);prime[:2]=b'\0\0'
    for q in range(2,math.isqrt(a.P)+1):
        if prime[q]: prime[q*q::q]=b'\0'*((a.P-q*q)//q+1)
    lnK=sum(math.log(i) for i in range(2,a.P+1) if prime[i])-math.log(a.D)
    SL=math.ceil(a.window*(lnK+math.log(a.end)))
    env=os.environ.copy(); env.pop('HUNT_DRY',None);env['HUNTER_GPU']='0'
    start_cpu=cpuchild()+time.process_time(); start_wall=time.monotonic()
    m=a.start; j=0; sumrows=totalprp=complete=screened=0; best=0.; counts={str(x):0 for x in [10,15,20,25,30,35,40,45,50,55]}
    batchfile=(out/'batches.jsonl').open('w',buffering=1); raw=(out/'trials.tsv').open('w',buffering=1)
    def elapsed():return cpuchild()+time.process_time()-start_cpu
    failure=None; bestrow=None
    while m<a.end:
        remaining=a.budget-elapsed()
        if remaining<2:break
        n=min(a.batch,a.end-m)
        cmd=[binary]+(['hunt'] if a.driver=='native' else [])+[str(a.P),str(a.D),str(m),str(n),str(SL),str(a.sieve),str(a.cutoff),'15',str(rec)]
        rawbatch=out/f'job-{j:05d}.out'; err=out/f'job-{j:05d}.err'
        def cap():
            cap=max(1,math.floor(remaining))
            resource.setrlimit(resource.RLIMIT_CPU,(cap,cap))
        c0=elapsed(); wall=time.monotonic()
        with rawbatch.open('w') as fo,err.open('w') as fe:
            r=subprocess.run(cmd,stdout=fo,stderr=fe,env=env,preexec_fn=cap)
        rows=prps=done=0; summary={}
        with rawbatch.open() as f:
            for line in f:
                v=line.rstrip().split('\t')
                if len(v)>=20 and v[0]=='T':
                    try:
                        gap=int(v[7]);merit=float(v[8]);tr=int(v[10])+int(v[11]);ok=int(v[4]);mm=int(v[1])
                        assert m<=mm<m+n and tr>=0
                    except (ValueError,AssertionError):continue
                    rows+=1;prps+=tr;done+=ok;raw.write(line)
                    if ok:
                        for t in counts:
                            counts[t]+=merit>=float(t)
                        if merit>best:best=merit;bestrow={'m':mm,'left':int(v[5]),'right':int(v[6]),'gap':gap,'merit':merit}
                elif v[0]=='#':
                    summary=dict(w.split('=',1) for w in v[1:] if '=' in w)
        sumrows+=rows;totalprp+=prps;complete+=done;screened+=int(summary.get('cand',0))
        event=dict(batch=j,start=m,assigned=n,completed_batch=bool(summary),screened_from_complete_batches=screened,tested=rows,PRPs=prps,completed=done,cpu=elapsed()-c0,cpu_total=elapsed(),wall=time.monotonic()-wall,returncode=r.returncode,best=best,summary=summary)
        batchfile.write(json.dumps(event)+'\n')
        # Flush and preserve the canonical raw rows; duplicate job data are optional for tiny failures.
        if r.returncode==0 and summary:rawbatch.unlink(); err.unlink()
        if r.returncode not in (0,-signal.SIGKILL,-signal.SIGXCPU):
            failure=f'baseline child returncode={r.returncode}';break
        if r.returncode==0 and not summary:
            failure='missing normal summary';break
        m+=n;j+=1
        if r.returncode!=0:break
    s=dict(config=cfg,wall_s=time.monotonic()-start_wall,cpu_s=elapsed(),completed_batches=sum(1 for x in (out/'batches.jsonl').open() if json.loads(x)['completed_batch']),screened_complete_batches=screened,candidates_tested=sumrows,PRPs=totalprp,completed_gaps=complete,threshold_counts=counts,best=best,best_row=bestrow,last_assigned_exclusive=m,failure=failure)
    (out/'summary.json').write_text(json.dumps(s,indent=2))
    print(json.dumps(s),flush=True)
    return 2 if failure else 0
if __name__=='__main__':raise SystemExit(main())
