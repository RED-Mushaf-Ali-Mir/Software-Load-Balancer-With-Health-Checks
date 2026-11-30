"""Timed load-balancer failure experiment. Run with --help for options."""
import argparse
import asyncio
import csv
import hashlib
import json
import os
import platform
import resource
from datetime import datetime, timezone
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
UPSTREAMS = [(HOST, p) for p in PORTS]
FRONTEND = HOST
DURATION = 60


class Lab:
    def __init__(self, stack, mode, anchors=None):
        self.stack = stack
        self.mode = mode
        self.anchors = anchors
        self.prefix = "slb-" + uuid.uuid4().hex[:10]
        self.processes = {}

    def create(self):
        if self.mode == "docker" and not self.anchors:
            subprocess.run(["docker", "build", "-f", "backends/nginx/dockerfile",
                            "-t", self.prefix, "backends/nginx"], cwd=ROOT, check=True)
            self.stack.callback(subprocess.run, ["docker", "image", "rm", self.prefix], check=False)
        for i, delay in enumerate((0, 100, 500)):
            if self.mode == "docker":
                name = self.prefix + "-" + NAMES[i]
                subprocess.run(["docker", "create", "--name", name, *self.network_args(i),
                                *(["-e", "SLB_VISUAL=1"] if os.getenv("SLB_VISUAL") == "1" else []),
                                "-e", f"BACKEND_NAME={NAMES[i]}", "-e", f"DELAY_MS={delay}",
                                os.environ["SLB_IMAGE"] if self.anchors else self.prefix], check=True)
                self.stack.callback(subprocess.run, ["docker", "rm", "-f", name], check=False)
            else:
                self.stack.callback(self.stop, i)
            self.start(i)

    def network_args(self, i):
        if self.anchors:
            return ["--label", "slb.run=" + os.environ["SLB_IMAGE"],
                    "--network", "container:" + self.anchors[i]]
        return ["-p", f"{HOST}:{PORTS[i]}:80"]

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
    if path.is_file():
        # The Python proxy's quiet log contains only startup and state transitions.
        health = dict.fromkeys(NAMES, "UP")
        addresses = {f"{host}:{port}": name for (host, port), name in zip(UPSTREAMS, NAMES)}
        for line in path.read_text().splitlines():
            fields = line.split()
            if len(fields) >= 5 and fields[1] == "[health]" and fields[2] in addresses:
                health[addresses[fields[2]]] = fields[4]
        return health, None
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


async def get(port, path="/", keepalive=False, host=None):
    reader, writer = await asyncio.open_connection(host or FRONTEND, port)
    try:
        connection = "keep-alive" if keepalive else "close"
        writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: {connection}\r\n\r\n".encode())
        await writer.drain()
        headers = await reader.readuntil(b"\r\n\r\n")
        parts = headers.split(b"\r\n", 1)[0].split()
        if len(parts) < 2 or not parts[0].startswith(b"HTTP/") or not parts[1].isdigit():
            raise ValueError("malformed status line")
        status = int(parts[1])
        body = (await reader.read()).decode(errors="replace").strip()  # Requires upstream EOF.
        return status, body, b"connection: close" in headers.lower()
    finally:
        writer.close()


