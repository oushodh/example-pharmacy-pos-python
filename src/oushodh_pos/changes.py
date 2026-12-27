"""The change check: which of our medicines changed since the last check."""

from datetime import datetime, timezone


def check_changes(db, client, since=None):
    """Returns (since, SKUs to review). Nothing from an answer is saved. The first run only saves a starting time."""
    now = client.meta()["last_import"] or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    last = db.execute("SELECT checked_at FROM checks ORDER BY id DESC LIMIT 1").fetchone()
    since = since or (last["checked_at"] if last else None)
    flagged = set()

    if since:
        cursor = None
        while True:
            page = client.list_medicines(limit=10, updated_since=since, cursor=cursor)
            for medicine in page["items"]:
                ours = db.execute("SELECT sku FROM items WHERE oushodh_uuid = ?", (medicine["uuid"],))
                flagged.update(row["sku"] for row in ours)
            cursor = page["next"]
            if cursor is None:
                break

    # Saved last, so a failed check starts again from the same time.
    with db:
        db.execute("INSERT INTO checks (checked_at) VALUES (?)", (now,))
    return since, sorted(flagged)
