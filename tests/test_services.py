"""System tests: every request goes through the real API gateway to the real images."""
import io
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd
import pytest
from pymongo import MongoClient

from conftest import GATEWAY, movements, stock, wait_for


def order(api, code, quantity, customer="Tester"):
    return api.post("/orders/place", json={"customer_name": customer, "product_code": code, "quantity": quantity})


def events_after(api, cursor, code):
    return [e for e in api.get("/alerts/events", params={"after": cursor}).json()["events"] if e["product_code"] == code]


@pytest.fixture(scope="module")
def mongo():
    return MongoClient(os.environ["MONGO_URL"])


# ---------- API gateway
def test_gateway_unknown_route_is_json_404(api):
    r = api.get("/nope")
    assert r.status_code == 404 and "detail" in r.json()


@pytest.mark.parametrize("path", ["/dashboard", "/alerts", "/orders", "/nope"])
def test_gateway_allows_the_browser(api, path):
    assert api.get(path, headers={"Origin": "http://localhost"}).headers.get_list("access-control-allow-origin") == ["*"]


# ---------- orders
def test_order_updates_stock_and_records_transaction(api, product):
    code = product(20)
    assert order(api, code, 3).status_code == 200
    assert stock(api, code) == 17
    assert sorted(t["change"] for t in movements(api, code)) == [-3, 20]


@pytest.mark.parametrize("quantity,status", [(21, 400), (0, 422), (-5, 422)])
def test_bad_order_changes_nothing(api, product, quantity, status):
    code = product(20)
    assert order(api, code, quantity).status_code == status
    assert stock(api, code) == 20 and len(movements(api, code)) == 1


def test_unknown_product_is_rejected(api):
    assert order(api, "no-such-code", 1).status_code in (400, 404)


def test_parallel_orders_never_oversell(api, product):
    """80 orders at once on one product with 50 units, spread over several replicas."""
    code = product(50)
    with httpx.Client(base_url=GATEWAY, timeout=30, limits=httpx.Limits(max_connections=80)) as c, ThreadPoolExecutor(80) as pool:
        codes = list(pool.map(lambda _: order(c, code, 1).status_code, range(80)))
    assert codes.count(200) == 50 and codes.count(400) == 30
    assert stock(api, code) == 0
    assert sum(t["change"] for t in movements(api, code)) == 0


# ---------- transactions
def transact(api, code, change):
    return api.post("/transactions/add", json={"product_code": code, "change": change, "transaction_type": "Correction",
                                               "timestamp": "2025-01-01 10:00:00"})


def test_transaction_changes_stock(api, product):
    code = product(20)
    assert transact(api, code, -5).status_code == 200 and stock(api, code) == 15
    assert transact(api, code, 7).status_code == 200 and stock(api, code) == 22
    assert sum(t["change"] for t in movements(api, code)) == 22


@pytest.mark.parametrize("change,status", [(-21, 400), (0, 400), (2_147_483_647, 400)])
def test_bad_transaction_changes_nothing(api, product, change, status):
    code = product(20)
    assert transact(api, code, change).status_code == status
    assert stock(api, code) == 20 and len(movements(api, code)) == 1


def test_transaction_for_unknown_product(api):
    assert transact(api, "no-such-code", 5).status_code == 404
    assert movements(api, "no-such-code") == []


def test_parallel_orders_and_transactions_stay_consistent(api, product):
    """Orders and transactions use different services but the same row."""
    code = product(30)
    with httpx.Client(base_url=GATEWAY, timeout=30, limits=httpx.Limits(max_connections=60)) as c, ThreadPoolExecutor(60) as pool:
        run = lambda i: (order(c, code, 1) if i % 2 else transact(c, code, -1)).status_code
        codes = list(pool.map(run, range(60)))
    assert codes.count(200) == 30 and codes.count(400) == 30
    assert stock(api, code) == 0 and sum(t["change"] for t in movements(api, code)) == 0


