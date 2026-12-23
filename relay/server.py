"""Loopback-only dashboard. A disconnected runtime still serves the practice lab."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import json
import webbrowser

from .evaluate import matching_profile
from .gateway import Gateway
from .ollama import Ollama, Unavailable
from .tasks import ROOT


def connect(engine=None):
    try:
        engine=engine or Ollama()
        engine.check()
        profile=matching_profile(engine)
        if profile is None:
            return None,"Models found. Calibrate, then restart this server."
        return Gateway(engine,profile),"Ready"
    except (Unavailable,OSError,ValueError) as e:
        return None,str(e)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,data,status=200):
        mime="text/html" if isinstance(data,bytes) else "application/json"
        if not isinstance(data,bytes):
            data=json.dumps(data,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        allowed={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
        origin=self.headers.get("Origin")
        if self.headers.get("Host") not in allowed or (origin and origin not in {"http://"+h for h in allowed}):
            self.send({"error":"Local requests only."},403)
            return False
        return True

    def do_GET(self):
        if not self.local():
            return
        target=urlsplit(self.path).path
        gw=self.server.gateway
        if target in ("/","/index.html","/campus.html"):
            name="campus.html" if target=="/campus.html" else "index.html"
            data=(ROOT/"docs"/name).read_bytes()
            if name=="index.html":
                data=data.replace(b'data-server="off"',b'data-server="on"',1)
            self.send(data)
        elif target=="/api/status":
            self.send(dict(ready=gw is not None,message=self.server.message,
                           profile=gw.profile["p95_ms"] if gw else None))
        elif target=="/api/traces":
            self.send(gw.history() if gw else [])
        else:
            self.send({"error":"Not found."},404)

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/api/route","/api/clear"):
            return self.send({"error":"Not found."},404)
        if self.headers.get_content_type()!="application/json":
            return self.send({"error":"Expected application/json."},415)
        if not self.server.gateway:
            return self.send({"error":self.server.message},503)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 1<=n<=12000:
                return self.send({"error":"Invalid request length."},413)
            body=json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(body,dict):
                raise ValueError("Expected an object.")
            if self.path=="/api/clear":
                self.server.gateway.clear()
                return self.send({"cleared":True})
            valid={"kind","prompt","budget","target_ms","policy","cache"}
            if not {"kind","prompt"}<=body.keys()<=valid:
                raise ValueError("Expected kind, prompt and optional policy fields.")
            result=self.server.gateway.route(**body)
            self.send(result,502 if result["status"]=="backend_error" else 200)
        except (ValueError,RecursionError,UnicodeError):
            self.send({"error":"Invalid JSON or request parameters."},400)


def serve(port,open_tab,engine=None):
    from .build import export
    export()
    with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
        server.gateway,server.message=connect(engine)
        url=f"http://127.0.0.1:{server.server_port}/"
        print(f"{url}  {server.message}  (Ctrl+C to stop)",flush=True)
        if open_tab:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
