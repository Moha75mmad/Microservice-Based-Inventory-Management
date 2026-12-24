"""System tests for lists, error handling and the behaviour when a dependency is down."""
import io
import os
import struct
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import psycopg2
import pytest
from pymongo import MongoClient

from conftest import GATEWAY, movements, stock, wait_for

SERVICES = {"inventory-service": 8000, "order-service": 8001, "load-online-retail-service": 8002, "dashboard-service": 8003,
            "stream-service": 8004, "transaction-service": 8005, "alert-service": 8006}


@pytest.fixture(scope="module")
def mongo():
    return MongoClient(os.environ["MONGO_URL"])


@pytest.fixture
def db():
    connection = psycopg2.connect(os.environ["INVENTORY_DB"])
    yield connection
    connection.close()


def tag():
    return f"Z{uuid.uuid4().hex[:10]}"


def add(api, **change):
    body = {"product_code": tag(), "name": "Item", "category": "Test", "quantity": 1, "price": 1.0, **change}
    return api.post("/inventory/add", json=body)


# ---------- health and gateway
@pytest.mark.parametrize("name,port", SERVICES.items())
def test_every_service_reports_health(api, name, port):
    assert httpx.get(f"http://{name}:{port}/health", timeout=10).json() == {"status": "ok"}


def test_gateway_health(api):
    assert api.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/orders/place", "/inventory/add", "/inventory/upload", "/transactions/add", "/clear-all-data"])