async def ready(port, stats):
    for _ in range(80):
        try:
            for (host, p), name in zip(UPSTREAMS, NAMES):
                response = await asyncio.wait_for(get(p, host=host), 4)
                if response[0] in (502, 503):
                    break  # Nginx can accept requests before its app is ready.
                if response[:2] != (200, "Hello from " + name):
                    raise RuntimeError(f"Unexpected backend identity on {p}: {response[:2]}")
            else:
                status, body, closes = await asyncio.wait_for(get(port, keepalive=not stats.is_file()), 3)
                health, _ = snapshot(stats)
                if status == 200 and closes and all(health.get(n) == "UP" for n in NAMES):
                    return classify(status, body)
        except (ConnectionError, FileNotFoundError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(.1)
    raise RuntimeError("Preflight failed: check backend identities, HAProxy health and connection closure")


def classify(status, body):
    if status != 200:
        return f"http_{status}"
    for name in NAMES:
        if body == "Hello from " + name:
            return name
    return "invalid_200_body"


async def request_outcome(port):
    try:
        status, body, _ = await asyncio.wait_for(get(port), 10)
        return classify(status, body)
    except asyncio.TimeoutError:
        return "timeout"
    except (ValueError, asyncio.LimitOverrunError, asyncio.IncompleteReadError):
        return "malformed_response"
    except OSError as exc:
        return type(exc).__name__


def select_victim(requested, algo, probes):
    if requested != "selected":
        return requested
    if algo != "iphash" or len(set(probes)) != 1 or probes[0] not in NAMES:
        raise ValueError("Selected victim requires stable source-hash preflight responses")
    return probes[0]


async def measure(lab, port, stats, pid, concurrency, victim, duration, stop_at, restart_at):
    clock = time.monotonic
    start = clock()
    epoch = time.time()
    samples = []
    active = peak = 0
    observations = []
    events = {}
    transitions = []
    latest_health = {}
    error_states = Counter()
    stopped = False

    def control(operation, name):
        nonlocal stopped
        operation(NAMES.index(victim))
        stopped = name == "stop"
        events[name + "_completed_s"] = clock() - start

    async def worker():
        nonlocal active, peak
        while True:
            before = clock()
            active += 1
            peak = max(peak, active)
            try:
                result = await request_outcome(port)
            finally:
                active -= 1
            end = clock()
            samples.append((end - start, (end - before) * 1000, result, before - start))
            if result not in NAMES:
                error_states[(len(transitions)-1, result)] += 1

    baseline_cpu = cpu_seconds(pid)
    workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
    try:
        action = None
        while (elapsed := clock() - start) < duration:
            health, sessions = snapshot(stats)
            elapsed = clock() - start
            if health != latest_health:
                latest_health = health
                transitions.append(dict(t_s=elapsed, health=health))
            observations.append((elapsed, active, sessions))
            if action and action.done():
                await action
                action = None
            if elapsed >= stop_at and "stop_s" not in events:
                if health[victim] != "UP":
                    raise RuntimeError(f"Victim already unhealthy at stop: {health}")
                events["stop_s"] = elapsed
                action = asyncio.create_task(asyncio.to_thread(control, lab.stop, "stop"))
            if elapsed >= restart_at and "restart_s" not in events and action is None:
                events["restart_s"] = elapsed
                action = asyncio.create_task(asyncio.to_thread(control, lab.start, "restart"))
            state = health[victim]
            if "stop_s" in events and state.startswith("DOWN"):
                events.setdefault("down_s", clock() - start)
            if "restart_s" in events and state == "UP" and "down_s" in events:
                events.setdefault("up_s", clock() - start)
            await asyncio.sleep(.1)
    finally:
        wall = clock() - start
        end_cpu = cpu_seconds(pid)
        for worker_task in workers:
            worker_task.cancel()
        results = await asyncio.gather(*workers, return_exceptions=True)
        try:
            if action:
                await asyncio.shield(action)
        finally:
            if stopped:
                await asyncio.to_thread(lab.start, NAMES.index(victim))
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError):
            raise result
    if not (0 < events.get("stop_s", 0) < events.get("down_s", 0) < events.get("restart_s", 0) < events.get("up_s", 0) < wall):
        raise RuntimeError(f"Incomplete proxy health transitions: {events}")
    cpu = (end_cpu - baseline_cpu) * 100 / wall
    windows = [("all", 0, wall), ("baseline", 0, events["stop_s"]),
               ("detecting", events["stop_s"], events["down_s"]),
               ("down", events["down_s"], events["restart_s"]),
               ("recovering", events["restart_s"], events["up_s"]),
               ("restored", events["up_s"], wall)]
    rows = []
    for phase, begin, end in windows:
        counts = Counter()
        latencies = []
        errors = Counter()
        for timestamp, latency, result, _ in samples:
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
    accepted = [s for t, _, s in observations if t >= 1 and s is not None]
    down_starts = Counter(result for end, _, result, begin in samples
                          if begin >= events["down_s"] and end < events["restart_s"] and result in NAMES)
    if not down_starts:
        raise RuntimeError("No successful new request demonstrated failover during DOWN")
    if down_starts[victim]:
        raise RuntimeError(f"Observed DOWN victim served a new request: {down_starts}")
    restored = Counter(result for end, _, result, begin in samples
                       if begin >= events["up_s"] and result in NAMES)
    return dict(measurement_epoch_s=epoch, restored_window_routes=dict(restored), duration_s=wall, scheduled_stop_s=stop_at, scheduled_restart_s=restart_at,
                health_transitions=transitions, down_window_routes=dict(down_starts),
                errors_by_observation=[dict(observation=i, category=k, count=v)
                                       for (i,k),v in sorted(error_states.items())],
                frontend_sessions_p50=percentile(accepted, 50),
                frontend_sessions_p05=percentile(accepted, 5),
                concurrency=concurrency, peak_in_flight=peak,
                min_sampled_in_flight=min(n for t,n,_ in observations if t >= 1),
                max_monitor_gap_s=max(b[0]-a[0] for a,b in zip(observations, observations[1:])),
                lb_cpu_percent=cpu, **events, phases=rows)


