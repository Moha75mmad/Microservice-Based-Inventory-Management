import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Body, FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, text
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from database import SessionLocal, commit_with_next, get_db, handle_database_errors, init_db, load_csv
from internal_api import ServiceError, call
from models import Order, OrderRequest
from paging import PageParams, paginate

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8000")
REQUEST_SECONDS = 30  # longer than the longest possible request to inventory-service

log = logging.getLogger("uvicorn.error")

init_db()


class Canceller(threading.Thread):
    """Cancels unfinished orders, so stock is not taken without an order (for example when a replica fails halfway)"""

    def __init__(self):
        super().__init__(daemon=True)

    def run(self):
        while True:
            time.sleep(1)
            try:
                while self.cancel_one():
                    pass
            except Exception as e:
                log.error("Unfinished orders will be cancelled later: %s", getattr(e, "detail", e))
                time.sleep(2)

    def cancel_one(self):
        with SessionLocal() as db:
            request = (
                db.query(OrderRequest).filter(OrderRequest.expires < func.now())
                .order_by(OrderRequest.expires).with_for_update(skip_locked=True).first()
            )
            if request is None:
                return False
            call("inventory", "POST", f"{INVENTORY_URL}/internal/stock/cancel", json={"reference": request.reference})
            log.warning("Cancelled unfinished order %s", request.reference)
            db.delete(request)
            db.commit()
            return True


@asynccontextmanager
async def lifespan(app):
    Canceller().start()
    yield


app = FastAPI(lifespan=lifespan)
handle_database_errors(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

class OrderCreate(BaseModel):
    customer_name: str
    product_code: str
    quantity: int = Field(gt=0, le=2_147_483_647)

def as_dict(order):
    return {c: getattr(order, c) for c in ("id", "customer_name", "product_code", "quantity", "status")}

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/orders/place")
def place_order(order: OrderCreate, db: Session = Depends(get_db)):
    # 1) Save the request, so the stock change can be undone if something fails halfway
    reference = f"order:{uuid.uuid4().hex}"
    commit_with_next(db)
    db.add(OrderRequest(reference=reference, expires=func.now() + timedelta(seconds=REQUEST_SECONDS)))
    db.commit()

    # 2) inventory-service checks and reduces the stock, and also sends its transaction to transaction-service
    try:
        call("inventory", "POST", f"{INVENTORY_URL}/internal/stock/change", json={
            "reference": reference, "product_code": order.product_code, "change": -order.quantity, "transaction_type": "ADD Order",
            "committed_by_caller": True,
        })
    except ServiceError as error:
        mine = db.query(OrderRequest).filter(OrderRequest.reference == reference)
        if error.final:
            mine.delete()
        else:
            # It is unknown whether the stock was reduced, so Canceller cancels it
            mine.update({OrderRequest.expires: func.now()}, synchronize_session=False)
        db.commit()
        raise

    # 3) Create the order. This commit is final and makes the two earlier steps durable too. If the request was cancelled in the meantime, no order is saved
    if not db.query(OrderRequest).filter(OrderRequest.reference == reference).delete():
        db.rollback()
        raise HTTPException(status_code=503, detail="The order took too long and was cancelled. Try again.")
    db_order = Order(
        customer_name=order.customer_name,
        product_code=order.product_code,
        quantity=order.quantity,
        status="Pending"
    )
    db.add(db_order)
    db.flush()
    saved = as_dict(db_order)  # before the commit, to avoid an extra round trip to the database
    db.commit()

    return {"message": "Order placed successfully", "order": saved}

@app.get("/orders")
def get_orders(page: PageParams = Depends(), db: Session = Depends(get_db)):
    orders, total = paginate(
        db.query(Order), page, Order,
        search_in=["customer_name", "product_code", "status"],
        sortable=["id", "customer_name", "product_code", "quantity", "status"],
    )
    return {"orders": [as_dict(o) for o in orders], "total": total}

# ---------- Internal API, for the data collection service
@app.post("/internal/orders/import")
def import_orders(batch: str = Query(min_length=1), body: bytes = Body(media_type="text/csv"), db: Session = Depends(get_db)):
    _, saved = load_csv(db, "orders", ["customer_name", "product_code", "quantity", "status"], body, batch=batch)
    db.commit()
    return {"added": saved}

@app.post("/internal/orders/import/cancel")
def cancel_import(batch: str = Query(min_length=1), db: Session = Depends(get_db)):
    removed = db.query(Order).filter(Order.batch == batch).delete()
    db.commit()
    return {"removed": removed}

@app.post("/internal/clear")
def clear(db: Session = Depends(get_db)):
    db.execute(text("DELETE FROM orders"))
    db.commit()
    return {"message": "Orders cleared"}
