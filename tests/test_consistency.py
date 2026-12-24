"""System tests: every service owns its data, and stock, orders and transactions agree even when a call between services fails."""
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
import psycopg2
import pytest
from pymongo import MongoClient
from pymongo.errors import OperationFailure

from conftest import movements, stock, wait_for

INVENTORY, ORDERS, TRANSACTIONS = "http://inventory-service:8000", "http://order-service:8001", "http://transaction-service:8005"


def place(base, code, quantity):
    return httpx.post(f"{base}/orders/place", timeout=60, json={"customer_name": "Tester", "product_code": code, "quantity": quantity})


def change(code, amount, reference, **extra):
    return httpx.post(f"{INVENTORY}/internal/stock/change", timeout=30, json={
        "reference": reference, "product_code": code, "change": amount, "transaction_type": "Test", **extra})


def cancel(reference):
    return httpx.post(f"{INVENTORY}/internal/stock/cancel", timeout=30, json={"reference": reference}).json()


def orders_of(api, code):
    return api.get("/orders", params={"search": code}).json()["total"]


def total(api, path):
    return api.get(path, params={"limit": 1}).json()["total"]


def query(database, sql, *values):
    connection = psycopg2.connect(os.environ[database])
    try:
        with connection.cursor() as c:
            c.execute(sql, values)
            return c.fetchall()
    finally:
        connection.close()


def ref():
    return f"test:{uuid.uuid4().hex}"


@pytest.fixture(scope="module")
def mongo():
    return MongoClient(os.environ["MONGO_URL"])


# ---------- data ownership
@pytest.mark.parametrize("path", ["/internal/stock/low?below=5", "/internal/products/codes", "/internal/reviews", "/internal/clear"])
def test_internal_addresses_are_not_public(api, path):
    assert api.get(path).status_code == 404 and api.post(path).status_code == 404


@pytest.mark.parametrize("user,table", [("orders", "inventory"), ("transactions", "inventory"), ("inventory", "orders"), ("orders", "transactions")])
def test_a_service_cannot_read_the_tables_of_another(api, user, table):
    connection = psycopg2.connect(f"postgresql://{user}:password@postgres:5432/{table}")
    with connection.cursor() as c, pytest.raises(psycopg2.errors.InsufficientPrivilege):
        c.execute(f"select * from {table}")
    connection.close()


def test_mongo_users_are_limited_to_their_own_database(api):
    client = MongoClient("mongodb://stream:password@mongo:27017")
    client.stream.stream_state.find_one()
    for name, collection in (("collector", "reviews"), ("alerts", "alert_events")):
        with pytest.raises(OperationFailure, match="not authorized"):
            client[name][collection].find_one()


# ---------- the stock API
def test_repeating_a_stock_change_has_no_effect(api, product):
    code, reference = product(10), ref()
    with ThreadPoolExecutor(12) as pool:
        replies = list(pool.map(lambda _: change(code, -4, reference).json(), range(12)))
    assert [r["duplicate"] for r in replies].count(False) == 1 and {r["quantity"] for r in replies} == {6}
    assert sorted(t["change"] for t in movements(api, code)) == [-4, 10]


def test_repeating_a_change_that_used_the_last_units(api, product):
    """The repeat must report success, not 'insufficient stock'."""
    code, reference = product(4), ref()
    assert change(code, -4, reference).json() == {"quantity": 0, "duplicate": False}
    assert change(code, -4, reference).json() == {"quantity": 0, "duplicate": True}


@pytest.mark.parametrize("amount,status", [(-11, 400), (2_147_483_640, 400), (0, 400), (3_000_000_000, 422)])
def test_refused_stock_changes(api, product, amount, status):
    code = product(10)
    assert change(code, amount, ref()).status_code == status and stock(api, code) == 10
    assert change("no-such-code", 1, ref()).status_code == 404


