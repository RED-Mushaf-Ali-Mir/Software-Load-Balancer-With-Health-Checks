
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "tools/benchmark/run.py"

def run_test(name, port, concurrency, requests, repeats):
    for repeat in range(1, repeats + 1):
        print(
            f"\n[{name}] Run {repeat}/{repeats} "
            f"| Concurrency: {concurrency}",
            flush=True
        )

        command = [
            sys.executable,
            str(RUNNER),
            "--name", name,
            "--port", str(port),
            "--concurrency", str(concurrency),
            "--requests", str(requests)
        ]

        subprocess.run(command, check=True)
        time.sleep(2)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--algo", default="rr")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()

    if args.concurrency < 1 or args.requests < args.concurrency:
        parser.error("Requests must be >= concurrency >= 1")
    if args.repeats < 1:
        parser.error("Repeats must be at least 1")

    implementations = [
        (f"python_{args.algo}", 8080),
        (f"haproxy_{args.algo}", 8081)
    ]

    for name, port in implementations:
        run_test(
            name,
            port,
            args.concurrency,
            args.requests,
            args.repeats
        )

    print("\nAll benchmark runs completed.")
    print("View results using:")
    print("python3 tools/benchmark/report.py")

if __name__ == "__main__":
    main()
