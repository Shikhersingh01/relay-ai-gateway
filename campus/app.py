"""Local-only Relay HTTP entry point."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit
import webbrowser

from gateway import Gateway, MAX_BUDGET, DEFAULT_MS, USD_PER_CREDIT
from models import ROOT

WEB = ROOT / "web"
PUBLIC = {"/": (WEB / "index.html", "text/html"), "/app.js": (WEB / "app.js", "text/javascript"),
          "/style.css": (WEB / "style.css", "text/css"),
          "/api/benchmark": (ROOT / "results" / "benchmark.json", "application/json")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep request URLs and user input out of console logs.

    def respond(self, data, kind="application/json", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            allowed.update(("127.0.0.1", "localhost"))
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in allowed or (origin and origin not in
                                                        {f"http://{h}" for h in allowed}):
            self.respond({"error": "Local requests only."}, status=403)
            return False
        return True

    def do_GET(self):
        if not self.local():
            return
        path = urlsplit(self.path).path
        g = self.server.gateway
        if path == "/api/info":
            self.respond(dict(forecasts=g.forecasts, budget=MAX_BUDGET, target_ms=DEFAULT_MS,
                              usd_per_credit=USD_PER_CREDIT, swift=g.models.swift.size,
                              atlas=g.models.atlas.size))
        elif path == "/api/traces":
            self.respond(g.traces())
        elif path in PUBLIC and PUBLIC[path][0].is_file():
            file, mime = PUBLIC[path]
            self.respond(file.read_bytes(), mime)
        else:
            self.respond({"error": "Resource unavailable."}, status=404)

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/api/route", "/api/cache/clear"):
            return self.respond({"error": "Unknown endpoint."}, status=404)
        if self.headers.get_content_type() != "application/json":
            return self.respond({"error": "Use application/json."}, status=415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 8192:
                return self.respond({"error": "Expected a JSON body up to 8192 bytes."}, status=413)
            payload = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/cache/clear":
                self.server.gateway.clear_cache()
                return self.respond({"cleared": True})
            if "text" not in payload or set(payload) - {"text","budget","latency_ms","strategy","cache"}:
                raise ValueError("Provide text and supported policy parameters.")
            self.respond(self.server.gateway.route(**payload))
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            self.respond({"error": "Malformed JSON."}, status=400)
        except ValueError as exc:
            self.respond({"error": str(exc)}, status=400)


def make_server(port, gateway=None):
    engine = gateway or Gateway()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.gateway = engine
    return server


def main():
    parser = argparse.ArgumentParser(description="Start Relay on loopback.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the dashboard in your browser")
    args = parser.parse_args()
    with make_server(args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Relay is running at {url}  (Ctrl+C to stop)", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
