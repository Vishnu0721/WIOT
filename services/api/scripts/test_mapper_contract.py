"""Offline asserts for P2 dual-schema Atlas mapper (no Mongo required)."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.repositories.mongo.mapper import (  # noqa: E402
    doc_includes_apps_snapshot,
    map_doc_to_running_apps,
    map_telemetry_doc_to_device,
    resolve_device_key,
    resolve_human_label,
)


def main() -> int:
    portal_doc = {
        "device_name": "B_Vishnu",
        "timestamp": datetime(2026, 8, 7, 7, 59, 10, tzinfo=timezone.utc),
        "cpu_utilization": 37.5,
        "memory_utilization": {"percent": 75.6},
        "running_threads": 100,
        "network_response_time": 63.13,
    }
    osagent_doc = {
        "device_id": "WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55",
        "timestamp": datetime(2026, 8, 5, 12, 48, 31, tzinfo=timezone.utc),
        "cpu_percent": 17.0,
        "memory": {"percent": 82.4, "total": 1, "used": 1, "available": 0},
        "total_threads": 3500,
        "network_latency_ms": 28.4,
        "running_applications_count": 120,
        "running_applications": [],
        "rdp_sessions": "Unavailable",
    }
    empty = {"timestamp": datetime.now(timezone.utc), "cpu_percent": 1}

    assert resolve_device_key(portal_doc) == "B_Vishnu"
    assert resolve_device_key(osagent_doc).startswith("WIOT-")
    assert resolve_device_key(empty) == ""

    mapped_portal = map_telemetry_doc_to_device(portal_doc)
    assert mapped_portal is not None
    assert mapped_portal.id == "B_Vishnu"
    assert mapped_portal.vitals.cpu_percent == 37.5
    assert mapped_portal.vitals.memory_percent == 75.6
    assert mapped_portal.capabilities is None

    mapped_agent = map_telemetry_doc_to_device(osagent_doc)
    assert mapped_agent is not None
    assert mapped_agent.vitals.cpu_percent == 17.0
    assert mapped_agent.vitals.memory_percent == 82.4
    assert mapped_agent.vitals.thread_count == 3500
    assert mapped_agent.vitals.network_latency_ms == 28.4
    assert mapped_agent.vitals.rdp_session_count is None
    assert mapped_agent.capabilities is None

    caps_doc = {
        **portal_doc,
        "capabilities": {
            "restart": False,
            "ota": True,
            "rdp": True,
            "ignored": "nope",
        },
    }
    mapped_caps = map_telemetry_doc_to_device(caps_doc)
    assert mapped_caps is not None
    assert mapped_caps.capabilities == {"restart": False, "ota": True, "rdp": True}

    named_agent = {
        **osagent_doc,
        "device_name": "TEAMMATE-LAPTOP",
        "hostname": "TEAMMATE-LAPTOP",
    }
    assert resolve_device_key(named_agent) == "TEAMMATE-LAPTOP"
    assert resolve_human_label(named_agent, "WIOT-x") == "TEAMMATE-LAPTOP"
    mapped_named = map_telemetry_doc_to_device(named_agent)
    assert mapped_named is not None
    assert mapped_named.id == "TEAMMATE-LAPTOP"
    assert mapped_named.name == "TEAMMATE-LAPTOP"

    assert map_telemetry_doc_to_device(empty) is None

    apps_doc = {
        "running_applications": [
            {
                "name": "chrome.exe",
                "pid": 932,
                "cpu_percent": 1.5,
                "memory_rss_mb": 220.4,
                "memory_percent": 1.2,
            },
            {
                "name": "chrome.exe",
                "pid": 5336,
                "cpu_percent": 0.2,
                "memory_rss_mb": 80.0,
            },
            {
                "name": "legacy.exe",
                "pid": 10,
                "cpu_percent": 3,
                "memory_mb": 64,
            },
        ]
    }
    apps = map_doc_to_running_apps(apps_doc)
    assert len(apps) == 3
    by_pid = {app.pid: app for app in apps}
    assert by_pid[932].memory_mb == 220.4
    assert by_pid[5336].memory_mb == 80.0
    assert by_pid[10].memory_mb == 64.0
    # Same executable name with different PIDs stay separate rows.
    assert [a.pid for a in apps if a.name == "chrome.exe"] == [932, 5336]

    # Legacy name-only shape — show every name; pid=0 (no invented OS pids).
    legacy = map_doc_to_running_apps(
        {
            "running_applications": {
                "count": 3,
                "apps": ["AggregatorHost.exe", "Cursor.exe", ""],
            }
        }
    )
    assert [a.name for a in legacy] == ["AggregatorHost.exe", "Cursor.exe"]
    assert all(a.pid == 0 for a in legacy)

    # No portal hard-cap (agent may send 150+ / 200+ processes).
    big = map_doc_to_running_apps(
        {
            "running_applications": [
                {"name": f"proc{i}.exe", "pid": i + 1, "cpu_percent": 0.1}
                for i in range(220)
            ]
        }
    )
    assert len(big) == 220

    assert doc_includes_apps_snapshot({"running_applications_count": 0}) is True
    assert doc_includes_apps_snapshot({"running_applications": []}) is True
    assert doc_includes_apps_snapshot({"running_applications": {"apps": []}}) is True
    assert doc_includes_apps_snapshot({"cpu_percent": 1}) is False
    assert map_doc_to_running_apps({"running_applications": []}) == []

    # Portal rename overlays display name only — inventory id stays agent key.
    from app.repositories.mongo.device_aliases import apply_alias

    assert mapped_named is not None
    aliased = apply_alias(mapped_named, {"TEAMMATE-LAPTOP": "Lab PC"})
    assert aliased.id == "TEAMMATE-LAPTOP"
    assert aliased.name == "Lab PC"
    assert aliased.hostname == "TEAMMATE-LAPTOP"

    print("mapper contract ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
