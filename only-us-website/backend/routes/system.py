"""Health, visits, and presence endpoints."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@router.get("/api/push/config")
def push_config() -> dict[str, Any]:
    return {"enabled": push_enabled(), "public_key": VAPID_PUBLIC_KEY}


@router.get("/api/spaces/{space_id}/presence")
async def space_presence_status(space_id: int, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    con = db()
    try:
        space = require_space_member(con, int(user["id"]), space_id)
    finally:
        con.close()
    return await space_presence(space)


@router.post("/api/visits")
def record_visit(
    data: VisitIn,
    request: Request,
    authorization: str = Header(""),
) -> dict[str, bool]:
    user = optional_user_from_authorization(authorization)
    ip = request_ip(request)[:80]
    check_rate_limit(f"visits:{ip}", 120, 60, "访问过于频繁，请稍后再试")
    user_agent = request.headers.get("user-agent", "")[:260]
    path = (data.path or "/").strip()[:180] or "/"
    space_id = data.space_id if isinstance(data.space_id, int) else None
    con = db()
    try:
        if space_id is not None:
            member = None
            if user:
                member = con.execute(
                    "SELECT 1 FROM couple_members WHERE space_id = ? AND user_id = ?",
                    (space_id, user["id"]),
                ).fetchone()
            if member is None:
                space_id = None
        con.execute(
            "INSERT INTO site_visits(user_id, space_id, path, ip, user_agent, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user["id"] if user else None, space_id, path, ip, user_agent, now_iso()),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"ok": True}
