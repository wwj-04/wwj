"""WebSocket delivery and Redis-backed presence tracking."""

import json
import re
import time
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import WebSocket


class PresenceHub:
    def __init__(
        self,
        *,
        redis_module: Any,
        redis_url: str,
        presence_key_prefix: str,
        presence_ttl_seconds: int,
        process_id: str,
        member_ids_loader: Callable[[int], list[int]],
        clean_identity: Callable[[str | None], str],
        clean_device_type: Callable[[str | None], str],
        now_iso: Callable[[], str],
        logger: Any,
    ) -> None:
        self.redis_module = redis_module
        self.redis_url = redis_url
        self.presence_key_prefix = presence_key_prefix
        self.presence_ttl_seconds = presence_ttl_seconds
        self.process_id = process_id
        self.member_ids_loader = member_ids_loader
        self.clean_identity = clean_identity
        self.clean_device_type = clean_device_type
        self.now_iso = now_iso
        self.logger = logger
        self.clients: dict[int, set[WebSocket]] = {}
        self.client_meta: dict[WebSocket, dict[str, Any]] = {}
        self.redis_client: Any | None = None
        self.redis_ready = False
        self.redis_retry_at = 0.0

    def configure_presence_store(self) -> None:
        self._redis(force=True)

    def _redis(self, force: bool = False):
        disabled = self.redis_url.lower() in {"", "0", "false", "no", "off", "disabled"}
        if disabled or self.redis_module is None:
            return None
        if self.redis_client is not None:
            return self.redis_client
        if not force and time.time() < self.redis_retry_at:
            return None
        try:
            client = self.redis_module.Redis.from_url(
                self.redis_url,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
                health_check_interval=30,
            )
            client.ping()
            self.redis_client = client
            self.redis_retry_at = 0
            if not self.redis_ready:
                self.logger.info("Redis presence store is ready")
            self.redis_ready = True
            return client
        except Exception as exc:
            if force or self.redis_ready:
                self.logger.warning("Redis presence store is unavailable, falling back to local memory: %s", exc)
            self.redis_client = None
            self.redis_ready = False
            self.redis_retry_at = time.time() + 30
            return None

    def _redis_error(self, exc: Exception) -> None:
        if self.redis_ready:
            self.logger.warning("Redis presence store failed, falling back to local memory: %s", exc)
        self.redis_client = None
        self.redis_ready = False
        self.redis_retry_at = time.time() + 30

    def _presence_key(self, meta: dict[str, Any]) -> str:
        space_id = int(meta.get("space_id") or 0)
        identity = self.clean_identity(meta.get("identity"))
        identity = identity if identity in {"male", "female"} else "unknown"
        device_type = self.clean_device_type(meta.get("device_type"))
        user_id = int(meta.get("user_id") or 0)
        connection_id = str(meta.get("connection_id") or uuid.uuid4().hex)
        meta["connection_id"] = connection_id
        return (
            f"{self.presence_key_prefix}:space:{space_id}:identity:{identity}:"
            f"device:{device_type}:user:{user_id}:conn:{connection_id}"
        )

    def _save_presence(self, meta: dict[str, Any]) -> None:
        client = self._redis()
        if client is None:
            return
        try:
            key = self._presence_key(meta)
            meta["presence_key"] = key
            payload = {
                "user_id": int(meta.get("user_id") or 0),
                "space_id": int(meta.get("space_id") or 0),
                "identity": self.clean_identity(meta.get("identity")) or "unknown",
                "device_type": self.clean_device_type(meta.get("device_type")),
                "session_id": str(meta.get("session_id") or ""),
                "connection_id": str(meta.get("connection_id") or ""),
                "process_id": self.process_id,
                "connected_at": str(meta.get("connected_at") or self.now_iso()),
                "refreshed_at": self.now_iso(),
            }
            client.setex(key, self.presence_ttl_seconds, json.dumps(payload, ensure_ascii=False))
        except Exception as exc:
            self._redis_error(exc)

    def _delete_presence(self, meta: dict[str, Any]) -> None:
        client = self._redis()
        if client is None:
            return
        try:
            key = meta.get("presence_key") or self._presence_key(meta)
            client.delete(key)
        except Exception as exc:
            self._redis_error(exc)

    def _scan_presence_keys(self, pattern: str) -> list[str]:
        client = self._redis()
        if client is None:
            return []
        try:
            return list(client.scan_iter(match=pattern, count=200))
        except Exception as exc:
            self._redis_error(exc)
            return []

    def _local_online_count(self, user_id: int) -> int:
        return len(self.clients.get(user_id, set()))

    def _local_online_users(self) -> set[int]:
        return {user_id for user_id, sockets in self.clients.items() if sockets}

    def _local_online_connections(self) -> int:
        return sum(len(sockets) for sockets in self.clients.values())

    def _local_identity_device_online(self, space_id: int, identity: str, device_type: str) -> bool:
        return any(
            meta.get("space_id") == space_id
            and meta.get("identity") == identity
            and meta.get("device_type") == device_type
            for meta in self.client_meta.values()
        )

    async def connect(
        self,
        user_id: int,
        ws: WebSocket,
        session_id: str = "",
        space_id: int | None = None,
        identity: str = "",
        device_type: str = "desktop",
        subprotocol: str | None = None,
    ) -> None:
        await ws.accept(subprotocol=subprotocol)
        self.clients.setdefault(user_id, set()).add(ws)
        self.client_meta[ws] = {
            "user_id": user_id,
            "session_id": session_id,
            "space_id": space_id,
            "identity": identity,
            "device_type": device_type,
            "connected_at": self.now_iso(),
            "connection_id": uuid.uuid4().hex,
        }
        self._save_presence(self.client_meta[ws])

    def disconnect(self, user_id: int, ws: WebSocket) -> None:
        self.clients.get(user_id, set()).discard(ws)
        meta = self.client_meta.pop(ws, None)
        if meta:
            self._delete_presence(meta)

    def refresh_ws_presence(self, ws: WebSocket) -> None:
        meta = self.client_meta.get(ws)
        if meta:
            self._save_presence(meta)

    def online_count(self, user_id: int) -> int:
        pattern = f"{self.presence_key_prefix}:space:*:identity:*:device:*:user:{int(user_id)}:conn:*"
        return max(self._local_online_count(user_id), len(self._scan_presence_keys(pattern)))

    def online_users(self) -> set[int]:
        users = self._local_online_users()
        pattern = f"{self.presence_key_prefix}:space:*:identity:*:device:*:user:*:conn:*"
        for key in self._scan_presence_keys(pattern):
            match = re.search(r":user:(\d+):conn:", key)
            if match:
                users.add(int(match.group(1)))
        return users

    def online_connections(self) -> int:
        pattern = f"{self.presence_key_prefix}:space:*:identity:*:device:*:user:*:conn:*"
        return max(self._local_online_connections(), len(self._scan_presence_keys(pattern)))

    def identity_device_online(self, space_id: int, identity: str, device_type: str) -> bool:
        identity = self.clean_identity(identity)
        device_type = self.clean_device_type(device_type)
        pattern = f"{self.presence_key_prefix}:space:{int(space_id)}:identity:{identity}:device:{device_type}:user:*:conn:*"
        return bool(self._scan_presence_keys(pattern)) or self._local_identity_device_online(int(space_id), identity, device_type)

    async def send_user(self, user_id: int, payload: dict[str, Any]) -> None:
        for ws in list(self.clients.get(user_id, set())):
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(user_id, ws)

    async def send_session(self, user_id: int, session_id: str, payload: dict[str, Any]) -> None:
        for ws in list(self.clients.get(user_id, set())):
            if self.client_meta.get(ws, {}).get("session_id") != session_id:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(user_id, ws)

    async def broadcast_space(self, space_id: int, payload: dict[str, Any]) -> None:
        ids = self.member_ids_loader(space_id)
        payload = {**payload, "space_id": space_id}
        for user_id in ids:
            await self.send_user(user_id, payload)
