#!/usr/bin/env python3
"""Farm-zone test (law 2): records per CPU-hour, 3853#/2310 (predicted peak ~1650 digits) vs 6007#/2310 (current farm).
Counts completed gaps that beat the official record list at run time; emits GitHub annotations with the tallies."""
import argparse,csv,json,re,subprocess,sys
from pathlib import Path
ARMS={'3853':dict(P=3853,D=2310,phase=79),'6007':dict(P=6007,D=2310,phase=1049)}
def records(path):
    R={}
    for line in open(path,encoding='utf-8',errors='ignore'):
        if not line.startswith('INSERT'):continue
        v=re.search(r'VALUES\s*\((\d+),(?:[^,]*,){6}\s*([0-9.]+)',line)
        if v:g=int(v[1]);R[g]=max(R.get(g,0.),float(v[2]))
    return R
ap=argparse.ArgumentParser();ap.add_argument('arm');ap.add_argument('--rep',type=int,default=0);ap.add_argument('--cpu',type=int,default=18000)
ap.add_argument('--bin',default='build/farm');ap.add_argument('--gaps',default='pgl/allgaps.sql');ap.add_argument('--out',default='results')
a=ap.parse_args();arm=ARMS[a.arm];out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
R=records(a.gaps);assert len(R)>50000,len(R)
start=4_500_000_000_000_000_000+(int(a.arm)*10+a.rep)*10**12
rows=out/f'farm_{a.arm}_{a.rep}.csv'
cmd=[a.bin,str(arm['P']),str(arm['D']),str(start),'100000','50','.125','10000','1000000',str(rows),str(a.cpu),'.02','18,25','ordinary',str(31000+a.rep),'1',str(arm['phase']),'1000000','1','1','10000']
print(' '.join(cmd),flush=True);rc=subprocess.run(cmd).returncode
comp=rec=near=0;cpu=0.;best=(0,0,'');recs=[]
for r in csv.DictReader(open(rows)):
    if r['status']!='complete':continue
    comp+=1;g=int(r['gap']);m=float(r['merit']);old=R.get(g,0.)
    if m>best[0]:best=(m,g,r['m'])
    if m>old:rec+=1;recs.append(dict(gap=g,merit=m,m=r['m'],left=r['left'],old=old))
    elif m>old-1:near+=1
for r in csv.DictReader(open(str(rows)+'.batches')):cpu+=float(r['cpu_s'])
s=dict(arm=a.arm,rep=a.rep,rc=rc,cpu_h=cpu/3600,completed=comp,records=rec,near_records_within_1=near,records_per_cpu_h=rec/max(cpu/3600,1e-9),best=best,record_rows=recs[:50])
json.dump(s,open(out/f'summary_{a.arm}_{a.rep}.json','w'),indent=1)
print(f"::notice title=farm {a.arm} rep{a.rep}::cpu_h={cpu/3600:.2f} completed={comp} records={rec} near={near} rec_per_cpu_h={s['records_per_cpu_h']:.3f} best={best[0]:.3f} gap {best[1]}")
for x in recs[:20]:print(f"::notice title=record {a.arm}::gap {x['gap']} merit {x['merit']:.4f} (old {x['old']:.4f}) m={x['m']} left={x['left']}")
