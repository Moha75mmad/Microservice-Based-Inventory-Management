"""Collects the customer reviews: download, cleaning and storage in MongoDB. stream-service gets them from this service."""
import os
import shutil
import tempfile
import urllib.request

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from pymongo.errors import BulkWriteError

from mongo import mongo

REVIEWS_URL = os.getenv(
    "REVIEWS_URL",
    "https://drive.usercontent.google.com/u/0/uc?id=1IHM2en4-A4-1QDgYovzPuWFL1QiSPI1M&export=download",
)

router = APIRouter(prefix="/internal")
reviews = mongo["reviews"]
state = mongo["review_state"]


def parse_reviews(path):
    """Reads the CSV file, cleans it and returns the MongoDB documents"""
    # The file was saved with a Windows encoding (characters such as ’ and • break in latin1)
    df = pd.read_csv(path, encoding="cp1252", encoding_errors="replace")
    df = df.rename(columns={
        "Customer name": "customer_name",
        "Rating": "rating",
        "Category": "category",
        "Comments": "comments",
    })
    df["rating"] = pd.to_numeric(df["rating"].astype(str).str.split().str[0], errors="coerce")
    df = df.dropna(subset=["customer_name", "rating", "comments"])
    df["category"] = df["category"].fillna("Others")
    df = df.drop_duplicates(["customer_name", "rating", "category", "comments"]).reset_index(drop=True)
    return [
        {
            "_id": i,
            "customer_name": str(row.customer_name),
            "rating": int(row.rating),
            "category": str(row.category),
            "comments": str(row.comments),
        }
        for i, row in enumerate(df.itertuples(index=False))
    ]


def collect_reviews():
    """The dataset is downloaded only once. Returns the number of reviews"""
    loaded = state.find_one({"_id": "loaded"})
    if loaded:
        return loaded["count"]

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "customer_reviews.csv")
        try:
            with urllib.request.urlopen(REVIEWS_URL, timeout=30) as response, open(path, "wb") as file:
                shutil.copyfileobj(response, file)
        except OSError:
            raise HTTPException(status_code=424, detail="The review dataset could not be downloaded. Try again in a moment.")
        documents = parse_reviews(path)

    try:
        reviews.insert_many(documents, ordered=False)
    except BulkWriteError as e:
        # Another replica saved the same reviews at the same time
        if any(error["code"] != 11000 for error in e.details["writeErrors"]):
            raise
    state.update_one({"_id": "loaded"}, {"$set": {"count": len(documents)}}, upsert=True)
    return len(documents)


@router.get("/reviews")
def get_reviews(after: int = Query(-1, ge=-1), limit: int = Query(500, ge=1, le=1000)):
    total = collect_reviews()
    found = reviews.find({"_id": {"$gt": after}}).sort("_id", 1).limit(limit)
    return {"reviews": [{"id": r.pop("_id"), **r} for r in found], "total": total}
