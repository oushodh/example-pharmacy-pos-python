import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import httpx
import pytest
from oushodh import APIConnectionError, OushodhError

from oushodh_pos.changes import check_changes
from oushodh_pos.client import make_client
from oushodh_pos.db import create, find_item
from oushodh_pos.routes import dispatch
from oushodh_pos.web import FILES, serve, static_file

NAPA = "01a1ba6f-f4d6-7143-ac84-9376f520eef8"
OTHER = "00000000-0000-0000-0000-000000000000"
MEDICINE = {
    "id": "MED-1",
    "uuid": NAPA,
    "product_name": "Napa 500 mg Tablet",
    "generic_name": "Paracetamol",
    "strength": None,
    "dosage_form": "Tablet",
    "manufacturer": {"id": 1, "name": "Beximco"},
    "prices": {"currency": "BDT", "unit": None, "sizes": [], "strip": None, "packs": []},
}


class FakeClient:
    def __init__(self, fail=False, uuid=NAPA):
        self.fail, self.uuid, self.calls = fail, uuid, []

    def answer(self, value, *call):
        self.calls.append(call)
        if self.fail:
            raise APIConnectionError("network down")
        return value

    def search(self, q, *, limit):
        return self.answer({"items": [MEDICINE, {**MEDICINE, "uuid": OTHER}], "total": 2}, "search", q, limit)

    def get_medicine(self, ref):
        return self.answer({**MEDICINE, "uuid": self.uuid}, "get", ref)

    def meta(self):
        return self.answer({"last_import": "2026-11-30T00:00:00Z"}, "meta")

    # Two short pages: only "next" says where the list ends.
    def list_medicines(self, *, limit, updated_since, cursor):
        page = {"items": [{"uuid": NAPA}], "next": None} if cursor else {"items": [{"uuid": OTHER}], "next": "p2"}
        return self.answer(page, "list", limit, updated_since, cursor)


@pytest.fixture
def db(tmp_path):
    return create(str(tmp_path / "pos.db"))


def get(db, client, path):
    status, _, body = dispatch(db, client, "GET", path, {})
    return status, json.loads(body)


def post(db, path, value, origin="http://shop.test"):
    headers = {"Origin": origin, "Host": "shop.test"}
    status, _, body = dispatch(db, None, "POST", path, headers, json.dumps(value).encode())
    return status, json.loads(body)


def test_search_asks_for_10_rows_marks_stock_and_refuses_short_text(db):
    client = FakeClient()
    status, body = get(db, client, "/search?q=nap")
    assert status == 200 and client.calls == [("search", "nap", 10)]
    assert [(i["stocked"], i["sku"]) for i in body["items"]] == [(True, "1001"), (False, None)]
    assert body["items"][0]["manufacturer"] == "Beximco" and "prices" not in body["items"][0]
    assert get(db, client, "/search?q=na")[0] == 400 and len(client.calls) == 1
    assert get(db, FakeClient(fail=True), "/search?q=nap")[0] == 502


def test_item_is_live_and_falls_back_to_our_record(db):
    _, body = get(db, FakeClient(), "/items/1001")
    assert body["live"] and body["details"]["generic_name"] == "Paracetamol"
    status, body = get(db, FakeClient(fail=True), "/items/1001")
    assert status == 200 and body["item"]["name"] == "Napa 500 mg tablet"
    assert body["live"] is False and body["details"] is None
    assert get(db, FakeClient(), "/items/nope")[0] == 404


def test_item_without_a_medicine_never_calls_the_api(db):
    client = FakeClient()
    assert get(db, client, "/items/1019")[1]["live"] is False and client.calls == []


def test_merged_medicine_saves_the_returned_uuid(db):
    assert get(db, FakeClient(uuid=OTHER), "/items/1007")[1]["item"]["oushodh_uuid"] == OTHER
    assert find_item(db, "1007")["oushodh_uuid"] == OTHER


def test_without_a_key_the_counter_still_sells(db):
    assert get(db, None, "/items")[1]["has_key"] is False
    assert get(db, None, "/items/1001")[1]["live"] is False
    assert get(db, None, "/search?q=napa")[0] == 503
    assert post(db, "/sales", {"lines": [{"sku": "1001", "qty": 1}]})[0] == 201