def test_transaction_can_trigger_an_alert(api, product):
    code = product(8)
    assert transact(api, code, -4).status_code == 200
    assert wait_for(lambda: events_after(api, 1, code), 5)


# ---------- alert service
def test_alert_threshold_is_fewer_than_five(api, product):
    five, four = product(5), product(4)
    listed = lambda c: api.get("/alerts", params={"search": c}).json()
    assert listed(five)["total"] == 0 and listed(four)["total"] == 1
    assert listed(four)["threshold"] == 5


def test_alert_within_one_second_and_only_once(api, product):
    code = product(6)
    time.sleep(1.5)
    cursor = api.get("/alerts/events").json()["cursor"]
    assert order(api, code, 1).status_code == 200            # 5 left: no alert
    time.sleep(1.5)
    assert events_after(api, cursor, code) == []
    assert order(api, code, 1).status_code == 200            # 4 left: alert
    started = time.time()
    found = wait_for(lambda: events_after(api, cursor, code), 5)
    delay = time.time() - started
    assert found and found[0]["quantity"] == 4
    assert delay <= 1.0, f"alert took {delay:.2f}s"
    order(api, code, 1)
    time.sleep(1.5)
    assert len(events_after(api, cursor, code)) == 1          # several replicas, still one event


def test_alert_fires_again_after_restock(api, product):
    code = product(3)
    assert wait_for(lambda: events_after(api, 1, code), 5)
    scan = lambda n: api.post("/inventory/scan", json={"device_id": "t", "product_code": code, "change": n})
    assert scan(10).status_code == 200
    time.sleep(1.5)
    assert scan(-10).status_code == 200
    assert wait_for(lambda: len(events_after(api, 1, code)) == 2, 5)


def test_another_replica_takes_over_the_monitor(api, product, mongo):
    code = product(6)
    time.sleep(1.5)
    # The lease now belongs to a replica that no longer exists
    mongo.alerts.alert_state.update_one({"_id": "monitor"}, {"$set": {
        "holder": "dead-replica", "expires": datetime.now(timezone.utc) + timedelta(seconds=4)}})
    order(api, code, 3)
    assert wait_for(lambda: events_after(api, 1, code), 10)
    assert mongo.alerts.alert_state.find_one({"_id": "monitor"})["holder"] != "dead-replica"


# ---------- inventory analysis
def test_report_numbers(api, product):
    category = f"Cat-{uuid.uuid4().hex[:8]}"
    for quantity in (9, 10, 50):
        product(quantity, price=2.5, category=category)
    body = api.get("/inventory/report").json()
    row = next(c for c in body["categories"] if c["category"] == category)
    assert row == {"category": category, "products": 3, "units": 69, "value": 172.5, "low_stock": 1, "low_stock_percent": 33.3}
    assert body["low_stock_threshold"] == 10
    for key in ("products", "units", "low_stock"):
        assert body["totals"][key] == sum(c[key] for c in body["categories"])


def test_low_stock_is_fewer_than_ten(api, product):
    nine, ten = product(9), product(10)
    total = lambda c: api.get("/inventory/low-stock", params={"search": c}).json()["total"]
    assert total(nine) == 1 and total(ten) == 0


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_chart_is_a_png(api, theme):
    r = api.get("/inventory/report/chart.png", params={"theme": theme})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n" and len(r.content) > 5000


def test_parallel_charts(api):
    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(lambda _: api.get("/inventory/report/chart.png").status_code, range(16))) == {200}


# ---------- data collection
def upload(api, name, content):
    return api.post("/inventory/upload", files={"file": (name, content)})


def test_csv_upload_reports_every_row(api, product):
    known, new = product(7), f"U-{uuid.uuid4().hex[:8]}"
    text = f"product_code,name,quantity,price\n{new},Upload item,12,1.5\n{new},Again,1,1\n{known},Known,99,1\n,No code,1,1\nX,Bad,abc,1\n"
    body = upload(api, "items.csv", text.encode()).json()
    assert body == {"rows": 5, "added": 1, "skipped": {"missing": 1, "invalid": 1, "duplicate": 1, "existing": 1}}
    assert stock(api, new) == 12 and stock(api, known) == 7
    assert [t["change"] for t in movements(api, new)] == [12]


