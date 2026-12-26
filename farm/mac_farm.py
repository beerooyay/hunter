"""Run farm waves on your own machine (built for a Mac, works on Linux too).

Same pinned engine and ledger as the cloud farm. Each local wave:

  1. claims a fresh session number on the farm-ledger branch, which maps to a
     multiplier block the cloud can never reach (see LOCAL_BASE),
  2. freezes the live table plus every known find,
  3. splits the machine into 4-core shards (like one GitHub runner each),
  4. hunts, drains and verifies, then harvests into the ledger and pushes it.

    python3 farm/mac_farm.py setup            # once: build Praetor + the pinned hunter
    python3 farm/mac_farm.py run --hours 4    # one wave
    python3 farm/mac_farm.py run --loop       # back to back until you touch STOP

Everything lives in ~/hunter-farm (override with HUNTER_FARM_HOME). Touch
~/hunter-farm/STOP to stop after the current wave; Ctrl-C stops right away
(the campaign drains and still writes its results).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import farm  # noqa: E402

CAMPAIGN_SHA = "cee4bd9775e404620180045053fc874416a2bcb0"
PRAETOR_SHA = "e51ddcc577bbb2030c75c0b3bbb2ac2ce85c47cd"
REPO = os.environ.get("HUNTER_FARM_REPO", "https://github.com/beerooyay/hunter.git")
PRAETOR = "https://github.com/ceeboozwah/Praetor.git"
# Cloud waves use run_id * 1e8 (run ids are ~5.1e10 today, so ~5.1e18).
# Local sessions use fake run ids from 1.7e11 up, i.e. multipliers from 1.7e19,
# under the 1.84e19 uint64 limit and far above anything the cloud will reach
# for years. Session n gets run id LOCAL_BASE + n.
LOCAL_BASE = 170_000_000_000
MAX_SESSIONS = 4_000_000  # keeps run_id * 1e8 + 255 shards inside uint64
CORES_PER_SHARD = 4
HOME = Path(os.environ.get("HUNTER_FARM_HOME", Path.home() / "hunter-farm"))


def sh(cmd, cwd=None, env=None, check=True, quiet=False):
    if not quiet:
        print("+ " + " ".join(map(str, cmd)), flush=True)
    return subprocess.run(list(map(str, cmd)), cwd=cwd, env=env, check=check, text=True,
                          stdout=subprocess.PIPE if quiet else None)


def perf_cores():
    if platform.system() == "Darwin":
        for key in ("hw.perflevel0.physicalcpu", "hw.physicalcpu"):
            r = subprocess.run(["sysctl", "-n", key], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip().isdigit():
                return int(r.stdout.strip())
    return os.cpu_count() or 1


def wave_port(run_id, shard):
    """A fresh port block per wave. macOS holds a closed port for ~30 s, and the
    next wave starts seconds after the last, so reusing ports killed shards
    with "Address already in use"."""
    return 20000 + (int(run_id) % 5000) * 8 + int(shard)


def shard_plan(cores):
    """Split cores into shards of CORES_PER_SHARD; a remainder of 2+ gets its own shard."""
    full, rest = divmod(max(1, cores), CORES_PER_SHARD)
    sizes = [CORES_PER_SHARD] * full + ([rest] if rest >= 2 or not full else [])
    return sizes


# ---------- setup ----------

def setup(args):
    HOME.mkdir(parents=True, exist_ok=True)
    praetor = HOME / "Praetor"
    if not (praetor / "target/release/ourc").exists():
        if not praetor.exists():
            sh(["git", "init", "-q", praetor])
            sh(["git", "-C", praetor, "remote", "add", "origin", PRAETOR])
        sh(["git", "-C", praetor, "fetch", "-q", "--depth", "1", "origin", PRAETOR_SHA])
        sh(["git", "-C", praetor, "checkout", "-q", "--detach", "FETCH_HEAD"])
        sh(["cargo", "build", "-q", "--release", "-p", "ourc"], cwd=praetor)
    engine = HOME / "engine"
    if not engine.exists():
        sh(["git", "clone", "-q", REPO, engine])
    sh(["git", "-C", engine, "fetch", "-q", "origin", CAMPAIGN_SHA])
    sh(["git", "-C", engine, "checkout", "-q", "--detach", CAMPAIGN_SHA])
    env = dict(os.environ, OURC=str(praetor / "target/release/ourc"),
               OUR_RUNTIME=str(praetor / "compiler/runtime"))
    sh(["./build.sh"], cwd=engine, env=env)
    sh([sys.executable, "-u", "blitz_tests.py", "--native"], cwd=engine)
    print(f"\nready: {perf_cores()} performance cores -> shards {shard_plan(perf_cores())}")


# ---------- ledger ----------

def ledger_sync(ledger):
    if not (ledger / ".git").exists():
        r = sh(["git", "clone", "-q", "--branch", "farm-ledger", REPO, ledger], check=False)
        if r.returncode:
            sh(["git", "init", "-q", "-b", "farm-ledger", ledger])
            sh(["git", "-C", ledger, "remote", "add", "origin", REPO])
        return
    sh(["git", "-C", ledger, "fetch", "-q", "origin", "farm-ledger"], check=False)
    sh(["git", "-C", ledger, "reset", "-q", "--hard", "origin/farm-ledger"], check=False)


def ledger_push(ledger, message, change):
    """Apply change() on top of the newest ledger and push; retry if the cloud pushed first."""
    for attempt in range(6):
        ledger_sync(ledger)
        result = change()
        sh(["git", "-C", ledger, "add", "-A"])
        if sh(["git", "-C", ledger, "diff", "--cached", "--quiet"], check=False).returncode == 0:
            return result
        sh(["git", "-C", ledger, "commit", "-q", "-m", message])
        if sh(["git", "-C", ledger, "push", "-q", "origin", "HEAD:farm-ledger"], check=False).returncode == 0:
            return result
        if push_with_gh(ledger):
            return result
        time.sleep(5 * (attempt + 1))
    raise RuntimeError("could not push the ledger after 6 tries")


def push_with_gh(ledger):
    """Fallback when git's own credentials fail (for example a locked macOS
    keychain): push once with the gh CLI's token, without saving it anywhere."""
    if not shutil.which("gh") or not REPO.startswith("https://github.com/"):
        return False
    r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
    token = r.stdout.strip()
    if r.returncode or not token:
        return False
    url = REPO.replace("https://", f"https://x-access-token:{token}@", 1)
    return subprocess.run(["git", "-C", str(ledger), "push", "-q", url, "HEAD:farm-ledger"],
                          capture_output=True).returncode == 0