def test_cancelling_returns_the_stock_once(api, product):
    code, reference = product(10), ref()
    change(code, -3, reference)
    assert wait_for(lambda: len(movements(api, code)) == 2, 5)
    assert cancel(reference) == {"reversed": True} and cancel(reference) == {"reversed": False}
    assert stock(api, code) == 10
    assert sorted(t["change"] for t in movements(api, code)) == [-3, 3, 10]
    assert change(code, -3, reference).status_code == 409 and stock(api, code) == 10


def test_cancelling_before_the_change_arrives_blocks_it(api, product):
    code, reference = product(10), ref()
    assert cancel(reference) == {"reversed": False}
    assert change(code, -3, reference).status_code == 409
    assert stock(api, code) == 10 and len(movements(api, code)) == 1


def test_low_stock_list_is_only_sent_when_it_changed(api, product):
    code = product(2)
    get = lambda tag=None: httpx.get(f"{INVENTORY}/internal/stock/low", params={"below": 5}, headers={"If-None-Match": tag} if tag else {})
    first = get().json()
    assert [code, "Test item", 2] in first["items"] and get(first["tag"]).status_code == 304
    change(code, 1, ref())
    second = get(first["tag"])
    assert second.status_code == 200 and [code, "Test item", 3] in second.json()["items"]


# ---------- transactions reach the transaction service
def test_a_transaction_is_recorded_once_however_often_it_is_sent(api):
    row = {"reference": ref(), "product_code": f"T-{uuid.uuid4().hex[:8]}", "change": 5, "transaction_type": "Test", "timestamp": "2025-01-01 00:00:00"}
    with ThreadPoolExecutor(10) as pool:
        send = lambda _: httpx.post(f"{TRANSACTIONS}/internal/transactions/record", json=[row], timeout=30).status_code
        assert set(pool.map(send, range(10))) == {200}
    assert api.get("/transactions", params={"search": row["product_code"]}).json()["total"] == 1


def test_changes_wait_while_the_transaction_service_is_away(api):
    """The product is added through a replica that can't reach the transaction service."""
    code = f"T-{uuid.uuid4().hex[:10]}"
    body = {"product_code": code, "name": "Waiting", "category": "Test", "quantity": 7, "price": 1}
    assert httpx.post("http://inventory-without-transactions:8000/inventory/add", json=body, timeout=30).status_code == 200
    assert wait_for(lambda: [t["change"] for t in api.get("/transactions", params={"search": code}).json()["transactions"]] == [7], 10)
    assert wait_for(lambda: query("INVENTORY_DB", "select bool_and(delivered) from stock_movements where product_code = %s", code) == [(True,)], 5)


def test_the_waiting_list_is_read_through_its_index(api):
    """Without the index every order would read the whole table of past stock changes."""
    source = open("/backend/inventory_service/relay.py", encoding="utf-8").read()
    sql = source.split('WAITING = text("""')[1].split('"""')[0].replace(":batch", "500")
    plan = query("INVENTORY_DB", f"set enable_seqscan = off; explain {sql}")
    assert any("ix_stock_movements_waiting" in line for (line,) in plan), plan


def test_a_manual_transaction_survives_a_crash_after_the_stock_changed(api, product):
    """The caller promised to record the transaction but never did."""
    code = product(5)
    change(code, 3, ref(), recorded_by_caller=True)
    assert len(api.get("/transactions", params={"search": code}).json()["transactions"]) <= 1
    assert wait_for(lambda: sum(t["change"] for t in api.get("/transactions", params={"search": code}).json()["transactions"]) == 8, 15)


def test_manual_transaction_with_a_lost_reply_counts_once(api, product):
    code = product(20)
    r = httpx.post("http://transactions-with-first-reply-lost:8005/transactions/add", timeout=30, json={
        "product_code": code, "change": -5, "transaction_type": "Correction", "timestamp": "2025-01-01 10:00:00"})
    assert r.status_code == 200 and r.json()["transaction"]["id"]
    time.sleep(11)          # the inventory service sends its own copy after ten seconds
    assert stock(api, code) == 15 and sorted(t["change"] for t in movements(api, code)) == [-5, 20]


