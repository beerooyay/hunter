# MECH search pilot

Do configurations that discover more previously unlisted gap sizes per search CPU-hour also produce more high-merit gaps per search CPU-hour? Track improvements to known sizes separately. A discovery here means absent from the specified table. It does not establish the earliest occurrence of a gap in the integers or acceptance by the project.

## Scope fixed before kickoff

* 19 machines share a 7200-second window with up to four cores each. In discovery mode one process shares the cores. Other modes use one process per core. Eight workers search 16001#/30030 for new sizes, six diverse merit families and five 1439#/2310 workers search for high merits.
* Use actual user plus system CPU time of search children, including startup, inline endpoint checks and final in-flight work. Exclude external verification, the Python parent and job setup. Report a second rate including external verification CPU. Nominal allocation is separate. Multithreaded CPU time can exceed elapsed time.
* The search policy is unchanged; reservation and time limits accommodate the longer sprint. The parent records process usage at exit. CSV summaries, hashing and archiving happen outside the timed search. No sampling thread or network calls during search.
* Count unique gap sizes first found or improved against the same frozen table. Hold scores within 0.00005 of the baseline as rounding ties. Choose the best eligible score per width within each family. Repeat independently across all machines. Never add family counts to get the fleet total.
* Count independently rechecked observations at merit 29 or above, including non-records. Report 30 or above separately. A hit can also count as a record. Endpoints are probable primes. A pending check is unresolved.
* Preserve zero-result runs. Separate incomplete searches, corrupt or missing reports and timed-out verification. Inspect exclusions and pending counts before interpreting any rates. A complete sprint without a hit contributes its measured CPU time. Never treat missing data as zero.

## Reproduce the analysis

Download the mech-study artifact and all mech-result-N artifacts before they expire (requested retention 90 days). Unzip the study artifact in a fresh Linux directory and each raw worker artifact into shards/mech-result-N/. The checksum file covers both. Raw CSVs, batch logs, and progress files may be losslessly gzip-compressed after the search. Regenerate the tables offline using the stored inputs. These commands do not run the search binaries.

```sh
sha256sum -c SHA256SUMS
tar -xzf runtime.tar.gz
export STARTS_AT=$(python3 -c 'import json; print(json.load(open("paper/pilot.json"))["epoch"])')
python3 study.py
```

* The runtime manifest records file checksums, Git revision, run number, public record source, compiler, GMP version and schedule. See the workflow at that revision for build flags and pinned engine and local data commits. Times are UTC Unix seconds.
* public-start.txt is the normalized public table at build time. records.txt is the frozen table after incorporating known-results.tsv. The search uses the merged baseline. aggregate/public-end.txt records the later public comparison when available. Submission eligibility uses the stronger of the frozen and live scores. The shortlist alone cannot recover a public-only search.
* Each shards/mech-result-N/report.json lists the CPU model, runner image, exact commands, assignments, usage and verification results. CORE.csv preserves attempted candidates, scores, pruning and interrupted results. The merit engine also emits .batches and .progress files. Read multipliers as decimal strings or unsigned 64-bit integers. A reserved range does not imply full coverage.
* paper/lanes.csv includes usable lanes. Screened counts come from the cursor or batch counters. Unsupported counts are blank. Search PRPs and supplemental inline endpoint checks are distinct. Threshold counts are raw completed observations. Best merit is blank if no gap finished.
* paper/candidates.csv joins to raw rows by shard, core and one-based data row. It includes potential records and candidates scoring at least 29. Classifications precede deduplication. paper/families.csv and paper/pilot.json give deduplicated estimates. See aggregate/READY.txt for the separate live comparison. Recheck before submitting.

## Limits and follow-up

This is a pilot. Primorial, divisor, phase, pruning and thread count vary together. Treat machines as clusters. Use repeated disjoint blocks on matched hardware, rotate assignments, freeze a common reference and report uncertainty across waves. Zero successes over a short exposure are weak evidence.

Scores are conditional on selection. Evaluate them on held-out future waves among selected candidates. Pruned candidates have unknown outcomes. For a population-wide prediction test, independently sample and finish rejected candidates offline using the stored commands, inputs and ranges. Account for those costs and sampling probabilities separately.

## Selection audit

After the search, paper/audit-sample.csv takes a simple random sample without replacement of up to 32 positions per lane from the first screening stage, including proxy screening where used. It uses the predeclared mech-v1 seed based on run, shard and core. It records each position's inclusion probability and original status. An unattempted position may have been filtered out or reached at the deadline. This is a sampling frame for independent follow-up, outside the timed sprint. It contains no new verification claims. Preserve inclusion weights when combining lanes. The sample is too small on its own to estimate rare-event rates.
