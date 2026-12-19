"""Tiny local HTTP server: static front end + JSON API. Binds to localhost only."""
from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .graph import KnowledgeGraph

STATIC = (Path(__file__).parent / "static").resolve()
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}
mimetypes.add_type("text/javascript", ".js")


def make_handler(graph: KnowledgeGraph):
    class Handler(BaseHTTPRequestHandler):
        server_version = "kgraph/1.0"

        # -- plumbing ---------------------------------------------------------
        def log_message(self, fmt, *args):  # quiet by default
            if getattr(self.server, "verbose", False):
                super().log_message(fmt, *args)

        def _host_ok(self) -> bool:
            """Reject foreign Host headers (DNS-rebinding protection for a local server)."""
            h = self.headers.get("Host") or ""
            if h.startswith("["):
                host = h[: h.find("]") + 1]
            else:
                host = h.rsplit(":", 1)[0] if ":" in h else h
            return host in ALLOWED_HOSTS

        def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj, status: int = 200):
            self._send(status, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(),
                       "application/json; charset=utf-8")

        def _static(self, rel: str):
            target = (STATIC / rel).resolve()
            if not target.is_file() or STATIC not in target.parents:
                return self._json({"error": "not found"}, 404)
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype, cache="no-cache")

        # -- routes -----------------------------------------------------------
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "forbidden host"}, 403)
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path in ("/", "/index.html"):
                    return self._static("index.html")
                if url.path.startswith("/static/"):
                    return self._static(url.path[len("/static/"):])
                if url.path == "/api/graph":
                    return self._json(graph.graph())
                if url.path == "/api/search":
                    text = (q.get("q") or [""])[0][:300]
                    limit = max(1, min(100, int((q.get("limit") or ["25"])[0])))
                    return self._json(graph.search(text, limit))
                if url.path == "/api/note":
                    note = graph.note((q.get("id") or [""])[0])
                    return self._json(note, 200) if note else self._json({"error": "unknown note"}, 404)
                if url.path == "/api/health":
                    return self._json({"ok": True})
            except ValueError:
                return self._json({"error": "bad request"}, 400)
            except Exception as exc:  # never kill the server on a bad note
                return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            self._json({"error": "not found"}, 404)

        def do_POST(self):
            if not self._host_ok():
                return self._json({"error": "forbidden host"}, 403)
            if urlparse(self.path).path == "/api/reindex":
                graph.refresh(force=True)
                return self._json({"ok": True, "stats": graph.graph()["stats"]})
            self._json({"error": "not found"}, 404)

    return Handler


def serve(root: str, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False, verbose: bool = False):
    graph = KnowledgeGraph(root)
    httpd = ThreadingHTTPServer((host, port), make_handler(graph))
    httpd.verbose = verbose
    url = f"http://{host}:{httpd.server_address[1]}/"
    s = graph.graph()["stats"]
    print(f"kgraph: {s['notes']} notes, {s['links']} links, {s['mentions']} unlinked mentions, "
          f"{s['similar']} similarity edges")
    print(f"serving {graph.root} at {url}  (Ctrl+C to stop)")
    if open_browser:
        import webbrowser
        threading.Timer(0.4, webbrowser.open, args=(url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()
