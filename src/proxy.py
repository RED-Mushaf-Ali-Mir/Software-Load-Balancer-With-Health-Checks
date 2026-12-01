# ═════════════════════════ imports ═════════════════════════
import asyncio                     # UNCHANGED
from dataclasses import dataclass  # UNCHANGED
import argparse                    # UNCHANGED
import os
import sys
VISUAL = os.getenv("SLB_VISUAL") == "1"
import zlib                        # UNCHANGED
import time                        # NEW (D2): time.monotonic() to time each request
from datetime import datetime      # UNCHANGED
import yaml                        # UNCHANGED

# NEW (K1): limits and header names for keep-alive handling
MAX_BODY = 10 * 1024 * 1024                                        # refuse bodies over 10 MB
HOP_BY_HOP = {b"connection", b"keep-alive", b"proxy-connection"}  # per-connection headers, never forwarded

# CHANGED: removed LISTEN_PORT = 8080 (unused; the port comes from config.yaml)


# ═════════════════════════ Backend ═════════════════════════
#Weakness: it spreads request counts, not work. If backend3 is five times slower, it still gets a third of the requests and its queue grows while backend1 sits idle. You'll measure this, and it's why least-connections exists.
@dataclass
class Backend:
    host: str                      # UNCHANGED
    port: int                      # UNCHANGED
    healthy: bool = True           # UNCHANGED
    active: int = 0                # UNCHANGED
    total: int = 0                 # UNCHANGED
    ewma_ms: float | None = None   # NEW (D2): smoothed response time; None = not measured yet
    weight: int = 1                # NEW (D2): share of traffic, 1..max_weight
    current: int = 0               # NEW (D2): running score for smooth weighted round robin

    @property
    def name(self):                # UNCHANGED
        return f"{self.host}:{self.port}"

    # NEW (D2): fold one latency sample into the EWMA
    #   ewma = alpha * sample + (1 - alpha) * ewma
    def observe(self, ms, alpha):
        if self.ewma_ms is None:
            self.ewma_ms = ms                      # first sample: take it as-is
        else:
            self.ewma_ms = alpha * ms + (1 - alpha) * self.ewma_ms


# ═════════════════════════ algorithms ═════════════════════════
class RoundRobin:                  # UNCHANGED (whole class)
    def __init__ (self , backends):
        self.backends = backends
        self.index = 0
    def pick(self , client_ip = None):
        n = len(self.backends)
        for _ in range(n):
            b = self.backends[self.index % n]
            self.index += 1
            if b.healthy:
                return b
        return None

class LeastConnections:            # UNCHANGED (whole class)
    def __init__ (self , backends):
        self.backends = backends
    def pick(self , client_ip = None):
        healthy = [b for b in self.backends if b.healthy]
        if not healthy:
            return None
        return min(healthy , key=lambda b:(b.active , b.total))

class IPHash:                      # UNCHANGED (whole class)
    def __init__ (self , backends):
        self.backends = backends
    def pick (self , client_ip = None):
        n = len(self.backends)
        start = zlib.crc32(client_ip.encode()) % n
        for i in range(n):
            b = self.backends[(start + i) % n]
            if b.healthy:
                return b
        return None


# NEW (D2): whole class. Weights follow measured latency.
class DynamicWeighted:
    def __init__(self, backends, max_weight=10):
        self.backends = backends
        self.max_weight = max_weight
        for b in backends:
            b.weight = max_weight                  # start equal until we have data

    # Called every update_interval_s by weight_updater().
    # Fastest backend gets max_weight; others get it in proportion; never below 1.
    def update_weights(self):
        samples = [b.ewma_ms for b in self.backends
                   if b.healthy and b.ewma_ms is not None]
        if not samples:
            return
        fastest = max(min(samples), 0.1)           # 0.1 guards against divide-by-zero
        for b in self.backends:
            if b.ewma_ms is None:
                b.weight = self.max_weight         # never measured: give it a chance
            else:
                ratio = fastest / max(b.ewma_ms, 0.1)
                b.weight = max(1, round(self.max_weight * ratio))  # floor 1 = no starvation

    # Smooth weighted round robin (nginx's method):
    # everyone adds its weight to current, highest current wins, winner subtracts total.
    def pick(self, client_ip=None):
        healthy = [b for b in self.backends if b.healthy]
        if not healthy:
            return None
        total = sum(b.weight for b in healthy)
        for b in healthy:
            b.current += b.weight
        best = max(healthy, key=lambda b: b.current)
        best.current -= total
        return best