# ---------- orders when the inventory service fails
def unfinished():
    return query("ORDERS_DB", "select count(*) from order_requests")[0][0]


def test_order_with_a_lost_reply_is_placed_once(api, product):
    code = product(20)
    assert place("http://orders-with-first-reply-lost:8001", code, 3).status_code == 200
    assert stock(api, code) == 17 and orders_of(api, code) == 1
    assert sorted(t["change"] for t in movements(api, code)) == [-3, 20]


def test_lost_reply_for_the_last_units_is_still_an_order(api, product):
    code = product(3)
    assert place("http://orders-with-first-reply-lost:8001", code, 3).status_code == 200
    assert stock(api, code) == 0 and orders_of(api, code) == 1


def test_order_without_any_reply_gives_the_stock_back(api, product):
    """The stock was reduced, but the order service never heard about it."""
    code = product(20)
    r = place("http://orders-with-all-replies-lost:8001", code, 3)
    assert r.status_code == 503 and "inventory service" in r.json()["detail"]
    assert wait_for(lambda: stock(api, code) == 20 and unfinished() == 0, 15)
    assert orders_of(api, code) == 0 and sum(t["change"] for t in movements(api, code)) == 20


def test_order_while_the_inventory_service_is_down(api, product):
    code = product(20)
    assert place("http://orders-without-inventory:8001", code, 3).status_code == 503
    assert httpx.get("http://orders-without-inventory:8001/orders", params={"limit": 1}, timeout=10).status_code == 200
    assert wait_for(lambda: unfinished() == 0, 15)
    assert stock(api, code) == 20 and orders_of(api, code) == 0 and len(movements(api, code)) == 1


def test_order_service_crash_after_the_stock_was_reduced(api, product):
    """A replica died between reducing the stock and saving the order: only its request is left."""
    code, reference = product(9), ref()
    change(code, -9, reference)
    connection = psycopg2.connect(os.environ["ORDERS_DB"])
    with connection, connection.cursor() as c:
        c.execute("insert into order_requests values (%s, now())", (reference,))
    connection.close()
    assert wait_for(lambda: stock(api, code) == 9 and unfinished() == 0, 10)
    assert orders_of(api, code) == 0


def test_refused_order_leaves_nothing_behind(api, product):
    code = product(2)
    assert place(ORDERS, code, 3).status_code == 400 and place(ORDERS, "no-such-code", 1).status_code == 404
    assert unfinished() == 0


# ---------- alerts
def test_alert_list_while_the_inventory_service_is_down(api):
    assert httpx.get("http://alerts-without-inventory:8006/alerts", timeout=30).status_code == 503
    assert httpx.get("http://alerts-without-inventory:8006/alerts/events", timeout=30).status_code == 200


def test_a_replica_that_cannot_check_the_stock_hands_over(api, product, mongo):
    code = product(6)
    time.sleep(1.5)
    broken = MongoClient(os.environ["MONGO_URL"]).alerts.alert_state
    cursor = api.get("/alerts/events").json()["cursor"]
    for _ in range(3):      # give every replica, also the broken one, chances to take the lease
        broken.update_one({"_id": "monitor"}, {"$set": {"holder": "nobody", "expires": datetime.now(timezone.utc)}})
        time.sleep(1)
    change(code, -3, ref())
    seen = lambda: [e for e in api.get("/alerts/events", params={"after": cursor}).json()["events"] if e["product_code"] == code]
    assert wait_for(seen, 15)


# ---------- imports into three services
def csv_file(*codes):
    return {"file": ("a.csv", "product_code,name,quantity,price\n" + "".join(f"{c},Import,6,1\n" for c in codes))}


def clean_up_retail(api):
    api.post("/clear-all-data")


def test_import_with_a_lost_reply_is_saved_once(api):
    codes = [f"T-{uuid.uuid4().hex[:10]}" for _ in range(3)]
    r = httpx.post("http://collector-with-replies-lost:8002/inventory/upload", files=csv_file(*codes), timeout=60)
    assert r.status_code == 200 and r.json()["added"] == 3
    for code in codes:
        assert stock(api, code) == 6 and [t["change"] for t in movements(api, code)] == [6]


