import os
import asyncio
import socket
import subprocess
from datetime import datetime

import psutil
from ping3 import ping
from pymongo import MongoClient
from dotenv import load_dotenv

# =====================================================
# Load Environment Variables
# =====================================================

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI")
DATABASE_NAME = os.getenv("DATABASE_NAME", "wiot")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "telemetry")

if not MONGODB_URI:
    raise ValueError("MONGODB_URI not found in .env")

# =====================================================
# MongoDB Configuration
# =====================================================

client = MongoClient(MONGODB_URI)

db = client[DATABASE_NAME]

telemetry_collection = db[COLLECTION_NAME]

# =====================================================
# Initialize CPU Measurement
# =====================================================

psutil.cpu_percent(None)

# =====================================================
# Metric Collection Functions
# =====================================================

async def get_cpu():
    return await asyncio.to_thread(psutil.cpu_percent, 1)


async def get_memory():
    mem = psutil.virtual_memory()

    return {
        "total": mem.total,
        "used": mem.used,
        "available": mem.available,
        "percent": mem.percent,
    }


async def get_threads():
    total_threads = 0

    for process in psutil.process_iter():
        try:
            total_threads += process.num_threads()
        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            pass

    return total_threads


async def get_running_apps():
    apps = []

    for process in psutil.process_iter(["pid", "name"]):
        try:
            apps.append(process.info)
        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            pass

    return apps


async def get_latency():
    latency = await asyncio.to_thread(ping, "8.8.8.8")

    if latency is None:
        return None

    return round(latency * 1000, 2)


async def get_rdp_sessions():
    try:
        output = await asyncio.to_thread(
            subprocess.check_output,
            "qwinsta",
            shell=True,
        )

        return output.decode()

    except Exception:
        return "Unavailable"


# =====================================================
# Collect Metrics
# =====================================================

async def collect_metrics():

    cpu, memory, threads, apps, latency, rdp = await asyncio.gather(
        get_cpu(),
        get_memory(),
        get_threads(),
        get_running_apps(),
        get_latency(),
        get_rdp_sessions(),
    )

    metrics = {
        "device_id": socket.gethostname(),
        "timestamp": datetime.utcnow(),

        "cpu_percent": cpu,

        "memory": memory,

        "total_threads": threads,

        "running_applications_count": len(apps),

        "running_applications": apps,

        "network_latency_ms": latency,

        "rdp_sessions": rdp,
    }

    return metrics


# =====================================================
# Upload Metrics
# =====================================================

async def upload_metrics():

    metrics = await collect_metrics()

    try:
        telemetry_collection.insert_one(metrics)

        print("=" * 70)
        print("Successfully Uploaded to MongoDB")
        print("=" * 70)
        print(f"Device ID       : {metrics['device_id']}")
        print(f"Timestamp       : {metrics['timestamp']}")
        print(f"CPU Usage       : {metrics['cpu_percent']} %")
        print(f"Memory Usage    : {metrics['memory']['percent']} %")
        print(f"Threads         : {metrics['total_threads']}")
        print(f"Applications    : {metrics['running_applications_count']}")
        print(f"Network Latency : {metrics['network_latency_ms']} ms")
        print("=" * 70)

    except Exception as e:
        print("MongoDB Upload Failed")
        print(e)


# =====================================================
# Main Loop
# =====================================================

async def main():

    print("wIoT Agent Started...")
    print(f"Connected to Database : {DATABASE_NAME}")
    print(f"Collection            : {COLLECTION_NAME}")

    while True:
        await upload_metrics()
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())