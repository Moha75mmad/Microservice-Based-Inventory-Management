import os

from fastapi.responses import JSONResponse
from pymongo import MongoClient
from pymongo.errors import PyMongoError

# MongoDB for non-relational data. Every service has its own database and user (see the service's yaml file)
MONGO_URL = os.environ["MONGO_URL"]

# If the primary fails, requests wait a few seconds until a new one is elected
client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=12000, connectTimeoutMS=3000, socketTimeoutMS=15000, tz_aware=True)
mongo = client[os.environ["MONGO_DB"]]


def handle_mongo_errors(app):
    @app.exception_handler(PyMongoError)
    def mongo_error(request, error):
        return JSONResponse({"detail": "The database is not available right now. Try again in a moment."}, status_code=503)
