
import json
from pathlib import Path
from statistics import mean, stdev

# Read our Round Robin experiment
path = Path(
    "results/benchmarks/experiments/"
    "20261129_030520_ace870/results.json"
)

data = json.loads(path.read_text())

# Separate throughput values by implementation
python_rates = []
haproxy_rates = []

for run in data:
    if run["implementation"] == "python":
        python_rates.append(run["throughput"])

    elif run["implementation"] == "haproxy":
        haproxy_rates.append(run["throughput"])

# Calculate averages
python_avg = mean(python_rates)
haproxy_avg = mean(haproxy_rates)

print("\nROUND ROBIN BENCHMARK SUMMARY")
print("-" * 35)
print(f"Python LB : {python_avg:.2f} req/s")
print(f"HAProxy   : {haproxy_avg:.2f} req/s")
# Calculate performance consistency
python_sd = stdev(python_rates)
haproxy_sd = stdev(haproxy_rates)

print("\nPERFORMANCE CONSISTENCY")
print("-" * 35)
print(f"Python SD  : {python_sd:.2f} req/s")
print(f"HAProxy SD : {haproxy_sd:.2f} req/s")