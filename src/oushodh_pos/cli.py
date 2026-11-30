"""pos serve | pos check-changes [--since TIME]"""

import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from oushodh import Oushodh, OushodhError

from . import routes
from .changes import check_changes
from .db import connect

DEFAULT_BASE_URL = "https://api.oushodh.dev"


def make_client():
    """The key comes from OUSHODH_API_KEY and stays in this process."""
    return Oushodh(base_url=os.environ.get("OUSHODH_BASE_URL") or DEFAULT_BASE_URL, timeout=10.0)


def dispatch(db, client, method, target, body=None):
    url = urlparse(target)
    parts = [unquote(p) for p in url.path.strip("/").split("/")]
    if method == "GET" and parts == ["search"]:
        return routes.search(db, client, parse_qs(url.query).get("q", [""])[0])
    if method == "GET" and len(parts) == 2 and parts[0] == "items":
        return routes.get_item(db, client, parts[1])
    if method == "POST" and parts == ["sales"]:
        return routes.create_sale(db, body)
    return 404, {"error": "not found"}


def make_handler(db_path, client):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def handle_any(self, method):
            body = None
            if method == "POST":
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"null")
                except ValueError:
                    return self.respond(400, {"error": "body is not JSON"})
            db = connect(db_path)  # one connection a request: threads do not share one
            try:
                self.respond(*dispatch(db, client, method, self.path, body))
            finally:
                db.close()

        def do_GET(self):
            self.handle_any("GET")

        def do_POST(self):
            self.handle_any("POST")

        def log_message(self, fmt, *args):
            logging.getLogger("pos").info(fmt, *args)

    return Handler


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db_path = os.environ.get("POS_DB") or "pos.db"

    if argv[:1] == ["serve"]:
        port = int(os.environ.get("PORT") or 8080)
        server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(db_path, make_client()))
        print(f"POS listening on http://127.0.0.1:{port}")
        server.serve_forever()
    elif argv[:1] == ["check-changes"]:
        since = argv[2] if argv[1:2] == ["--since"] and len(argv) > 2 else None
        try:
            since, flagged = check_changes(connect(db_path), make_client(), since)
        except OushodhError as error:
            print(f"Oushodh error: {error.message} (status {error.status})", file=sys.stderr)
            return 1
        if since is None:
            print("First check: time saved. Nothing to review yet.")
        else:
            print(f"Changed since {since}: {len(flagged)} item(s) to review")
            for sku in flagged:
                print(f"  review SKU {sku}")
    else:
        print("usage: pos serve | pos check-changes [--since TIME]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