def test_browser_preflight_is_allowed(api, path):
    r = api.options(path, headers={"Origin": "http://localhost", "Access-Control-Request-Method": "POST",
                                   "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] in ("*", "http://localhost")


@pytest.mark.parametrize("path", ["/orders", "/dashboard", "/alerts/events", "/inventory/report", "/stream_data"])
def test_gateway_answers_json_when_a_service_is_down(path):
    r = httpx.get(f"http://gateway-without-services:8080{path}", timeout=15)
    assert r.status_code in (502, 503) and "not responding" in r.json()["detail"]
    assert r.headers["access-control-allow-origin"] == "*"


@pytest.mark.parametrize("megabytes", [21, 26])
def test_too_large_upload_gives_413(api, megabytes):
    """The service refuses more than 20 MB, the gateway more than 25 MB."""
    r = api.post("/inventory/upload", files={"file": ("big.csv", b"x" * megabytes * 1024 * 1024)})
    assert r.status_code == 413 and "larg" in r.json()["detail"]


# ---------- paging, search and sorting
@pytest.fixture(scope="module")
def listed(api):
    """Seven products, each with one order and two transactions, all found by one search word."""
    word = tag()
    for i in range(7):
        code = f"{word}-{i}"
        assert add(api, product_code=code, name=f"Name {6 - i}", quantity=i + 2, price=10 - i).status_code == 200
        assert api.post("/orders/place", json={"customer_name": f"Buyer {i}", "product_code": code, "quantity": 1}).status_code == 200
    return word


LISTS = [("/inventory/analyze", "inventory_items", 7), ("/orders", "orders", 7), ("/transactions", "transactions", 14),
         ("/inventory/low-stock", "items", 7), ("/alerts", "alerts", 4)]


@pytest.mark.parametrize("path,key,total", LISTS)
def test_pages_cover_every_row_once(api, listed, path, key, total):
    ids = []
    for offset in range(0, total + 3, 3):
        body = api.get(path, params={"search": listed, "limit": 3, "offset": offset}).json()
        assert body["total"] == total and len(body[key]) <= 3
        ids += [r["id"] for r in body[key]]
    assert len(ids) == total and len(set(ids)) == total


@pytest.mark.parametrize("path,key,total", LISTS)
def test_every_list_sorts_both_ways(api, listed, path, key, total):
    codes = lambda desc: [r["product_code"] for r in api.get(
        path, params={"search": listed, "sort": "product_code", "desc": desc}).json()[key]]
    assert codes(False) == sorted(codes(False)) and codes(True) == codes(False)[::-1]


@pytest.mark.parametrize("path,key,total", LISTS)
def test_bad_list_parameters(api, path, key, total):
    status = lambda **p: api.get(path, params=p).status_code
    assert status(sort="password") == 400
    assert [status(limit=0), status(limit=501), status(offset=-1), status(search="x" * 201)] == [422] * 4


def test_sorting_by_number(api, listed):
    rows = api.get("/inventory/analyze", params={"search": listed, "sort": "price"}).json()["inventory_items"]
    assert [r["price"] for r in rows] == [4, 5, 6, 7, 8, 9, 10]


def test_search_ignores_case_and_treats_wildcards_as_text(api, listed):
    total = lambda s: api.get("/inventory/analyze", params={"search": s}).json()["total"]
    assert total(listed.lower()) == total(f"  {listed.upper()} ") == 7
    assert total(f"{listed}%") == 0 and total(f"{listed}_1") == 0
    special = f"50%_{tag()}"
    add(api, name=special)
    assert total(special) == 1


def test_search_covers_other_columns(api):
    word = tag()
    code = add(api, category=f"Cat {word}", quantity=9).json()["item"]["product_code"]
    api.post("/orders/place", json={"customer_name": f"Ms {word}", "product_code": code, "quantity": 1})
    api.post("/transactions/add", json={"product_code": code, "change": 1, "transaction_type": word, "timestamp": "2025-01-01 00:00:00"})
    for path in ("/inventory/analyze", "/orders", "/transactions"):
        assert api.get(path, params={"search": word}).json()["total"] == 1, path


# ---------- adding items
def test_added_item_is_returned_and_logged(api):
    item = add(api, name="Lamp", category="Lights", quantity=30, price=2.75).json()["item"]
    row = api.get("/inventory/analyze", params={"search": item["product_code"]}).json()["inventory_items"][0]
    assert row == {"id": item["id"], "product_code": item["product_code"], "name": "Lamp", "category": "Lights", "quantity": 30, "price": 2.75}
    log = movements(api, item["product_code"])
    assert [(t["change"], t["transaction_type"]) for t in log] == [(30, "Add Inventory")]
    datetime.strptime(log[0]["timestamp"], "%Y-%m-%d %H:%M:%S")


@pytest.mark.parametrize("change", [{"quantity": -1}, {"quantity": 2_147_483_648}, {"quantity": "many"}, {"price": -1}, {"name": None}])
def test_bad_item_is_rejected(api, change):
    code = tag()
    assert add(api, product_code=code, **change).status_code == 422
    assert api.get("/inventory/analyze", params={"search": code}).json()["total"] == 0 and movements(api, code) == []


def test_existing_code_is_rejected(api, product):
    code = product(20)
    r = add(api, product_code=code, name="Other", quantity=5)
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    assert api.get("/inventory/analyze", params={"search": code}).json()["total"] == 1
    assert stock(api, code) == 20 and len(movements(api, code)) == 1


def test_same_code_added_in_parallel_is_saved_once(api):
    """Twenty requests at once, spread over several replicas."""
    code = tag()
    with httpx.Client(base_url=GATEWAY, timeout=30) as c, ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: add(c, product_code=code).status_code, range(20)))
    assert codes.count(200) == 1 and codes.count(409) == 19
    assert api.get("/inventory/analyze", params={"search": code}).json()["total"] == 1 and len(movements(api, code)) == 1


def test_order_is_saved_as_pending(api, product):
    code = product(5)
    r = api.post("/orders/place", json={"customer_name": "Ada", "product_code": code, "quantity": 2}).json()["order"]
    saved = api.get("/orders", params={"search": code}).json()["orders"]
    assert saved == [r] and (r["customer_name"], r["quantity"], r["status"]) == ("Ada", 2, "Pending")


def test_summary_adds_up_each_type(api, product):
    code, kind = product(50), tag()
    for name, change in ((kind, 5), (f" {kind.lower()} ", -8)):
        api.post("/transactions/add", json={"product_code": code, "change": change, "transaction_type": name, "timestamp": "2025-01-01 00:00:00"})
    rows = api.get("/transactions/summary").json()
    assert [r for r in rows if r["transaction_type"] == kind.lower()] == [{"transaction_type": kind.lower(), "units": -3, "count": 2}]
    assert [abs(r["units"]) for r in rows] == sorted((abs(r["units"]) for r in rows), reverse=True)
    assert sum(r["count"] for r in rows) == api.get("/transactions", params={"limit": 1}).json()["total"]


# ---------- database start-up
@pytest.mark.parametrize("name,tables", [("INVENTORY_DB", ["inventory", "stock_movements"]), ("ORDERS_DB", ["order_requests", "orders"]),
                                         ("TRANSACTIONS_DB", ["transactions"])])
