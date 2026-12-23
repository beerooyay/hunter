"""Offline MECH pilot export. Only runs after the workers have finished."""
from collections import Counter, defaultdict
import csv
import gzip
import json
import re
import random
from pathlib import Path

import sprint as s


def open_raw(path):
    """Read losslessly compressed post-search files or legacy raw files."""
    compressed = path.with_name(path.name + ".gz")
    if compressed.is_file():
        return gzip.open(compressed, "rt", newline="")
    return path.open(newline="")


def stages(folder, lane):
    """Count work from existing logs, including batches that yielded no tested gap."""
    core = lane["core"]
    if lane["command"][0] == "./tail":
        with open_raw(folder/f"{core}.csv.batches") as f:
            totals = Counter()
            for row in csv.DictReader(f):
                for k in ("screened","deep_screened","proxy_screened","tested","prp","verify_prp"):
                    totals[k] += int(row[k])
        m = lane["metrics"]
        if (totals["tested"],totals["prp"],totals["verify_prp"]) != (m["tested"],m["prps"],m["endpoint_prps"]):
            raise ValueError("inconsistent batch totals")
        return totals["proxy_screened"], totals["screened"], totals["deep_screened"]
    text = (folder/f"{core}.log").read_text()
    match = re.search(r"prescreen_cursor (\d+) decisions (\d+) tests (\d+)", text)
    if not match:
        raise ValueError("missing engine counters")
    cursor, tested, tests = map(int,match.groups())
    m = lane["metrics"]
    first = lane["start"] + (lane["phase"]-lane["start"]) % lane["d"]
    count, remainder = divmod(cursor-first,lane["d"])
    if (count < 0 or remainder or cursor > lane["stop"]+lane["d"] or
            tested != m["tested"] or tests != m["prps"]):
        raise ValueError("inconsistent sprint counters")
    # The last deep pass may have stopped midway. Never impute its size.
    return None, count, None


def write_csv(path, rows, fields=None):
    with path.open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=fields or list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def family(a):
    return f'{a["role"]} {a["p"]}#/{a["d"]}'


def classify(h, baseline):
    if h["status"] != "verified":
        return h["status"]
    if h["gap"] not in baseline:
        return "new"
    diff = h["merit"] - baseline[h["gap"]]
    if abs(diff) <= .00005:
        return "tie"
    return "improved" if diff > 0 else "below"


def rates(lanes, hits):
    # Count each width once per family, then independently for the fleet.
    winners = {}
    for h in hits:
        if h["frozen_result"] not in ("new","improved"):
            continue
        old = winners.get(h["gap"])
        if old is None or h["merit"] > old["merit"]:
            winners[h["gap"]] = h
    hours = sum(a["cpu_s"] for a in lanes)/3600
    verification = sum(a["verify_cpu_s"] for a in lanes)/3600
    def per(n, t):
        return n/t if t else None
    fresh = sum(h["frozen_result"]=="new" for h in winners.values())
    n = len(winners)
    high = [h for h in hits if h["status"]=="verified" and h["merit"]>=29]
    return dict(workers=len(set(a["shard"] for a in lanes)),lanes=len(lanes),
                search_cpu_h=hours, verification_cpu_h=verification,
                allocated_h=sum(a["allocated_s"] for a in lanes)/3600,
                tested=sum(a["tested"] for a in lanes),completed=sum(a["completed"] for a in lanes),
                prps=sum(a["prps"] for a in lanes),
                new_sizes=fresh, improved_sizes=n-fresh,
                unique_records=n, records_per_search_cpu_h=per(n,hours),
                new_per_search_cpu_h=per(fresh,hours),
                records_per_search_and_verify_cpu_h=per(n,hours+verification),
                verified_ge29=len(high), verified_ge30=sum(h["merit"]>=30 for h in high),
                verified_ge29_per_search_cpu_h=per(len(high),hours),
                pending=sum(h["status"]=="pending" for h in hits),
                failed=sum(h["status"]=="failed" for h in hits),
                ties=sum(h["frozen_result"]=="tie" for h in hits))


