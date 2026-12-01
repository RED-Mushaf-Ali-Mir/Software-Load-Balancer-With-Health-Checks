"""Show routed Python failover using the benchmark's three Docker services."""
import itertools
import os
import threading
import json
import subprocess
import signal
import sys
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

import yaml

from failure import Lab, NAMES, ROOT


def wait_for(description, ready):
    for _ in range(50):
        if ready():
            return
        time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {description}")


VISUAL = os.getenv("SLB_VISUAL") == "1"
request_ids = itertools.count(1)


def follow_backend(stack, lab, index):
    name = NAMES[index]
    proc = subprocess.Popen(["docker", "logs", "-f", "--tail", "0", lab.prefix + "-" + name],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    def relay():
        for line in proc.stdout:
            if line.startswith("Trace "):
                print(line.rstrip(), flush=True)
    thread = threading.Thread(target=relay, daemon=True)
    thread.start()
    def close():
        proc.terminate()
        proc.wait()
        thread.join()
        proc.stdout.close()
    stack.callback(close)


def show_rotation(expected, phase):
    print(f"Batch: {phase}", flush=True)
    replies = []
    latencies = []
    batch_start = time.monotonic()
    for _ in range(6):
        rid = next(request_ids)
        headers = ["-H", f"X-SLB-Request: {rid}"] if VISUAL else []
        if VISUAL:
            print(f"Trace {rid} client sent GET /", flush=True)
        started = time.monotonic()
        result = subprocess.run(
            ["ip", "netns", "exec", "client", "curl", "--noproxy", "*", "-fsS", "--max-time", "4",
             *headers, "http://10.10.1.20:8080/"], text=True, stdout=subprocess.PIPE
        )
        body = result.stdout.strip()
        if VISUAL:
            outcome = f"received {body}" if result.returncode == 0 else f"failed (curl {result.returncode})"
            print(f"Trace {rid} client {outcome}", flush=True)
        result.check_returncode()
        if VISUAL and body in {f"Hello from {name}" for name in NAMES}:
            now = time.monotonic()
            latencies.append((now - started) * 1000)
            ordered = sorted(latencies)
            position = 0.95 * (len(ordered) - 1)
            lower = int(position)
            p95 = ordered[lower] + (position - lower) * (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower])
            rate = len(ordered) / (now - batch_start)
            print(f"Measure {phase}|{len(ordered)}|{rate:.2f}|{p95:.1f}|{rid}|{latencies[-1]:.1f}|{now - batch_start:.3f}", flush=True)
        print(body, flush=True)
        replies.append(body)
    if Counter(replies) != Counter({f"Hello from {name}": 6 // len(expected) for name in expected}):
        raise RuntimeError(f"Unexpected round-robin distribution: {replies}")
    counts = [replies.count(f"Hello from {name}") for name in NAMES]
    distribution = " / ".join(map(str, counts))
    print(f"{phase}: {distribution}", flush=True)
    return distribution


def main(context):
    global stage
    with ExitStack() as stack:
        stage = 3
        lab = Lab(stack, "docker", context["anchors"])
        lab.create()
        if VISUAL:
            for index in range(3):
                follow_backend(stack, lab, index)
        directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        config = yaml.safe_load((ROOT / "network/manual.yaml").read_text())
        for backend, suffix in zip(config["backends"], (2, 6, 10), strict=True):
            backend.update(host=f"10.10.4.{suffix}", port=80)
            url = f"http://{backend['host']}/health"
            wait_for(f"{url} from lb; check the backend container listener and docker logs", lambda: subprocess.run(
                ["ip", "netns", "exec", "lb", "curl", "--noproxy", "*",
                 "-fs", "--max-time", "1", url], capture_output=True
            ).stdout.strip() == b"OK")
            if VISUAL:
                print(f"Probe startup GET /health {url} OK", flush=True)
        print("[3/6] Three Docker health endpoints PASS", flush=True)
        path = directory / "proxy.yaml"
        path.write_text(yaml.safe_dump(config))
        log = directory / "proxy.log"
        stage = 4
        print("[4/6] Starting Python proxy and checking rotation", flush=True)
        port = str(config["listen"]["port"])
        listeners = subprocess.check_output(
            ["ip", "netns", "exec", "lb", "ss", "-H", "-ltn", "sport = :" + port], text=True)
        if listeners.strip():
            raise RuntimeError(f"[4/6] FAIL: port {port} is occupied inside lb. Check the existing listener with ss -ltn.")
        output = stack.enter_context(log.open("w"))
        proxy = subprocess.Popen(
            ["ip", "netns", "exec", "lb", sys.executable, "-u", "src/proxy.py",
             "--config", str(path), "--algo", "roundrobin"], stdout=output
        )
        stack.callback(proxy.wait)
        stack.callback(proxy.terminate)
        wait_for("proxy listener", lambda: "LB on " in log.read_text())
        print("All three Docker backends are serving", flush=True)
        batches = {"Healthy": show_rotation(NAMES, "Healthy")}
        print("[4/6] Healthy rotation PASS", flush=True)
        stage = 5
        print("[5/6] Checking failure and recovery", flush=True)
        for action, state, expected in [
            (lab.stop, "DOWN", (NAMES[0], NAMES[2])),
            (lab.start, "UP", NAMES),
        ]:
            print("Stop requested: backend2" if state == "DOWN" else "Restart requested: backend2", flush=True)
            action_start = time.monotonic()
            action(1)
            if VISUAL and state == "UP":
                follow_backend(stack, lab, 1)
            marker = f"10.10.4.6:80 is {state}"
            wait_for(marker, lambda: marker in log.read_text())
            if VISUAL:
                print(f"Transition {state} {time.monotonic() - action_start:.2f}", flush=True)
            else:
                print(next(line for line in log.read_text().splitlines() if marker in line), flush=True)
            phase = "Backend2 down" if state == "DOWN" else "Recovered"
            batches[phase] = show_rotation(expected, phase)
        print("[5/6] Failure and recovery PASS", flush=True)
        print("Verified replies · " + " · ".join(f"{phase}: {counts}" for phase, counts in batches.items()), flush=True)


if __name__ == "__main__":
    stage = 3
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        main(json.loads(Path(sys.argv[1]).read_text()))
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        hint = {3: "Check docker info and the backend health URL.",
                4: "Check the lb listener and the client reply.",
                5: "Check backend2 restart and the DOWN/UP log."}[stage]
        sys.exit(f"[{stage}/6] FAIL: {exc}. {hint}")
