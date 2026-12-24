import os
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
import pandas as pd
import stock
from database import get_db, handle_database_errors, init_db
from models import InventoryItem, StockMovement
from paging import PageParams, paginate
from report import draw_report

# Threshold of the low-stock report (the critical alert in alert-service has its own threshold)
LOW_STOCK_THRESHOLD = int(os.getenv("LOW_STOCK_THRESHOLD", "10"))

init_db()

@asynccontextmanager
async def lifespan(app):
    stock.relay.start()
    yield

app = FastAPI(lifespan=lifespan)
handle_database_errors(app)
app.include_router(stock.router)

# Add the CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method (including OPTIONS)
    allow_headers=["*"],  # allow every header
)

class InventoryCreate(BaseModel):
    product_code: str
    name: str
    category: str
    quantity: int = Field(ge=0, le=2_147_483_647)  # largest value of the stock column
    price: float = Field(ge=0, le=1e12)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/inventory/add")
def add_inventory(item: InventoryCreate, db: Session = Depends(get_db)):
    db_item = InventoryItem(**item.dict())
    db.add(db_item)

    # The event of adding an item to the inventory. transaction-service records it as a transaction
    db.add(StockMovement(
        reference=f"add:{uuid.uuid4().hex}",
        product_code=item.product_code,
        change=item.quantity,  # change in stock
        transaction_type="Add Inventory",  # transaction type (added to the inventory)
        timestamp=stock.now()  # current time
    ))

    # The product and its event are saved together or not at all
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This product code already exists. Use a transaction to change its stock.")
    stock.relay.wake.set()
    db.refresh(db_item)

    return {"message": "Item added successfully", "item": db_item}

@app.get("/inventory/analyze")
def analyze_inventory(page: PageParams = Depends(), db: Session = Depends(get_db)):
    items, total = paginate(
        db.query(InventoryItem), page, InventoryItem,
        search_in=["product_code", "name", "category"],
        sortable=["id", "product_code", "name", "category", "quantity", "price"],
    )
    return {
        "inventory_items": [
            {
                "id": item.id,
                "product_code": item.product_code,
                "name": item.name,
                "category": item.category,
                "quantity": item.quantity if item.quantity is not None else 0,
                "price": float(item.price) if item.price is not None else 0.0
            }
            for item in items
        ],
        "total": total
    }

def build_report(db):
    """Totals of each category, from the highest value to the lowest"""
    quantity = func.coalesce(InventoryItem.quantity, 0)
    query = (
        db.query(
            func.coalesce(InventoryItem.category, "Unknown").label("category"),
            func.count(InventoryItem.id).label("products"),
            func.sum(quantity).label("units"),
            func.sum(quantity * func.coalesce(InventoryItem.price, 0)).label("value"),
            func.sum(case((quantity < LOW_STOCK_THRESHOLD, 1), else_=0)).label("low_stock"),
        )
        .group_by(func.coalesce(InventoryItem.category, "Unknown"))
    )
    df = pd.DataFrame(query.all(), columns=["category", "products", "units", "value", "low_stock"])
    df = df.astype({"products": int, "units": int, "value": float, "low_stock": int})
    df["low_stock_percent"] = (df["low_stock"] / df["products"] * 100).round(1)
    df["value"] = df["value"].round(2)
    return df.sort_values(["value", "category"], ascending=[False, True]).reset_index(drop=True)

@app.get("/inventory/report")
def inventory_report(db: Session = Depends(get_db)):
    df = build_report(db)
    return {
        "totals": {
            "products": int(df["products"].sum()),
            "units": int(df["units"].sum()),
            "value": round(float(df["value"].sum()), 2),
            "low_stock": int(df["low_stock"].sum()),
        },
        "categories": df.to_dict("records"),
        "low_stock_threshold": LOW_STOCK_THRESHOLD
    }

@app.get("/inventory/report/chart.png")
def inventory_report_chart(theme: str = Query("light", pattern="^(light|dark)$"), db: Session = Depends(get_db)):
    image = draw_report(build_report(db), LOW_STOCK_THRESHOLD, theme)
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})

@app.get("/inventory/low-stock")
def low_stock(page: PageParams = Depends(), below: int = Query(LOW_STOCK_THRESHOLD, ge=0), db: Session = Depends(get_db)):
    items, total = paginate(
        db.query(InventoryItem).filter(InventoryItem.quantity < below), page, InventoryItem,
        search_in=["product_code", "name", "category"],
        sortable=["id", "product_code", "name", "category", "quantity", "price"],
    )
    return {"items": items, "total": total, "threshold": below}

# OPTIONS route for the CORS preflight
@app.options("/inventory/add")
async def options_inventory_add():
    return {"message": "OK"}