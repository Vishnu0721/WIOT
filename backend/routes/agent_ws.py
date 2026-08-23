"""The endpoint agents dial into and hold open.

This is the inbound half of command delivery. The agent authenticates with
the same per-device token it uses for telemetry; nothing here grants an agent
any authority beyond receiving commands addressed to itself.
"""

import logging

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from backend import auth, command_watcher, ws_manager

router = APIRouter(tags=["agents"])
logger = logging.getLogger("wiot.backend")

# WebSocket close codes. 1008 is "policy violation", which is the closest
# thing the protocol has to 401/403; the reason string carries the detail.
CLOSE_POLICY = 1008
CLOSE_INTERNAL = 1011


def _bearer(header: str | None) -> str:
    if not header:
        return ""
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


@router.websocket("/api/agent/ws")
async def agent_channel(websocket: WebSocket):
    token = _bearer(websocket.headers.get("authorization"))
    if not token:
        # Refuse before accepting: an unauthenticated peer never gets a
        # usable socket, so there is no window in which it could send frames.
        await websocket.close(code=CLOSE_POLICY, reason="Missing bearer token")
        return

    try:
        device = await auth.authenticate_device_token(token)
    except PermissionError as e:
        await websocket.close(code=CLOSE_POLICY, reason=str(e))
        return
    except Exception as e:  # noqa: BLE001 - a DB outage is not an auth failure
        logger.error("Agent channel auth could not reach the database: %s", e)
        await websocket.close(code=CLOSE_INTERNAL, reason="Database unavailable")
        return

    device_id = device.get("device_id")

    # A device may only ever be itself on this channel. The header is a
    # convenience for logging and a cross-check; the token is what decides.
    claimed = websocket.headers.get("x-device-id")
    if claimed and claimed != device_id:
        await websocket.close(code=CLOSE_POLICY, reason="Token does not belong to that device_id")
        return

    await websocket.accept()
    connection = await ws_manager.manager.register(device_id, websocket)
    logger.info("Agent connected: %s", device_id)

    # Anything queued for this device while it was offline can go out now.
    # Nothing in the database changed when it reconnected, so without this
    # the commands would wait for the watcher's next periodic sweep.
    command_watcher.watcher.notify()

    try:
        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict):
                continue

            kind = message.get("type")
            if kind == "result":
                command_id = message.get("command_id")
                if command_id:
                    connection.resolve(command_id, message)
            elif kind == "hello":
                logger.info("Agent %s announced itself (%s)",
                            device_id, message.get("agent_version") or "version unknown")
            elif kind == "pong":
                pass
    except WebSocketDisconnect:
        logger.info("Agent disconnected: %s", device_id)
    except Exception as e:  # noqa: BLE001 - one bad socket must not take the API down
        logger.warning("Agent channel error for %s: %s", device_id, e)
    finally:
        await ws_manager.manager.unregister(connection)


@router.get("/api/agent/connections")
async def list_connections(_admin: str = Depends(auth.require_admin)):
    """Which devices are reachable right now — an operator's answer to "why
    is that command still pending?".

    Admin-only: the list of device IDs and who is online is fleet
    information, not something an unauthenticated caller should be able to
    enumerate.
    """
    return {
        "status": "success",
        "count": len(ws_manager.manager.connected_devices()),
        "connections": ws_manager.manager.describe_all(),
    }
