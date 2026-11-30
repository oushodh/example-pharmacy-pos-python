"""The change check: which of my mapped medicines changed since the last check."""

from datetime import datetime, timezone


def fmt(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_changes(db, client, since=None, now=None):
    """Return the SKUs to review. Only uuids that are in my own table are kept; the rest is dropped as it is read."""
    started = now or datetime.now(timezone.utc)
    client.meta()  # fails early when the key does not work

    last = db.execute("SELECT checked_at FROM checks ORDER BY id DESC LIMIT 1").fetchone()
    since = since or (last["checked_at"] if last else None)
    flagged = []

    if since is not None:
        mine = {r["oushodh_uuid"]: r["sku"] for r in db.execute("SELECT sku, oushodh_uuid FROM items WHERE oushodh_uuid IS NOT NULL")}
        for medicine in client.medicines(limit=500, updated_since=since):
            if medicine["uuid"] in mine and mine[medicine["uuid"]] not in flagged:
                flagged.append(mine[medicine["uuid"]])

    # The time is taken before the request, so a change made while it ran shows up next time.
    with db:
        db.execute("INSERT INTO checks (checked_at) VALUES (?)", (fmt(started),))
    return since, flagged
