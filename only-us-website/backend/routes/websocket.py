"""Authenticated realtime WebSocket endpoint."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.websocket("/ws")
async def websocket(ws: WebSocket) -> None:
    protocols = [item.strip() for item in ws.headers.get("sec-websocket-protocol", "").split(",") if item.strip()]
    subprotocol = None
    token = ws.query_params.get("token", "")
    if len(protocols) >= 2 and protocols[0] == "love-auth":
        token = protocols[1]
        subprotocol = "love-auth"
    payload = read_token(token)
    user = authenticated_user_from_payload(payload)
    user_id = int(user["id"])
    try:
        space_id = int(ws.query_params.get("space_id", "") or 0) or None
    except ValueError:
        space_id = None
    identity = clean_identity(user.get("identity"))
    if space_id:
        con = db()
        try:
            member_space = require_space_member(con, user_id, int(space_id))
            identity = clean_identity(member_space.get("identity"))
        finally:
            con.close()
    await hub.connect(
        user_id,
        ws,
        str(payload.get("session_id", "")),
        space_id=space_id,
        identity=identity,
        device_type=clean_device_type(ws.query_params.get("device_type")),
        subprotocol=subprotocol,
    )
    heartbeat_task = asyncio.create_task(presence_heartbeat(ws, user_id, str(payload.get("session_id", ""))))
    try:
        while True:
            await ws.receive_text()
            await asyncio.to_thread(hub.refresh_ws_presence, ws)
    except WebSocketDisconnect:
        pass
    finally:
        heartbeat_task.cancel()
        await heartbeat_task
        hub.disconnect(user_id, ws)
