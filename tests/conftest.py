import os
import time
import uuid

import httpx
import pytest

GATEWAY = os.getenv("GATEWAY_URL", "http://gateway:8080")
READY = ["/dashboard", "/alerts", "/inventory/analyze", "/orders", "/transactions", "/stream_data"]


@pytest.fixture(scope="session")
def api():
    client = httpx.Client(base_url=GATEWAY, timeout=30)
    deadline = time.time() + 90
    waiting = READY
    while waiting:
        assert time.time() < deadline, f"Not ready: {waiting}"
        try:
            waiting = [p for p in waiting if client.get(p).status_code != 200]
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    yield client


@pytest.fixture
def product(api):
    """Creates a product with a unique code and returns that code."""
    def create(quantity=20, price=2.0, category="Test", name="Test item"):
        code = f"T-{uuid.uuid4().hex[:10]}"
        r = api.post("/inventory/add", json={"product_code": code, "name": name, "category": category,
                                             "quantity": quantity, "price": price})
        assert r.status_code == 200, r.text
        return code
    return create


def stock(api, code):
    items = api.get("/inventory/analyze", params={"search": code}).json()["inventory_items"]
    return next(i["quantity"] for i in items if i["product_code"] == code)


def movements(api, code):
    """The transactions of a product. The inventory service sends them a moment after the stock changed,
    so this waits until they add up to the stock (at most five seconds)."""
    read = lambda: api.get("/transactions", params={"search": code, "limit": 500}).json()["transactions"]
    if api.get("/inventory/analyze", params={"search": code}).json()["total"]:
        wait_for(lambda: sum(t["change"] for t in read()) == stock(api, code), 5)
    return read()


def wait_for(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    return None
