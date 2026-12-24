"""Internal inventory API. Only this service changes the inventory table; the others use these routes."""
from datetime import timedelta
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from database import commit_with_next, get_db, load_csv
from models import InventoryItem, StockMovement
from relay import Relay

MAX_QUANTITY = 2_147_483_647  # largest value of the stock column
CALLER_SECONDS = 10

router = APIRouter(prefix="/internal")
relay = Relay()


def now():
    return pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")


class StockChange(BaseModel):
    reference: str = Field(min_length=1, max_length=300)
    product_code: str
    change: int = Field(ge=-MAX_QUANTITY, le=MAX_QUANTITY)
    transaction_type: str
    timestamp: Optional[str] = None
    # The caller records the transaction itself. If it could not, the relay records it a few seconds later
    recorded_by_caller: bool = False
    # The caller makes the final commit itself after this answer
    committed_by_caller: bool = False


class Reference(BaseModel):
    reference: str = Field(min_length=1, max_length=300)


# The condition is inside the UPDATE itself, so simultaneous requests never make the stock negative
CHANGE = text("""
    UPDATE inventory SET quantity = coalesce(quantity, 0) + :change
    WHERE product_code = :code
      AND (:change > 0 OR coalesce(quantity, 0)::bigint + :change >= 0)
      AND coalesce(quantity, 0)::bigint + :change <= :max
    RETURNING quantity
""")


def find_quantity(db, code):
    return db.query(func.coalesce(InventoryItem.quantity, 0)).filter(InventoryItem.product_code == code).scalar()


def already_done(db, body):
    """The result of a request that was already done with the same reference, or None"""
    movement = db.query(StockMovement).filter(StockMovement.reference == body.reference).first()
    if movement is None:
        return None
    if movement.cancelled:
        raise HTTPException(status_code=409, detail="This stock change was cancelled")
    return {"quantity": find_quantity(db, movement.product_code), "duplicate": True}


@router.post("/stock/change")
def change_stock(body: StockChange, db: Session = Depends(get_db)):
    if body.change == 0:
        raise HTTPException(status_code=400, detail="change must not be zero")

    if body.committed_by_caller:
        commit_with_next(db)
    quantity = db.execute(CHANGE, {"change": body.change, "code": body.product_code, "max": MAX_QUANTITY}).scalar()
    if quantity is None:
        done = already_done(db, body)
        if done:
            return done
        if find_quantity(db, body.product_code) is None:
            raise HTTPException(status_code=404, detail="Product not found in inventory")
        raise HTTPException(status_code=400, detail="The quantity is too large" if body.change > 0 else "Insufficient stock for the product")

    movement = {
        "reference": body.reference, "product_code": body.product_code, "change": body.change,
        "transaction_type": body.transaction_type, "timestamp": body.timestamp or now(),
    }
    if body.recorded_by_caller:
        movement["deliver_after"] = func.now() + timedelta(seconds=CALLER_SECONDS)
    saved = db.execute(insert(StockMovement).values(movement).on_conflict_do_nothing().returning(StockMovement.id)).scalar()
    if saved is None:
        # This request has already been done
        db.rollback()
        return already_done(db, body)

    # The stock and its event are saved together or not at all
    db.commit()
    if not body.recorded_by_caller:
        relay.wake.set()
    return {"quantity": quantity, "duplicate": False}


@router.post("/stock/cancel")
def cancel_change(body: Reference, db: Session = Depends(get_db)):
    """Undoes a change whose outcome the caller does not know. If it has not arrived yet, it is blocked from being done later"""
    tombstone = {"reference": body.reference, "change": 0, "delivered": True, "cancelled": True}
    if db.execute(insert(StockMovement).values(tombstone).on_conflict_do_nothing().returning(StockMovement.id)).scalar():
        db.commit()
        return {"reversed": False}

    movement = db.query(StockMovement).filter(StockMovement.reference == body.reference).with_for_update().one()
    if movement.cancelled:
        return {"reversed": False}
    db.query(InventoryItem).filter(InventoryItem.product_code == movement.product_code).update(
        {InventoryItem.quantity: InventoryItem.quantity - movement.change}, synchronize_session=False)
    if movement.delivered:
        db.add(StockMovement(
            reference=f"{body.reference}:cancel", product_code=movement.product_code, change=-movement.change,
            transaction_type="Cancelled Order", timestamp=now(),
        ))
    movement.cancelled = movement.delivered = True
    db.commit()
    relay.wake.set()
    return {"reversed": True}


@router.get("/stock/low")
def get_low_stock(below: int = Query(ge=0), if_none_match: Optional[str] = Header(None), db: Session = Depends(get_db)):
    """Every product below a limit. While nothing has changed, the answer is an empty 304"""
    low = InventoryItem.quantity < below
    tag = db.query(func.md5(func.coalesce(func.string_agg(
        text("product_code || ':' || quantity, ',' ORDER BY id")), ""))).filter(low).scalar()
    if tag == if_none_match:
        return Response(status_code=304)
    rows = db.query(InventoryItem.product_code, InventoryItem.name, InventoryItem.quantity).filter(low, InventoryItem.product_code.isnot(None))
    return {"tag": tag, "items": [list(row) for row in rows]}


@router.get("/products/codes")
def get_product_codes(db: Session = Depends(get_db)):
    return [code for (code,) in db.query(InventoryItem.product_code)]


@router.post("/products/import")
def import_products(reference: str = Query(min_length=1), body: bytes = Body(media_type="text/csv"), db: Session = Depends(get_db)):
    """Bulk insert of products. Either all of them are saved or none"""
    marker = {"reference": reference, "change": 0, "delivered": True}
    if db.execute(insert(StockMovement).values(marker).on_conflict_do_nothing().returning(StockMovement.id)).scalar() is None:
        raise HTTPException(status_code=409, detail="This import has already ended")
    received, saved = load_csv(db, "inventory", ["product_code", "name", "category", "quantity", "price"], body)
    if saved != received:
        raise HTTPException(status_code=409, detail="The inventory changed during the import. Try again.")
    db.commit()
    return {"added": saved}


@router.post("/products/import/settle")
def settle_import(body: Reference, db: Session = Depends(get_db)):
    """Says whether an import was saved. If it was not, it can't be saved later either"""
    tombstone = {"reference": body.reference, "change": 0, "delivered": True, "cancelled": True}
    db.execute(insert(StockMovement).values(tombstone).on_conflict_do_nothing())
    db.commit()
    return {"applied": not db.query(StockMovement.cancelled).filter(StockMovement.reference == body.reference).scalar()}


@router.post("/clear")
def clear(db: Session = Depends(get_db)):
    # Queued events are deleted too, so they don't reach transaction-service after the clean-up
    db.execute(text("DELETE FROM stock_movements WHERE product_code IS NOT NULL"))
    db.query(InventoryItem).delete()
    db.commit()
    return {"message": "Inventory cleared"}