def test_sale_keeps_name_and_price_and_takes_stock(db):
    status, body = post(db, "/sales", {"lines": [{"sku": "1001", "qty": 4}, {"sku": "1019", "qty": 1}]})
    assert status == 201 and body["total"] == 11.0
    db.execute("UPDATE items SET price = 9, name = 'renamed' WHERE sku = '1001'")
    line = db.execute("SELECT * FROM sale_lines").fetchone()
    assert (line["name_as_sold"], line["price_charged"], line["oushodh_uuid"]) == ("Napa 500 mg tablet", 1.5, NAPA)
    assert find_item(db, "1001")["stock"] == 196


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ([], 400),
        ([None], 400),
        ([{"sku": "1001", "qty": 0}], 400),
        ([{"sku": "1001", "qty": True}], 400),
        ([{"sku": "nope", "qty": 1}], 404),
        ([{"sku": "1007", "qty": 1}, {"sku": "1001", "qty": 9999}], 409),
    ],
)
def test_a_refused_sale_changes_nothing(db, lines, expected):
    assert post(db, "/sales", {"lines": lines})[0] == expected
    assert db.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0
    assert find_item(db, "1007")["stock"] == 60


def test_an_item_is_added_and_bad_ones_are_refused(db):
    good = {"sku": "2001", "name": "Napa box", "price": 5.5, "stock": 3, "oushodh_uuid": NAPA}
    bad = [{"sku": "a/b"}, {"name": " "}, {"price": None}, {"price": -1}, {"price": float("nan")}, {"stock": 1.5}]
    for change in [*bad, {"oushodh_uuid": "x"}]:
        assert post(db, "/items", {**good, **change})[0] == 400, change
    assert post(db, "/items", good, "https://elsewhere.test")[0] == 403
    assert dispatch(db, None, "POST", "/items", {}, b"{")[0] == 400
    assert post(db, "/items", good)[0] == 201 and post(db, "/items", good)[0] == 409


def test_check_changes_saves_a_time_first_then_flags_only_our_skus(db):
    client = FakeClient()
    assert check_changes(db, client) == (None, []) and client.calls == [("meta",)]
    post(db, "/items", {"sku": "2001", "name": "Napa box", "price": 5.5, "stock": 3, "oushodh_uuid": NAPA})
    since = "2026-11-30T00:00:00Z"
    assert check_changes(db, client) == (since, ["1001", "2001"])
    assert client.calls[-2:] == [("list", 10, since, None), ("list", 10, since, "p2")]


def test_a_failed_check_does_not_save_the_time(db):
    with pytest.raises(OushodhError):
        check_changes(db, FakeClient(fail=True), since="2026-11-01T00:00:00Z")
    assert db.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 0


def test_the_page_uses_this_server_only_and_no_value_becomes_html():
    page = static_file("/counter.html")[2].decode()
    assert "Set <code>OUSHODH_API_KEY</code> in <code>.env</code>, then start again" in page
    for file in FILES:
        text = static_file(file)[2].decode()
        assert not any(bad in text for bad in ("innerHTML", "insertAdjacentHTML", "api.oushodh.dev"))


def test_without_a_key_there_is_no_client(monkeypatch):
    monkeypatch.setenv("OUSHODH_API_KEY", "")
    assert make_client() is None


@pytest.mark.parametrize(
    ("max_retries", "status", "code", "calls"),
    [
        (0, 500, "internal", 1),
        (0, 429, "rate_limited", 1),
        (2, 429, "rate_limited", 3),
        (2, 429, "quota_exceeded", 1),
    ],
)
def test_the_counter_never_waits_but_the_job_does(monkeypatch, caplog, max_retries, status, code, calls):
    monkeypatch.setenv("OUSHODH_API_KEY", "test-key")
    seen = []

    def api(request):
        seen.append(request)
        headers = {"Retry-After": "0", "X-Request-Id": "req-1"}
        return httpx.Response(status, json={"error": {"code": code, "message": "no"}}, headers=headers)

    with pytest.raises(OushodhError):
        make_client(max_retries, httpx.MockTransport(api)).get_medicine(NAPA)
    assert len(seen) == calls
    assert f"{status} {code} request req-1" in caplog.text and "test-key" not in caplog.text


def test_server_sends_the_files_limits_the_body_and_hides_a_crash():
    def app(method, target, headers, body):
        if target == "/crash":
            raise RuntimeError("secret")
        return dispatch(None, None, method, target, headers, body)

    server = serve("127.0.0.1", 0, app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        for file in ("/", *FILES):
            with urlopen(base + file) as res:
                assert res.status == 200 and res.headers["X-Content-Type-Options"] == "nosniff"
        with pytest.raises(HTTPError) as error:
            urlopen(base + "/crash")
        assert error.value.code == 500 and b"secret" not in error.value.read()
        with pytest.raises(HTTPError) as error:
            urlopen(Request(base + "/sales", headers={"Content-Length": "70000"}, method="POST"))
        assert error.value.code == 413
    finally:
        server.shutdown()
        server.server_close()
