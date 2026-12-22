"""The three routes. Each takes the database and the SDK client and returns (status, JSON body)."""

import logging

from oushodh import OushodhError

log = logging.getLogger("pos")

# Shown live and never saved.
LIVE_FIELDS = ("id", "uuid", "product_name", "generic_name", "strength", "dosage_form", "manufacturer", "prices")


def item_row(row):
    return {k: row[k] for k in ("sku", "name", "price", "stock", "oushodh_uuid")}


def maker(medicine):
    return (medicine.get("manufacturer") or {}).get("name")


def search(db, client, q):
    if len(q.strip()) < 2:
        return 400, {"error": "q needs at least 2 characters"}
    try:
        answer = client.search(q, limit=10)
    except OushodhError as error:
        # Fall back to the shop's own names. The sale goes on.
        log.warning("search failed (status %s, code %s): own items only", error.status, error.code)
        rows = db.execute("SELECT * FROM items WHERE name LIKE ? LIMIT 10", (f"%{q}%",)).fetchall()
        return 200, {"live": False, "results": [{**item_row(r), "stocked": True} for r in rows]}

    stocked = {r["oushodh_uuid"]: r["sku"] for r in db.execute("SELECT sku, oushodh_uuid FROM items WHERE oushodh_uuid IS NOT NULL")}
    results = [
        {
            "uuid": m["uuid"],
            "id": m["id"],
            "product_name": m["product_name"],
            "manufacturer": maker(m),
            "stocked": m["uuid"] in stocked,
            "sku": stocked.get(m["uuid"]),
        }
        for m in answer["items"]
    ]
    return 200, {"live": True, "results": results}


def get_item(db, client, sku):
    row = db.execute("SELECT * FROM items WHERE sku = ?", (sku,)).fetchone()
    if row is None:
        return 404, {"error": "no such item"}
    body = {"item": item_row(row), "live": False}
    if row["oushodh_uuid"]:
        try:
            medicine = client.get_medicine(row["oushodh_uuid"])
            body["medicine"] = {**{k: medicine.get(k) for k in LIVE_FIELDS}, "manufacturer": maker(medicine)}
            body["live"] = True
        except OushodhError as error:
            log.warning("get_medicine failed for %s (status %s, code %s): own record only", sku, error.status, error.code)
    return 200, body


def create_sale(db, body):
    """The sale never calls the API, so a slow API cannot stop it."""
    lines = body.get("lines") if isinstance(body, dict) else None
    if not isinstance(lines, list) or not lines:
        return 400, {"error": "lines must be a non-empty list of {sku, qty}"}

    wanted = {}
    for line in lines:
        qty = line.get("qty") if isinstance(line, dict) else None
        if not isinstance(line.get("sku"), str) or type(qty) is not int or qty < 1:
            return 400, {"error": "each line needs a sku and a whole qty of 1 or more"}
        wanted[line["sku"]] = wanted.get(line["sku"], 0) + qty

    items = {}
    for sku, qty in wanted.items():
        row = db.execute("SELECT * FROM items WHERE sku = ?", (sku,)).fetchone()
        if row is None:
            return 404, {"error": f"no such item: {sku}"}
        if row["stock"] < qty:
            return 409, {"error": f"not enough stock: {sku}"}
        items[sku] = row

    with db:
        sale_id = db.execute("INSERT INTO sales DEFAULT VALUES").lastrowid
        for sku, qty in wanted.items():
            r = items[sku]
            # The name and price are kept as they were on the day of the sale.
            db.execute(
                "INSERT INTO sale_lines VALUES (?, ?, ?, ?, ?, ?)",
                (sale_id, sku, r["oushodh_uuid"], r["name"], r["price"], qty),
            )
            db.execute("UPDATE items SET stock = stock - ? WHERE sku = ?", (qty, sku))

    total = round(sum(items[s]["price"] * q for s, q in wanted.items()), 2)
    return 201, {"sale_id": sale_id, "total": total, "lines": [{"sku": s, "qty": q, "price_charged": items[s]["price"]} for s, q in wanted.items()]}
