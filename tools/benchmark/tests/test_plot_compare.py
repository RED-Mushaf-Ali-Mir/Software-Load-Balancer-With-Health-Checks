"""Regression tests for paired comparison report selection and data integrity."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plot_compare import collect, summarize_session


def make_rows(repeats, algorithm="rr", clients=50, duration=60):
    rows = []
    for rep in range(1, repeats + 1):
        for implementation in ("python", "haproxy"):
            rows.append({
                "algorithm": algorithm, "concurrency": clients,
                "target_duration_s": duration, "repeat": rep,
                "implementation": implementation, "throughput": 10 + rep,
                "completed": 100, "successful": 99, "failed": 1,
                "p95_ms": 30, "distribution": {"Hello from backend1": 99},
            })
    return rows


class ComparisonSelection(unittest.TestCase):
    def test_requires_matching_repetitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "results.json"
            rows = make_rows(3)
            rows.pop()
            file.write_text(json.dumps(rows))
            self.assertIsNone(summarize_session(file, 60, 3, True))

    def test_rejects_inconsistent_client_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "results.json"
            rows = make_rows(3)
            rows[0]["completed"] = 102
            file.write_text(json.dumps(rows))
            self.assertIsNone(summarize_session(file, 60, 3, True))

    def test_prefers_complete_session_over_newer_smoke(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / "20261129_100000_full"
            new = root / "20261129_200000_smoke"
            old.mkdir()
            new.mkdir()
            (old / "results.json").write_text(json.dumps(make_rows(3)))
            (new / "results.json").write_text(json.dumps(make_rows(1)))
            rows, _ = collect(root, 60, 3, partial=True)
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r["repeats"] == 3 for r in rows))
            self.assertTrue(all(r["source_session"] == old.name for r in rows))

    def test_rejects_missing_pairs_in_strict_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "results.json"
            file.write_text(json.dumps(make_rows(1)))
            self.assertIsNone(summarize_session(file, 60, 3, False))
            self.assertEqual(len(summarize_session(file, 60, 3, True)), 2)

    def test_skips_corrupt_experiment_files_without_losing_valid_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '20261129_100000_good').mkdir()
            (root / '20261129_110000_bad').mkdir()
            (root / '20261129_100000_good' / 'results.json').write_text(json.dumps(make_rows(3)))
            (root / '20261129_110000_bad' / 'results.json').write_text('{corrupt')
            rows, skipped = collect(root, 60, 3, partial=False)
            self.assertEqual(len(rows), 2)
            self.assertEqual(skipped, 1)


if __name__ == '__main__':
    unittest.main()
