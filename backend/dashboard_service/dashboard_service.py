import os
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

# The dashboard does not connect to a database. It gets each number from the API of the service that owns it
SOURCES = {
    "total_inventory_items": os.getenv("INVENTORY_URL", "http://inventory-service:8000") + "/inventory/analyze",
    "total_transactions": os.getenv("TRANSACTION_URL", "http://transaction-service:8005") + "/transactions",
    "total_orders": os.getenv("ORDER_URL", "http://order-service:8001") + "/orders",
    "total_alerts": os.getenv("ALERT_URL", "http://alert-service:8006") + "/alerts",
}

http = httpx.Client(timeout=httpx.Timeout(10, connect=2), limits=httpx.Limits(max_connections=100))
pool = ThreadPoolExecutor(max_workers=32)


def fetch_total(url):
    try:
        response = http.get(url, params={"limit": 1})
        response.raise_for_status()
        return response.json()["total"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard")
def get_dashboard():
    totals = dict(zip(SOURCES, pool.map(fetch_total, SOURCES.values())))
    # If a service is not available, the other numbers are still shown
    return {**totals, "unavailable": [name for name, total in totals.items() if total is None]}
