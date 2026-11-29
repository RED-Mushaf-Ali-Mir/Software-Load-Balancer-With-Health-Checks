"""Readable, fully offline dashboard for the CN load-balancer experiments.

Usage from repository root:
  python3 tools/benchmark/graphs_v2.py
"""
import json
from collections import Counter
from html import escape
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'results/benchmarks/experiments'
OUTPUT = ROOT / 'results/benchmarks/reports/dashboard_v2.html'

NAMES = {'rr': 'Round Robin', 'leastconn': 'Least Connections',
         'iphash': 'IP Hash / Source Hash'}
BACKENDS = ['Hello from backend1', 'Hello from backend2', 'Hello from backend3']


def average(rows, key):
    values = [float(row[key]) for row in rows if row.get(key) is not None]
    return mean(values) if values else None


def number(value, suffix=''):
    return 'N/A' if value is None else f'{value:,.2f}{suffix}'


def analyze(path):
    runs = json.loads(path.read_text(encoding='utf-8'))
    if not runs:
        return None
    first = runs[0]
    fingerprint = (first['algorithm'], first['concurrency'], first['target_duration_s'])
    if any((r['algorithm'], r['concurrency'], r['target_duration_s']) != fingerprint for r in runs):
        raise ValueError(f'Mixed experiment configurations: {path}')
    result = {'id': path.parent.name, 'algo': first['algorithm'],
              'concurrency': first['concurrency'], 'duration': first['target_duration_s'],
              'implementations': {}}
    for impl in ('python', 'haproxy'):
        selected = [row for row in runs if row['implementation'] == impl]
        if not selected:
            continue
        dist = Counter()
        for row in selected:
            dist.update(row.get('distribution', {}))
        throughput = [float(row['throughput']) for row in selected]
        total_success = sum(int(row['successful']) for row in selected)
        result['implementations'][impl] = {
            'runs': len(selected), 'rps': mean(throughput),
            'sd': stdev(throughput) if len(throughput) > 1 else None,
            'p50': average(selected, 'p50_ms'),
            'p95': average(selected, 'p95_ms'),
            'p99': average(selected, 'p99_ms'),
            'failed': sum(int(row['failed']) for row in selected),
            'success': total_success, 'distribution': dist,
        }
    return result


def throughput_chart(stats):
    maximum = max((s['rps'] for s in stats.values()), default=0)
    ticks = f'<div class="ticks"><span>0</span><span>{number(maximum / 2)}</span><span>{number(maximum)} req/s</span></div>'
    rows = []
    for impl in ('python', 'haproxy'):
        if impl not in stats:
            continue
        rps = stats[impl]['rps']
        width = (rps / maximum * 100) if maximum else 0
        rows.append(f'<div class="bar-row"><span class="row-name">{impl_label(impl)}</span>'
                    f'<div class="bar-track"><div class="bar-fill {impl}" style="width:{width:.2f}%"></div></div>'
                    f'<strong class="bar-value">{number(rps)} req/s</strong></div>')
    return '<div class="chart">' + ''.join(rows) + ticks + '</div>'


def impl_label(name):
    return 'Python LB' if name == 'python' else 'HAProxy'


def latency_table(stats):
    header = '<tr><th>Latency metric</th><th>Python LB</th><th>HAProxy</th></tr>'
    rows = []
    for key, label in (('p50', 'p50 · median'), ('p95', 'p95 · slowest 5% threshold'),
                       ('p99', 'p99 · slowest 1% threshold')):
        left = number(stats.get('python', {}).get(key), ' ms')
        right = number(stats.get('haproxy', {}).get(key), ' ms')
        rows.append(f'<tr><td>{label}</td><td>{left}</td><td>{right}</td></tr>')
    return f'<table class="latency">{header}{"".join(rows)}</table>'


def distribution_chart(stats):
    elements = []
    for impl in ('python', 'haproxy'):
        if impl not in stats:
            continue
        row = stats[impl]
        dist = row['distribution']
        total = sum(dist.values())
        segments = []
        labels = []
        for index, name in enumerate(BACKENDS, start=1):
            count = dist[name]
            pct = count / total * 100 if total else 0
            segments.append(f'<div class="segment b{index}" style="width:{pct:.3f}%" '
                            f'title="Backend {index}: {count:,} ({pct:.1f}%)"></div>')
            labels.append(f'<span><i class="key b{index}"></i>B{index}: {pct:.1f}% <em>({count:,})</em></span>')
        warning = ('<div class="warning">Backend count differs from successful requests.</div>'
                   if total != row['success'] else '')
        elements.append(f'<div class="dist-row"><strong>{impl_label(impl)}</strong>'
                        f'<div class="dist-bar">{"".join(segments)}</div>'
                        f'<div class="legend">{"".join(labels)}</div>{warning}</div>')
    return ''.join(elements)


