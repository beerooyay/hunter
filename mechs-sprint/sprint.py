"""One 19-mech benchmark. Search for 7200 seconds, then independently check candidates."""
from pathlib import Path
import usage
import csv, hashlib, json, math, os, resource, subprocess, sys, time, urllib.request

SECONDS = 7200
VERIFY_SECONDS = 1800
URL = "https://primegaps.cloudygo.com/merits.txt"
# 8 Garg-style discovery mechs, 6 diverse high-merit bands, 5 historic 1439# bands.
# The 16001#/30030 phases are taken from coefficients in the published A.Garg batches;
# workers search disjoint, previously unassigned multiplier windows.
PLAN = [
    ("new",16001,30030,22843), ("new",16001,30030,28417),
    ("new",16001,30030,25177), ("new",16001,30030,7289),
    ("new",16001,30030,8963),  ("new",16001,30030,2077),
    ("new",16001,30030,24671), ("new",16001,30030,22027),
    ("merit",337,210,61), ("merit",373,210,1),
    ("merit",409,30,1), ("merit",421,210,1),
    ("merit",503,210,1), ("merit",521,210,1),
    ("merit",1439,2310,53), ("merit",1439,2310,359),
    ("merit",1439,2310,1993), ("merit",1439,2310,1303),
    ("merit",1439,2310,1181)
]
# Feasible uint64 multiplier anchors. Each core gets a distinct band; phase is derived
# from the anchor so reservations remain wheel-coprime and reproducible.
ANCHORS = {
  8:[6213645659191,363988776293,8213645659191,2363988776293],
  9:[4000000000000000001,4002000000000000001,4004000000000000001,4006000000000000001],
 10:[5000000000000000001,5002000000000000001,5004000000000000001,5006000000000000001],
 11:[6000000000000000001,6002000000000000001,6004000000000000001,6006000000000000001],
 12:[8251500010435838041,8253500010435838041,8255500010435838041,8257500010435838041],
 13:[9000000000000000001,9002000000000000001,9004000000000000001,9006000000000000001],
 14:[17440361647223,17325055497313,17546437666213,25769303913071],
 15:[201504264571199,201151426732139,201261502249139,25394073504871],
 16:[1223553299725363,1028561919506207,441041839285477,17440361647223],
 17:[17440361647223,25394073504871,201151426732139,441041839285477],
 18:[25769303913071,201261502249139,1028561919506207,1223553299725363]
}
WIDTH = 500_000_000_000
def lane(shard, core, number):
    if not (0<=shard<19 and 0<=core<4 and 0<number<100000):
        raise ValueError("invalid reservation")
    role,p,d,phase=PLAN[shard]
    if p==16001:
        # A 20M reservation was exhausted after only 12 decisions in the
        # previous sprint. Use a fresh, much wider namespace, beyond runs 24/25.
        width=200_000_000
        slot=width+2*d
        low=1_000_000_000_000+(((number-1)*19+shard)*4+core)*slot
        low += (phase-low)%d
        return dict(role=role,p=p,d=d,phase=phase,start=low,stop=low+width,core=core)
    if role=="merit":
        anchor=ANCHORS[shard][core]
        phase=anchor%d
        if math.gcd(phase,d)!=1:
            anchor += next(x for x in range(1,d) if math.gcd((anchor+x)%d,d)==1)
            phase=anchor%d
        width=1_000_000_000_000
        low=anchor+100_000_000+((number-1)*44+(shard-8)*4+core)*width
        return dict(role=role,p=p,d=d,phase=phase,start=low,stop=low+width,core=core,anchor=anchor)
    raise ValueError("unknown role")

def matrix():
    return {"include":[dict(shard=i,role=a[0],p=a[1]) for i,a in enumerate(PLAN)]}

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def dump(path,obj):
    path=Path(path)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
    tmp.replace(path)

def read_table(data):
    records={}
    for line in data.decode().splitlines():
        if not line.strip():continue
        a,b,*_=line.split()
        g,m=int(a),float(b)
        if g<=0 or not math.isfinite(m) or m<=0 or g in records:raise ValueError("bad gap row")
        records[g]=m
    if len(records)<100000 or len(data)<1000000 or 2 not in records:
        raise ValueError("truncated table")
    return records