def test_failed_import_leaves_no_trace(api, mongo):
    """The transactions were sent already when the order service turned out to be away."""
    clean_up_retail(api)
    r = httpx.post("http://collector-without-orders:8002/inventory/load-online-retail", timeout=60)
    assert r.status_code == 503 and "order service" in r.json()["detail"]
    assert wait_for(lambda: mongo.collector.imports.count_documents({"state": "running"}) == 0, 60)
    assert [total(api, p) for p in ("/inventory/analyze", "/orders", "/transactions")] == [0, 0, 0]
    assert api.post("/inventory/load-online-retail").status_code == 200          # and it can simply be tried again
    clean_up_retail(api)


def test_import_of_a_crashed_replica_is_rolled_back(api, mongo):
    before = total(api, "/transactions"), total(api, "/orders")
    batch = f"import-{uuid.uuid4().hex[:12]}"
    mongo.collector.imports.insert_one({"_id": batch, "state": "running", "started": datetime.now(timezone.utc)})
    headers = {"Content-Type": "text/csv"}
    sent = httpx.post(f"{TRANSACTIONS}/internal/transactions/import", params={"batch": batch}, content=b"A1,5,Add Inventory,2025-01-01\n" * 100, headers=headers)
    assert sent.json() == {"added": 100}
    httpx.post(f"{ORDERS}/internal/orders/import", params={"batch": batch}, content=b"Customer 1,A1,5,Pending\n", headers=headers).raise_for_status()
    assert wait_for(lambda: mongo.collector.imports.find_one({"_id": batch})["state"] == "rolled back", 20)
    assert (total(api, "/transactions"), total(api, "/orders")) == before
    # a late request of the dead replica is refused
    late = httpx.post(f"{INVENTORY}/internal/products/import", params={"reference": batch}, content=b"A1,Late,Test,5,1\n", headers=headers)
    assert late.status_code == 409 and api.get("/inventory/analyze", params={"search": "A1"}).json()["total"] == 0


def test_import_is_refused_when_a_code_appeared_meanwhile(api, product):
    code, new = product(5), f"T-{uuid.uuid4().hex[:10]}"
    r = httpx.post(f"{INVENTORY}/internal/products/import", params={"reference": ref()}, headers={"Content-Type": "text/csv"},
                   content=f"{new},New,Test,1,1\n{code},Again,Test,9,1\n".encode())
    assert r.status_code == 409 and stock(api, code) == 5
    assert api.get("/inventory/analyze", params={"search": new}).json()["total"] == 0


def test_special_characters_survive_an_upload(api):
    code = f"T-{uuid.uuid4().hex[:10]}"
    text = f'product_code,name,quantity,price\n{code},"Lamp, 3"" ""blue"" – lámpara",2,1.25\n'
    assert api.post("/inventory/upload", files={"file": ("a.csv", text.encode())}).json()["added"] == 1
    assert api.get("/inventory/analyze", params={"search": code}).json()["inventory_items"][0]["name"] == 'Lamp, 3" "blue" – lámpara'


# ---------- reviews are collected by the data collection service
def test_stream_shows_what_the_collection_service_stored(api, mongo):
    page = httpx.get("http://load-online-retail-service:8002/internal/reviews", params={"after": 27, "limit": 5}, timeout=30).json()
    assert [r["id"] for r in page["reviews"]] == [28, 29] and page["total"] == 30
    shown = api.get("/stream_data").json()[-1]
    stored = mongo.collector.reviews.find_one({"_id": shown["id"]})
    assert shown == {"id": stored.pop("_id"), **stored}
    assert "reviews" not in mongo.stream.list_collection_names()


def test_stream_goes_on_while_the_collection_service_is_away(api):
    newest = [httpx.get("http://stream-with-dying-collector:8004/stream_data", timeout=60).json()[-1]["id"] for _ in range(2)]
    assert (newest[1] - newest[0]) % 30 == 1
