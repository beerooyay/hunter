"""python3 -m unittest discover -s farm -v"""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import farm

EXPR = "4466958216814001773*6007#/2310-83194"


def cand(gap, merit, status="OK", found=True, arm="6007.2310", variant="baseline", expr=None):
    return {"gap": gap, "merit": str(merit), "expression": expr or f"{gap}*6007#/2310-1",
            "verification_status": status, "reported_found": found,
            "provenance": [{"arm": arm, "variant": variant}]}


def manifest(lanes):
    return {"matrix": {"include": [dict(shard=i, arm=a, variant=v) for i, (a, v) in enumerate(lanes)]}}


class PlanTests(unittest.TestCase):
    def test_every_lane_floor_and_exact_count(self):
        m, _ = farm.plan([], 51211165993, 19)
        rows = m["include"]
        self.assertEqual([r["shard"] for r in rows], list(range(19)))
        seen = {(r["arm"], r["variant"]) for r in rows}
        self.assertEqual(seen, set(farm.LANES))

    def test_deterministic_per_run_and_varies_across_runs(self):
        self.assertEqual(farm.plan([], 7)[0], farm.plan([], 7)[0])
        self.assertTrue(any(farm.plan([], 7)[0] != farm.plan([], r)[0] for r in range(8, 30)))

    def test_evidence_moves_shards_to_the_productive_lane(self):
        stats = []
        for run in range(1, 6):
            for a, v in farm.LANES:
                hot = (a, v) == ("8009.2310", "baseline")
                stats.append((run, a, v, 3, 30 if hot else 0))
        rows = farm.plan(stats, 99)[0]["include"]
        hot = sum((r["arm"], r["variant"]) == ("8009.2310", "baseline") for r in rows)
        self.assertGreaterEqual(hot, len(rows) - len(farm.LANES))

    def test_small_local_wave_without_floor(self):
        rows = farm.plan([], 3, 2, floor=0)[0]["include"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all((r["arm"], r["variant"]) in farm.LANES for r in rows))

    def test_shard_split(self):
        import mac_farm
        self.assertEqual(mac_farm.shard_plan(12), [4, 4, 4])
        self.assertEqual(mac_farm.shard_plan(14), [4, 4, 4, 2])
        self.assertEqual(mac_farm.shard_plan(13), [4, 4, 4])
        self.assertEqual(mac_farm.shard_plan(1), [1])

    def test_local_run_ids_stay_clear_of_cloud_and_uint64(self):
        import mac_farm
        lo = mac_farm.LOCAL_BASE * 100_000_000
        hi = (mac_farm.LOCAL_BASE + mac_farm.MAX_SESSIONS) * 100_000_000 + 256 * 262_144
        self.assertGreater(lo, 51_211_165_993 * 100_000_000 * 3)
        self.assertLess(hi, 2**64)

    def test_wave_ports_differ_between_back_to_back_waves(self):
        import mac_farm
        a = {mac_farm.wave_port(170000000007, s) for s in range(8)}
        b = {mac_farm.wave_port(170000000008, s) for s in range(8)}
        self.assertFalse(a & b)
        self.assertTrue(all(1024 < p < 65536 for p in a | b))

    def test_old_evidence_decays(self):
        old = [(1, "6007.210", "baseline", 10, 100)] + [(r, "6007.2310", "baseline", 1, 0) for r in range(2, 40)]
        a, b = farm.posterior(old)[("6007.210", "baseline")]
        self.assertLess(a / b, 4.0)


class HarvestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_wave(self, run, cands, live, lanes=(("6007.2310", "baseline"),)):
        reports = [{"manifest": {"shard": str(i), "arm": a, "variant": v, "run_id": str(run),
                                 "outcome": "completed"}} for i, (a, v) in enumerate(lanes)]
        agg = {"candidates": cands, "candidate_counts": {"OK": len(cands), "PENDING": 0},
               "artifact_reports": reports}
        return farm.harvest(self.dir, agg, manifest(lanes), run, live, now=0)

    def test_only_verified_found_rows_that_beat_live_count(self):
        live = {100: Decimal("10"), 102: Decimal("10"), 104: Decimal("10")}
        r = self.run_wave(1, [cand(100, "11"), cand(102, "9"), cand(104, "12", status="PENDING"),
                              cand(106, "5", found=False), cand(108, "3")], live)
        self.assertEqual(r["new_records"], 2)  # 100 and the new size 108
        self.assertEqual((self.dir / "SUBMIT.txt").read_text().split("\n")[0].split()[0], "100")

    def test_best_per_gap_within_a_wave(self):
        r = self.run_wave(1, [cand(100, "11", expr="1*6007#/2310-1"), cand(100, "11.5", expr="2*6007#/2310-1")], {})
        self.assertEqual(r["new_records"], 1)
        self.assertIn("2*6007#/2310-1", (self.dir / "known.tsv").read_text())

    def test_later_wave_cannot_recount_a_gap_we_already_beat(self):
        self.run_wave(1, [cand(100, "11")], {100: Decimal("10")})
        r = self.run_wave(2, [cand(100, "10.5")], {100: Decimal("10")})
        self.assertEqual(r["new_records"], 0)
        r = self.run_wave(3, [cand(100, "12")], {100: Decimal("10")})
        self.assertEqual(r["new_records"], 1)

    def test_submit_list_prunes_itself_once_public_table_catches_up(self):
        self.run_wave(1, [cand(100, "11"), cand(102, "11")], {100: Decimal("10"), 102: Decimal("10")})
        self.run_wave(2, [], {100: Decimal("11"), 102: Decimal("10")})
        self.assertEqual((self.dir / "SUBMIT.txt").read_text().split(), ["102", "11", "102*6007#/2310-1"])

    def test_rounding_ties_are_not_records(self):
        r = self.run_wave(1, [cand(100, "10.00004")], {100: Decimal("10")})
        self.assertEqual(r["new_records"], 0)

    def test_stats_credit_lanes_and_reject_double_harvest(self):
        lanes = (("6007.2310", "baseline"), ("8009.2310", "half-cutoff"), ("8009.2310", "half-cutoff"))
        self.run_wave(5, [cand(100, "11", arm="8009.2310", variant="half-cutoff")], {}, lanes)
        stats = farm.read_stats(self.dir / "stats.tsv")
        self.assertIn((5, "8009.2310", "half-cutoff", 2, 1), stats)
        self.assertIn((5, "6007.2310", "baseline", 1, 0), stats)
        with self.assertRaises(ValueError):
            self.run_wave(5, [], {}, lanes)

    def test_failed_or_foreign_shards_are_not_exposure(self):
        lanes = (("6007.2310", "baseline"), ("6007.2310", "baseline"))
        reports = [{"manifest": {"shard": "0", "arm": "6007.2310", "variant": "baseline", "run_id": "9", "outcome": "completed"}},
                   {"manifest": {"shard": "1", "arm": "6007.2310", "variant": "baseline", "run_id": "9", "outcome": "failed"}},
                   {"manifest": {"shard": "1", "arm": "6007.2310", "variant": "baseline", "run_id": "8", "outcome": "completed"}}]
        r = farm.harvest(self.dir, {"candidates": [], "artifact_reports": reports}, manifest(lanes), 9, {}, now=0)
        self.assertEqual((r["shards"], r["planned"]), (1, 2))
        self.assertIn((9, "6007.2310", "baseline", 1, 0), farm.read_stats(self.dir / "stats.tsv"))

    def test_double_harvest_leaves_ledger_untouched(self):
        self.run_wave(1, [cand(100, "11")], {})
        before = (self.dir / "known.tsv").read_text()
        with self.assertRaises(ValueError):
            self.run_wave(1, [cand(102, "11")], {})
        self.assertEqual((self.dir / "known.tsv").read_text(), before)

    def test_known_merges_pinned_and_ledger_keeping_the_best(self):
        pinned = self.dir / "pinned.tsv"
        pinned.write_text(f"172180 29.0002 {EXPR}\n100 9 1*6007#/2310-1\n")
        (self.dir / "known.tsv").write_text("100 11 2*6007#/2310-1\n")
        rows = farm.merged_known(self.dir, pinned)
        self.assertEqual(rows[100], (Decimal("11"), "2*6007#/2310-1"))
        self.assertIn(172180, rows)

    def test_malformed_ledger_is_refused(self):
        (self.dir / "known.tsv").write_text("100 11 rm -rf\n")
        with self.assertRaises(ValueError):
            farm.read_rows(self.dir / "known.tsv")

    def test_truncated_live_table_is_refused(self):
        with self.assertRaises(ValueError):
            farm.parse_live(b"2 1.0\n4 2.0\n")

    def test_markdown_mentions_count(self):
        r = self.run_wave(1, [cand(100, "11")], {})
        self.assertIn("1 new records", farm.markdown(r))


if __name__ == "__main__":
    unittest.main()