def fetch():
    req=urllib.request.Request(URL,headers={"User-Agent":"MECH-record-benchmark/1"})
    for n in range(3):
        try:
            with urllib.request.urlopen(req,timeout=30) as r:data=r.read(20_000_000)
            return read_table(data)
        except (OSError,ValueError):
            if n==2:raise
            time.sleep(2**n)

def write_table(path, records):
    Path(path).write_text("".join(f"{g} {m:.4f}\n" for g,m in sorted(records.items())))

def gmp_version():
    import ctypes
    try:
        lib=ctypes.CDLL("libgmp.so.10")
        return ctypes.c_char_p.in_dll(lib,"__gmp_version").value.decode()
    except (OSError,ValueError,AttributeError):
        return None

def freeze():
    records=fetch()
    received=time.time()
    write_table("public-start.txt",records)
    for line in Path("known-results.tsv").read_text().splitlines():
        if not line.strip():continue
        g,m,_=line.split()
        if not math.isfinite(float(m)) or float(m)<=0 or int(g)<=0:raise ValueError("local row")
        records[int(g)]=max(float(m),records.get(int(g),0))
    write_table("records.txt",records)
    cfg=dict(run=os.environ["GITHUB_RUN_ID"],revision=os.environ["GITHUB_SHA"],
             number=int(os.environ["GITHUB_RUN_NUMBER"]),source=URL,records=len(records),
             public_received=received, schema=1,
             compiler=subprocess.check_output(["g++","--version"],text=True).splitlines()[0],
             gmp=gmp_version(),
             files={p:sha(p) for p in ("records.txt","mechs","tail","sprint.py","usage.py",
                "study.py","public-start.txt","known-results.tsv","mech.cpp","mechs.cpp","tail38.cpp")},
             seconds=SECONDS,matrix=matrix(),frozen=time.time())
    read_table(Path("records.txt").read_bytes())
    dump("manifest.json",cfg)
    print(json.dumps(cfg))

def command(a,seconds,cores,out):
    p,d,phase,lo,hi=(a[k] for k in ("p","d","phase","start","stop"))
    role=a["role"]
    if role in ("control","merit"):
        high=role=="merit"
        n,exp=(128,128) if high else (50,1)
        # The fastest 337# lanes exhausted the old 100k batch cap before
        # the hour ended. Make the reservation, not an arbitrary cap, the limit.
        batches=(hi-lo-2*d)//(n*exp*d)
        return list(map(str,["./tail",p,d,lo,batches,n,.125,10000,100000 if high else 1000000,
            out,seconds,.02,"20,30,40" if high else "18,25","count38" if high else "ordinary",
            31000+a["core"],1,phase,3000000 if high else 1000000,1,exp,10000]))
    return list(map(str,["./mechs",p,d,phase,lo,hi,seconds,cores if role=="new" else 1,
                         role,"records.txt",out]))

def read_results(path,a,records):
    stats=dict(tested=0,prps=0,completed=0,best=0,tails={str(t):0 for t in (20,25,29,30,40)})
    stats.update(outcomes={},endpoint_prps=0)
    hits=[]
    with open(path) as f:
        for row in csv.DictReader(f):
            stats["tested"]+=1
            stats["prps"]+=int(row["actual_PRPs"])
            status=row["status"]
            stats["outcomes"][status]=stats["outcomes"].get(status,0)+1
            stats["endpoint_prps"]+=int(row.get("verification_PRPs",0))
            if status!="complete":continue
            p,d,m,l,r,g=(int(row[k]) for k in ("P","d","m","left","right","gap"))
            score=float(row["merit"])
            if (not a["start"]<=m<a["stop"] or m%d!=a["phase"] or
                (p,d)!=(a["p"],a["d"]) or l<=0 or r<=0 or g!=l+r or g%2
                or not math.isfinite(score) or score<=0 or int(row.get("elapsed_ms",0))>SECONDS*1000):
                raise ValueError("unexpected candidate")
            stats["completed"]+=1
            stats["best"]=max(stats["best"],score)
            for t in stats["tails"]:stats["tails"][t]+=int(score>=int(t))
            old=records.get(g,0.)
            if score>=old-.00005 or score>=29:
                hits.append(dict(core=a["core"],row=stats["tested"],p=p,d=d,m=m,left=l,right=r,gap=g,merit=score,old=old,
                                 expression=f"{m}*{p}#/{d}-{l}",status="pending"))
    return stats,hits

