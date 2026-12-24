import os
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import ReturnDocument

from internal_api import ServiceError, call
from mongo import handle_mongo_errors, mongo

app = FastAPI()
handle_mongo_errors(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow every origin
    allow_credentials=True,
    allow_methods=["*"],  # allow every method
    allow_headers=["*"],  # allow every header
)

# The data collection service downloads, cleans and stores the reviews
COLLECTOR_URL = os.getenv("COLLECTOR_URL", "http://load-online-retail-service:8002")
WINDOW = 20
REFRESH_SECONDS = float(os.getenv("REFRESH_SECONDS", "600"))

# The current position of the stream is in MongoDB, so all replicas of the service share it
state = mongo["stream_state"]
cache = {"reviews": [], "loaded": 0.0}


def get_reviews():
    """A copy of the reviews stays in memory, so the stream goes on if the collection service is down for a while"""
    if cache["reviews"] and time.monotonic() - cache["loaded"] < REFRESH_SECONDS:
        return cache["reviews"]
    try:
        found, total = [], 1
        while len(found) < total:
            page = call("data collection", "GET", f"{COLLECTOR_URL}/internal/reviews", timeout=40,
                        params={"after": found[-1]["id"] if found else -1}).json()
            total = page["total"]
            if not page["reviews"]:
                break
            found += page["reviews"]
        cache["reviews"] = found
    except ServiceError as error:
        if not cache["reviews"]:
            raise ServiceError(503, error.detail, final=False)
    cache["loaded"] = time.monotonic()
    return cache["reviews"]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stream_data")
def stream_data():
    reviews = get_reviews()
    if not reviews:
        return []

    # Atomic increment, so two simultaneous requests never get the same position
    position = state.find_one_and_update(
        {"_id": "position"}, {"$inc": {"value": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )["value"] - 1

    # After the last review, the stream starts from the beginning
    current = position % len(reviews)
    return reviews[max(0, current - WINDOW + 1):current + 1]
