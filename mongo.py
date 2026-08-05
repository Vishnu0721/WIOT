from app import metrics
from pymongo import MongoClient

client = MongoClient(
)

db = client["wiot"]

collection = db["telemetry"]
collection.insert_one(metrics)