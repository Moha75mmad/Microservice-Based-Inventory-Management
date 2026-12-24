"""Bulk import into three services: it is either saved completely or leaves no trace.

Transactions and orders are sent first and products last. Saving the products in inventory-service is the point
where the import becomes final. If an error happens before that, or this service fails, the rest is deleted by the same id.
"""
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from internal_api import ServiceError, call
from mongo import mongo

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8000")
ORDER_URL = os.getenv("ORDER_URL", "http://order-service:8001")
TRANSACTION_URL = os.getenv("TRANSACTION_URL", "http://transaction-service:8005")
LOCK_SECONDS = 30
CHUNK = 50_000

log = logging.getLogger("uvicorn.error")
locks = mongo["locks"]
imports = mongo["imports"]


@contextmanager
def data_lock():
    """Across all replicas, only one import or clean-up runs at a time"""
    me = uuid.uuid4().hex
    until = lambda: datetime.now(timezone.utc) + timedelta(seconds=LOCK_SECONDS)
    try:
        locks.update_one({"_id": "data", "expires": {"$lt": datetime.now(timezone.utc)}}, {"$set": {"holder": me, "expires": until()}}, upsert=True)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Another import is running. Try again when it has finished.")

    done = threading.Event()

    def renew():
        while not done.wait(LOCK_SECONDS / 6):
            try:
                locks.update_one({"_id": "data", "holder": me}, {"$set": {"expires": until()}})
            except Exception as e:
                log.error("The import lock could not be renewed: %s", e)

    threading.Thread(target=renew, daemon=True).start()
    try:
        settle_unfinished()
        yield
    finally:
        done.set()
        locks.delete_one({"_id": "data", "holder": me})


def settle(reference):
    """Settles an unfinished import. Returns True if the products were saved"""
    applied = call("inventory", "POST", f"{INVENTORY_URL}/internal/products/import/settle", json={"reference": reference}).json()["applied"]
    if not applied:
        call("order", "POST", f"{ORDER_URL}/internal/orders/import/cancel", params={"batch": reference}, timeout=60)
        call("transaction", "POST", f"{TRANSACTION_URL}/internal/transactions/import/cancel", params={"batch": reference}, timeout=60)
    imports.update_one({"_id": reference}, {"$set": {"state": "done" if applied else "rolled back"}})
    return applied


def settle_unfinished():
    for document in list(imports.find({"state": "running"})):
        log.warning("Import %s did not finish. Saved: %s", document["_id"], settle(document["_id"]))


class Janitor(threading.Thread):
    """An import left half done by a failed replica is settled without any action from the user"""

    def __init__(self):
        super().__init__(daemon=True)

    def run(self):
        while True:
            time.sleep(5)
            try:
                if imports.find_one({"state": "running"}):
                    with data_lock():
                        pass
            except HTTPException as e:
                if e.status_code != 409:  # 409 means that import is still running
                    log.error("An unfinished import will be settled later: %s", e.detail)
            except Exception as e:
                log.error("An unfinished import will be settled later: %s", e)


def to_csv(df):
    return df.to_csv(index=False, header=False).encode()


def send(products, transactions, orders=None):
    """Must be called inside data_lock"""
    if products.empty:
        return
    reference = f"import-{uuid.uuid4().hex[:12]}"
    headers = {"Content-Type": "text/csv"}
    imports.insert_one({"_id": reference, "state": "running", "started": datetime.now(timezone.utc), "products": len(products)})
    try:
        for start in range(0, len(transactions), CHUNK):
            call("transaction", "POST", f"{TRANSACTION_URL}/internal/transactions/import", retry=False, timeout=60, headers=headers,
                 params={"batch": reference}, content=to_csv(transactions.iloc[start:start + CHUNK]))
        if orders is not None and len(orders):
            call("order", "POST", f"{ORDER_URL}/internal/orders/import", retry=False, timeout=60, headers=headers,
                 params={"batch": reference}, content=to_csv(orders))
        call("inventory", "POST", f"{INVENTORY_URL}/internal/products/import", retry=False, timeout=120, headers=headers,
             params={"reference": reference}, content=to_csv(products))
    except ServiceError:
        # The products may have been saved and only the answer lost
        if settle(reference):
            return
        raise
    imports.update_one({"_id": reference}, {"$set": {"state": "done"}})


def existing_codes():
    return set(call("inventory", "GET", f"{INVENTORY_URL}/internal/products/codes", timeout=30).json())


def clear_all():
    """Must be called inside data_lock. Transactions are deleted last, because inventory-service may send some until then"""
    call("order", "POST", f"{ORDER_URL}/internal/clear", timeout=60)
    call("inventory", "POST", f"{INVENTORY_URL}/internal/clear", timeout=60)
    call("transaction", "POST", f"{TRANSACTION_URL}/internal/clear", timeout=60)