def test_excel_upload(api):
    code, buffer = f"0{uuid.uuid4().int % 10**9}", io.BytesIO()
    pd.DataFrame({"SKU": [code], "Description": ["x"], "Qty": [3], "UnitPrice": [2]}).to_excel(buffer, index=False)
    assert upload(api, "items.xlsx", buffer.getvalue()).json()["added"] == 1
    assert stock(api, code) == 3


@pytest.mark.parametrize("name,content", [("a.pdf", b"x"), ("a.xlsx", b"not excel"), ("a.csv", b"foo,bar\n1,2\n"), ("a.csv", b"")])
def test_unusable_file_gives_400(api, name, content):
    r = upload(api, name, content)
    assert r.status_code == 400 and r.json()["detail"]


def test_scan_moves_stock_and_is_stored_in_mongo(api, product, mongo):
    code, scan_id = product(10), uuid.uuid4().hex
    body = {"device_id": "gate-1", "product_code": code, "change": -4, "scan_id": scan_id}
    assert api.post("/inventory/scan", json=body).json()["quantity"] == 6
    repeat = api.post("/inventory/scan", json=body).json()
    assert repeat["duplicate"] and stock(api, code) == 6
    assert mongo.collector.iot_scans.count_documents({"product_code": code}) == 1


def test_bad_scans(api, product):
    code = product(2)
    send = lambda c, n: api.post("/inventory/scan", json={"device_id": "g", "product_code": c, "change": n}).status_code
    assert [send(code, -3), send(code, 0), send("no-such-code", 1)] == [400, 400, 404]
    assert stock(api, code) == 2


def test_retail_import(api):
    r = api.post("/inventory/load-online-retail")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["message"].startswith("4 items added to inventory, 2 orders created, and 8 transactions")
    assert body["rows"] == 8 and body["skipped"] == {"duplicate": 1, "invalid": 1, "existing": 0}
    assert [stock(api, f"RT-{n}") for n in (1, 2, 3, 4)] == [5, 7, 1, 0]
    assert api.get("/inventory/analyze", params={"search": "rt-1"}).json()["total"] == 1       # three rows, one product
    assert sorted(t["change"] for t in movements(api, "RT-1")) == [-6, 5, 6]


# ---------- stream (MongoDB)
def test_reviews_are_cleaned_and_stored_in_mongo(api, mongo):
    api.get("/stream_data")
    assert mongo.collector.reviews.count_documents({}) == 30
    assert mongo.collector.reviews.find_one({"_id": 1})["comments"] == "It’s review number 1"


def test_stream_moves_one_review_at_a_time_across_replicas(api):
    newest = [api.get("/stream_data").json()[-1]["id"] for _ in range(6)]
    assert all((b - a) % 30 == 1 for a, b in zip(newest, newest[1:]))


# ---------- dashboard
def test_dashboard_matches_the_services(api, product):
    movements(api, product(1))
    body = api.get("/dashboard").json()
    total = lambda path: api.get(path, params={"limit": 1}).json()["total"]
    assert body == {
        "total_inventory_items": total("/inventory/analyze"), "total_transactions": total("/transactions"),
        "total_orders": total("/orders"), "total_alerts": total("/alerts"), "unavailable": [],
    }


def test_zz_clear_all_data(api):
    """Runs last: empties the test database."""
    assert api.post("/clear-all-data").status_code == 200
    body = api.get("/dashboard").json()
    assert [body[k] for k in ("total_inventory_items", "total_transactions", "total_orders", "total_alerts")] == [0] * 4
    assert api.get("/inventory/report").json()["totals"]["products"] == 0
    assert api.get("/inventory/report/chart.png").status_code == 200
