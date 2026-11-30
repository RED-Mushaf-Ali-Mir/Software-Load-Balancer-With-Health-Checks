
import argparse
import csv
import http.client
import json
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "results" / "benchmarks" / "experiments"

ALGORITHMS = {
    "rr": ("roundrobin", "haproxy.cfg"),
    "leastconn": ("leastconn", "leastconn.cfg"),
    "iphash": ("iphash", "source.cfg"),
}

def port_available(port):
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) != 0

def wait_for_server(port, process):
    for _ in range(50):
        if process.poll() is not None:
            raise RuntimeError(f"Load balancer exited: {process.returncode}")
        if not port_available(port):
            return
        time.sleep(0.1)
    raise RuntimeError(f"Server on port {port} did not start")

def request(port):
    start = time.perf_counter()
    conn = http.client.HTTPConnection(
        "127.0.0.1", port, timeout=8
    )
    try:
        conn.request("GET", "/", headers={"Connection": "close"})
        response = conn.getresponse()
        body = response.read().decode(errors="replace").strip()
        elapsed = (time.perf_counter() - start) * 1000

        valid = response.status == 200 and body.startswith(
            "Hello from backend"
        )
        return valid, elapsed, body if valid else "invalid_response"
    except Exception as exc:
        elapsed = (time.perf_counter() - start) * 1000
        return False, elapsed, type(exc).__name__
    finally:
        conn.close()

def percentile(values, p):
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * p / 100
    low = int(position)
    high = min(low + 1, len(values) - 1)
    fraction = position - low
    return values[low] * (1 - fraction) + values[high] * fraction

def benchmark(port, concurrency, duration):
    deadline = time.perf_counter() + duration
    results = []
    lock = threading.Lock()

    def worker():
        local = []
        while time.perf_counter() < deadline:
            local.append(request(port))
        with lock:
            results.extend(local)

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(worker) for _ in range(concurrency)]
        for future in futures:
            future.result()

    elapsed = time.perf_counter() - started
    successes = [r for r in results if r[0]]
    failures = [r for r in results if not r[0]]
    latencies = [r[1] for r in successes]

    distribution = Counter(r[2] for r in successes)
    errors = Counter(r[2] for r in failures)

    return {
        "duration_s": round(elapsed, 3),
        "completed": len(results),
        "successful": len(successes),
        "failed": len(failures),
        "throughput": round(len(successes) / elapsed, 2),
        "p50_ms": round(percentile(latencies, 50), 2) if latencies else None,
        "p95_ms": round(percentile(latencies, 95), 2) if latencies else None,
        "p99_ms": round(percentile(latencies, 99), 2) if latencies else None,
        "distribution": dict(distribution),
        "errors": dict(errors),
    }

def run_server(command, port, log_path):
    if not port_available(port):
        raise RuntimeError(
            f"Port {port} is occupied. Stop the existing load balancer first."
        )

    logfile = log_path.open("w")
    process = None
    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=logfile,
            stderr=subprocess.STDOUT,
        )
        wait_for_server(port, process)
        return process, logfile
    except BaseException:
        if process is None:
            logfile.close()
        else:
            stop_server(process, logfile)
        raise

def stop_server(process, logfile):
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    logfile.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--algo", choices=ALGORITHMS, default="rr"
    )
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=BASE, help="Directory for per-trial logs and results")
    args = parser.parse_args()

    if min(args.concurrency, args.duration, args.repeats) < 1:
        parser.error("Concurrency, duration and repeats must be positive")

    python_algo, haproxy_file = ALGORITHMS[args.algo]
    experiment_id = (
        datetime.now().strftime("%Y%m%d_%H%M%S")
        + "_" + uuid.uuid4().hex[:6]
    )
    folder = args.output / experiment_id
    folder.mkdir(parents=True)

    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    configurations = [
        (
            "python",
            8080,
            [sys.executable, "src/proxy.py", "--algo", python_algo],
        ),
        (
            "haproxy",
            8081,
            [
                "haproxy", "-db", "-f",
                f"backends/haproxy/{haproxy_file}"
            ],
        ),
    ]

    rows = []

    try:
        # Both ports must be free before the experiment begins.
        for _, port, _ in configurations:
            if not port_available(port):
                raise RuntimeError(
                    f"Port {port} is occupied. Stop that load balancer first."
                )

        # Pair each Python run with a HAProxy run, reversing the order.
        for repeat in range(1, args.repeats + 1):
            ordered = (configurations if repeat % 2 == 1
                       else list(reversed(configurations)))
            order_names = " -> ".join(item[0] for item in ordered)
            print(f"\nPair {repeat}/{args.repeats}: {order_names}", flush=True)

            for implementation, port, command in ordered:
                process, logfile = run_server(
                    command,
                    port,
                    folder / f"{implementation}_run{repeat}.log",
                )

                try:
                    # Let health checks settle before measuring.
                    time.sleep(4)
                    ok, _, response = request(port)
                    if not ok:
                        raise RuntimeError(
                            f"{implementation} preflight failed: {response}"
                        )

                    metrics = benchmark(port, args.concurrency, args.duration)
                    row = {
                        "experiment_id": experiment_id,
                        "git_revision": revision,
                        "client_connection": "close",
                        "algorithm": args.algo,
                        "implementation": implementation,
                        "repeat": repeat,
                        "concurrency": args.concurrency,
                        "target_duration_s": args.duration,
                        **metrics,
                    }
                    rows.append(row)
                    print(
                        f"  {implementation}: {metrics['throughput']} req/s | "
                        f"p95={metrics['p95_ms']} ms | "
                        f"failed={metrics['failed']}",
                        flush=True,
                    )
                finally:
                    stop_server(process, logfile)

                time.sleep(2)

    finally:
        (folder / "results.json").write_text(
            json.dumps(rows, indent=2)
        )

        if rows:
            with (folder / "summary.csv").open(
                "w", newline=""
            ) as file:
                writer = csv.DictWriter(
                    file, fieldnames=rows[0].keys()
                )
                writer.writeheader()
                writer.writerows(rows)

    print("\n" + "=" * 65)
    print(f"EXPERIMENT: {experiment_id}")
    print("=" * 65)

    for implementation in ("python", "haproxy"):
        selected = [
            r for r in rows
            if r["implementation"] == implementation
        ]
        if not selected:
            continue

        print(
            f"{implementation:<12}"
            f"avg throughput: "
            f"{mean(r['throughput'] for r in selected):.2f} req/s"
            f" | failures: {sum(r['failed'] for r in selected)}"
        )

    print(f"\nResults: {folder}")

if __name__ == "__main__":
    main()