def claim_session(ledger, host):
    path = ledger / "local-sessions.tsv"

    def change():
        rows = path.read_text().splitlines() if path.exists() else ["# session\trun_id\thost\tclaimed_utc"]
        n = 1 + max((int(r.split("\t")[0]) for r in rows if r and not r.startswith("#")), default=0)
        if n >= MAX_SESSIONS:
            raise RuntimeError("local session space exhausted")
        rows.append(f"{n}\t{LOCAL_BASE + n}\t{host}\t{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
        path.write_text("\n".join(rows) + "\n")
        return LOCAL_BASE + n

    return ledger_push(ledger, "Claim local farm session", change)


# ---------- one wave ----------

def wave(args):
    engine, ledger = HOME / "engine", HOME / "ledger"
    if not (engine / "hunter").exists():
        raise SystemExit("run `python3 farm/mac_farm.py setup` first")
    host = platform.node().split(".")[0] or "local"
    run_id = claim_session(ledger, host) if not args.no_push else LOCAL_BASE + int(time.time()) % MAX_SESSIONS
    sizes = shard_plan(args.cores or perf_cores())
    work = HOME / "waves" / str(run_id)
    work.mkdir(parents=True)
    print(f"wave {run_id}: {len(sizes)} shards {sizes}, {args.hours} h", flush=True)

    # Plan lanes and freeze the table exactly like the cloud build job.
    stage = work / "stage"
    shutil.copytree(engine, stage, ignore=shutil.ignore_patterns(".git", "build"))
    shutil.copy(HERE.parent / "one-wave-overlay/blitz_plan.py", stage / "blitz_plan.py")
    known = stage / "blitz/known-results.tsv"
    farm.write_rows(known, farm.merged_known(ledger, known))
    plan, means = farm.plan(farm.read_stats(ledger / "stats.tsv"), run_id, len(sizes), floor=0)
    (stage / "plan.json").write_text(json.dumps(plan))
    env = dict(os.environ, GITHUB_SHA=CAMPAIGN_SHA)
    freeze = ("import json, blitz_plan; p = json.load(open('plan.json')); "
              "blitz_plan.matrix = lambda shards=100: p; "
              f"blitz_plan.prepare({args.live_file!r}, {len(sizes)})")
    sh([sys.executable, "-c", freeze], cwd=stage, env=env)

    procs = []
    for row, cores in zip(plan["include"], sizes):
        d = work / f"shard-{row['shard']}"
        d.mkdir()
        for name in ("hunter", "records.txt", "build-manifest.json", "blitz_campaign.py",
                     "blitz_report.py", "cloud-state-template.tsv"):
            shutil.copy2(stage / name, d / name)
        senv = dict(env, GITHUB_RUN_ID=str(run_id), GITHUB_RUN_ATTEMPT="1",
                    HUNTER_ARM=row["arm"], HUNTER_SHARD=str(row["shard"]),
                    HUNTER_VARIANT=row["variant"], HUNTER_CORES=str(cores),
                    HUNTER_SECONDS=str(int(args.hours * 3600)),
                    HUNTER_PORT=str(wave_port(run_id, row["shard"])))
        log = open(d / "campaign.log", "w")
        cmd = [sys.executable, "-u", "blitz_campaign.py"]
        if platform.system() == "Darwin":
            cmd = ["caffeinate", "-i"] + cmd   # keep the Mac awake while hunting
        procs.append(subprocess.Popen(cmd, cwd=d, env=senv, stdout=log, stderr=subprocess.STDOUT))
        print(f"  shard {row['shard']}: {row['arm']} {row['variant']} on {cores} cores", flush=True)
    try:
        for p in procs:
            p.wait()
    except KeyboardInterrupt:
        print("stopping: shards drain and verify, then the wave is harvested", flush=True)
        for p in procs:
            p.wait()

    agg = work / "aggregate"
    sh([sys.executable, "-I", str(stage / "blitz_report.py"), "--aggregate", str(work), str(agg)])
    aggregate = json.loads((agg / "blitz-aggregate.json").read_text())
    manifest = json.loads((stage / "build-manifest.json").read_text())
    live = (farm.parse_live(Path(args.live_file).read_bytes()) if args.live_file else farm.fetch_live())
    if args.no_push:
        result = farm.harvest(work / "ledger-copy", aggregate, manifest, run_id, live)
    else:
        result = ledger_push(ledger, f"Harvest local wave {run_id} ({host})",
                             lambda: farm.harvest(ledger, aggregate, manifest, run_id, live))
    (work / "summary.md").write_text(farm.markdown(result))
    print(farm.markdown(result), flush=True)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    r = sub.add_parser("run")
    r.add_argument("--hours", type=float, default=4.0)
    r.add_argument("--cores", type=int, help="default: all performance cores")
    r.add_argument("--loop", action="store_true", help="start the next wave when one finishes")
    r.add_argument("--live-file", help="use a saved public table instead of downloading it")
    r.add_argument("--no-push", action="store_true", help="test run: keep the ledger local")
    args = p.parse_args(argv)
    if args.cmd == "setup":
        return setup(args)
    if not 0 < args.hours <= 5:
        raise SystemExit("--hours must be in (0, 5]; the engine caps a hunt at 5 hours")
    stop = HOME / "STOP"
    while True:
        wave(args)
        if not args.loop or stop.exists():
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
