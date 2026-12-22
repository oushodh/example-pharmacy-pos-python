import pytest
from oushodh import APIConnectionError

from oushodh_pos.changes import check_changes
from oushodh_pos.cli import dispatch
from oushodh_pos.db import connect

NAPA = "01a1ba6f-f4d6-7143-ac84-9376f520eef8"


class FakeClient:
    def __init__(self, fail=False, changed=()):
        self.fail, self.changed, self.since = fail, changed, None

    def _maybe_fail(self):
        if self.fail:
            raise APIConnectionError("network down")

    def search(self, q, *, limit=None):
        self._maybe_fail()
        assert limit == 10
        return {"items": [
            {"uuid": NAPA, "id": "MED-1", "product_name": "Napa 500 mg Tablet", "manufacturer": {"id": 1, "name": "Beximco"}},
            {"uuid": "other", "id": "MED-2", "product_name": "Napa Extra", "manufacturer": {"id": 1, "name": "Beximco"}},
        ], "total": 2}

    def get_medicine(self, ref):
        self._maybe_fail()
        return {"id": "MED-1", "uuid": ref, "product_name": "Napa 500 mg Tablet", "generic_name": "Paracetamol",
                "strength": "500 mg", "dosage_form": "Tablet", "manufacturer": {"id": 1, "name": "Beximco"}, "prices": {}, "last_updated": "x"}

    def meta(self):
        self._maybe_fail()
        return {"client": "t"}

    def medicines(self, *, limit=None, updated_since=None, q=None):
        assert limit == 10
        self.since = updated_since
        return iter([{"uuid": u} for u in self.changed])


@pytest.fixture
def db(tmp_path):
    return connect(str(tmp_path / "pos.db"))


def test_search_marks_stocked_items(db):
    status, body = dispatch(db, FakeClient(), "GET", "/search?q=napa")
    assert status == 200 and body["live"]
    assert body["results"][0]["stocked"] and body["results"][0]["sku"] == "1001"
    assert not body["results"][1]["stocked"]
    assert body["results"][0]["manufacturer"] == "Beximco"


def test_search_needs_two_characters(db):
    assert dispatch(db, FakeClient(), "GET", "/search?q=n")[0] == 400


def test_item_live_and_fallback(db):
    status, body = dispatch(db, FakeClient(), "GET", "/items/1001")
    assert body["live"] and body["medicine"]["generic_name"] == "Paracetamol" and body["medicine"]["manufacturer"] == "Beximco"
    status, body = dispatch(db, FakeClient(fail=True), "GET", "/items/1001")
    assert status == 200 and body["live"] is False and "medicine" not in body and body["item"]["name"] == "Napa 500 mg tablet"


def test_unmapped_item_has_no_live_details(db):
    status, body = dispatch(db, FakeClient(), "GET", "/items/1019")
    assert status == 200 and body["live"] is False


def test_sale_keeps_name_and_price_and_takes_stock(db):
    status, body = dispatch(db, FakeClient(fail=True), "POST", "/sales", {"lines": [{"sku": "1001", "qty": 4}]})
    assert status == 201 and body["total"] == 6.0  # works with the API down
    db.execute("UPDATE items SET price = 9, name = 'renamed' WHERE sku = '1001'")
    line = db.execute("SELECT * FROM sale_lines").fetchone()
    assert (line["name_as_sold"], line["price_charged"], line["oushodh_uuid"]) == ("Napa 500 mg tablet", 1.5, NAPA)
    assert db.execute("SELECT stock FROM items WHERE sku = '1001'").fetchone()[0] == 196


def test_sale_rejects_bad_lines_and_low_stock(db):
    assert dispatch(db, None, "POST", "/sales", {"lines": []})[0] == 400
    assert dispatch(db, None, "POST", "/sales", {"lines": [{"sku": "1001", "qty": 0}]})[0] == 400
    assert dispatch(db, None, "POST", "/sales", {"lines": [{"sku": "nope", "qty": 1}]})[0] == 404
    assert dispatch(db, None, "POST", "/sales", {"lines": [{"sku": "1001", "qty": 9999}]})[0] == 409


def test_check_changes_flags_only_my_uuids(db):
    since, flagged = check_changes(db, FakeClient(changed=["stranger", NAPA]), since="2026-11-01T00:00:00Z")
    assert flagged == ["1001"]
    # The time was saved: the next check starts from it.
    client = FakeClient()
    since, flagged = check_changes(db, client)
    assert since is not None and client.since == since and flagged == []


def test_first_check_only_saves_the_time(db):
    client = FakeClient(changed=[NAPA])
    since, flagged = check_changes(db, client)
    assert since is None and flagged == [] and client.since is None
    assert db.execute("SELECT COUNT(*) FROM checks").fetchone()[0] == 1
