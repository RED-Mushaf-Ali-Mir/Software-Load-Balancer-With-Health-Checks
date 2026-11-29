
import json
from pathlib import Path
from statistics import mean,stdev
from collections import Counter

# Folder containing all our experiments
base = Path("results/benchmarks/experiments")

# Find every results.json inside experiment folders
files = sorted(base.glob("*/results.json"))

print("\nDISCOVERED EXPERIMENTS")
print("-" * 45)

for file in files:
    runs = json.loads(file.read_text())

    if not runs:
        continue

    algorithm = runs[0]["algorithm"]

    print(f"Experiment : {file.parent.name}")
    print(f"Algorithm  : {algorithm}")
    print(f"Total runs : {len(runs)}")
    for implementation in ("python", "haproxy"):
        rates = [
            float(run["throughput"])
            for run in runs
            if run["implementation"] == implementation
        ]

        if not rates:
            continue

        average = mean(rates)

        deviation = stdev(rates) if len(rates) > 1 else 0.0

        # Collect p95 latency values for this implementation
        p95_values = [
            float(run["p95_ms"])
            for run in runs
            if run["implementation"] == implementation
            and run["p95_ms"] is not None
        ]

        # Count all failed requests
        failed_requests = sum(
            int(run["failed"])
            for run in runs
            if run["implementation"] == implementation
        )
        # Count successful responses handled by each backend
        distribution = Counter()

        for run in runs:
            if run["implementation"] == implementation:
                distribution.update(run.get("distribution", {}))

        total = sum(distribution.values())

        print("   BACKEND DISTRIBUTION")
        if total == 0:
            print("   No successful backend responses found")
        else:
            for backend in ("backend1", "backend2", "backend3"):
                key = f"Hello from {backend}"

                count = distribution.get(key, 0)
                percentage = count / total * 100

                print(
                    f"   {backend:<10}: "
                    f"{count:>6} requests "
                    f"({percentage:>5.1f}%)"
                )


        # Calculate average p95
        avg_p95 = mean(p95_values) if p95_values else None

        latency_text = (
            f"{avg_p95:.2f} ms"
            if avg_p95 is not None
            else "N/A"
        )

        print(f"   Average p95 : {latency_text}")
        print(f"   Total failed: {failed_requests}")
        print(
            f"{implementation:<9} | "
            f"Average: {average:.2f} req/s | "
            f"SD: {deviation:.2f} | "
            f"Runs: {len(rates)}"
        )
    print("-" * 45)
