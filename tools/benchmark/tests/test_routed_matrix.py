import sys
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import routed_matrix as matrix


class ResumeMatrix(unittest.TestCase):
    def test_only_missing_load_is_run_for_contiguous_repetitions(self):
        all_keys = set(product(matrix.PROFILES, matrix.ALGORITHMS, matrix.LOADS, matrix.REPEATS))
        missing = {("normal", "rr", 200, r) for r in (2, 3)}
        with patch.object(matrix, "completed", side_effect=[all_keys - missing, all_keys]), \
             patch.object(matrix.subprocess, "run") as runner:
            matrix.sweep(Path("/tmp/trials"), SimpleNamespace(implementation="python", run=True))
        command = runner.call_args.args[0]
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(command[command.index("--first-repeat")+1], "2")
        self.assertEqual(command[command.index("--repeats")+1], "2")
        self.assertEqual(command[command.index("--concurrency")+1:command.index("--output")], ["200"])