ALGOS = {
    "roundrobin": RoundRobin,      # UNCHANGED
    "leastconn": LeastConnections, # UNCHANGED
    "iphash": IPHash,              # UNCHANGED
    "dynamic": DynamicWeighted,    # NEW (D2): enables --algo dynamic
}


# ═════════════════════════ errors ═════════════════════════
async def send_error(writer, status, message):   # UNCHANGED (whole function)
    body = (message + "\n").encode()
    writer.write(
        f"HTTP/1.1 {status}\r\n".encode()
        + b"Content-Length: " + str(len(body)).encode() + b"\r\n"
        b"Connection: close\r\n\r\n" + body
    )
    await writer.drain()


# ═════════════════════════ health checks ═════════════════════════
async def check_once(backend, timeout):          # UNCHANGED (whole function)
    """Return True if backend answers GET /health with status 200."""
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(backend.host, backend.port), timeout)
        writer.write(
            b"GET /health HTTP/1.1\r\n"
            b"Host: lb\r\n"
            b"Connection: close\r\n\r\n")
        await writer.drain()
        status_line = await asyncio.wait_for(reader.readline(), timeout)
        return b" 200 " in status_line
    except (OSError, asyncio.TimeoutError):
        return False
    finally:
        if writer:
            writer.close()

def ts():                                        # UNCHANGED
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]

def report_health(message):
    print(message)
    if VISUAL:
        print(message, file=sys.stderr, flush=True)


async def watch(backend, interval, fail_threshold, timeout):   # UNCHANGED (whole function)
    fails = 0
    while True:
        ok = await check_once(backend, timeout)
        if VISUAL:
            print(f"Probe proxy GET /health {backend.name} {'OK' if ok else 'failed'}", file=sys.stderr, flush=True)
        if ok:
            fails = 0
            if not backend.healthy:
                backend.healthy = True
                report_health(f"[{ts()}] [health] {backend.name} is UP")
        else:
            fails += 1
            if fails >= fail_threshold and backend.healthy:
                backend.healthy = False
                report_health(f"[{ts()}] [health] {backend.name} is DOWN ({fails} failures)")
        await asyncio.sleep(interval)


# NEW (D2): background task, recompute weights every interval and log them
async def weight_updater(balancer, interval):
    while True:
        await asyncio.sleep(interval)
        balancer.update_weights()
        parts = []
        for b in balancer.backends:
            e = "n/a" if b.ewma_ms is None else f"{b.ewma_ms:.1f}ms"
            down = "" if b.healthy else " DOWN"
            parts.append(f"{b.port} w={b.weight} ewma={e}{down}")
        print(f"[{ts()}] [weights] " + " | ".join(parts))


# ═════════════════════════ HTTP helpers (all NEW, K1) ═════════════════════════

# NEW (K1): split header block into lines + {lowercase-name: value}
def parse_request_head(head):
    lines = head[:-4].split(b"\r\n")             # [:-4] drops the final \r\n\r\n
    headers = {}
    for line in lines[1:]:                       # lines[0] is "GET / HTTP/1.1"
        name, sep, value = line.partition(b":")
        if sep:
            headers[name.strip().lower()] = value.strip()
    return lines, headers

# NEW (K1): HTTP rule. 1.1 keeps open unless "close"; 1.0 closes unless "keep-alive"
def wants_keep_alive(request_line, headers):
    version = request_line.rsplit(b" ", 1)[-1]
    conn = headers.get(b"connection", b"").lower()
    if version == b"HTTP/1.1":
        return conn != b"close"
    return conn == b"keep-alive"

# NEW (K1): copy the request for the backend, forcing Connection: close
# so the backend closes after replying and "read until closed" = end of reply
def build_upstream_request(lines, body):
    out = [lines[0]]
    for line in lines[1:]:
        name = line.partition(b":")[0].strip().lower()
        if line and name not in HOP_BY_HOP:
            out.append(line)
    out.append(b"Connection: close")
    return b"\r\n".join(out) + b"\r\n\r\n" + body

def complete_chunks(body):
    """Check chunk boundaries before reusing the downstream connection."""
    offset = 0
    while True:
        end = body.find(b"\r\n", offset)
        if end < 0:
            return False
        size_text = body[offset:end].partition(b";")[0]
        if not size_text or any(ch not in b"0123456789ABCDEFabcdef" for ch in size_text):
            return False
        size = int(size_text, 16)
        offset = end + 2
        if size == 0:
            trailers = body[offset:].split(b"\r\n")
            return trailers[-2:] == [b"", b""] and all(b":" in field for field in trailers[:-2])
        if size > len(body) - offset or body[offset + size:offset + size + 2] != b"\r\n":
            return False
        offset += size + 2


