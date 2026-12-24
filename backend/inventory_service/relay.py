import logging
import os
import threading
import time

from sqlalchemy import text

from database import commit_with_next, engine
from internal_api import call

TRANSACTION_URL = os.getenv("TRANSACTION_URL", "http://transaction-service:8005")
BATCH = 500
POLL_SECONDS = 0.5
GATHER_SECONDS = 0.02  # under heavy load, several changes are sent together
KEEP_DAYS = 7

log = logging.getLogger("uvicorn.error")

# The condition "delivered IS FALSE" must match the index condition in models.py exactly, otherwise the whole table is read every time
WAITING = text("""
    SELECT id, reference, product_code, change, transaction_type, timestamp FROM stock_movements
    WHERE delivered IS FALSE AND deliver_after <= now() ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED
""")


class Relay(threading.Thread):
    """Delivers the saved stock changes to transaction-service.

    If that service is down, the rows stay in the database and are sent when it is back.
    The receiver ignores a reference it already has, so sending twice is safe.
    """

    def __init__(self):
        super().__init__(daemon=True)
        self.wake = threading.Event()
        self.purged = 0.0

    def run(self):
        while True:
            if self.wake.wait(POLL_SECONDS):
                time.sleep(GATHER_SECONDS)
            self.wake.clear()
            try:
                while self.deliver():
                    pass
                self.purge()
            except Exception as e:
                log.error("Stock movements are waiting for the transaction service: %s", getattr(e, "detail", e))
                # The rows have been released. If the problem is in this replica only, another one sends them in the meantime
                time.sleep(3)

    def deliver(self):
        with engine.begin() as connection:
            rows = connection.execute(WAITING, {"batch": BATCH}).mappings().all()
            if not rows:
                return False
            records = [{k: v for k, v in row.items() if k != "id"} for row in rows]
            call("transaction", "POST", f"{TRANSACTION_URL}/internal/transactions/record", retry=False, json=records)
            commit_with_next(connection)  # if this is lost, only these rows are sent again
            connection.execute(text("UPDATE stock_movements SET delivered = true WHERE id = ANY(:ids)"), {"ids": [r["id"] for r in rows]})
        return len(rows) == BATCH

    def purge(self):
        if time.monotonic() - self.purged < 3600:
            return
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM stock_movements WHERE delivered AND created < now() - make_interval(days => :days)"), {"days": KEEP_DAYS})
        self.purged = time.monotonic()
