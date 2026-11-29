#!/usr/bin/env python3
"""Plot fair, matched custom Python LB vs HAProxy baseline benchmark results.

Run from the repo root:
    python3 tools/benchmark/plot_compare.py
    python3 tools/benchmark/plot_compare.py --allow-partial

Reads experiment.py's results.json files. Does NOT merge unrelated sessions.
Requires matplotlib: python3 -m pip install matplotlib
"""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'results/benchmarks/experiments'
DEST = ROOT / 'results/benchmarks/reports/paired_baseline'
ALGOS = {'rr': 'Round Robin', 'leastconn': 'Least Connections', 'iphash': 'IP / Source Hash'}
IMPLS = ('python', 'haproxy')
LOADS = (50, 200, 500)


def summarize_session(path, duration=60, repeats=3, partial=False):
    """Return paired summaries, or None when a session cannot be compared fairly."""
    rows = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(rows, list) or not rows:
        return None
    a, c = rows[0].get('algorithm'), rows[0].get('concurrency')
    if a not in ALGOS or c not in LOADS:
        return None
    if any((r.get('algorithm'), r.get('concurrency'), r.get('target_duration_s')) !=
           (a, c, duration) for r in rows):
        return None
    # Reject malformed or ambiguous input, rather than silently dropping bad runs.
    if any(r.get('implementation') not in IMPLS for r in rows):
        return None
    try:
        if any((int(r['completed']) != int(r['successful']) + int(r['failed'])
                or sum(int(n) for n in r['distribution'].values()) != int(r['successful'])
                or int(r['repeat']) < 1
                or not math.isfinite(float(r['throughput']))
                or float(r['throughput']) < 0) for r in rows):
            return None
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    grouped = {impl: [r for r in rows if r.get('implementation') == impl] for impl in IMPLS}
    if any(not grouped[impl] for impl in IMPLS):
        return None
    # Repetitions must be matched across implementations, never compare 1 vs 3 runs.
    repeat_sets = [set(r.get('repeat') for r in grouped[impl]) for impl in IMPLS]
    if repeat_sets[0] != repeat_sets[1] or len(repeat_sets[0]) != len(grouped['python']) or len(repeat_sets[1]) != len(grouped['haproxy']):
        return None
    n = len(repeat_sets[0])
    if n < (1 if partial else repeats):
        return None
    output = []
    for impl in IMPLS:
        samples = grouped[impl]
        def calc(k):
            values = [float(r[k]) for r in samples if r.get(k) is not None]
            return (mean(values), stdev(values) if len(values) > 1 else 0.0) if values else (None, None)
        throughput, throughput_sd = calc('throughput')
        p95, p95_sd = calc('p95_ms')
        fail_rates = [100 * int(r.get('failed', 0)) / int(r['completed']) for r in samples if int(r.get('completed', 0)) > 0]
        fail_rate = mean(fail_rates) if len(fail_rates) == n else None
        fail_sd = stdev(fail_rates) if len(fail_rates) > 1 else 0.0 if fail_rates else None
        backend_totals = [sum(int(r.get('distribution', {}).get(f'Hello from backend{i}', 0)) for r in samples) for i in (1, 2, 3)]
        total_backend = sum(backend_totals)
        backend_pct = [100 * x / total_backend if total_backend else None for x in backend_totals]
        output.append(dict(algorithm=a, concurrency=c, duration_s=duration, implementation=impl,
                           repeats=n, source_session=path.parent.name,
                           throughput_mean=throughput, throughput_sd=throughput_sd,
                           p95_ms_mean=p95, p95_ms_sd=p95_sd,
                           failure_pct_mean=fail_rate, failure_pct_sd=fail_sd,
                           backend1_pct=backend_pct[0], backend2_pct=backend_pct[1], backend3_pct=backend_pct[2]))
    return output


def collect(source, duration, repeats, partial):
    valid = {}
    skipped = 0
    for path in sorted(source.glob('*/results.json')):
        try:
            item = summarize_session(path, duration, repeats, partial)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            print(f'NOTE: skipping unreadable/malformed {path}: {exc}')
            item = None
        if item is None:
            skipped += 1
            continue
        key = item[0]['algorithm'], item[0]['concurrency']
        previous = valid.get(key)
        # A newer smoke run must never displace a complete three-repeat session.
        # Equal-sized sessions are resolved by the sorted, timestamped directory name.
        if previous and item[0]['repeats'] < previous[0]['repeats']:
            print(f'NOTE: keeping {previous[0]["source_session"]} for {key}: '
                  f'{item[0]["source_session"]} has fewer paired repetitions')
            continue
        if previous:
            print(f'NOTE: selected {path.parent.name} for {key} '
                  f'({item[0]["repeats"]} paired repetitions)')
        valid[key] = item
    rows = [row for _, pair in sorted(valid.items()) for row in pair]
    return rows, skipped