# NEW (K1): fix the backend's reply for a keep-alive client:
# replace its Connection header, and add Content-Length if missing
def rewrite_response(raw, keep_alive, method=b"GET"):
    head, sep, body = raw.partition(b"\r\n\r\n")
    if not sep:
        return None                              # empty or broken reply → caller sends 502
    lines = head.split(b"\r\n")
    out = [lines[0]]
    status_parts = lines[0].split()
    if len(status_parts) < 2 or not status_parts[1].isdigit():
        return None
    bodyless = method == b"HEAD" or status_parts[1] in (b"204", b"304")
    has_length = has_chunked = False
    for line in lines[1:]:
        name = line.partition(b":")[0].strip().lower()
        if name in HOP_BY_HOP:
            continue
        if name == b"content-length":
            value = line.partition(b":")[2].strip()
            if not value.isdigit() or (not bodyless and (value.lstrip(b"0") or b"0") != str(len(body)).encode()):
                return None
            has_length = True
        if name == b"transfer-encoding":
            if line.partition(b":")[2].strip().lower().split(b",")[-1].strip() != b"chunked":
                return None
            has_chunked = True
        out.append(line)
    if (has_length and has_chunked) or (bodyless and body):
        return None
    if has_chunked and not bodyless and not complete_chunks(body):
        return None
    if not bodyless and not has_length and not has_chunked:
        out.append(b"Content-Length: " + str(len(body)).encode())
    out.append(b"Connection: keep-alive" if keep_alive else b"Connection: close")
    return b"\r\n".join(out) + b"\r\n\r\n" + body

# NEW (K1): connect, send, collect the whole reply.
# This is your old connect + relay code moved into its own function. It keeps
# your teammate's per-step upstream timeout (connect, drain, each read).
async def forward(backend, request, timeout):
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(backend.host, backend.port), timeout)
    try:
        writer.write(request)
        await asyncio.wait_for(writer.drain(), timeout)
        chunks = []
        while True:
            chunk = await asyncio.wait_for(reader.read(65536), timeout)
            if not chunk:
                break                            # backend closed → reply complete
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        writer.close()


# ═════════════════════════ client handler ═════════════════════════
# CHANGED: was make_handler(balancer, upstream_timeout=10.0) handling ONE request.
# Now takes an opts dict and loops over many requests per connection (K1),
# timing each one for the dynamic weights (D2).
def make_handler(balancer, opts):
    async def handle_client(client_reader, client_writer):
        client_ip = client_writer.get_extra_info("peername")[0]   # UNCHANGED idea
        served = 0                                                # NEW (K1): requests on this connection
        try:
            while True:                                           # NEW (K1): the keep-alive loop
                # 1. NEW (K1): wait for the next request; drop idle clients
                try:
                    head = await asyncio.wait_for(
                        client_reader.readuntil(b"\r\n\r\n"), opts["idle_timeout"])
                except (asyncio.IncompleteReadError, asyncio.TimeoutError):
                    break                                         # client closed or idle too long

                lines, headers = parse_request_head(head)

                # 2. NEW (K1): request body via Content-Length
                if b"chunked" in headers.get(b"transfer-encoding", b"").lower():
                    await send_error(client_writer, "501 Not Implemented",
                                     "Chunked request bodies not supported")
                    break
                try:
                    length = int(headers.get(b"content-length", b"0"))
                except ValueError:
                    await send_error(client_writer, "400 Bad Request", "Bad Content-Length")
                    break
                if length < 0 or length > MAX_BODY:
                    await send_error(client_writer, "413 Payload Too Large", "Body too large")
                    break
                body = bytearray()
                while len(body) < length:
                    try:
                        chunk = await asyncio.wait_for(
                            client_reader.read(min(65536, length - len(body))), opts["idle_timeout"])
                    except asyncio.TimeoutError:
                        await send_error(client_writer, "408 Request Timeout", "Request body timed out")
                        return
                    if not chunk:
                        return
                    body.extend(chunk)
                keep_alive = wants_keep_alive(lines[0], headers)

                # 3. UNCHANGED logic: pick, 503 if nobody healthy
                backend = balancer.pick(client_ip)
                if backend is None:
                    await send_error(client_writer, "503 Service Unavailable",
                                     "No healthy backends")
                    break

                # 4. CHANGED: forward via forward(), and time it (NEW, D2)
                if VISUAL:
                    rid = headers.get(b"x-slb-request", b"")
                    if rid.isdigit() and len(rid) <= 3:
                        print(f"Trace {rid.decode()} proxy chose {backend.name}", file=sys.stderr, flush=True)
                backend.active += 1                               # UNCHANGED
                backend.total += 1                                # UNCHANGED
                start = time.monotonic()                          # NEW (D2)
                try:
                    raw = await forward(backend, build_upstream_request(lines, body),
                                        opts["upstream_timeout"])
                except asyncio.TimeoutError:                      # UNCHANGED idea: 504; must come BEFORE OSError
                    await send_error(client_writer, "504 Gateway Timeout", "Backend timed out")
                    break
                except OSError:                                   # UNCHANGED idea: 502
                    await send_error(client_writer, "502 Bad Gateway",
                                     f"Backend {backend.name} unreachable")
                    break
                finally:
                    backend.active -= 1                           # UNCHANGED (moved here, runs per request)
                backend.observe((time.monotonic() - start) * 1000, opts["alpha"])   # NEW (D2)

                # 5. NEW (K1): rewrite headers and send the reply
                response = rewrite_response(raw, keep_alive, lines[0].split(b" ", 1)[0])
                if response is None:
                    await send_error(client_writer, "502 Bad Gateway",
                                     f"Bad reply from {backend.name}")
                    break
                client_writer.write(response)
                await client_writer.drain()
                served += 1
                if not opts["quiet"]:                             # CHANGED: print only without --quiet
                    print(f"Served {client_ip} via backend {backend.port} (req {served} on this conn)")

                if not keep_alive:                                # NEW (K1)
                    break
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionResetError):
            pass                                                  # CHANGED: added 2 more error types
        finally:
            client_writer.close()                                 # UNCHANGED

    return handle_client


