"""Host-side observer for the presentation launcher. Only loopback can connect."""
import csv
import json
import os
import signal
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/benchmark/evidence"
FILES = {
    "/": (Path(__file__).with_name("viewer.html"), "text/html"),
    **{"/" + name: (EVIDENCE / name, "image/png") for name in
       ("throughput.png", "latency_p95.png", "failure-timeline.png")},
}
events = []
lock = threading.Lock()


def record(line):
    with lock:
        events.append(line)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/events":
            with lock:
                body = json.dumps(events).encode()
            kind = "application/json"
        elif self.path == "/evidence":
            tables = {}
            for name in ("metrics", "routed"):
                with (EVIDENCE / f"{name}.csv").open(newline="") as stream:
                    tables[name] = list(csv.DictReader(stream))
            body = json.dumps(tables).encode()
            kind = "application/json"
        elif self.path in FILES:
            path, kind = FILES[self.path]
            body = path.read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def open_browser(url):
    if os.getenv("SSH_CONNECTION") or os.getenv("SSH_TTY"):
        return
    command = ["xdg-open", url]
    if os.geteuid() == 0:
        uid = os.getenv("SUDO_UID", "")
        if not uid.isdecimal() or int(uid) == 0:
            return
        runtime = f"/run/user/{int(uid)}"
        if not Path(runtime, "bus").is_socket():
            return
        # Use the desktop user's session environment and default browser.
        command = ["sudo", "-n", "-H", "-u", f"#{uid}", "env",
                   f"XDG_RUNTIME_DIR={runtime}", f"DBUS_SESSION_BUS_ADDRESS=unix:path={runtime}/bus",
                   "systemd-run", "--user", "--quiet", "--collect", "--", *command]
    elif not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        return
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True)
    except (OSError, subprocess.CalledProcessError):
        print("Open the printed URL in your browser.", flush=True)


def main(profile):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Open {url} · Ctrl+C closes the viewer", flush=True)
        threading.Thread(target=open_browser, args=(url,), daemon=True).start()
        with subprocess.Popen(["bash", "tools/benchmark/routed.sh", profile, "--presentation"],
                              env=dict(os.environ, SLB_VISUAL="1"), cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, start_new_session=True) as run:
            try:
                for line in run.stdout:
                    print(line, end="", flush=True)
                    line = line.strip()
                    if (line.startswith(("Measure ", "Transition ", "Trace ", "Probe ", "[", "Batch:", "Hello from ", "Stop requested:", "Restart requested:",
                                         "Healthy:", "Backend2 down:", "Recovered:"))
                            and ("/6]" in line or "[health]" in line or not line.startswith("["))):
                        record(line)
                status = run.wait()
            except (KeyboardInterrupt, SystemExit):
                if run.poll() is None:
                    os.killpg(run.pid, signal.SIGINT)
                run.wait()
                raise
        record("RESULT: " + ("PASS" if status == 0 else f"FAIL (exit {status}); see terminal diagnostic"))
        if sys.stdin.isatty():
            try:
                input("Run finished. Press Enter to close the viewer. ")
            except (EOFError, KeyboardInterrupt):
                pass
        return status


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    sys.exit(main(sys.argv[1]))
