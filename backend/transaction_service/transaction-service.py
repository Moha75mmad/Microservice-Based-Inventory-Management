import os
import uuid
from typing import List, Optional

from fastapi import Body, FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from database import commit_with_next, get_db, handle_database_errors, init_db, is_outage, load_csv
from internal_api import ServiceError, call
from models import TransactionRecord
from paging import PageParams, paginate

INVENTORY_URL = os.getenv("INVENTORY_URL", "http://inventory-service:8000")
MAX_QUANTITY = 2_147_483_647  # largest value of the stock column

init_db()

app = FastAPI()
handle_database_errors(app)

# Add the CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

class TransactionCreate(BaseModel):
    product_code: str
    change: int = Field(ge=-MAX_QUANTITY, le=MAX_QUANTITY)
    transaction_type: str
    timestamp: str

class StockMovement(BaseModel):
    reference: str
    product_code: str
    change: int
    transaction_type: Optional[str] = None
    timestamp: Optional[str] = None

def as_dict(record):
    return {c: getattr(record, c) for c in ("id", "product_code", "change", "transaction_type", "timestamp")}

def record_movements(db, movements):
    """Records stock changes. A change that is already recorded is not recorded again"""
    references = [m["reference"] for m in movements]
    known = {r for (r,) in db.query(TransactionRecord.reference).filter(TransactionRecord.reference.in_(references))}
    new = [m for m in movements if m["reference"] not in known]
    if new:
        db.execute(insert(TransactionRecord).on_conflict_do_nothing(index_elements=["reference"]), new)
    db.commit()

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/transactions/add")
def add_transaction(transaction: TransactionCreate, db: Session = Depends(get_db)):
    movement = {"reference": f"transaction:{uuid.uuid4().hex}", **transaction.dict()}

    # Only inventory-service changes the stock. It also rejects unknown products and insufficient stock
    try:
        call("inventory", "POST", f"{INVENTORY_URL}/internal/stock/change", json={
            **movement, "recorded_by_caller": True, "committed_by_caller": True,
        })
    except ServiceError as error:
        if error.status_code == 503:
            error.detail = "The inventory service did not answer. Check the transactions list before you try again."
        raise error

    # This commit is final. If it fails, either the stock change is lost too, or inventory-service sends this transaction a few seconds later
    try:
        added = insert(TransactionRecord).values(movement).on_conflict_do_nothing(index_elements=["reference"]).returning(TransactionRecord.id)
        number = db.execute(added).scalar()
        db.commit()
        if number is None:
            # inventory-service has already sent this transaction
            number = db.query(TransactionRecord.id).filter(TransactionRecord.reference == movement["reference"]).scalar()
        saved = {"id": number, **transaction.dict()}
    except DBAPIError as error:
        if not is_outage(error):
            raise
        raise HTTPException(status_code=503, detail="The database is not available right now. Check the transactions list before you try again.")
    return {"message": "Transaction recorded successfully", "transaction": saved}

@app.get("/transactions")
def get_transactions(page: PageParams = Depends(), db: Session = Depends(get_db)):
    transactions, total = paginate(
        db.query(TransactionRecord), page, TransactionRecord,
        search_in=["product_code", "transaction_type", "timestamp"],
        sortable=["id", "product_code", "change", "transaction_type", "timestamp"],
    )
    return {"transactions": [as_dict(t) for t in transactions], "total": total}

@app.get("/transactions/summary")
def get_transactions_summary(db: Session = Depends(get_db)):
    # Sum of the stock changes for each transaction type (not case-sensitive)
    kind = func.lower(func.trim(TransactionRecord.transaction_type))
    units = func.coalesce(func.sum(TransactionRecord.change), 0)
    rows = db.query(kind, units, func.count(TransactionRecord.id)).group_by(kind).order_by(func.abs(units).desc()).all()
    return [{"transaction_type": t or "other", "units": u, "count": c} for t, u, c in rows]

# ---------- Internal API
@app.post("/internal/transactions/record")
def record(movements: List[StockMovement], db: Session = Depends(get_db)):
    # Changes from orders, scans and new products arrive from inventory-service
    # inventory-service marks them as delivered after this answer. If they are lost before that, it sends them again
    commit_with_next(db)
    record_movements(db, [m.dict() for m in movements])
    return {"received": len(movements)}

@app.post("/internal/transactions/import")
def import_transactions(batch: str = Query(min_length=1), body: bytes = Body(media_type="text/csv"), db: Session = Depends(get_db)):
    _, saved = load_csv(db, "transactions", ["product_code", "change", "transaction_type", "timestamp"], body, batch=batch)
    db.commit()
    return {"added": saved}

@app.post("/internal/transactions/import/cancel")
def cancel_import(batch: str = Query(min_length=1), db: Session = Depends(get_db)):
    removed = db.query(TransactionRecord).filter(TransactionRecord.batch == batch).delete()
    db.commit()
    return {"removed": removed}

@app.post("/internal/clear")
def clear(db: Session = Depends(get_db)):
    db.execute(text("DELETE FROM transactions"))
    db.commit()
    return {"message": "Transactions cleared"}
