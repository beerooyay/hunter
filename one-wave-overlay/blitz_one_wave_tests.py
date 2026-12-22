import os
import collections
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import blitz_plan
from blitz_one_wave import coverage, start


class OneWaveTests(unittest.TestCase):
    def test_exact_mix_and_original_default(self):
        old = blitz_plan.matrix()
        self.assertEqual(old, blitz_plan.matrix(100))
        small = blitz_plan.matrix(19)
        expected = [dict(r) for r in old["include"][:19]]
        if not os.getenv("HUNTER_CONTINUE"):
            for i, arm in {5: "20011.30030", 6: "16001.2310",
                           15: "20011.30030", 16: "24001.30030"}.items():
                expected[i]["arm"] = arm
        self.assertEqual(small["include"], expected)
        counts = collections.Counter(r["arm"] for r in small["include"])
        self.assertEqual(counts, {"6007.2310": 8, "8009.2310": 7, "6007.210": 4}
                         if os.getenv("HUNTER_CONTINUE") else
                         {"6007.2310": 6, "8009.2310": 5, "6007.210": 4,
                          "20011.30030": 2, "16001.2310": 1, "24001.30030": 1})
        self.assertEqual(collections.Counter(r["variant"] for r in small["include"]),
                         {"baseline": 15, "half-cutoff": 4})
        with self.assertRaises(ValueError):
            blitz_plan.matrix(21)

    def test_frontier_families_config_and_native_shallow_smoke(self):
        import blitz_campaign
        root = Path(__file__).resolve().parent
        for shard, arm in [(5, "20011.30030"), (6, "16001.2310"), (16, "24001.30030")]:
            with self.subTest(arm=arm):
                cfg = blitz_campaign.make_config({
                    "GITHUB_RUN_ID": "50927138054", "HUNTER_SHARD": str(shard),
                    "HUNTER_ARM": arm, "HUNTER_VARIANT": "baseline"}, cpu_count=4)
                state = blitz_campaign.render_state(
                    (root / "cloud-state-template.tsv").read_text(), cfg["base"])
                rows = [line.split("\t") for line in state.splitlines()]
                selected = [r for r in rows if r[1:3] == [str(cfg["P"]), str(cfg["d"])]]
                self.assertEqual(len(selected), 1)
                self.assertEqual(int(selected[0][4]), cfg["base"])
                if (root / "hunter").is_file() and (root / "records.txt").is_file():
                    env = dict(os.environ, HUNT_DRY="1", HUNTER_GPU="0")
                    text = subprocess.check_output([
                        str(root / "hunter"), "hunt", str(cfg["P"]), str(cfg["d"]),
                        str(cfg["base"]), "12", selected[0][24], "1000000", "0", "15",
                        str(root / "records.txt")], env=env, text=True, timeout=90, cwd=root)
                    self.assertIn(f"P={cfg['P']}\td={cfg['d']}", text)
                    self.assertIn("engine=praetor", text)

    def test_policy_keeps_frozen_records_unchanged_and_ignores_controls(self):
        import blitz_campaign
        import blitz_report
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frozen = root / "records.txt"
            frozen.write_text("".join(f"{2*i} 15.0000 real\n" for i in range(1, 100_001)))
            original = frozen.read_bytes()
            manifest = {"raw_record_table_sha256": blitz_report.sha256(frozen)}
            blitz_campaign.prepare_discovery_policy({"arm": "6007.2310"}, root, manifest)
            self.assertNotIn("search_policy", manifest)
            self.assertFalse((root / "learning").exists())
            blitz_campaign.prepare_discovery_policy({"arm": "20011.30030"}, root, manifest)
            policy = root / "learning/known-records.txt"
            self.assertEqual(frozen.read_bytes(), original)
            rows = policy.read_text().splitlines()
            self.assertEqual(len(rows), 100_000)
            self.assertEqual(rows[0], "2 100.0000 policy-existing")
            self.assertEqual(rows[-1], "200000 100.0000 policy-existing")
            self.assertEqual(manifest["search_policy"]["policy_sha256"], blitz_report.sha256(policy))
            with self.assertRaises(ValueError):
                blitz_campaign.prepare_discovery_policy({"arm": "20011.30030"}, root, manifest)

    def test_new_gap_exports_only_verified_absent_sizes(self):
        import blitz_report
        from unittest.mock import patch
        import tempfile
        def row(g, m, old, status="OK", found=True):
            return dict(gap=g, merit=m, expression=f"1*16001#/30030-{g}",
                        verification_status=status, reported_found=found,
                        evidence=[dict(previous_record_merit=old)],
                        provenance=[dict(arm="16001.30030")])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = blitz_report.write_frontier_exports(out, [
                row(300000, "18.0", "0.0000"), row(300000, "19.0", "0.0000"),
                row(300002, "20.0", "15.0000"),
                row(300004, "20.0", "0.0000", "PENDING"),
                row(300006, "20.0", "0.0000", found=False)])
            self.assertEqual(result["unique_missing_gap_sizes"], 1)
            self.assertEqual(result["by_arm"]["16001.30030"], 1)
            self.assertTrue((out / "NEW_GAPS.txt").read_text().startswith("300000 19."))

    def test_cli_matrix_equals_manifest_without_live_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "blitz").mkdir()
            (root / "blitz/known-results.tsv").touch()
            records = root / "fixture.txt"
            records.write_text("".join(f"{i} 20.0000 fixture\n" for i in range(1, 100_001)))
            with patch.object(blitz_plan, "ROOT", root):
                manifest = blitz_plan.prepare(records, 19)
        output = subprocess.check_output([sys.executable, "blitz_plan.py", "--matrix", "--shards", "19"])
        self.assertEqual(manifest["matrix"], json.loads(output))
        self.assertEqual(manifest["search_seconds"], (16_464 if os.getenv("HUNTER_CONTINUE") else 18_000))

    def test_kickoff_wait_and_late_admission(self):
        states = iter([65, 90])
        slept = []
        self.assertTrue(start(90, clock=lambda: next(states), sleep=slept.append)["admitted"])
        self.assertEqual(slept, [25])
        self.assertTrue(start(90, clock=lambda: 105)["admitted"])
        self.assertFalse(start(90, clock=lambda: 105.01)["admitted"])
        with self.assertRaises(ValueError):
            start(0)

    def fixture(self):
        timestamp = datetime.fromtimestamp(95, timezone.utc).isoformat()
        return [{"manifest": dict(r, shard=str(r["shard"]), run_id="123", outcome="completed",
                                   stop_reason="configured hunt deadline", hunt_seconds_requested=(16_464 if os.getenv("HUNTER_CONTINUE") else 18_000),
                                   hunt_started_at=timestamp)} for r in blitz_plan.matrix(19)["include"]]

    def test_complete_coverage_and_late_native_start(self):
        records = self.fixture()
        self.assertTrue(coverage(records, "123", 90)["complete"])
        records[0]["manifest"]["hunt_started_at"] = datetime.fromtimestamp(121, timezone.utc).isoformat()
        c = coverage(records, "123", 90)
        self.assertFalse(c["complete"])
        self.assertEqual(c["late_or_missing_native_start_shards"], [0])

    def test_incomplete_wrong_run_duplicate_and_short_duration(self):
        records = self.fixture()
        records[0]["manifest"]["hunt_seconds_requested"] = 2
        records[1]["manifest"]["run_id"] = "122"
        c = coverage(records[:-1] + [records[2]], "123", 90)
        self.assertFalse(c["complete"])
        self.assertEqual(c["missing_shards"], [1, 18])
        self.assertEqual(c["not_full_duration_shards"], [0])
        self.assertEqual(c["duplicate_shards"], [2])
        self.assertEqual(c["foreign_or_malformed"], 1)


if __name__ == "__main__":
    unittest.main()
