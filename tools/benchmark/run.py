
import argparse
import csv
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results" / "benchmarks" / "automated"

def extract(pattern, output, cast=float):
    match = re.search(pattern, output, re.MULTILINE)
    return cast(match.group(1)) if match else None

def run_benchmark(name, port, concurrency, requests):
    RESULTS.mkdir(parents=True, exist_ok=True)

    command = [
        "ab",
        "-n", str(requests),
        "-c", str(concurrency),
        f"http://127.0.0.1:{port}/"
    ]

    print(f"Testing {name}: {requests} requests, concurrency {concurrency}")

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300
    )

    output = result.stdout + result.stderr

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"{name}_c{concurrency}_{timestamp}"

    (RESULTS / f"{filename}.txt").write_text(output)

    if result.returncode != 0:
        raise RuntimeError(
            f"ApacheBench failed for {name}:\n{output[-1500:]}"
        )

    metrics = {
        "timestamp": timestamp,
        "name": name,
        "port": port,
        "concurrency": concurrency,
        "requested": requests,
        "completed": extract(
            r"^Complete requests:\s+(\d+)",
            output, int
        ),
        "failed": extract(
            r"^Failed requests:\s+(\d+)",
            output, int
        ),
        "non_2xx": extract(r"^Non-2xx responses:\s+(\d+)", output, int) or 0,
        "throughput": extract(
            r"^Requests per second:\s+([\d.]+)",
            output
        ),
        "duration_s": extract(
            r"^Time taken for tests:\s+([\d.]+)",
            output
        ),
    }

    for percentile in (50, 95, 99):
        metrics[f"p{percentile}_ms"] = extract(
            rf"^\s*{percentile}%\s+(\d+)",
            output, int
        )

    if any(value is None for value in metrics.values()):
        raise RuntimeError(
            f"Missing metrics in ApacheBench output: {filename}.txt"
        )

    csv_path = RESULTS / "summary_v2.csv"
    exists = csv_path.exists() and csv_path.stat().st_size > 0

    with csv_path.open("a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=metrics.keys())
        if not exists:
            writer.writeheader()
        writer.writerow(metrics)

    print(
        f"Completed: {metrics['throughput']} req/s, "
        f"p95={metrics['p95_ms']} ms, "
        f"failed={metrics['failed']}, non-2xx={metrics['non_2xx']}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--requests", type=int, default=100)
    args = parser.parse_args()

    run_benchmark(
        args.name,
        args.port,
        args.concurrency,
        args.requests
    )
