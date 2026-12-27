"""The one SDK client of this app."""

import logging
import os

import httpx  # installed with the SDK, whose http_client option takes it
from oushodh import Oushodh

log = logging.getLogger("oushodh_api")

NO_KEY = "Set OUSHODH_API_KEY in .env, then start again. Get a free key: https://app.oushodh.dev/keys"


def log_failure(response):
    """Logs each failed answer with the request ID, which the SDK's error does not carry."""
    if response.is_success:
        return
    response.read()
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        code = "-"
    request_id = response.headers.get("X-Request-Id", "-")
    log.warning("oushodh %s: %s %s request %s", response.request.url.path, response.status_code, code, request_id)


def make_client(max_retries=0, transport=None):
    """None without a key, so the app still starts and can say what to do.

    A person waits at the counter. The SDK would wait the whole Retry-After, up to a minute, so it does not retry there.
    """
    if not os.environ.get("OUSHODH_API_KEY"):
        return None
    return Oushodh(
        base_url=os.environ.get("OUSHODH_BASE_URL") or "https://api.oushodh.dev",
        timeout=8.0,
        max_retries=max_retries,
        http_client=httpx.Client(transport=transport, event_hooks={"response": [log_failure]}),
    )