def verify(hit,cores,timeout):
    cmd=["./mechs","verify"]+[str(hit[k]) for k in ("p","d","m","left","right")]+[str(cores)]
    try:r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
    except subprocess.TimeoutExpired:return
    if r.returncode==1:
        hit["status"]="failed"
        return
    r.check_returncode()
    merit=float(r.stdout)
    if not math.isclose(merit,hit["merit"],rel_tol=1e-10):
        raise ValueError("merit mismatch")
    hit.update(merit=merit,status="verified")

def cpu():
    t=resource.getrusage(resource.RUSAGE_CHILDREN)
    return t.ru_utime+t.ru_stime

def run_one(cfg,shard,epoch,cores,seconds=SECONDS):
    records=read_table(Path("records.txt").read_bytes())
    out=Path("results")
    out.mkdir()
    count=1 if PLAN[shard][0]=="new" else cores
    lanes=[lane(shard,i,cfg["number"]) for i in range(count)]
    rep=dict(run=cfg["run"],shard=shard,seconds=seconds,cores=cores,epoch=epoch,
             snapshot=cfg["files"]["records.txt"],lanes=lanes,hits=[],finished=False,
             host=usage.host(),verification_cpu_seconds=0.)
    report=out/"report.json"
    dump(report,rep)
    if time.time()<epoch:time.sleep(epoch-time.time())
    start=time.time()
    if start-epoch>120:raise RuntimeError("late worker, no second wave")
    rep["start"]=start
    deadline=time.monotonic()+seconds
    threads=[];t0=cpu()
    try:
        for a in lanes:
            stem=out/str(a["core"])
            args=command(a,max(0.01,deadline-time.monotonic()),cores,str(stem)+".csv")
            a["command"]=args
            with open(str(stem)+".log","w") as log:
                threads.append(subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT))
        dump(report,rep)
        while time.monotonic()<deadline:
            if all([usage.reap(p,a) for p,a in zip(threads,lanes)]):break
            time.sleep(min(.2,max(0,deadline-time.monotonic())))
    finally:
        rep["stop"]=time.time()
        usage.stop(threads,lanes,grace=60)
    rep["drained"]=time.time()
    rep["search_cpu_seconds"]=cpu()-t0
    rep["codes"]=[p.returncode for p in threads]
    dump(report,rep)
    if abs(rep["search_cpu_seconds"]-sum(a["usage"]["cpu_s"] for a in lanes))>.002:
        raise RuntimeError("per-lane accounting mismatch")
    for a in lanes:
        stats,hits=read_results(out/(str(a["core"])+".csv"),a,records)
        a["metrics"]=stats
        rep["hits"].extend(hits)
    rep["finished"]=(all(p.returncode==0 for p in threads) and rep["stop"]>=start+seconds-2)
    dump(report,rep)
    print("Search finished",json.dumps(rep),flush=True)
    limit=time.monotonic()+VERIFY_SECONDS
    for h in sorted(rep["hits"],key=lambda h:(h["old"]>=h["merit"],-h["merit"])):
        if time.monotonic()>=limit:break
        before=cpu()
        clock=time.monotonic()
        verify(h,cores,max(.001,limit-clock))
        h["verify_wall_s"]=time.monotonic()-clock
        h["verify_cpu_s"]=cpu()-before
        rep["verification_cpu_seconds"]=cpu()-t0-rep["search_cpu_seconds"]
        dump(report,rep)
        print(json.dumps(h),flush=True)
    if not rep["finished"]:raise RuntimeError("incomplete search")
    if any(h["status"]=="failed" for h in rep["hits"]):raise RuntimeError("failed verification")

