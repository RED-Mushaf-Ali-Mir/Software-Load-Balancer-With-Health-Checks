#!/usr/bin/env bash
# Fast local regression checks. Does not change Git state or start/stop containers.
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo"
mode=${1:---offline}
if [[ "$mode" != --offline && "$mode" != --live ]]; then
  echo 'Usage: bash scripts/check_local.sh [--offline|--live]' >&2
  exit 2
fi
printf '\n=== Branch and working tree (read-only) ===\n'
git status --short | head -60 || true
if [[ $(git branch --show-current) == main ]]; then
  echo 'WARNING: you are on main; do not commit benchmarking work there.' >&2
fi
printf '\n=== Required files ===\n'
for file in backends/nginx/app.py backends/nginx/default.conf.template backends/nginx/dockerfile \
  backends/haproxy/haproxy.cfg backends/haproxy/leastconn.cfg backends/haproxy/source.cfg \
  tools/benchmark/experiment.py tools/benchmark/failure.py tools/benchmark/failure_report.py \
  tools/benchmark/plot_compare.py; do
  if [[ ! -f "$file" ]]; then echo "MISSING $file" >&2; exit 1; fi
done
printf '\n=== Python source compilation ===\n'
python3 - <<'PY'
from pathlib import Path
files = [*Path('src').rglob('*.py'), *Path('tools').rglob('*.py'), *Path('backends').rglob('*.py')]
for path in files:
    compile(path.read_bytes(), str(path), 'exec')
print(f'PASS: {len(files)} Python files compiled')
PY
printf '\n=== Shell syntax ===\n'
while IFS= read -r -d '' file; do bash -n "$file"; done \
  < <(find network scripts tools -name '*.sh' -type f -print0)
printf 'PASS: shell syntax\n'
printf '\n=== Unit tests ===\n'
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/benchmark/tests -v
if command -v node >/dev/null; then
  node tools/benchmark/tests/viewer_health.cjs
  echo "PASS: viewer maps health transitions for all three backends"
else
  echo "SKIP: viewer health test requires Node.js"
fi
printf '\n=== HAProxy configs ===\n'
if command -v haproxy >/dev/null 2>&1; then
  for file in backends/haproxy/*.cfg; do haproxy -c -f "$file"; done
else
  if [[ "$mode" == --live ]]; then echo 'FAIL: HAProxy not installed' >&2; exit 1; fi
  echo 'SKIP: HAProxy executable unavailable (run --live on Ubuntu)'
fi
if [[ "$mode" == --live ]]; then
  printf '\n=== Published backend contract ===\n'
  python3 tools/benchmark/verify_backends.py
else
  echo 'SKIP: live backends not checked (use --live with three running backends)'
fi
printf '\nPASS: all available checks succeeded (%s)\n' "$mode"
