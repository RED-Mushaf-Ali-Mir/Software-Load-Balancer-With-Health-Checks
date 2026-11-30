import asyncio
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import failure
from failure_report import validate, summarize


class Measurements(unittest.TestCase):
    def test_categories(self):
        for code in (502, 503, 504):
            self.assertEqual(failure.classify(code, "Hello from backend1"), f"http_{code}")
        self.assertEqual(failure.classify(200, "backend1"), "invalid_200_body")
        self.assertEqual(failure.classify(200, "Hello from backend1"), "backend1")

    def test_transport_categories(self):
        for error, expected in ((TimeoutError(), "timeout"), (ValueError(), "malformed_response"),
                                (ConnectionRefusedError(), "ConnectionRefusedError"),
                                (ConnectionResetError(), "ConnectionResetError")):
            with patch.object(failure, "get", AsyncMock(side_effect=error)):
                self.assertEqual(asyncio.run(failure.request_outcome(1)), expected)

    def test_trace_spans_down_boundary(self):
        data = dict(measurement_epoch_s=1000, phases=[{}, dict(phase="detecting",start_s=30,end_s=33),
                                                        dict(phase="down",start_s=33,end_s=45)])
        trace = failure.trace_errors(["SLBERR 1032 950 400 503 backend2 SC 3"], data)
        self.assertEqual(trace, [dict(phase="down",accepted_phase="detecting",status=503,
                                      server="backend2",termination="SC",retries="3",count=1)])

    def test_python_health_log_tracks_down_and_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "health.log"
            host, port = failure.UPSTREAMS[1]
            path.write_text(f"[12:00:03] [health] {host}:{port} is DOWN (3 failures)\n")
            health, sessions = failure.snapshot(path)
            self.assertEqual(health, {"backend1": "UP", "backend2": "DOWN", "backend3": "UP"})
            self.assertIsNone(sessions)
            with path.open("a") as stream:
                stream.write(f"[12:00:15] [health] {host}:{port} is UP\n")
            self.assertEqual(failure.snapshot(path)[0]["backend2"], "UP")

    def test_selection(self):
        self.assertEqual(failure.select_victim("backend2", "rr", []), "backend2")
        self.assertEqual(failure.select_victim("selected", "iphash", ["backend1"] * 3), "backend1")
        for algo, probes in (("rr", ["backend1"]), ("iphash", ["backend1", "backend2"]), ("iphash", ["http_503"])):
            with self.assertRaises(ValueError):
                failure.select_victim("selected", algo, probes)

    def test_owned_process_cleanup_on_exception(self):
        proc = Mock()
        with self.assertRaisesRegex(RuntimeError, "injected"), patch.object(subprocess, "Popen", return_value=proc):
            with ExitStack() as stack:
                lab = failure.Lab(stack, "local")
                lab.create()
                raise RuntimeError("injected")
        self.assertEqual(proc.kill.call_count, 3)
        self.assertEqual(proc.wait.call_count, 3)
        self.assertFalse(lab.processes)

    def test_statistics(self):
        row = dict(phase="all", req_s=1, p50_ms=2, p95_ms=3, p99_ms=4,
                   failed=0, backend1=1, backend2=0, backend3=0)
        first = dict(implementation="haproxy", algorithm="rr", backend="local",
                     network_profile="normal", concurrency=50, victim_policy="backend2",
                     victim="backend2", target_duration_s=60, run_id="first", phases=[row])
        second = dict(first, run_id="second", phases=[dict(row,req_s=3)])
        stats = summarize([first, second])[0]
        self.assertEqual(stats["req_s_mean"], 2)
        self.assertAlmostEqual(stats["req_s_sd"], 2**.5)
        self.assertIsNone(summarize([first])[0]["req_s_sd"])
        self.assertEqual(len(summarize([first,dict(second,network_profile="delay")])), 2)
        with self.assertRaises(ValueError):
            summarize([first,first])

    def test_legacy_totals_and_phase_boundaries(self):
        folder = failure.ROOT / "results/benchmarks/failure/submitted-46240895411/rr"
        data = json.loads((folder/"c50.json").read_text())
        validate(data, folder/"c50.csv")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"c50.csv"
            with (folder/"c50.csv").open() as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            rows[1]["end_s"] = str(float(rows[1]["end_s"]) + 1)
            with path.open("w") as f:
                writer = csv.DictWriter(f, fieldnames=reader.fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaises(ValueError):
                validate(data, path)
        data.update(victim="backend2", run_id="bad")
        with self.assertRaises(ValueError):
            validate(data, folder/"c50.csv")

    def test_command_and_observation_order(self):
        folder = failure.ROOT / "results/benchmarks/failure/submitted-46240895411/rr"
        data = json.loads((folder/"c50.json").read_text())
        data.update(run_id="test",victim="backend2",scheduled_stop_s=30,scheduled_restart_s=45,
                    stop_completed_s=10,restart_completed_s=46)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"c50.csv"
            with (folder/"c50.csv").open() as f, path.open("w") as out:
                reader=csv.DictReader(f)
                writer=csv.DictWriter(out, fieldnames=[*reader.fieldnames,"victim","run_id"])
                writer.writeheader()
                writer.writerows(dict(row,victim="backend2",run_id="test") for row in reader)
            with self.assertRaisesRegex(ValueError,"ordering"):
                validate(data,path)