def trace_errors(lines, data):
    """Group HAProxy-side outcomes by estimated completion time on its wall clock."""
    counts = Counter()
    windows = data["phases"][1:]
    for line in lines:
        if not line.startswith("SLBERR "):
            continue
        _, seconds, millis, total_ms, status, server, termination, retries = line.split()
        if int(status) < 500:
            continue
        accepted = int(seconds) + int(millis) / 1000 - data["measurement_epoch_s"]
        accepted_phase = next((w["phase"] for w in windows if w["start_s"] <= accepted < w["end_s"]), "outside")
        elapsed = accepted + int(total_ms) / 1000
        for window in windows:
            if window["start_s"] <= elapsed < window["end_s"]:
                counts[(window["phase"], accepted_phase, status, server, termination, retries)] += 1
                break
    return [dict(phase=phase, accepted_phase=accepted_phase, status=int(code), server=server, termination=term, retries=retries, count=count)
            for (phase, accepted_phase, code, server, term, retries), count in sorted(counts.items())]


async def run(args):
    global FRONTEND, UPSTREAMS
    if args.first_repeat < 1 or args.repeats < 1 or len(set(args.concurrency)) != len(args.concurrency):
        raise ValueError("Positive repeats and unique concurrencies required")
    if args.trace_errors and args.implementation != "haproxy":
        raise ValueError("--trace-errors requires HAProxy")
    anchors = None
    if args.routed:
        if args.backend != "docker":
            raise ValueError("Routed experiments require the Docker topology launcher")
        context = json.loads(args.routed.read_text())
        FRONTEND = "10.10.1.20"
        UPSTREAMS = [(f"10.10.4.{i}", 80) for i in (2, 6, 10)]
        anchors = context["anchors"]
    if args.backend == "docker":
        subprocess.run(["docker", "info"], stdout=subprocess.DEVNULL, check=True)
    fd_limit = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
    # Python keeps a client and upstream socket per in-flight request, plus health probes.
    required = max(args.concurrency) * (2 if args.implementation == "python" else 1) + 64
    if fd_limit < required:
        raise RuntimeError(f"Job soft descriptor limit {fd_limit}; need at least {required}. See the routed benchmark command in README.md.")
    for port in (() if anchors else (*PORTS, args.port)):
        if not port_available(port):
            raise RuntimeError(f"Port {port} is occupied")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    out = args.output / (args.backend + "-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True)
    with ExitStack() as stack:
        lab = Lab(stack, args.backend, anchors)
        lab.create()
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        if args.implementation == "python":
            import yaml
            proxy_config = yaml.safe_load((ROOT / "config.yaml").read_text())
            proxy_config["listen"] = dict(host=FRONTEND, port=args.port)
            proxy_config["backends"] = [dict(host=h, port=p) for h, p in UPSTREAMS]
            config = tmp / "proxy.yaml"
            config.write_text(yaml.safe_dump(proxy_config))
            stats = tmp / "health.log"
            logs = stack.enter_context(stats.open("w"))
            command = [sys.executable, "-u", "src/proxy.py", "--config", str(config),
                       "--algo", ALGORITHMS[args.algo][0], "--quiet"]
        else:
            stats = tmp / "stats"
            cfg = (ROOT / "backends/haproxy" / ALGORITHMS[args.algo][1]).read_text()
            cfg = cfg.replace("global\n", f"global\n    stats socket {stats}\n")
            for i,(host,p) in enumerate(UPSTREAMS):
                cfg = cfg.replace(f"127.0.0.1:{9001+i} check", f"{host}:{p} check")
            cfg = cfg.replace('bind "127.0.0.1:', f'bind "{FRONTEND}:')
            logs = None
            if args.trace_errors:
                cfg = cfg.replace("global\n", "global\n    log stdout format raw local0\n")
                cfg = cfg.replace("    mode http", "    mode http\n    log global\n    option dontlog-normal"
                                  "\n    log-format SLBERR\\ %Ts\\ %ms\\ %Tt\\ %ST\\ %s\\ %ts\\ %rc")
                logs = stack.enter_context((tmp / "errors.log").open("wb"))
            config = tmp / "haproxy.cfg"
            config.write_text(cfg)
            command = ["haproxy", "-db", "-f", str(config)]
        if anchors:
            command = ["ip", "netns", "exec", "lb", *command]
        proc = subprocess.Popen(command, stdout=logs, cwd=ROOT,
                                env=dict(os.environ, SLB_PORT=str(args.port)))
        stack.callback(proc.wait)
        stack.callback(proc.terminate)
        duration, stop_at, restart_at = (14, 3, 9) if args.smoke else (60, 30, 45)
        for repeat in range(args.first_repeat, args.first_repeat + args.repeats):
            for c in args.concurrency:
                probes = [await ready(args.port, stats)]
                if args.algo == "iphash":
                    for _ in range(2):
                        status, body, _ = await asyncio.wait_for(get(args.port), 4)
                        probes.append(classify(status, body))
                victim = select_victim(args.victim, args.algo, probes)
                log_offset = logs.tell() if logs else 0
                started = datetime.now(timezone.utc).isoformat()
                try:
                    data = await measure(lab, args.port, stats, proc.pid, c, victim, duration, stop_at, restart_at)
                finally:
                    await ready(args.port, stats)
                if args.trace_errors:
                    with (tmp / "errors.log").open("rb") as stream:
                        stream.seek(log_offset)
                        data["haproxy_error_trace"] = trace_errors((line.decode() for line in stream), data)
                if args.victim == "selected" and not data["restored_window_routes"].get(victim):
                    raise RuntimeError("Selected backend did not resume serving this source")
                data.update(proxy_sha256=hashlib.sha256((ROOT / "src/proxy.py").read_bytes()).hexdigest(),
                            git_revision=revision, client_connection="close", backend_delays_ms=[0, 100, 500],
                            backend=args.backend, algorithm=args.algo, target_duration_s=duration,
                            implementation=args.implementation, network_profile=context["profile"] if anchors else "loopback",
                            repetition=repeat, run_id=f"{out.name}-c{c}-r{repeat}", victim=victim,
                            victim_policy=args.victim, preflight_routes=probes, timestamp=started,
                            host=platform.node(), kernel=platform.release(), fd_limit=fd_limit, cpu_count=os.cpu_count(),
                            postflight_all_up=True)
                path = out / f"c{c}-r{repeat}.json"
                if data["min_sampled_in_flight"] != c:
                    raise RuntimeError(f"Offered concurrency fell below {c}")
                with path.with_suffix(".csv").open("w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=["run_id","victim",*data["phases"][0]], lineterminator="\n")
                    writer.writeheader()
                    for row in data["phases"]:
                        writer.writerow({**row, "run_id":data["run_id"], "victim":victim, "errors": json.dumps(row["errors"])})
                # Publish JSON last. A completed JSON always has its phase CSV.
                pending = path.with_suffix(".json.tmp")
                pending.write_text(json.dumps(data, indent=2)+"\n")
                pending.replace(path)
                render(out)
                print(f"Saved {path}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--implementation", choices=("haproxy", "python"), default="haproxy")
    parser.add_argument("--output", type=Path, default=ROOT / "results/benchmarks/failure")
    parser.add_argument("--backend", choices=("docker", "local"), default="docker")
    parser.add_argument("--concurrency", type=int, choices=(50, 200, 500), nargs="+", default=[50, 200, 500])
    parser.add_argument("--algo", choices=ALGORITHMS, default="rr")
    parser.add_argument("--port", choices=(8080, 8081), type=int, default=8081)
    parser.add_argument("--victim", choices=(*NAMES, "selected"), default="backend2",
                        help="Use selected for the backend serving this source IP with iphash")
    parser.add_argument("--first-repeat", type=int, default=1, help="First repetition number when resuming a matrix")
    parser.add_argument("--repeats", type=int, default=1, help="Independent stop/restore cycles per concurrency")
    parser.add_argument("--smoke", action="store_true", help="14 seconds, stop at 3 and restart at 9")
    parser.add_argument("--trace-errors", action="store_true", help="Summarize HAProxy-side server, retries and termination state for 5xx responses")
    parser.add_argument("--routed", type=Path, help="Runtime context created by routed.sh")
    asyncio.run(run(parser.parse_args()))
