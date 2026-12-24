"""Live test: kill the primary database while orders are coming in, and check that nothing confirmed is lost.

    python tests/failover.py postgres
    python tests/failover.py mongo

It runs against the deployed system (kubectl and http://localhost:8000), uses one product of its own
(ZZHA-...) and removes that product's rows at the end.
"""
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

GATEWAY = "http://127.0.0.1:8000"      # "localhost" first tries IPv6 on Windows, which is slow
WORKERS = 8
BEFORE, AFTER, LIMIT = 5, 10, 90      # seconds of load before the kill, of success after it, and at most in total


def request(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    call = urllib.request.Request(GATEWAY + path, data, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=30) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        return error.code, None
    except (OSError, ValueError):
        return 0, None


def kubectl(*args):
    return subprocess.run(["kubectl", *args], check=True, capture_output=True, text=True).stdout.strip()


def postgres_primary():
    return kubectl("get", "cluster", "warehouse-db", "-o", "jsonpath={.status.currentPrimary}")


def mongo_primary():
    for n in range(3):
        try:
            if kubectl("exec", f"mongo-{n}", "--", "mongosh", "--quiet", "--eval", "db.hello().isWritablePrimary") == "true":
                return f"mongo-{n}"
        except subprocess.CalledProcessError:
            pass
    return None


class Load:
    """Sends requests without a pause and remembers when each one was answered, and how."""

    def __init__(self, send):
        self.send, self.results, self.lock, self.stop = send, [], threading.Lock(), threading.Event()
        self.threads = [threading.Thread(target=self.run, daemon=True) for _ in range(WORKERS)]
        for thread in self.threads:
            thread.start()

    def run(self):
        while not self.stop.is_set():
            started = time.monotonic()
            name, ok = self.send()
            with self.lock:
                self.results.append((time.monotonic(), ok, name, time.monotonic() - started))
            if not ok:
                time.sleep(0.2)

    def finish(self, killed):
        """Goes on until everything has worked for a while, then returns (all results, seconds without any success)."""
        while time.monotonic() - killed < LIMIT:
            time.sleep(0.5)
            with self.lock:
                failures = [t for t, ok, *_ in self.results if not ok]
                recent = [ok for t, ok, *_ in self.results if t > time.monotonic() - 2]
            if recent and all(recent) and time.monotonic() - max([killed, *failures]) > AFTER:
                break
        self.stop.set()
        for thread in self.threads:
            thread.join(40)
        good = sorted(t for t, ok, *_ in self.results if ok)
        assert good and good[-1] > killed + 1, "The system did not recover"
        return self.results, max(b - a for a, b in zip(good, good[1:]))


def kill(pod):
    print(f"Killing {pod}")
    kubectl("delete", "pod", pod, "--grace-period=0", "--force")
    return time.monotonic()


def report(results, gap):
    slowest = max(r[3] for r in results if r[1])
    print(f"  {len(results)} requests, {sum(not ok for _, ok, *_ in results)} refused; longest time without an answer {gap:.1f} s; slowest accepted request {slowest:.1f} s")


def eventually(check, seconds=40):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "Stock, orders and transactions do not agree"
        time.sleep(1)


def rows(path, key, code):
    found = []
    while True:
        status, body = request(f"{path}?search={code}&limit=500&offset={len(found)}")
        assert status == 200
        found += body[key]
        if len(found) >= body["total"] or not body[key]:
            return found


def test_postgres():
    code, start = f"ZZHA-{uuid.uuid4().hex[:8]}", 1_000_000
    assert request("/inventory/add", {"product_code": code, "name": "Failover test", "category": "Test", "quantity": start, "price": 1})[0] == 200
    old = postgres_primary()
    try:
        def order():
            name = uuid.uuid4().hex
            return name, request("/orders/place", {"customer_name": name, "product_code": code, "quantity": 1})[0] == 200

        load = Load(order)
        time.sleep(BEFORE)
        results, gap = load.finish(kill(old))
        report(results, gap)
        new = postgres_primary()
        print(f"  primary before: {old}, now: {new}")
        assert new != old

        stock = lambda: rows("/inventory/analyze", "inventory_items", code)[0]["quantity"]
        orders = lambda: rows("/orders", "orders", code)
        time.sleep(3)
        eventually(lambda: stock() == start - len(orders()))
        eventually(lambda: sum(t["change"] for t in rows("/transactions", "transactions", code)) == stock())
        saved = [o["customer_name"] for o in orders()]
        confirmed = {name for _, ok, name, _ in results if ok}
        print(f"  confirmed orders: {len(confirmed)}, saved: {len(saved)}, lost: {len(confirmed - set(saved))}, saved twice: {len(saved) - len(set(saved))}")
        assert confirmed <= set(saved) and len(saved) == len(set(saved))
    finally:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        from warehouse_db import psql
        for database, table in (("orders", "orders"), ("inventory", "stock_movements"), ("inventory", "inventory"), ("transactions", "transactions")):
            psql(database, "-c", f"DELETE FROM {table} WHERE product_code = '{code}'")


def test_mongo():
    old = mongo_primary()
    load = Load(lambda: (None, request("/stream_data")[0] == 200))
    time.sleep(BEFORE)
    results, gap = load.finish(kill(old))
    report(results, gap)
    new = mongo_primary()
    print(f"  primary before: {old}, now: {new}")
    assert new and request("/alerts/events")[0] == 200


if __name__ == "__main__":
    tests = {"postgres": test_postgres, "mongo": test_mongo}
    if len(sys.argv) != 2 or sys.argv[1] not in tests:
        sys.exit(__doc__)
    tests[sys.argv[1]]()
    print("PASSED")
