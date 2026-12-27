"""The routes. client is None when there is no key."""

import json
import re
from urllib.parse import parse_qs, unquote, urlsplit

from oushodh import OushodhError

from .db import add_item, find_item, save_uuid
from .web import log, same_site, send_json, static_file

# ValueError: an answer that is not JSON, or a key with letters that a header cannot hold.
API_ERRORS = (OushodhError, ValueError)
SKU = r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}"
UUID = r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
MAX_NUMBER = 10_000_000


def refuse(status, error):
    return send_json(status, {"error": error})


def described(medicine):
    """What the counter shows of a medicine. Answered, never saved."""
    fields = {k: medicine[k] for k in ("product_name", "generic_name", "strength", "dosage_form")}
    return {**fields, "manufacturer": (medicine["manufacturer"] or {}).get("name")}


def search(db, client, q):
    if not 3 <= len(q) <= 100:
        return refuse(400, "Type 3 to 100 letters.")
    if client is None:
        return refuse(503, "Search needs an API key. Set OUSHODH_API_KEY in .env, then start again.")
    try:
        answer = client.search(q, limit=10)
    except API_ERRORS as error:
        log.warning("search failed: %s", error)
        return refuse(502, "Search is not available right now. Pick the item from your stock.")

    items = []
    for m in answer["items"]:
        own = db.execute("SELECT sku FROM items WHERE oushodh_uuid = ?", (m["uuid"],)).fetchone()
        ours = {"stocked": own is not None, "sku": own["sku"] if own else None}
        items.append({"uuid": m["uuid"], "id": m["id"], **described(m), **ours})
    return send_json(200, {"items": items})


def get_items(db, client):
    rows = db.execute("SELECT * FROM items ORDER BY name").fetchall()
    return send_json(200, {"items": [dict(r) for r in rows], "has_key": client is not None})


def get_item(db, client, sku):
    row = find_item(db, sku)
    if row is None:
        return refuse(404, "No such SKU")
    item, details = dict(row), None
    if item["oushodh_uuid"] and client:
        try:
            medicine = client.get_medicine(item["oushodh_uuid"])
        except API_ERRORS as error:
            log.warning("details for %s unavailable: %s", sku, error)
        else:
            details = {**described(medicine), "prices": medicine["prices"]}
            # Two records were merged: the old uuid still works, but the returned one is the one to keep.
            if medicine["uuid"] != item["oushodh_uuid"]:
                save_uuid(db, sku, medicine["uuid"])
                item["oushodh_uuid"] = medicine["uuid"]
    return send_json(200, {"item": item, "live": details is not None, "details": details})


def create_item(db, body):
    b = body if isinstance(body, dict) else {}
    sku, name, price, stock, uuid = (b.get(k) for k in ("sku", "name", "price", "stock", "oushodh_uuid"))
    if not isinstance(sku, str) or not re.fullmatch(SKU, sku):
        return refuse(
            400,
            "The SKU needs 1 to 40 letters, numbers, dots, dashes or underscores. Start with a letter or a number.",
        )
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        return refuse(400, "Write a name of 1 to 120 characters.")
    if type(price) not in (int, float) or not 0 <= price < MAX_NUMBER:
        return refuse(400, "Write a price such as 12 or 12.50.")
    if type(stock) is not int or not 0 <= stock < MAX_NUMBER:
        return refuse(400, "Stock is a whole number, 0 or more.")
    if uuid is not None and not (isinstance(uuid, str) and re.fullmatch(UUID, uuid)):
        return refuse(400, "Pick a medicine from the list.")
    if not add_item(db, sku, name.strip(), price, stock, uuid):
        return refuse(409, "Another item has this SKU.")
    return send_json(201, {"item": dict(find_item(db, sku))})


def create_sale(db, body):
    """A sale never calls the API, so a slow API cannot stop it."""
    lines = body.get("lines") if isinstance(body, dict) else None
    if not isinstance(lines, list) or not lines:
        return refuse(400, "A sale needs at least one line.")

    wanted = {}
    for line in lines:
        sku, qty = (line.get("sku"), line.get("qty")) if isinstance(line, dict) else (None, None)
        if not isinstance(sku, str) or type(qty) is not int or qty < 1:
            return refuse(400, "Each line needs a SKU and a whole quantity of 1 or more.")
        wanted[sku] = wanted.get(sku, 0) + qty

    with db:
        # Locks the table before the stock is read, so two counters cannot sell the last box twice.
        db.execute("BEGIN IMMEDIATE")
        sold = []
        for sku, qty in wanted.items():
            item = find_item(db, sku)
            if item is None:
                return refuse(404, f"No such SKU {sku}")
            if item["stock"] < qty:
                return refuse(409, f"Not enough stock for {sku}")
            sold.append((item, qty))

        sale_id = db.execute("INSERT INTO sales DEFAULT VALUES").lastrowid
        for item, qty in sold:
            # The name and price are kept as they were on the day of the sale.
            db.execute(
                "INSERT INTO sale_lines VALUES (?, ?, ?, ?, ?, ?)",
                (sale_id, item["sku"], item["oushodh_uuid"], item["name"], item["price"], qty),
            )
            db.execute("UPDATE items SET stock = stock - ? WHERE sku = ?", (qty, item["sku"]))

    lines = [{"sku": i["sku"], "name_as_sold": i["name"], "price_charged": i["price"], "qty": q} for i, q in sold]
    total = round(sum(i["price"] * q for i, q in sold), 2)
    return send_json(201, {"id": sale_id, "lines": lines, "total": total})


def dispatch(db, client, method, target, headers, body=b""):
    url = urlsplit(target)
    path = unquote(url.path)

    if method == "POST" and path in ("/items", "/sales"):
        if not same_site(headers):
            return refuse(403, "This request came from another site.")
        try:
            sent = json.loads(body)
        except ValueError:
            return refuse(400, "This request could not be read.")
        return create_item(db, sent) if path == "/items" else create_sale(db, sent)

    if method == "GET":
        if path == "/":
            return static_file("/counter.html")
        if path == "/search":
            return search(db, client, parse_qs(url.query).get("q", [""])[0].strip())
        if path == "/items":
            return get_items(db, client)
        if path.startswith("/items/"):
            return get_item(db, client, path.removeprefix("/items/"))
        if file := static_file(path):
            return file
    return refuse(404, "Not found")
