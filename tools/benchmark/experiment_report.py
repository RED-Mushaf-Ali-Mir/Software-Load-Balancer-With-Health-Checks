
import json
from collections import Counter
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTS = ROOT / "results/benchmarks/experiments"


def average(rows, field):
    values = [
        float(row[field])
        for row in rows
        if row.get(field) is not None
    ]
    return mean(values) if values else None


def display(value):
    return f"{value:.2f}" if value is not None else "N/A"


def report_experiment(path):
    runs = json.loads(path.read_text())

    if not runs:
        return

    algorithm = runs[0]["algorithm"]
    concurrency = runs[0]["concurrency"]
    duration = runs[0]["target_duration_s"]

    # Prevent different configurations from being mixed.
    if any(
        (
            r["algorithm"],
            r["concurrency"],
            r["target_duration_s"],
        ) != (algorithm, concurrency, duration)
        for r in runs
    ):
        raise ValueError(f"Mixed configurations in {path}")

    print("\n" + "=" * 92)
    print(f"Experiment: {path.parent.name}")
    print(
        f"Algorithm: {algorithm} | "
        f"Concurrency: {concurrency} | "
        f"Duration: {duration}s/run"
    )
    print("-" * 92)

    print(
        f"{'Balancer':<12}"
        f"{'Runs':>6}"
        f"{'Avg req/s':>13}"
        f"{'SD':>9}"
        f"{'p50 ms':>11}"
        f"{'p95 ms':>11}"
        f"{'p99 ms':>11}"
        f"{'Failed':>10}"
    )
    print("-" * 92)

    for implementation in ("python", "haproxy"):
        selected = [
            r for r in runs
            if r["implementation"] == implementation
        ]

        if not selected:
            print(f"{implementation:<12}No results")
            continue

        rates = [float(r["throughput"]) for r in selected]
        sd = stdev(rates) if len(rates) > 1 else None
        failed = sum(int(r["failed"]) for r in selected)

        print(
            f"{implementation:<12}"
            f"{len(selected):>6}"
            f"{mean(rates):>13.2f}"
            f"{display(sd):>9}"
            f"{display(average(selected, 'p50_ms')):>11}"
            f"{display(average(selected, 'p95_ms')):>11}"
            f"{display(average(selected, 'p99_ms')):>11}"
            f"{failed:>10}"
        )

        # Combine backend counts from all repetitions.
        distribution = Counter()

        for run in selected:
            distribution.update(run.get("distribution", {}))

        total = sum(distribution.values())
        parts = []

        for number in (1, 2, 3):
            count = distribution[f"Hello from backend{number}"]
            percentage = 100 * count / total if total else 0

            parts.append(
                f"B{number}: {count} ({percentage:.1f}%)"
            )

        print("   Backend traffic: " + " | ".join(parts))

        successful = sum(
            int(r["successful"]) for r in selected
        )

        if total != successful:
            print(
                "   WARNING: Backend counts do not "
                "match successful requests"
            )

    print(
        "Note: Latency percentiles are averages of "
        "per-run percentiles."
    )


def main():
    paths = sorted(EXPERIMENTS.glob("*/results.json"))

    if not paths:
        raise SystemExit("No experiment results found.")

    for path in paths:
        report_experiment(path)


if __name__ == "__main__":
    main()