def reconcile(hits,live):
    best={};pending=[];ties=[];high=[]
    for h in hits:
        if h["status"]!="verified":
            pending.append(h);continue
        if h["merit"]>=29:high.append(h)
        g=h["gap"];prior=max(h["old"],live.get(g,0.))
        if abs(h["merit"]-prior)<=.00005:
            ties.append(h);continue
        if h["merit"]<=prior:continue
        if g not in best or h["merit"]>best[g]["merit"]:best[g]=h
    ready=sorted(best.values(),key=lambda h:h["gap"])
    return ready,pending,ties,high

def collect(cfg,epoch):
    out=Path("aggregate");out.mkdir()
    reports={};hits=[];stats={}
    for path in sorted(Path("shards").rglob("report.json")):
        r=json.loads(path.read_text());i=r["shard"]
        if (i in reports or i not in range(19) or r["run"]!=cfg["run"] or
            r["seconds"]!=SECONDS or r["epoch"]!=epoch or r["snapshot"]!=cfg["files"]["records.txt"]):
            raise ValueError("duplicate, mixed or foreign shard")
        reports[i]=r
        for a in r["lanes"]:
            key=f'{a["role"]} {a["p"]}#/{a["d"]}'
            t=stats.setdefault(key,dict(core_hours=0,completed=0,prps=0,best=0,records=0,new=0))
            v=a.get("metrics",{})
            t["core_hours"]+=r["cores"]*SECONDS/3600/len(r["lanes"])
            t["completed"]+=v.get("completed",0);t["prps"]+=v.get("prps",0)
            t["best"]=max(t["best"],v.get("best",0))
        hits.extend(dict(h,shard=i) for h in r["hits"])
    dump(out/"all-candidates.json",hits)
    live=fetch()
    received=time.time()
    write_table(out/"public-end.txt", live)
    dump(out/"end.json",dict(received=received,sha256=sha(out/"public-end.txt")))
    ready,pending,ties,high=reconcile(hits,live)
    def export(name,rows):
        (out/name).write_text("".join(f'{x["gap"]} {x["merit"]:.4f} {x["expression"]}\n' for x in rows))
    for h in ready:
        t=stats[f'{PLAN[h["shard"]][0]} {h["p"]}#/{h["d"]}']
        t["records"]+=1
        t["new"]+=int(h["old"]==0 and h["gap"] not in live)
    for t in stats.values():
        t["records_per_allocated_core_hour"]=t["records"]/t["core_hours"]
    export("READY.txt",ready)
    fresh=[h for h in ready if h["old"]==0 and h["gap"] not in live]
    export("NEW_GAPS.txt",fresh)
    export("HIGH_MERIT_29_PLUS.txt",high)
    dump(out/"review.json",dict(unverified_or_failed=pending,rounded_ties=ties))
    missing=[i for i in range(19) if i not in reports or not reports[i]["finished"]]
    result=dict(unique_verified_improvements_including_new=len(ready),new_sizes=len(fresh),
                target=10,unfinished_shards=missing,by_family=stats,checked=time.time(),
                pending_or_failed=len(pending),ties=len(ties),verified_29_plus=len(high),
                note="Probable-prime checks, compared to published list. Check again before submitting.")
    dump(out/"summary.json",result)
    print(json.dumps(result,indent=2))
    if missing:raise RuntimeError("partial benchmark")

def main():
    if os.environ.get("GITHUB_RUN_ATTEMPT")!="1":raise ValueError("fresh runs only")
    task=sys.argv[1]
    if task=="freeze":return freeze()
    cfg=json.loads(Path("manifest.json").read_text())
    if cfg["run"]!=os.environ["GITHUB_RUN_ID"] or cfg["revision"]!=os.environ["GITHUB_SHA"]:
        raise RuntimeError("mixed build")
    if any(sha(p)!=digest for p,digest in cfg["files"].items()):raise RuntimeError("checksum mismatch")
    epoch=int(os.environ["STARTS_AT"])
    if task=="collect":return collect(cfg,epoch)
    if task!="run":raise ValueError("task")
    run_one(cfg,int(sys.argv[2]),epoch,min(4,len(os.sched_getaffinity(0))))

if __name__=="__main__":main()
