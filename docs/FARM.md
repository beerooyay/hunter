# The farm: records on autopilot

## Why this exists

Measured from the Actions history, not vibes:

| setup | verified finds | runners x time | finds per runner-hour |
| --- | ---: | --- | ---: |
| one-wave (Praetor hunter, 6007#/2310, 8009#/2310, 6007#/210) | 49 to 80 per wave, mean ~66 over 18 waves (Nov 25 to Dec 22) | 19 to 20 x 5 h | ~0.69 |
| MECH hive, 120 min (run 51211165993) | 6 | 19 x 2 h | ~0.16 |

The merit-30/40 lanes in the hive used 88 of 152 core-hours and produced zero
table improvements; all 6 finds came from the 16001#/30030 discovery lane.
The one-wave engine is about 4x better at filling the table, and no one-wave
ran after Dec 22. Waves were also launched by hand (a commit per wave), so the
runners sat idle between launches and every launch cost a model session.

## What the farm does

`.github/workflows/hunter-farm.yml` runs the exact pinned one-wave engine
(campaign `cee4bd9`, Praetor `e51ddcc`) in a loop:

1. **gate**: one wave at a time; scheduled runs only when `HUNTER_FARM=on`.
2. **build**: compiler from cache (cargo only on a cache miss), hunter build,
   farm tests, `blitz_tests.py --native`, then plan and freeze the table.
3. **hunt**: 19 shards x 5 h on fresh multipliers (`run_id*1e8 + shard*262144`).
4. **harvest**: aggregate, credit new records, commit to the `farm-ledger`
   branch, then dispatch the next wave. A two-hourly watchdog restarts the
   chain if a wave fails, so a broken build can never loop.

Cycle is about 5 h 20 m, so roughly 4.5 waves a day instead of 1 to 2.

## The ledger (`farm-ledger` branch)

- `SUBMIT.txt`: paste into the public table. Rebuilt every wave against the live
  table, so submitted lines vanish by themselves.
- `known.tsv`: our verified finds the public table lacks. Merged into the next
  wave's frozen table, so later waves never re-count a gap we already beat
  (before this, every wave only knew the 43 results pinned on Nov 22).
- `stats.tsv`: per wave and lane, completed shards and new records.
- `waves.tsv`: one line per wave.

## Lane allocation

Six lanes (6007/8009 x 2310 baseline and half-cutoff, 6007/210, 8009/210).
Each keeps one shard; the other 13 go by Thompson sampling on a Gamma-Poisson
posterior of new records per completed shard, with old waves decayed by 0.85
each. Prior: 3.5 records per shard (the one-wave average) worth 2 shards.
Seeded by run id, so a wave's plan is reproducible.

## Controls

- Start: set the repository variable `HUNTER_FARM` to `on` (Settings, Secrets
  and variables, Actions, Variables), then run the workflow once by hand.
- Stop: set `HUNTER_FARM` to anything else. The running wave finishes and
  nothing new starts. Cancel the run to stop at once.
- One-off wave: run the workflow by hand with `HUNTER_FARM` off.

## Caveats

- OK means probable-prime checks against a frozen table, not certificates.
  Check `SUBMIT.txt` against the live table before submitting (it already is,
  as of the last harvest).
- GitHub's terms limit what Actions may be used for, and a 24/7 fleet is the
  kind of usage they notice. This is your call; the off switch is one variable.
- Scheduled workflows in public repos stop after 60 days without repository
  activity. Ledger commits count as activity.
