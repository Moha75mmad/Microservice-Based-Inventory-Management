import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from internal_api import call
from mongo import handle_mongo_errors, mongo

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8000")

# Critical stock level: a product below this number raises an alert
ALERT_THRESHOLD = int(os.getenv("ALERT_THRESHOLD", "5"))
CHECK_INTERVAL = float(os.getenv("CHECK_INTERVAL_SECONDS", "0.5"))
LEASE_SECONDS = 5
KEEP_DAYS = 7  # how long alert events are kept

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("alert-service")

events = mongo["alert_events"]    # alert events
low = mongo["alert_low"]          # products that have already raised an alert
state = mongo["alert_state"]      # the replica that is in charge of monitoring


class StockMonitor(threading.Thread):
    """Gets the list of low products from inventory-service and records an alert event for each new one.

    Only one replica does the monitoring. If it fails, another one carries on from the same point
    within a few seconds, because the state is in MongoDB.
    """

    def __init__(self):
        super().__init__(daemon=True)
        self.me = uuid.uuid4().hex
        self.leading = False
        self.tag = None  # version of the last list that was checked

    def run(self):
        while True:
            try:
                leader = self.lead()
                if leader:
                    self.check(started=leader.get("started", False))
            except Exception as e:
                self.tag = None
                log.error("Stock check failed, trying again: %s", getattr(e, "detail", e))
                self.step_down()
            time.sleep(CHECK_INTERVAL)

    def step_down(self):
        """The problem may be in this replica only, so another one takes over the monitoring"""
        try:
            state.update_one({"_id": "monitor", "holder": self.me}, {"$set": {"expires": datetime.now(timezone.utc)}})
        except Exception as e:
            log.error("MongoDB is not available: %s", e)
        time.sleep(2)

    def lead(self):
        """Takes or renews the monitoring lease. Returns None if another replica is in charge"""
        now = datetime.now(timezone.utc)
        try:
            doc = state.find_one_and_update(
                {"_id": "monitor", "$or": [{"holder": self.me}, {"expires": {"$lt": now}}]},
                {"$set": {"holder": self.me, "expires": now + timedelta(seconds=LEASE_SECONDS)}},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            doc = None
        if bool(doc) != self.leading:
            self.leading = bool(doc)
            self.tag = None
            log.info("This replica %s the stock monitor", "runs" if doc else "no longer runs")
        return doc

    def check(self, started):
        # If the list has not changed since the last check, the answer is an empty 304
        response = call(
            "inventory", "GET", f"{INVENTORY_URL}/internal/stock/low", accept=(200, 304),
            params={"below": ALERT_THRESHOLD}, headers={"If-None-Match": self.tag} if self.tag else {},
        )
        if response.status_code == 304:
            return
        body = response.json()
        is_low = {code: (name, quantity) for code, name, quantity in body["items"]}
        known = {d["_id"] for d in low.find({}, {"_id": 1})}

        recovered = list(known - is_low.keys())
        if recovered:
            low.delete_many({"_id": {"$in": recovered}})
        found = [code for code in is_low if code not in known]
        if not started:
            # First start: products that are already low do not raise new alerts
            if found:
                low.insert_many([{"_id": code} for code in found], ordered=False)
            state.update_one({"_id": "monitor", "holder": self.me}, {"$set": {"started": True}})
            log.info("Watching stock levels. Threshold %s, already low: %s", ALERT_THRESHOLD, len(is_low))
        elif found:
            self.record(found, is_low)
        self.tag = body["tag"]

    def record(self, codes, is_low):
        last = events.find_one(sort=[("_id", -1)])
        now = datetime.now(timezone.utc)
        # The id is based on time, so it always increases
        first_id = max(time.time_ns() // 1000, last["_id"] + 1 if last else 0)
        events.insert_many([
            {
                "_id": first_id + n,
                "product_code": code,
                "name": is_low[code][0],
                "quantity": is_low[code][1],
                "message": f"Low stock warning for {is_low[code][0]} (Code: {code})",
                "created": now,
            }
            for n, code in enumerate(codes)
        ])
        low.insert_many([{"_id": code} for code in codes], ordered=False)
        if len(codes) > 20:
            log.warning("Low stock: %s products dropped below %s", len(codes), ALERT_THRESHOLD)
        else:
            for code in codes:
                log.warning("Low stock: %s has %s left", code, is_low[code][1])


monitor = StockMonitor()


@asynccontextmanager
async def lifespan(app):
    events.create_index("created", expireAfterSeconds=KEEP_DAYS * 86400)
    monitor.start()
    yield


app = FastAPI(title="Alert service", lifespan=lifespan)
handle_mongo_errors(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

@app.get("/health")
def health():
    return {"status": "ok"}

# Every product that is below the threshold right now
@app.get("/alerts")
def get_alerts(limit: int = 50, offset: int = 0, search: str = "", sort: str = "id", desc: bool = False):
    page = call(
        "inventory", "GET", f"{INVENTORY_URL}/inventory/low-stock",
        params={"below": ALERT_THRESHOLD, "limit": limit, "offset": offset, "search": search, "sort": sort, "desc": desc},
    ).json()
    return {
        "alerts": [
            {
                "id": item["id"],
                "product_code": item["product_code"],
                "name": item["name"],
                "quantity": item["quantity"],
                "message": f"Low stock warning for {item['name']} (Code: {item['product_code']})"
            }
            for item in page["items"]
        ],
        "total": page["total"],
        "threshold": ALERT_THRESHOLD
    }

# New events: the client sends the previous cursor back in "after"
@app.get("/alerts/events")
def get_alert_events(after: int = Query(0, ge=0)):
    if not after:
        last = events.find_one(sort=[("_id", -1)])
        return {"events": [], "cursor": last["_id"] if last else 1}
    found = list(events.find({"_id": {"$gt": after}}).sort("_id", 1).limit(500))
    return {
        "events": [
            {
                "id": e["_id"],
                "product_code": e["product_code"],
                "name": e["name"],
                "quantity": e["quantity"],
                "message": e["message"],
                "timestamp": e["created"].strftime("%Y-%m-%d %H:%M:%S"),
            }
            for e in found
        ],
        "cursor": found[-1]["_id"] if found else after,
    }
