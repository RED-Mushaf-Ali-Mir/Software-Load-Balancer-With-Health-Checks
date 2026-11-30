import io
import subprocess
import unittest
from contextlib import redirect_stdout
from itertools import count
from unittest.mock import patch

import presentation


class RequestTraceTests(unittest.TestCase):
    def run_batch(self, replies):
        results = [subprocess.CompletedProcess([], code, body) for code, body in replies]
        with patch.object(presentation, "VISUAL", True), patch.object(
            presentation, "request_ids", count(1)
        ), patch.object(presentation.subprocess, "run", side_effect=results) as run:
            presentation.show_rotation(presentation.NAMES, "Healthy")
            return [call.args[0] for call in run.call_args_list]

    def test_each_request_carries_its_own_id(self):
        replies = [(0, "Hello from " + name) for name in presentation.NAMES] * 2
        with redirect_stdout(io.StringIO()):
            commands = self.run_batch(replies)
        for number, command in enumerate(commands, 1):
            self.assertIn(f"X-SLB-Request: {number}", command)

    def test_timeout_records_last_observed_step(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(subprocess.CalledProcessError):
            self.run_batch([(28, "")])
        self.assertIn("Trace 1 client failed (curl 28)", output.getvalue())
        self.assertNotIn("client received", output.getvalue())
