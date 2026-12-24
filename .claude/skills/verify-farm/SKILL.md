---
name: verify-farm
description: Verify any change to the Hunter farm (farm/, hunter-farm.yml, the pinned engine) before pushing it.
---

# Verify the farm

Run all of these; report what passed and failed.

1. `python3 -m unittest discover -s farm -v`
2. `actionlint .github/workflows/hunter-farm.yml` (`pip install actionlint-py`).
3. Build the pinned engine the way CI does:
   - Praetor `e51ddcc` into `/tmp/Praetor`, `cargo build --release -p ourc`.
   - `git worktree add /tmp/pin cee4bd9`, then
     `OURC=/tmp/Praetor/target/release/ourc OUR_RUNTIME=/tmp/Praetor/compiler/runtime ./build.sh`.
   - `python3 blitz_tests.py --native` (about 6 s).
4. One real shard, about 5 minutes: copy `farm/` and `one-wave-overlay/` into
   `/tmp/pin/.farm/`, run the workflow's plan/freeze step with
   `prepare("<local merits file>", ...)` and a fake 40-hex `GITHUB_SHA`, then
   `GITHUB_RUN_ID=777 GITHUB_RUN_ATTEMPT=1 HUNTER_ARM=6007.2310 HUNTER_SHARD=0
   HUNTER_VARIANT=baseline HUNTER_SECONDS=150 python3 blitz_campaign.py` in a
   scratch copy. Expect outcome `completed`, stop reason `configured hunt deadline`.
5. Aggregate that shard with `blitz_report.py --aggregate` and run
   `farm.py harvest` into an empty ledger with `--live`. Expect one completed
   shard in `stats.tsv`, and a second harvest of the same run to be refused.

The live table host (primegaps.cloudygo.com) may be blocked in sandboxes; use
the pinned `records.txt` as the live file there.
