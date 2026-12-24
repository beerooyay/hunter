"""Hunter farm: the zero-token glue around the proven one-wave engine.

The engine (pinned campaign source cee4bd9, native Praetor hunter, blitz_campaign
and blitz_report) is unchanged. This file only decides what each wave hunts and
remembers what earlier waves found, so the farm can run back to back without a
person or a model launching every wave.

    python3 farm.py plan    LEDGER_DIR RUN_ID [--shards 16]        -> matrix JSON
    python3 farm.py known   LEDGER_DIR PINNED_KNOWN OUT            -> merged known-results.tsv
    python3 farm.py harvest LEDGER_DIR AGGREGATE_JSON MANIFEST RUN_ID [--live merits.txt]

The ledger is a plain directory (the farm-ledger branch in CI):

    known.tsv    best verified local find per gap that the public table does not
                 have yet ("gap merit expression"). Fed into the next wave's
                 frozen table, so later waves never re-count a gap we already beat.
    SUBMIT.txt   the lines to paste into the public table. Rebuilt every harvest,
                 so lines drop out by themselves once the public table has them.
    stats.tsv    per wave, per lane: shards, new records. Drives the allocation.
    waves.tsv    one line per wave.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

MERITS_URL = "https://primegaps.cloudygo.com/merits.txt"
EXPR = re.compile(r"[0-9]+\*[0-9]+#/[0-9]+-[0-9]+")

# Every lane the pinned engine accepts (blitz_campaign.ALLOWED_ARMS x variants).
LANES = [
    ("6007.2310", "baseline"), ("6007.2310", "half-cutoff"),
    ("8009.2310", "baseline"), ("8009.2310", "half-cutoff"),
    ("6007.210", "baseline"), ("8009.210", "baseline"),
]
# Per-lane finds per 5-hour shard, measured from the logs of 190 one-wave
# shards (10 waves, Dec 15 to Dec 21). 8009/210 never ran; it gets the overall
# mean. Worth PRIOR_SHARDS shards of evidence, so live results take over fast.
HISTORY = {
    ("6007.2310", "baseline"): 3.37, ("6007.2310", "half-cutoff"): 3.50,
    ("8009.2310", "baseline"): 3.26, ("8009.2310", "half-cutoff"): 3.25,
    ("6007.210", "baseline"): 3.00, ("8009.210", "baseline"): 3.26,
}
PRIOR_SHARDS = 3.0
DECAY = 0.85          # per wave: the table improves, so old evidence counts less
FLOOR = 1             # every lane keeps at least one shard of exploration
TIE = Decimal("0.00005")


# ---------- small file helpers ----------

def read_rows(path):
    """Rows of 'gap merit expression' -> {gap: (Decimal merit, expression)}."""
    rows = {}
    path = Path(path)
    if not path.is_file():
        return rows
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        f = line.split()
        if len(f) != 3 or not EXPR.fullmatch(f[2]):
            raise ValueError(f"{path}:{n}: expected 'gap merit expression'")
        g, m = int(f[0]), Decimal(f[1])
        if g <= 0 or g % 2 or not m.is_finite() or m <= 0:
            raise ValueError(f"{path}:{n}: bad gap or merit")
        if g not in rows or m > rows[g][0]:
            rows[g] = (m, f[2])
    return rows


def write_rows(path, rows):
    text = "".join(f"{g} {m} {e}\n" for g, (m, e) in sorted(rows.items()))
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def parse_live(data):
    live = {}
    for line in data.decode("utf-8", "replace").splitlines():
        f = line.split()
        if len(f) < 2 or not f[0].isdigit():
            continue
        live[int(f[0])] = max(Decimal(f[1]), live.get(int(f[0]), Decimal(0)))
    if len(live) < 100_000:
        raise ValueError("refusing a missing or truncated public table")
    return live


def fetch_live():
    req = urllib.request.Request(MERITS_URL, headers={"User-Agent": "Hunter-farm/1"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return parse_live(r.read(20_000_000))
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(5 * 2 ** attempt)


def read_stats(path):
    out = []
    path = Path(path)
    if path.is_file():
        for line in path.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                run, arm, variant, shards, records = line.split("\t")[:5]
                out.append((int(run), arm, variant, int(shards), int(records)))
    return out


# ---------- plan: Thompson sampling over lanes ----------

def posterior(stats):
    """Decayed Gamma-Poisson posterior per lane: (alpha, beta) in records, shards."""
    runs = sorted({s[0] for s in stats})
    age = {run: len(runs) - 1 - i for i, run in enumerate(runs)}
    post = {lane: [HISTORY[lane] * PRIOR_SHARDS, PRIOR_SHARDS] for lane in LANES}
    for run, arm, variant, shards, records in stats:
        if (arm, variant) in post:
            w = DECAY ** age[run]
            post[(arm, variant)][0] += w * records
            post[(arm, variant)][1] += w * shards
    return post


def plan(stats, run_id, shards=16, floor=FLOOR):
    if not max(1, len(LANES) * floor) <= shards <= 255:
        raise ValueError("shard count out of range")
    rng = random.Random(int(run_id))
    post = posterior(stats)
    counts = {lane: floor for lane in LANES}
    for _ in range(shards - floor * len(LANES)):
        draw = {lane: rng.gammavariate(a, 1.0 / b) for lane, (a, b) in post.items()}
        counts[max(draw, key=draw.get)] += 1
    # Interleave lanes so a partially queued wave still samples every lane.
    order, left = [], dict(counts)
    while any(left.values()):
        for lane in LANES:
            if left[lane]:
                order.append(lane)
                left[lane] -= 1
    rows = [dict(shard=i, arm=a, variant=v) for i, (a, v) in enumerate(order)]
    means = {f"{a}/{v}": round(al / be, 3) for (a, v), (al, be) in post.items()}
    return {"include": rows}, means


# ---------- known: what the next wave must treat as already found ----------

def merged_known(ledger_dir, pinned_path):
    rows = read_rows(pinned_path)
    for g, row in read_rows(Path(ledger_dir) / "known.tsv").items():
        if g not in rows or row[0] > rows[g][0]:
            rows[g] = row
    return rows


# ---------- harvest: credit a finished wave ----------

def harvest(ledger_dir, aggregate, manifest, run_id, live, now=None):
    ledger = Path(ledger_dir)
    ledger.mkdir(parents=True, exist_ok=True)
    stats = ledger / "stats.tsv"
    if stats.exists() and str(run_id) in {l.split("\t")[0] for l in stats.read_text().splitlines()}:
        raise ValueError(f"run {run_id} was already harvested")
    known = read_rows(ledger / "known.tsv")
    matrix = manifest.get("matrix", {}).get("include", [])
    planned = {(str(r["shard"]), r["arm"], r["variant"]) for r in matrix}
    # Only shards that ran their full search count as exposure, so a runner
    # that died early never makes its lane look worse than it is.
    done = set()
    for rep in aggregate.get("artifact_reports", []):
        m = rep.get("manifest", {})
        ident = (str(m.get("shard")), m.get("arm"), m.get("variant"))
        if ident in planned and m.get("outcome") == "completed" and str(m.get("run_id")) == str(run_id):
            done.add(ident)
    shards = {}
    for _, arm, variant in done:
        shards[(arm, variant)] = shards.get((arm, variant), 0) + 1

    best = {}   # gap -> (merit, expression, lane)
    for c in aggregate.get("candidates", []):
        if c.get("verification_status") != "OK" or not c.get("reported_found"):
            continue
        prov = (c.get("provenance") or [{}])[0]
        lane = (prov.get("arm"), prov.get("variant"))
        g, m = int(c["gap"]), Decimal(str(c["merit"]))
        if g not in best or m > best[g][0]:
            best[g] = (m, c["expression"], lane)

    new = {}
    for g, (m, e, lane) in best.items():
        bar = max(live.get(g, Decimal(0)), known.get(g, (Decimal(0),))[0])
        if m > bar + TIE:
            new[g] = (m, e, lane)
            known[g] = (m, e)

    # Keep only what the public table still lacks; that is also the submit list.
    known = {g: r for g, r in known.items() if r[0] > live.get(g, Decimal(0)) + TIE}
    write_rows(ledger / "known.tsv", known)
    (ledger / "SUBMIT.txt").write_text(
        "".join(f"{g} {m} {e}\n" for g, (m, e) in sorted(known.items())))

    credit = {}
    for m, e, lane in new.values():
        credit[lane] = credit.get(lane, 0) + 1
    if not stats.exists():
        stats.write_text("# run\tarm\tvariant\tshards\tnew_records\n")
    with stats.open("a") as f:
        for lane in sorted(set(shards) | set(credit), key=lambda l: (str(l[0]), str(l[1]))):
            if lane[0] is None:
                continue
            f.write(f"{run_id}\t{lane[0]}\t{lane[1]}\t{shards.get(lane, 0)}\t{credit.get(lane, 0)}\n")

    counts = aggregate.get("candidate_counts", {})
    waves = ledger / "waves.tsv"
    if not waves.exists():
        waves.write_text("# run\tharvested_utc\tshards_completed\tverified_ok\tpending\tnew_records\tsubmit_queue\n")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    with waves.open("a") as f:
        f.write(f"{run_id}\t{stamp}\t{len(done)}/{len(matrix)}\t{counts.get('OK', 0)}\t"
                f"{counts.get('PENDING', 0)}\t{len(new)}\t{len(known)}\n")
    return {"run": str(run_id), "shards": len(done), "planned": len(matrix), "verified_ok": counts.get("OK", 0),
            "pending": counts.get("PENDING", 0), "new_records": len(new),
            "submit_queue": len(known),
            "by_lane": {f"{a}/{v}": credit.get((a, v), 0) for a, v in shards},
            "new": [f"{g} {m} {e}" for g, (m, e, _) in sorted(new.items())]}


def markdown(result, means=None):
    lines = [f"## Hunter farm wave {result['run']}", "",
             f"**{result['new_records']} new records** (verified, beating the live table and every earlier wave) "
             f"from {result['shards']} of {result['planned']} shards that finished. Submit queue: **{result['submit_queue']}** lines in "
             "`SUBMIT.txt` on the `farm-ledger` branch.", "",
             "| lane | new records |", "| --- | ---: |"]
    lines += [f"| {k} | {v} |" for k, v in sorted(result["by_lane"].items())]
    if result["new"]:
        lines += ["", "```", *result["new"], "```"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan"); a.add_argument("ledger"); a.add_argument("run_id"); a.add_argument("--shards", type=int, default=16)
    b = sub.add_parser("known"); b.add_argument("ledger"); b.add_argument("pinned"); b.add_argument("out")
    c = sub.add_parser("harvest"); c.add_argument("ledger"); c.add_argument("aggregate"); c.add_argument("manifest")
    c.add_argument("run_id"); c.add_argument("--live"); c.add_argument("--summary")
    args = p.parse_args(argv)
    if args.cmd == "plan":
        matrix, means = plan(read_stats(Path(args.ledger) / "stats.tsv"), args.run_id, args.shards)
        print(json.dumps(matrix, separators=(",", ":")))
        print("lane posterior means (records/shard): " + json.dumps(means), file=sys.stderr)
    elif args.cmd == "known":
        write_rows(args.out, merged_known(args.ledger, args.pinned))
    else:
        live = parse_live(Path(args.live).read_bytes()) if args.live else fetch_live()
        result = harvest(args.ledger, json.loads(Path(args.aggregate).read_text()),
                         json.loads(Path(args.manifest).read_text()), args.run_id, live)
        print(json.dumps({k: v for k, v in result.items() if k != "new"}))
        if args.summary:
            with open(args.summary, "a") as f:
                f.write(markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