def draw(rows, output, required_repeats):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    present_algos = [(key, title) for key, title in ALGOS.items()
                     if any(r['algorithm'] == key for r in rows)]
    width = {1: 7.2, 2: 10, 3: 13.5}[len(present_algos)]
    metrics = [
        ('throughput', 'throughput_mean', 'throughput_sd', 'Successful requests per second', 'Higher is better'),
        ('latency_p95', 'p95_ms_mean', 'p95_ms_sd', 'Mean of per-run p95 latency (ms)', 'Lower is better'),
        ('failure_rate', 'failure_pct_mean', 'failure_pct_sd', 'Failed requests (%)', 'Lower is better'),
    ]
    for slug, avg, sd, ylabel, direction in metrics:
        fig, axs = plt.subplots(1, len(present_algos), figsize=(width, 4.6), layout='constrained', sharey=True, squeeze=False)
        axs = axs[0]
        for ax, (algo, title) in zip(axs, present_algos):
            x = np.arange(3)
            for i, (impl, name) in enumerate((('python', 'Custom Python LB'), ('haproxy', 'HAProxy'))):
                selected = {(r['algorithm'], r['concurrency'], r['implementation']): r for r in rows}
                values = [selected.get((algo, c, impl), {}).get(avg) for c in LOADS]
                errors = [selected.get((algo, c, impl), {}).get(sd) for c in LOADS]
                bars_x = x + (i - .5) * .36
                valid_indexes = [j for j, v in enumerate(values) if v is not None]
                if valid_indexes:
                    ax.bar([bars_x[j] for j in valid_indexes], [values[j] for j in valid_indexes],
                           width=.34, yerr=[errors[j] or 0. for j in valid_indexes], capsize=3, label=name)
            ax.set_title(title)
            ax.set_xticks(x, [str(c) for c in LOADS])
            ax.set_xlabel('Concurrent clients')
            ax.grid(axis='y', alpha=.2)
            ax.set_axisbelow(True)
        axs[0].set_ylabel(ylabel)
        handles, labels = next(((h, l) for ax in axs for h, l in [ax.get_legend_handles_labels()] if h), ([], []))
        if handles:
            fig.legend(handles, labels, loc='lower center', bbox_to_anchor=(.5, -.11), ncol=2)
        combinations = {(r['algorithm'], r['concurrency']) for r in rows}
        if any(r['repeats'] < required_repeats for r in rows):
            status = 'PRELIMINARY: some cells have too few paired repetitions'
        elif len(combinations) < len(ALGOS) * len(LOADS):
            status = f'PARTIAL MATRIX: shown cells have >= {required_repeats} paired repetitions'
        else:
            status = f'{rows[0]["duration_s"]} s per run, >= {required_repeats} paired repetitions'
        fig.suptitle(f'Custom Python load balancer vs HAProxy — {direction}\n{status}')
        path = output / (slug + '.png')
        fig.savefig(path, dpi=160, bbox_inches='tight')
        plt.close(fig)
        print(f'Plot: {path}')

    fig, axs = plt.subplots(1, len(present_algos), figsize=(width, 4.6), layout='constrained', sharey=True, squeeze=False)
    axs = axs[0]
    selected = {(r['algorithm'], r['concurrency'], r['implementation']): r for r in rows}
    for ax, (algo, title) in zip(axs, present_algos):
        x, labels = [], []
        for concurrency in LOADS:
            for impl, short in (('python', 'Py'), ('haproxy', 'HA')):
                record = selected.get((algo, concurrency, impl))
                if record and record['backend1_pct'] is not None:
                    x.append(len(labels)); labels.append(f'{concurrency}\n{short}')
                    bottom = 0
                    for idx in (1, 2, 3):
                        value = record[f'backend{idx}_pct']
                        ax.bar(len(labels)-1, value, bottom=bottom, label=f'Backend {idx}' if len(labels)==1 else None)
                        bottom += value
        ax.set_xticks(x, labels)
        ax.set_title(title)
        ax.set_ylim(0,100)
        ax.grid(axis='y', alpha=.2)
        ax.set_axisbelow(True)
    axs[0].set_ylabel('% of successful requests')
    handles, labels = next(((h, l) for ax in axs for h, l in [ax.get_legend_handles_labels()] if h), ([], []))
    if handles:
        fig.legend(handles, labels, loc='lower center', bbox_to_anchor=(.5, -.11), ncol=2)
    fig.suptitle('Backend distribution — Python LB vs HAProxy (Py / HA)')
    path = output / 'backend_distribution.png'
    fig.savefig(path, dpi=160, bbox_inches='tight')
    plt.close(fig)
    print(f'Plot: {path}')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, default=SOURCE)
    p.add_argument('--output', type=Path, default=DEST)
    p.add_argument('--duration', type=int, default=60)
    p.add_argument('--repeats', type=int, default=3)
    p.add_argument('--allow-partial', action='store_true', help='Show preliminary pairs with fewer than required repetitions')
    args = p.parse_args()
    if args.duration < 1 or args.repeats < 1:
        p.error('duration and repeats must be positive')
    rows, skipped = collect(args.source, args.duration, args.repeats, args.allow_partial)
    if not rows:
        raise SystemExit(f'No matched comparison sessions found (skipped {skipped}). Run experiment.py for 50/200/500 and each algorithm; use --allow-partial for preliminary data.')
    args.output.mkdir(parents=True, exist_ok=True)
    csv_path = args.output / 'comparison_summary.csv'
    with csv_path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'Comparable pairs: {len(rows)//2}; skipped sessions: {skipped}. CSV: {csv_path}')
    draw(rows, args.output, args.repeats)
    missing = [(algo, c) for algo in ALGOS for c in LOADS
               if not any(r['algorithm'] == algo and r['concurrency'] == c for r in rows)]
    if missing:
        print(f'Missing experiment combinations: {missing}. Do not claim full coverage.')


if __name__ == '__main__':
    main()
