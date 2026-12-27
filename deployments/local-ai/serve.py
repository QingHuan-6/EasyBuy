"""Loopback adapters for the shop's existing inference contracts."""
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

ROOT = Path(os.environ["SHOP_AI_HOME"])
MODELS = ROOT / "models"
lock = Lock()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def reply(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self.reply({"service": service, "ready": True})
        else:
            self.send_error(404)

    def do_POST(self):
        if self.headers.get("Origin") or self.headers.get("Authorization") != "Bearer " + os.environ["SHOP_LOCAL_TOKEN"]:
            self.send_error(403)
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 20 * 1024**2:
                raise ValueError("invalid request size")
            body = self.rfile.read(n)
            with lock:
                result = infer(self.path, body if service == "asr" else json.loads(body))
        except Exception:
            traceback.print_exc()
            self.reply({"error": "local inference failed"}, 422)
            return
        self.reply(result)


if __name__ == "__main__":
    service = sys.argv[1]
    if service not in ("asr", "vectors", "gpu"):
        raise ValueError(service)
    sys.stderr = sys.stdout = open(ROOT / (service + ".log"), "a", encoding="utf-8", buffering=1)
    if service == "asr":
        from voice import load
        port = 18004
    elif service == "vectors":
        from vectors import load
        port = 19531
    elif service == "gpu":
        from gpu import load
        port = 18001
    else:
        raise ValueError(service)
    infer = load(MODELS)
    print(service, "ready", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
