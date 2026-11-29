"""Timed loopback HAProxy failure experiment. Run with --help for options."""
import argparse
import asyncio
import csv
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from failure_report import render
from experiment import ALGORITHMS, ROOT, percentile, port_available

HOST = "127.0.0.1"
PORTS = (19001, 19002, 19003)
NAMES = ("backend1", "backend2", "backend3")
VICTIM = 1
DURATION = 60


class Lab:
    def __init__(self, stack, mode):
        self.stack = stack
        self.mode = mode
        self.prefix = "slb-" + uuid.uuid4().hex[:10]
        self.processes = {}

    def create(self):
        if self.mode == "docker":
            subprocess.run(["docker", "build", "-f", "backends/nginx/dockerfile",
                            "-t", self.prefix, "backends/nginx"], cwd=ROOT, check=True)
            self.stack.callback(subprocess.run, ["docker", "image", "rm", self.prefix], check=False)
        for i, delay in enumerate((0, 100, 500)):
            if self.mode == "docker":
                name = self.prefix + "-" + NAMES[i]
                subprocess.run(["docker", "create", "--name", name, "-p", f"{HOST}:{PORTS[i]}:80",
                                "-e", f"BACKEND_NAME={NAMES[i]}", "-e", f"DELAY_MS={delay}",
                                self.prefix], check=True)
                self.stack.callback(subprocess.run, ["docker", "rm", "-f", name], check=False)
            else:
                self.stack.callback(self.stop, i)
            self.start(i)

    def start(self, i):
        if self.mode == "docker":
            subprocess.run(["docker", "start", self.prefix + "-" + NAMES[i]], check=True)
        else:
            env = dict(os.environ, PORT=str(PORTS[i]), NAME=NAMES[i],
                       DELAY_MS=str((0, 100, 500)[i]))
            self.processes[i] = subprocess.Popen([sys.executable, "tools/dev_backend.py"],
                                                 cwd=ROOT, env=env, stdout=subprocess.DEVNULL)

    def stop(self, i):
        if self.mode == "docker":
            subprocess.run(["docker", "kill", self.prefix + "-" + NAMES[i]], check=True)
        elif proc := self.processes.pop(i, None):
            proc.kill()
            proc.wait()