def session_card(item):
    stats = item['implementations']
    python = stats.get('python')
    haproxy = stats.get('haproxy')
    if python and haproxy and python['rps']:
        diff = (haproxy['rps'] / python['rps'] - 1) * 100
        comparison = f'HAProxy vs Python: {diff:+.2f}% throughput (descriptive; not a significance test)'
    else:
        comparison = 'Comparison unavailable'
    meta = (f"{item['concurrency']} concurrent clients · {item['duration']}s per run · "
            f"Session {escape(item['id'])}")
    run_counts = ' / '.join(f'{impl_label(n)}: {s["runs"]} runs, {s["failed"]} failures'
                            for n, s in stats.items())
    return f'''<section class="card">
        <div class="card-header"><h2>{escape(NAMES.get(item['algo'], item['algo']))}</h2>
        <div class="subtitle">{meta}</div></div>
        <h3>Throughput <small>Higher is better · same scale for both bars</small></h3>
        {throughput_chart(stats)}
        <div class="note">{escape(comparison)}</div>
        <h3>Response time <small>Lower is better · average of per-run percentiles</small></h3>
        {latency_table(stats)}
        <h3>Backend distribution <small>Percentage of successful requests</small></h3>
        {distribution_chart(stats)}
        <div class="footer-meta">{escape(run_counts)}</div>
        </section>'''


CSS = '''
:root{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#152539;background:#f4f6fb;font-size:16px}
*{box-sizing:border-box}body{margin:0 auto;padding:28px 20px 70px;max-width:1080px}
h1{font-size:1.85rem;line-height:1.3;margin:0 0 8px}h2{font-size:1.45rem;margin:0 0 7px}
h3{font-size:1.08rem;margin:27px 0 15px}h3 small{font-size:.85rem;font-weight:400;color:#536479;margin-left:7px}
.subhead,.subtitle{color:#536479;line-height:1.55}.subhead{margin:0 0 24px}.subtitle{font-size:.91rem}
.card{border:1px solid #d8e0e9;background:white;border-radius:16px;padding:28px 30px 26px;margin:22px 0;box-shadow:0 2px 14px #15253909}
.card-header{border-bottom:1px solid #e8edf3;padding-bottom:15px}
.chart{padding:5px 0 0}.bar-row{display:grid;grid-template-columns:106px 1fr 154px;align-items:center;gap:16px;margin:15px 0}
.row-name{font-weight:650}.bar-track{height:30px;background:#edf2f7;border-radius:6px;overflow:hidden}
.bar-fill{height:100%;border-radius:6px}.python{background:#2457b2}.haproxy{background:#178464}
.bar-value{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;font-size:.97rem}
.ticks{display:flex;justify-content:space-between;margin-left:122px;margin-right:154px;border-top:1px solid #95a4b6;color:#536479;font-size:.8rem;padding-top:7px}
.note{background:#f2f6fc;color:#283f5a;padding:10px 13px;border-radius:8px;margin-top:19px;font-size:.9rem}
.latency{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.latency th,.latency td{border-bottom:1px solid #e6ecf2;padding:13px 9px;text-align:right}
.latency th:first-child,.latency td:first-child{text-align:left}.latency th{color:#465b72;background:#f7f9fc}
.dist-row{margin:15px 0 22px}.dist-row>strong{display:block;margin-bottom:9px}
.dist-bar{height:25px;display:flex;overflow:hidden;background:#edf2f7;border-radius:6px}
.segment{height:100%}.b1{background:#2463b5}.b2{background:#d79312}.b3{background:#8b55bb}
.legend{display:flex;gap:20px;flex-wrap:wrap;margin-top:10px;font-size:.89rem}
.legend span{display:inline-flex;align-items:center;gap:6px}.legend em{font-style:normal;color:#536479}
.key{width:11px;height:11px;display:inline-block;border-radius:2px}
.warning{color:#a23e10;margin-top:8px}.footer-meta{border-top:1px solid #e8edf3;padding-top:12px;color:#536479;font-size:.87rem}
.caution{background:#fffbeb;border:1px solid #f2db9b;border-radius:10px;padding:15px;margin:25px 0;font-size:.91rem;line-height:1.6}
@media(max-width:650px){body{padding:18px 12px}.card{padding:18px 14px}.bar-row{grid-template-columns:78px minmax(0,1fr);gap:8px}
.bar-value{grid-column:2;text-align:left;margin-top:-5px}.ticks{margin-left:86px;margin-right:0}h3 small{display:block;margin:5px 0 0}
.legend{gap:10px}.latency th,.latency td{padding:12px 4px;font-size:.82rem}}
'''


def main():
    paths = sorted(SOURCE.glob('*/results.json'))
    data = [item for p in paths if (item := analyze(p)) is not None]
    if not data:
        raise SystemExit(f'No nonempty experiment results found in {SOURCE}')
    cards = '\n'.join(session_card(item) for item in data)
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>CN | Load Balancer Performance</title><style>{CSS}</style></head><body>'
            f'<h1>Load Balancer Performance</h1>'
            f'<p class="subhead">Python load balancer vs HAProxy · Repeatable experiments · '
            f'{len(data)} session(s)</p>'
            f'<div class="caution"><strong>How to read this:</strong> Each experiment uses its own throughput '
            f'scale; compare the two implementations within the same card. '
            f'Comparing algorithms directly requires accounting for their different backend traffic distributions. '
            f'All latency percentiles are averages of per-run percentiles, not pooled percentiles.</div>'
            f'{cards}</body></html>')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(html, encoding='utf-8')
    print(f'Dashboard saved: {OUTPUT}')
    print(f'Experiment sessions: {len(data)}')


if __name__ == '__main__':
    main()