def test_every_service_creates_only_its_own_tables(api, name, tables):
    connection = psycopg2.connect(os.environ[name])
    with connection.cursor() as c:
        c.execute("select tablename from pg_tables where schemaname = 'public' order by 1")
        assert [t for (t,) in c.fetchall()] == tables
    connection.close()


# ---------- report
def test_missing_values_do_not_break_lists_and_report(api, db):
    code = tag()
    with db, db.cursor() as c:
        c.execute("insert into inventory (product_code, name) values (%s, 'No numbers')", (code,))
    row = api.get("/inventory/analyze", params={"search": code}).json()["inventory_items"][0]
    assert (row["quantity"], row["price"], row["category"]) == (0, 0, None)
    assert any(c["category"] == "Unknown" for c in api.get("/inventory/report").json()["categories"])
    assert api.get("/inventory/report/chart.png").status_code == 200


def test_unknown_chart_theme(api):
    assert api.get("/inventory/report/chart.png", params={"theme": "pink"}).status_code == 422


def test_chart_drawing_and_short_numbers():
    sys.path.insert(0, "/backend/inventory_service")
    import pandas as pd
    from report import MAX_CATEGORIES, draw_report, short
    assert [short(n) for n in (0, 999, 1000, 87_100, 2_500_000, 3e9)] == ["0", "999", "1K", "87.1K", "2.5M", "3B"]
    frame = lambda n: pd.DataFrame({"category": [f"C{i}" * 20 for i in range(n)], "value": range(n), "low_stock": range(n)})
    height = lambda n: struct.unpack(">I", draw_report(frame(n), 10)[20:24])[0]
    assert height(0) > 100 and height(5) < height(MAX_CATEGORIES) == height(40)   # at most twelve categories are drawn


# ---------- alerts
def test_alert_row_and_event_fields(api, product, mongo):
    cursor = api.get("/alerts/events").json()["cursor"]
    code = product(2, name="Rare part")
    row = api.get("/alerts", params={"search": code}).json()["alerts"][0]
    message = f"Low stock warning for Rare part (Code: {code})"
    assert (row["product_code"], row["name"], row["quantity"], row["message"]) == (code, "Rare part", 2, message)
    find = lambda: [e for e in api.get("/alerts/events", params={"after": cursor}).json()["events"] if e["product_code"] == code]
    event = wait_for(find, 5)[0]
    assert (event["name"], event["quantity"], event["message"]) == ("Rare part", 2, message)
    assert mongo.alerts.alert_events.find_one({"_id": event["id"]})["product_code"] == code


def test_event_cursor_never_repeats_an_event(api, product):
    cursor = api.get("/alerts/events").json()["cursor"]
    codes, seen = {product(1) for _ in range(5)}, []
    end = time.time() + 5
    while time.time() < end and not codes <= set(seen):
        body = api.get("/alerts/events", params={"after": cursor}).json()
        assert body["cursor"] >= cursor
        cursor = body["cursor"]
        seen += [e["product_code"] for e in body["events"]]
        time.sleep(0.1)
    assert codes <= set(seen) and len(seen) == len(set(seen))
    assert api.get("/alerts/events", params={"after": -1}).status_code == 422


def test_old_events_expire(mongo):
    index = next(i for i in mongo.alerts.alert_events.list_indexes() if "expireAfterSeconds" in i)
    assert index["key"] == {"created": 1} and index["expireAfterSeconds"] == 7 * 86400


def test_many_products_dropping_at_once(api, product):
    cursor = api.get("/alerts/events").json()["cursor"]
    word = tag()
    text = "product_code,name,quantity,price\n" + "".join(f"{word}-{i},Bulk,1,1\n" for i in range(300))
    assert api.post("/inventory/upload", files={"file": ("bulk.csv", text)}).json()["added"] == 300
    found = lambda: {e["product_code"] for e in api.get("/alerts/events", params={"after": cursor}).json()["events"]
                     if e["product_code"].startswith(word)}
    assert wait_for(lambda: len(found()) == 300, 8), len(found())