def snapshot(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(1)
        sock.connect(str(path))
        sock.sendall(b"show stat\n")
        with sock.makefile() as stream:
            health = {}
            for row in csv.DictReader(stream):
                if row["svname"] == "FRONTEND":
                    sessions = int(row["scur"])
                elif row["svname"] in NAMES:
                    health[row["svname"]] = row["status"]
            return health, sessions


def cpu_seconds(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().split()
    return sum(map(int, fields[13:15])) / os.sysconf("SC_CLK_TCK")


async def get(port, path="/", keepalive=False):
    reader, writer = await asyncio.open_connection(HOST, port)
    try:
        connection = "keep-alive" if keepalive else "close"
        writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: {connection}\r\n\r\n".encode())
        await writer.drain()
        headers = await reader.readuntil(b"\r\n\r\n")
        status = int(headers.split()[1])
        body = (await reader.read()).decode().strip()  # Requires upstream EOF.
        return status, body, b"connection: close" in headers.lower()
    finally:
        writer.close()


async def ready(port, stats):
    for _ in range(80):
        try:
            for p, name in zip(PORTS, NAMES):
                response = await asyncio.wait_for(get(p), 3)
                if response[0] in (502, 503):
                    break  # Nginx can accept requests before its app is ready.
                if response[:2] != (200, "Hello from " + name):
                    raise RuntimeError(f"Unexpected backend identity on {p}: {response[:2]}")
            else:
                status, _, closes = await asyncio.wait_for(get(port, keepalive=True), 3)
                health, _ = snapshot(stats)
                if status == 200 and closes and all(health.get(n) == "UP" for n in NAMES):
                    return
        except (ConnectionError, FileNotFoundError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(.1)
    raise RuntimeError("Preflight failed: check backend identities, HAProxy health and connection closure")


async def measure(lab, port, stats, pid, concurrency):
    clock = time.monotonic
    start = clock()
    samples = []
    active = peak = 0
    observations = []
    events = {}

    async def worker():
        nonlocal active, peak
        while True:
            before = clock()
            active += 1
            peak = max(peak, active)
            try:
                status, body, _ = await asyncio.wait_for(get(port), 10)
                name = body.removeprefix("Hello from ")
                result = name if status == 200 and name in NAMES else f"HTTP {status} or invalid body"
            except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError) as exc:
                result = type(exc).__name__
            finally:
                active -= 1
            end = clock()
            if end - start < DURATION:
                samples.append((end - start, (end - before) * 1000, result))

    baseline_cpu = cpu_seconds(pid)
    workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
    try:
        action = None
        while (elapsed := clock() - start) < DURATION:
            health, sessions = snapshot(stats)
            observations.append((elapsed, active, sessions))
            if action and action.done():
                await action
                action = None
            if elapsed >= 30 and "stop_s" not in events:
                events["stop_s"] = elapsed
                action = asyncio.create_task(asyncio.to_thread(lab.stop, VICTIM))
            if elapsed >= 45 and "restart_s" not in events and action is None:
                events["restart_s"] = elapsed
                action = asyncio.create_task(asyncio.to_thread(lab.start, VICTIM))
            state = health[NAMES[VICTIM]]
            if "stop_s" in events and state.startswith("DOWN"):
                events.setdefault("down_s", clock() - start)
            if "restart_s" in events and state == "UP" and "down_s" in events:
                events.setdefault("up_s", clock() - start)
            await asyncio.sleep(.1)
    finally:
        for worker_task in workers:
            worker_task.cancel()
        results = await asyncio.gather(*workers, return_exceptions=True)
        if action:
            await action
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
            raise result
    if set(events) != {"stop_s", "down_s", "restart_s", "up_s"}:
        raise RuntimeError(f"Incomplete HAProxy health transitions: {events}")
    cpu = (cpu_seconds(pid) - baseline_cpu) * 100 / (clock() - start)
    windows = [("all", 0, DURATION), ("baseline", 0, events["stop_s"]),
               ("detecting", events["stop_s"], events["down_s"]),
               ("down", events["down_s"], events["restart_s"]),
               ("recovering", events["restart_s"], events["up_s"]),
               ("restored", events["up_s"], DURATION)]
    rows = []
    for phase, begin, end in windows:
        counts = Counter()
        latencies = []
        errors = Counter()
        for timestamp, latency, result in samples:
            if begin <= timestamp < end:
                if result in NAMES:
                    counts[result] += 1
                    latencies.append(latency)
                else:
                    errors[result] += 1
        row = dict(phase=phase, start_s=begin, end_s=end, successful=len(latencies),
                   failed=sum(errors.values()), req_s=len(latencies)/(end-begin),
                   **{n: counts[n] for n in NAMES})
        for p in (50, 95, 99):
            row[f"p{p}_ms"] = percentile(latencies, p)
        rows.append({**row, "errors": dict(errors)})
    accepted = [s for t, _, s in observations if t >= 1]
    return dict(frontend_sessions_p50=percentile(accepted, 50),
                frontend_sessions_p05=percentile(accepted, 5),
                concurrency=concurrency, peak_in_flight=peak,
                min_sampled_in_flight=min(n for t,n,_ in observations if t >= 1),
                max_monitor_gap_s=max(b[0]-a[0] for a,b in zip(observations, observations[1:])),
                lb_cpu_percent=cpu, **events, phases=rows)


async def run(args):
    for port in (*PORTS, args.port):
        if not port_available(port):
            raise RuntimeError(f"Port {port} is occupied")
    out = ROOT / "results/benchmarks/failure" / (args.backend + "-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True)
    with ExitStack() as stack:
        lab = Lab(stack, args.backend)
        lab.create()
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stats = tmp / "stats"
        cfg = (ROOT / "backends/haproxy" / ALGORITHMS[args.algo][1]).read_text()
        cfg = cfg.replace("global\n", f"global\n    stats socket {stats}\n")
        for i,p in enumerate(PORTS):
            cfg = cfg.replace(f":{9001+i} check", f":{p} check")
        config = tmp / "haproxy.cfg"
        config.write_text(cfg)
        proc = subprocess.Popen(["haproxy", "-db", "-f", config], env=dict(os.environ, SLB_PORT=str(args.port)))
        stack.callback(proc.wait)
        stack.callback(proc.terminate)
        for c in args.concurrency:
            await ready(args.port, stats)
            data = await measure(lab, args.port, stats, proc.pid, c)
            data.update(backend=args.backend, algorithm=args.algo, duration_s=DURATION)
            (out / f"c{c}.json").write_text(json.dumps(data, indent=2)+"\n")
            with (out / f"c{c}.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=data["phases"][0])
                writer.writeheader()
                for row in data["phases"]:
                    writer.writerow({**row, "errors": json.dumps(row["errors"])})
            render(out)
            print(f"Saved {out}/c{c}.csv", flush=True)
            if data["min_sampled_in_flight"] != c:
                raise RuntimeError(f"Offered concurrency fell below {c}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("docker", "local"), default="docker")
    parser.add_argument("--concurrency", type=int, choices=(50, 200, 500), nargs="+", default=[50, 200, 500])
    parser.add_argument("--algo", choices=ALGORITHMS, default="rr")
    parser.add_argument("--port", choices=(8080, 8081), type=int, default=8080)
    asyncio.run(run(parser.parse_args()))
