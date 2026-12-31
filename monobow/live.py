"""Run the experiment and let a browser watch each completed attempt over loopback."""

import argparse
import json
import re
import threading
import webbrowser
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .build import enrich, page
from .train import train

WAIT = """<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="1">
<body style="font:20px system-ui;background:#0b121c;color:#6de4cb;padding:8%">
MonoBow　正在求解第一轮弓弦接触…</body>""".encode()


class Stream:
    def __init__(self, out, budget, studio=False):
        self.studio = studio
        self.out = out
        self.budget = budget
        self.html = WAIT
        self.trials = []
        self.end = None
        self.error = False
        self.lock = threading.Lock()

    def capture(self, data):
        trial = deepcopy(data["trials"][-1])
        for r in trial["rows"]:
            enrich(self.out, r, data["audio_hz"], data["duration"])
        with self.lock:
            self.trials.append(trial)
            if len(self.trials) == 1:
                boot = dict(
                    data,
                    live=True,
                    budget=self.budget,
                    trials=[trial],
                    champion=1,
                    blind=[],
                )
                self.html = page(boot).encode()

    def finish(self, data):
        end = {
            k: deepcopy(data[k])
            for k in ("test", "blind", "champion", "test_passes", "blind_passes")
        }
        for r in end["test"] + end["blind"]:
            enrich(self.out, r, data["audio_hz"], data["duration"])
        html = page(dict(data, trials=self.trials, **end)).encode()
        (self.out / "MonoBow.html").write_bytes(html)
        if self.studio:
            (self.out / "MonoBow-Studio.html").write_bytes(html)
        with self.lock:
            self.end = end
            self.html = html

    def after(self, n):
        with self.lock:
            batch = self.trials[n : n + 4]
            end = self.end if n + len(batch) == len(self.trials) else None
            return dict(trials=batch, end=end, error=self.error)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        stream = self.server.stream
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return self.send_error(403)
        if self.path == "/":
            content = stream.html
            kind = "text/html"
        elif match := re.fullmatch(r"/progress/(\d{1,4})", self.path):
            content = json.dumps(
                stream.after(int(match[1])), ensure_ascii=False, separators=(",", ":")
            ).encode()
            kind = "application/json"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


def live(out, seed, attempts, port, no_browser, studio=False):
    if out.exists():
        raise FileExistsError(f"Use a new output directory: {out}")
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        stream = server.stream = Stream(out, attempts, studio)
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if not no_browser:
                webbrowser.open(url)
            data = train(out, seed=seed, attempts=attempts, progress=stream.capture)
            stream.finish(data)
            print("Replay saved. Ctrl+C stops the local viewer.", flush=True)
            thread.join()
        except KeyboardInterrupt:
            pass
        except Exception:
            stream.error = True
            raise
        finally:
            server.shutdown()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=Path("run_live"))
    p.add_argument("--attempts", type=int, default=40)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--seed", type=int, default=17)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument(
        "--studio",
        action="store_true",
        help="Also save the integrated viewer as MonoBow-Studio.html",
    )
    live(**vars(p.parse_args()))
