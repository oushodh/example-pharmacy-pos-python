"""The HTTP side: answers, static files, the body limit and the check for requests from another site."""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger("pos")

MAX_BODY = 64 * 1024
STATIC = Path(__file__).parent / "static"
FILES = {
    "/counter.html": "text/html; charset=utf-8",
    "/counter.js": "text/javascript; charset=utf-8",
    "/style.css": "text/css; charset=utf-8",
    "/medicine-search.js": "text/javascript; charset=utf-8",
}
SAFETY = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
}


def send(status, kind, body):
    return status, {"Content-Type": kind}, body


def send_json(status, value):
    return send(status, "application/json", json.dumps(value).encode())


def static_file(path):
    """The answer for a file in static/, or None."""
    return send(200, FILES[path], (STATIC / path[1:]).read_bytes()) if path in FILES else None


def same_site(headers):
    """False for a request that another site sent. A browser adds Origin to every POST; curl sends none."""
    origin, host = headers.get("Origin"), headers.get("Host")
    return not origin or origin in (f"http://{host}", f"https://{host}")


def serve(host, port, app):
    """app(method, target, headers, body) returns (status, headers, body)."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def answer(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if 0 <= length <= MAX_BODY:
                    status, headers, body = app(self.command, self.path, self.headers, self.rfile.read(length))
                else:
                    status, headers, body = send(413, "text/plain", b"The body is too large.")
            except Exception:
                log.exception("request failed")
                status, headers, body = send(500, "text/plain", b"The server could not do this. Try again.")
            self.send_response(status)
            for name, value in {**headers, **SAFETY, "Content-Length": str(len(body))}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = answer

    return ThreadingHTTPServer((host, port), Handler)
