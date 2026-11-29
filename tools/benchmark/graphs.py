
import json
from collections import Counter
from html import escape
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "results/benchmarks/experiments"
DEST = ROOT / "results/benchmarks/reports/dashboard.html"


def average(rows, field):
    values = [
        float(row[field])
        for row in rows
        if row.get(field) is not None
    ]
    return mean(values) if values else None


def metric_bar(name, value, maximum, color, unit):
    width = 100 * value / maximum if maximum else 0

    return (
        f'<div class="metric-row">'
        f'<span>{escape(name)}</span>'
        f'<div class="track">'
        f'<div class="fill {color}" style="width:{width:.2f}%">'
        f'</div></div>'
        f'<strong>{value:,.2f} {unit}</strong>'
        f'</div>'
    )


def make_card(path):
    runs = json.loads(path.read_text())

    if not runs:
        return ""

    config = (
        runs[0]["algorithm"],
        runs[0]["concurrency"],
        runs[0]["target_duration_s"],
    )

    if any(
        (r["algorithm"], r["concurrency"], r["target_duration_s"])
        != config
        for r in runs
    ):
        raise ValueError(f"Mixed configurations: {path}")

    stats = {}

    for name in ("python", "haproxy"):
        selected = [
            r for r in runs
            if r["implementation"] == name
        ]

        if not selected:
            continue

        rates = [float(r["throughput"]) for r in selected]
        distribution = Counter()

        for run in selected:
            distribution.update(run.get("distribution", {}))

        stats[name] = {
            "rps": mean(rates),
            "sd": stdev(rates) if len(rates) > 1 else None,
            "p95": average(selected, "p95_ms"),
            "failed": sum(int(r["failed"]) for r in selected),
            "successful": sum(int(r["successful"]) for r in selected),
            "dist": distribution,
            "runs": len(selected),
        }

    titles = {
        "rr": "Round Robin",
        "leastconn": "Least Connections",
        "iphash": "IP / Source Hash",
    }

    title = titles.get(config[0], config[0])

    section = [
        f'<section class="card"><h2>{escape(title)}</h2>',
        f'<p class="muted">Session {escape(path.parent.name)}'
        f' | {config[1]} clients | {config[2]} s/run</p>',
    ]

    # Graph 1: Throughput
    # Graph 2: p95 latency
    for field, label, unit, note in (
        ("rps", "Throughput", "req/s", "Higher is better"),
        ("p95", "Average p95 latency", "ms", "Lower is better"),
    ):
        available = [
            (name, s[field])
            for name, s in stats.items()
            if s[field] is not None
        ]

        maximum = max(
            (value for _, value in available),
            default=0,
        )

        section.append(
            f"<h3>{label} <small>{note}</small></h3>"
        )

        for name, value in available:
            section.append(
                metric_bar(name.upper(), value, maximum, name, unit)
            )

    # Graph 3: Backend distribution
    section.append(
        "<h3>Backend distribution "
        "<small>Successful responses</small></h3>"
    )

    for name, s in stats.items():
        total = sum(s["dist"].values())
        segments = []
        legend = []

        for number in (1, 2, 3):
            count = s["dist"][f"Hello from backend{number}"]
            percentage = 100 * count / total if total else 0

            segments.append(
                f'<div class="seg b{number}" '
                f'style="width:{percentage:.2f}%"></div>'
            )

            legend.append(
                f"B{number}: {count:,} ({percentage:.1f}%)"
            )

        sd_text = (
            f"{s['sd']:.2f}"
            if s["sd"] is not None
            else "N/A"
        )

        section.append(
            f'<p><b>{name.upper()}</b> | {s["runs"]} runs | '
            f'SD: {sd_text} req/s | '
            f'Failures: {s["failed"]}</p>'
        )

        section.append(
            '<div class="stack">'
            + "".join(segments)
            + "</div>"
        )

        section.append(
            '<p class="muted">'
            + " | ".join(legend)
            + "</p>"
        )

        if total != s["successful"]:
            section.append(
                '<p class="warning">'
                "Warning: Backend counts do not match successes."
                "</p>"
            )

    section.append("</section>")
    return "\n".join(section)


def main():
    paths = sorted(SOURCE.glob("*/results.json"))

    if not paths:
        raise SystemExit("No experiment results found.")

    cards = [make_card(path) for path in paths]
    cards = [card for card in cards if card]

    if not cards:
        raise SystemExit("All experiment results are empty.")

    page = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Load Balancer Benchmarks</title>
<style>
body {
    font: 15px system-ui, sans-serif;
    background: #f5f7fb;
    color: #172338;
    max-width: 980px;
    margin: 30px auto;
    padding: 0 18px;
}
.card {
    background: white;
    border: 1px solid #dde3eb;
    border-radius: 14px;
    padding: 22px;
    margin: 20px 0;
}
h2 { margin: 0; }
h3 { margin-top: 24px; }
small, .muted {
    color: #65748a;
    font-size: 12px;
    font-weight: 400;
}
.metric-row {
    display: grid;
    grid-template-columns: 86px 1fr 120px;
    gap: 12px;
    align-items: center;
    margin: 12px 0;
}
.track {
    height: 21px;
    background: #edf1f6;
    border-radius: 5px;
    overflow: hidden;
}
.fill { height: 100%; border-radius: 5px; }
.python { background: #2367c8; }
.haproxy { background: #1b9e77; }
.stack {
    display: flex;
    height: 18px;
    background: #edf1f6;
    border-radius: 5px;
    overflow: hidden;
}
.b1 { background: #2367c8; }
.b2 { background: #e5a12a; }
.b3 { background: #9b69ca; }
.warning { color: #a13a20; }
p { margin: 9px 0; }

@media (max-width: 550px) {
    .metric-row {
        grid-template-columns: 65px 1fr 90px;
        gap: 7px;
        font-size: 12px;
    }
    .card { padding: 14px; }
}
</style>
</head>
<body>
<h1>Load Balancer Benchmark Dashboard</h1>
<p class="muted">
Bars are scaled within each experiment, not across algorithms.
</p>
"""

    page += "\n".join(cards)

    page += """
<p class="muted">
Latency values are averages of per-run percentiles, not pooled
request percentiles. Single-source-IP hashing is not a multi-client
distribution test.
</p>
</body>
</html>
"""

    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(page, encoding="utf-8")

    print(f"Dashboard generated: {DEST}")
    print(f"Experiment sessions: {len(cards)}")


if __name__ == "__main__":
    main()
