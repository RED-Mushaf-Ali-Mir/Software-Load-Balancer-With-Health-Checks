"""Check identity, latency, health, close header and EOF on the three published ports."""
import argparse
import asyncio
import time
from statistics import median

from failure import NAMES, get


async def verify(ports):
    for port, name, delay in zip(ports, NAMES, (0, .1, .5)):
        timings = {}
        for path, body in (("/", "Hello from " + name), ("/health", "OK")):
            times = []
            for _ in range(3):
                start = time.monotonic()
                response = await asyncio.wait_for(get(port, path, keepalive=True), 3)
                if response != (200, body, True):
                    raise RuntimeError(f"{port}{path} returned {response}")
                times.append(time.monotonic() - start)
            timings[path] = median(times)
        if timings["/health"] >= .075 or not delay-.025 <= timings["/"] <= delay+.075:
            raise RuntimeError(f"Unexpected unloaded timing at {port}: {timings}")
        print(f"{port} {name} GET {timings['/']:.3f}s health {timings['/health']:.3f}s, close + EOF")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ports", type=int, nargs=3, default=[9001,9002,9003])
    asyncio.run(verify(parser.parse_args().ports))