# ═════════════════════════ startup ═════════════════════════
def parse_args():
    p = argparse.ArgumentParser(description="Software load balancer")            # UNCHANGED
    p.add_argument("--algo", choices=ALGOS.keys(), default="roundrobin")         # UNCHANGED
    p.add_argument("--config", default="config.yaml")                            # UNCHANGED
    p.add_argument("--quiet", action="store_true",
                   help="no per-request logs (use for benchmarks)")              # NEW
    return p.parse_args()

async def main():
    args = parse_args()                                          # UNCHANGED
    with open(args.config) as f:                                 # UNCHANGED
        cfg = yaml.safe_load(f)

    backends = [Backend(b["host"], b["port"]) for b in cfg["backends"]]   # UNCHANGED
    dyn = cfg.get("dynamic", {})                                 # NEW (D2): optional config section

    # CHANGED: dynamic needs max_weight; the others are built as before
    if args.algo == "dynamic":
        balancer = DynamicWeighted(backends, dyn.get("max_weight", 10))
    else:
        balancer = ALGOS[args.algo](backends)

    # NEW: settings bundle passed to the handler
    opts = {
        "alpha": dyn.get("alpha", 0.3),                              # D2
        "upstream_timeout": cfg.get("upstream_timeout_s", 10.0),     # your teammate's key, same as before
        "idle_timeout": cfg.get("client_idle_timeout_s", 5),         # K1
        "quiet": args.quiet,
    }

    health = cfg["health"]                                       # UNCHANGED
    tasks = [   # CHANGED: renamed from watchers (now holds weight task too); keeps refs so tasks aren't garbage collected
        asyncio.create_task(
            watch(b, health["interval_s"], health["fail_threshold"], health.get("timeout_s", 1.0))
        )
        for b in backends
    ]
    if args.algo == "dynamic":                                   # NEW (D2): start weight task
        tasks.append(asyncio.create_task(
            weight_updater(balancer, dyn.get("update_interval_s", 2))))

    host, port = cfg["listen"]["host"], cfg["listen"]["port"]    # UNCHANGED
    server = await asyncio.start_server(make_handler(balancer, opts), host, port)   # CHANGED: passes opts
    print(f"LB on {host}:{port}, algo={args.algo}, backends={[b.name for b in backends]}")   # UNCHANGED

    async with server:                                           # UNCHANGED
        await server.serve_forever()


if __name__ == "__main__":                                       # UNCHANGED
    asyncio.run(main())
