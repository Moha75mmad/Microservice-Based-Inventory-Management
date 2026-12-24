import os
import shutil
import tempfile
import urllib.request
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
from pydantic import BaseModel, Field

import imports
import reviews
from cleaning import clean_products, read_table, split_retail
from internal_api import call
from mongo import handle_mongo_errors, mongo

RETAIL_URL = os.getenv(
    "RETAIL_URL",
    "https://archive.ics.uci.edu/ml/machine-learning-databases/00352/Online%20Retail.xlsx",
)
MAX_UPLOAD_MB = 20

@asynccontextmanager
async def lifespan(app):
    imports.Janitor().start()
    yield

app = FastAPI(lifespan=lifespan)
handle_mongo_errors(app)
app.include_router(reviews.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

# Raw data from IoT devices
scans = mongo["iot_scans"]

def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/inventory/load-online-retail")
def load_online_retail_data():
    with imports.data_lock():
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "Online_Retail.xlsx")
                # Download the Excel file
                with urllib.request.urlopen(RETAIL_URL, timeout=60) as response, open(path, "wb") as file:
                    shutil.copyfileobj(response, file)
                df = pd.read_excel(path)
            if df.empty:
                raise HTTPException(status_code=400, detail="Dataset is empty")
            items, orders, transactions, skipped = split_retail(df, imports.existing_codes(), now())
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to load Online Retail data: {str(e)}")
        imports.send(items, transactions, orders)

    return {
        "message": f"{len(items)} items added to inventory, {len(orders)} orders created, and {len(transactions)} transactions recorded from Online Retail dataset. "
                   f"Left out: {skipped['duplicate']} repeated rows, {skipped['invalid']} returns or invalid rows, {skipped['existing']} rows of products that were already in inventory.",
        "rows": len(df), "items": len(items), "orders": len(orders), "transactions": len(transactions), "skipped": skipped,
    }

# Bulk upload of products from a CSV or Excel file
@app.post("/inventory/upload")
def upload_products(file: UploadFile = File(...)):
    content = file.file.read(MAX_UPLOAD_MB * 1024 * 1024 + 1)
    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"The file is larger than {MAX_UPLOAD_MB} MB.")
    try:
        raw = read_table(file.filename, content)
        products, skipped = clean_products(raw)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=400, detail="The file could not be read. Check that it is a valid CSV or Excel file.")

    with imports.data_lock():
        # A product that already exists is not changed
        known = products["product_code"].isin(imports.existing_codes())
        products = products[~known]
        imports.send(products, pd.DataFrame({
            "product_code": products["product_code"], "change": products["quantity"],
            "transaction_type": "Add Inventory", "timestamp": now(),
        }))
    return {"rows": len(raw), "added": len(products), "skipped": {**skipped, "existing": int(known.sum())}}

class Scan(BaseModel):
    device_id: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    change: int = Field(ge=-1_000_000, le=1_000_000)  # positive: into the warehouse, negative: out
    scan_id: Optional[str] = Field(None, min_length=1, max_length=100)  # unique id of the scan on the device

# Ready for IoT barcode scanners. No device is connected to it yet
@app.post("/inventory/scan")
def receive_scan(scan: Scan):
    code = scan.product_code.strip()
    if scan.change == 0:
        raise HTTPException(status_code=400, detail="change must not be zero")

    # If a device sends a scan again after a network failure, the stock does not change twice
    key = f"{scan.device_id}:{scan.scan_id}" if scan.scan_id else uuid.uuid4().hex
    saved = scans.find_one({"_id": key}) if scan.scan_id else None
    if saved:
        return {"message": "Scan was already recorded", "duplicate": True, "quantity": saved["quantity"]}

    result = call("inventory", "POST", f"{imports.INVENTORY_URL}/internal/stock/change", json={
        "reference": f"scan:{key}", "product_code": code, "change": scan.change,
        "transaction_type": "Scan In" if scan.change > 0 else "Scan Out", "timestamp": now(),
    }).json()
    document = {**scan.dict(), "product_code": code, "received": datetime.now(timezone.utc), "quantity": result["quantity"]}
    scans.update_one({"_id": key}, {"$setOnInsert": document}, upsert=True)
    message = "Scan was already recorded" if result["duplicate"] else "Scan recorded"
    return {"message": message, "duplicate": result["duplicate"], "quantity": result["quantity"]}

# Deletes the data of all three services. Does not run at the same time as an import
@app.post("/clear-all-data")
def clear_all_data():
    with imports.data_lock():
        imports.clear_all()
    return {"message": "All data (inventory, orders, transactions) cleared successfully"}