# ---------- data collection
def test_only_one_import_at_a_time(api, product, mongo):
    code, locks = product(3), mongo.collector.locks
    expires = lambda seconds: datetime.now(timezone.utc) + timedelta(seconds=seconds)
    locks.insert_one({"_id": "data", "holder": "another replica", "expires": expires(60)})
    csv = {"file": ("a.csv", f"product_code,name,quantity,price\n{tag()},x,1,1\n")}
    try:
        for path, body in (("/inventory/upload", {"files": csv}), ("/inventory/load-online-retail", {}), ("/clear-all-data", {})):
            assert api.post(path, **body).status_code == 409, path
        assert stock(api, code) == 3
    finally:
        # the replica that held the lock is gone, so the lock runs out
        locks.update_one({"_id": "data"}, {"$set": {"expires": expires(-1)}})
    assert api.post("/inventory/upload", files=csv).json()["added"] == 1
    assert locks.count_documents({}) == 0


def test_second_retail_import_adds_nothing(api):
    assert api.post("/inventory/load-online-retail").status_code == 200
    before = api.get("/dashboard").json()
    assert api.post("/inventory/load-online-retail").json()["message"].startswith("0 items added")
    after = api.get("/dashboard").json()
    assert (after["total_inventory_items"], after["total_orders"]) == (before["total_inventory_items"], before["total_orders"])
    api.post("/clear-all-data")     # test_services.py runs its own first import


def test_failed_dataset_download_changes_nothing(api):
    before = api.get("/dashboard").json()
    r = httpx.post("http://collector-without-dataset:8002/inventory/load-online-retail", timeout=30)
    assert r.status_code == 500 and "Failed to load" in r.json()["detail"]
    assert api.get("/dashboard").json() == before


def test_scan_types_and_repeats(api, product, mongo):
    code = product(10)
    scan = lambda **b: api.post("/inventory/scan", json={"device_id": "gate-1", "product_code": code, **b})
    assert scan(change=3).json()["quantity"] == 13
    assert scan(change=3).json()["quantity"] == 16            # no scan_id: both count
    assert scan(change=-1, scan_id="1").json()["quantity"] == 15
    assert scan(change=-1, scan_id="1", device_id="gate-2").json()["quantity"] == 14   # ids are per device
    kinds = [(t["transaction_type"], t["change"]) for t in movements(api, code)]
    assert sorted(kinds) == [("Add Inventory", 10), ("Scan In", 3), ("Scan In", 3), ("Scan Out", -1), ("Scan Out", -1)]
    assert mongo.collector.iot_scans.find_one({"product_code": code, "device_id": "gate-2"})["change"] == -1


def test_same_scan_sent_in_parallel_counts_once(api, product):
    code, body = product(10), {"device_id": "gate-1", "change": -1, "scan_id": tag()}
    with ThreadPoolExecutor(12) as pool:
        replies = list(pool.map(lambda _: api.post("/inventory/scan", json={**body, "product_code": code}).json(), range(12)))
    assert [r["duplicate"] for r in replies].count(False) == 1 and stock(api, code) == 9


@pytest.mark.parametrize("body", [{"change": 1}, {"device_id": "", "change": 1}, {"device_id": "g", "change": 2_000_000}])
def test_malformed_scan(api, product, body):
    assert api.post("/inventory/scan", json={"product_code": product(1), **body}).status_code == 422


# ---------- stream
def test_stream_starts_again_after_the_last_review(api):
    ids = [api.get("/stream_data").json()[-1]["id"] for _ in range(31)]
    assert set(ids) == set(range(30)) and 0 in ids[1:]
    window = api.get("/stream_data").json()
    assert 1 <= len(window) <= 20 and [r["id"] for r in window] == sorted(r["id"] for r in window)
    assert set(window[0]) == {"id", "customer_name", "rating", "category", "comments"} and 1 <= window[0]["rating"] <= 5


def test_missing_review_dataset_gives_503(api):
    r = httpx.get("http://stream-without-reviews:8004/stream_data", timeout=30)
    assert r.status_code == 503 and "could not be downloaded" in r.json()["detail"]


# ---------- dashboard
def test_dashboard_works_while_one_service_is_down(api):
    r = httpx.get("http://dashboard-without-orders:8003/dashboard", timeout=15)
    body = r.json()
    assert r.status_code == 200 and body["unavailable"] == ["total_orders"] and body["total_orders"] is None
    assert body["total_inventory_items"] == api.get("/dashboard").json()["total_inventory_items"]