def load_worker(path,cfg,epoch,frozen,public,end):
    r = json.loads(path.read_text())
    i = r["shard"]
    if (i not in range(len(s.PLAN)) or r["run"]!=cfg["run"] or r["epoch"]!=epoch
            or r["snapshot"]!=cfg["files"]["records.txt"] or r["seconds"]!=cfg["seconds"]
            or not r["finished"] or not 1<=r["cores"]<=4):
        raise ValueError("incomplete or mismatched worker")
    n = 1 if s.PLAN[i][0]=="new" else r["cores"]
    if len(r["lanes"])!=n or r["codes"]!=[0]*n:
        raise ValueError("incorrect lane count or process failure")
    lanes,hits = [],[]
    by_core = defaultdict(list)
    for h in r["hits"]:
        if h["core"] not in range(n) or h["old"] != frozen.get(h["gap"],0.):
            raise ValueError("bad candidate attribution")
        by_core[h["core"]].append(h)
    for core, a in enumerate(r["lanes"]):
        expected = s.lane(i,core,cfg["number"])
        if any(a[k]!=v for k,v in expected.items()):
            raise ValueError("invalid assignment")
        proxy,screen,deep = stages(path.parent,a)
        u = a["usage"]
        m = a["metrics"]
        if u["exit_code"]!=0 or u["cpu_s"]<=0 or sum(m["outcomes"].values())!=m["tested"]:
            raise ValueError("invalid usage or attempt count")
        tag = dict(run=cfg["run"],shard=i,core=core,family=family(a))
        costs = sum(h.get("verify_cpu_s",0) for h in by_core[core])
        lanes.append(dict(**tag,role=a["role"],p=a["p"],d=a["d"],phase=a["phase"],
                          start_m=a["start"],stop_m_exclusive=a["stop"],cpu=r["host"]["cpu"],
                          epoch=epoch,started=r["start"],stop=r["stop"],drained=r["drained"],
                          allocated_s=r["cores"]*r["seconds"]/n,**u,verify_cpu_s=costs,
                          proxy_screened=proxy,screened=screen,deep_screened=deep,
                          tested=m["tested"],completed=m["completed"],prps=m["prps"],
                          inline_endpoint_prps=m["endpoint_prps"],best=m["best"] or None,
                          **{"raw_ge"+k:v for k,v in m["tails"].items()},
                          outcomes=json.dumps(m["outcomes"],sort_keys=True)))
        for h in by_core[core]:
            g = h["gap"]
            hits.append(dict(**tag,row=h["row"],gap=g,merit=h["merit"],expression=h["expression"],
                             status=h["status"],verify_cpu_s=h.get("verify_cpu_s"),
                             public_start=public.get(g),frozen=h["old"] or None,
                             end=end.get(g),frozen_result=classify(h,frozen),
                             public_start_result=classify(h,public)))
    if (abs(sum(a["cpu_s"] for a in lanes)-r["search_cpu_seconds"])>.002
            or abs(sum(a["verify_cpu_s"] for a in lanes)-r["verification_cpu_seconds"])>.002):
        raise ValueError("unattributed cpu time")
    return lanes,hits


def audit_sample(folder, lane):
    """A pre-specified sample for future independent evaluation, never a submission."""
    count = lane["proxy_screened"]
    if count is None:
        count = lane["screened"]
    if not count:
        return []
    k = min(32,count)
    p,d = lane["p"],lane["d"]
    start = lane["start_m"]
    first = start+(lane["phase"]-start)%d
    if first+(count-1)*d >= lane["stop_m_exclusive"]:
        raise ValueError("screen outside reservation")
    rng = random.Random(f'mech-v1/{lane["run"]}/{lane["shard"]}/{lane["core"]}')
    sample = {first+i*d:"unattempted" for i in sorted(rng.sample(range(count),k))}
    with open_raw(folder/f'{lane["core"]}.csv') as f:
        for row in csv.DictReader(f):
            m = int(row["m"])
            if m in sample:
                sample[m] = row["status"]
    return [dict(run=lane["run"],shard=lane["shard"],core=lane["core"],family=lane["family"],
                 p=p,d=d,m=m,original_status=status,population=count,draws=k,inclusion=k/count)
            for m,status in sample.items()]


def export(epoch):
    out = Path("paper")
    out.mkdir(exist_ok=True)
    cfg = json.loads(Path("manifest.json").read_text())
    if cfg["schema"]!=1 or any(s.sha(p)!=digest for p,digest in cfg["files"].items()):
        raise ValueError("wrong runtime or inputs")
    frozen,public = [s.read_table(Path(p).read_bytes()) for p in ("records.txt","public-start.txt")]
    end = {}
    end_meta = Path("aggregate/end.json")
    if end_meta.exists():
        p = Path("aggregate/public-end.txt")
        if s.sha(p)!=json.loads(end_meta.read_text())["sha256"]:
            raise ValueError("end table checksum mismatch")
        end = s.read_table(p.read_bytes())
    lanes,hits,errors = [],[],[]
    audit = []
    seen = set()
    for path in sorted(Path("shards").rglob("report.json")):
        try:
            rows, candidates = load_worker(path,cfg,epoch,frozen,public,end)
            i = rows[0]["shard"]
            if i in seen:
                raise ValueError("duplicate shard")
            sample = [x for a in rows for x in audit_sample(path.parent,a)]
            audit.extend(sample)
            seen.add(i)
            lanes.extend(rows)
            hits.extend(candidates)
        except (KeyError,ValueError,OSError,TypeError,IndexError) as e:
            errors.append(dict(path=str(path),reason=str(e)))
    missing = sorted(set(range(len(s.PLAN)))-seen)
    if lanes:
        write_csv(out/"lanes.csv",lanes)
    if audit:
        write_csv(out/"audit-sample.csv",audit)
    fields = "run shard core family row gap merit expression status verify_cpu_s public_start frozen end frozen_result public_start_result"
    write_csv(out/"candidates.csv",hits,fields.split())
    families = sorted(set(a["family"] for a in lanes))
    groups = [dict(family=f,**rates([a for a in lanes if a["family"]==f],
                                     [h for h in hits if h["family"]==f])) for f in families]
    complete = not errors and not missing
    if groups:
        write_csv(out/"families.csv",[dict(complete=complete,**g) for g in groups])
    summary = dict(run=cfg["run"],revision=cfg["revision"],epoch=epoch,complete=complete,
                   excluded_or_missing=missing,errors=errors,live_comparison=bool(end),
                   cohort=rates(lanes,hits),baseline="records.txt")
    s.dump(out/"pilot.json",summary)
    print(json.dumps(summary,indent=2))
    if not complete:
        raise RuntimeError("partial pilot, review exclusions")


if __name__=="__main__":
    import os
    export(int(os.environ["STARTS_AT"]))
