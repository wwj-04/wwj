"""Shared activities and home boards."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/shared-activities")
def list_activities(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    rows = [dict(r) for r in con.execute("SELECT * FROM shared_activities WHERE space_id = ? ORDER BY id DESC", (space["id"],))]
    con.close()
    return rows


@router.post("/api/shared-activities")
async def add_activity(data: ActivityIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    cur = con.execute("INSERT INTO shared_activities(space_id, category, title, description, status, timestamp) VALUES (?, ?, ?, ?, ?, ?)", (space["id"], data.category, data.title, data.description, data.status, now_iso()))
    con.commit()
    row = row_dict(con.execute("SELECT * FROM shared_activities WHERE id = ? AND space_id = ?", (cur.lastrowid, space["id"])).fetchone())
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "shared_activity", "payload": {"action": "create", "item": row}})
    return row or {}


@router.put("/api/shared-activities/{activity_id}")
async def edit_activity(activity_id: int, data: ActivityIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    con.execute("UPDATE shared_activities SET category = ?, title = ?, description = ?, status = ?, timestamp = ? WHERE id = ? AND space_id = ?", (data.category, data.title, data.description, data.status, now_iso(), activity_id, space["id"]))
    con.commit()
    row = row_dict(con.execute("SELECT * FROM shared_activities WHERE id = ? AND space_id = ?", (activity_id, space["id"])).fetchone())
    con.close()
    if not row:
        raise HTTPException(status_code=404, detail="没有找到这条共同经历")
    await hub.broadcast_space(int(space["id"]), {"type": "shared_activity", "payload": {"action": "update", "item": row}})
    return row


@router.delete("/api/shared-activities/{activity_id}")
async def delete_activity(activity_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    con.execute("DELETE FROM shared_activities WHERE id = ? AND space_id = ?", (activity_id, space["id"]))
    con.commit()
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "shared_activity", "payload": {"action": "delete", "id": activity_id}})
    return {"ok": True}


@router.get("/api/home-boards")
def list_home_boards(board_type: str = "praise", space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    if board_type not in ("praise", "grudge"):
        raise HTTPException(status_code=400, detail="board_type 只能是 praise 或 grudge")
    con = db()
    rows = [
        dict(r)
        for r in con.execute(
            """
            SELECT home_boards.*
            FROM home_boards
            WHERE home_boards.space_id = ? AND home_boards.board_type = ? ORDER BY home_boards.id DESC LIMIT 30
            """,
            (space["id"], board_type),
        )
    ]
    con.close()
    for row in rows:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
    return list(reversed(rows))


@router.post("/api/home-boards")
async def add_home_board(data: BoardIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    if data.board_type not in ("praise", "grudge"):
        raise HTTPException(status_code=400, detail="board_type 只能是 praise 或 grudge")
    if not data.content.strip():
        raise HTTPException(status_code=400, detail="内容不能为空")
    con = db()
    cur = con.execute("INSERT INTO home_boards(space_id, user_id, identity, board_type, content, timestamp) VALUES (?, ?, ?, ?, ?, ?)", (space["id"], user["id"], user["identity"], data.board_type, data.content.strip(), now_iso()))
    con.commit()
    row = row_dict(
        con.execute(
            """
            SELECT home_boards.*
            FROM home_boards
            WHERE home_boards.id = ? AND home_boards.space_id = ?
            """,
            (cur.lastrowid, space["id"]),
        ).fetchone()
    )
    con.close()
    if row:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
    await hub.broadcast_space(int(space["id"]), {"type": "home_board", "payload": {"action": "create", "board_type": data.board_type, "item": row}})
    return row or {}


@router.delete("/api/home-boards/{board_id}")
async def delete_home_board(board_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    row = con.execute("SELECT id, board_type FROM home_boards WHERE id = ? AND space_id = ?", (board_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这条记录")
    board_type = row["board_type"]
    con.execute("DELETE FROM home_boards WHERE id = ? AND space_id = ?", (board_id, space["id"]))
    con.commit()
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "home_board", "payload": {"action": "delete", "board_type": board_type, "id": board_id}})
    return {"ok": True}
