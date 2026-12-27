"""pos serve | pos check-changes [--since TIME]"""

import os
import sys
from contextlib import closing

from oushodh import OushodhError

from .changes import check_changes
from .client import NO_KEY, make_client
from .db import connect, create
from .routes import dispatch
from .web import serve


def run_check(path, since):
    client = make_client(max_retries=2)  # nobody waits for this job, so it can wait for the API
    if client is None:
        print(NO_KEY, file=sys.stderr)
        return 1
    try:
        with closing(create(path)) as db:
            since, skus = check_changes(db, client, since)
    except OushodhError as error:
        print(f"Check failed: {error.message} (status {error.status}). Run it again later.", file=sys.stderr)
        return 1
    if since is None:
        print("First check: the time is saved. There is nothing to review yet.")
    elif skus:
        print(f"Review these SKUs, their medicine record changed: {', '.join(skus)}")
    else:
        print("No medicine in your stock has changed since the last check.")
    return 0


def run_server(path):
    create(path).close()
    client = make_client()
    if client is None:
        print(NO_KEY)

    def app(*request):
        with closing(connect(path)) as db:  # one connection a request: threads do not share one
            return dispatch(db, client, *request)

    host, port = os.environ.get("HOST") or "127.0.0.1", int(os.environ.get("PORT") or 8080)
    server = serve(host, port, app)
    print(f"Counter on http://{host}:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0


def main():
    path = os.environ.get("POS_DB") or "pos.db"
    match sys.argv[1:]:
        case ["serve"]:
            return run_server(path)
        case ["check-changes"]:
            return run_check(path, None)
        case ["check-changes", "--since", since]:
            return run_check(path, since)
    print("usage: pos serve | pos check-changes [--since TIME]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
