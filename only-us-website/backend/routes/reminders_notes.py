"""Scheduled reminders and private notes."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/reminders")
def list_reminders(status: str = "all", space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    allowed = {"all", "pending", "sent", "cancelled", "failed"}
    if status not in allowed:
        raise HTTPException(status_code=400, detail="提醒状态不正确")
    user_id = int(space["user"]["id"])
    params: list[Any] = [space["id"], user_id, user_id]
    where = "WHERE r.couple_id = ? AND (r.creator_user_id = ? OR r.receiver_user_id = ?)"
    if status != "all":
        where += " AND r.status = ?"
        params.append(status)
    con = db()
    rows = [
        reminder_row(row, user_id)
        for row in con.execute(
            reminder_select_sql(where + " ORDER BY r.remind_at DESC, r.id DESC LIMIT 120"),
            params,
        )
    ]
    con.close()
    groups = {key: [item for item in rows if item["status"] == key] for key in ("pending", "sent", "cancelled", "failed")}
    return {"items": rows, "groups": groups}


@router.post("/api/reminders")
async def create_reminder(data: ReminderIn, request: Request, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    user_id = int(user["id"])
    content = clean_reminder_content(data.content)
    remind_at = parse_reminder_time(data.remind_at)
    check_rate_limit(
        f"reminder-create:{request_ip(request)}:{user_id}",
        REMINDER_CREATE_WINDOW_LIMIT,
        REMINDER_CREATE_WINDOW_SECONDS,
        "提醒创建太频繁，请稍后再试",
    )
    start, end = today_bounds()
    con = db()
    try:
        receiver = other_member(con, int(space["id"]), user_id)
        today_count = con.execute(
            """
            SELECT COUNT(*) AS total
            FROM reminders
            WHERE couple_id = ? AND creator_user_id = ? AND created_at >= ? AND created_at < ?
            """,
            (space["id"], user_id, start, end),
        ).fetchone()
        if int(today_count["total"] or 0) >= REMINDER_CREATE_DAILY_LIMIT:
            raise HTTPException(status_code=429, detail="今天创建的提醒有点多了，明天再继续吧")
        now = now_iso()
        cur = con.execute(
            """
            INSERT INTO reminders(couple_id, creator_user_id, receiver_user_id, content, remind_at, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (space["id"], user_id, int(receiver["user_id"]), content, remind_at, now, now),
        )
        con.commit()
        row = con.execute(reminder_select_sql("WHERE r.id = ?"), (cur.lastrowid,)).fetchone()
    finally:
        con.close()
    item = reminder_row(row, user_id)
    await hub.send_user(int(item["receiver_user_id"]), {"type": "reminder_update", "space_id": int(space["id"]), "payload": item})
    return item


@router.patch("/api/reminders/{reminder_id}")
async def update_reminder(reminder_id: int, data: ReminderIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user_id = int(space["user"]["id"])
    content = clean_reminder_content(data.content)
    remind_at = parse_reminder_time(data.remind_at)
    con = db()
    try:
        row = con.execute(
            "SELECT * FROM reminders WHERE id = ? AND couple_id = ? AND creator_user_id = ?",
            (reminder_id, space["id"], user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="没有找到这条提醒")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail="只有待提醒可以修改")
        updated_at = now_iso()
        con.execute(
            """
            UPDATE reminders
            SET content = ?, remind_at = ?, failure_reason = '', updated_at = ?
            WHERE id = ? AND couple_id = ? AND creator_user_id = ? AND status = 'pending'
            """,
            (content, remind_at, updated_at, reminder_id, space["id"], user_id),
        )
        con.commit()
        updated = con.execute(reminder_select_sql("WHERE r.id = ?"), (reminder_id,)).fetchone()
    finally:
        con.close()
    item = reminder_row(updated, user_id)
    await hub.send_user(int(item["receiver_user_id"]), {"type": "reminder_update", "space_id": int(space["id"]), "payload": item})
    return item


@router.post("/api/reminders/{reminder_id}/cancel")
async def cancel_reminder(reminder_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user_id = int(space["user"]["id"])
    con = db()
    try:
        row = con.execute(
            "SELECT * FROM reminders WHERE id = ? AND couple_id = ? AND creator_user_id = ?",
            (reminder_id, space["id"], user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="没有找到这条提醒")
        if row["status"] != "pending":
            raise HTTPException(status_code=400, detail="只有待提醒可以取消")
        con.execute(
            """
            UPDATE reminders
            SET status = 'cancelled', updated_at = ?
            WHERE id = ? AND couple_id = ? AND creator_user_id = ? AND status = 'pending'
            """,
            (now_iso(), reminder_id, space["id"], user_id),
        )
        con.commit()
        updated = con.execute(reminder_select_sql("WHERE r.id = ?"), (reminder_id,)).fetchone()
    finally:
        con.close()
    item = reminder_row(updated, user_id)
    await hub.send_user(int(item["receiver_user_id"]), {"type": "reminder_update", "space_id": int(space["id"]), "payload": item})
    return item


@router.get("/api/notes")
def list_notes(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    user = space["user"]
    con = db()
    rows = [dict(r) for r in con.execute("SELECT * FROM notes WHERE space_id = ? AND user_id = ? AND identity = ? ORDER BY id DESC", (space["id"], user["id"], user["identity"]))]
    con.close()
    return rows


@router.post("/api/notes")
def add_note(data: NoteIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    con = db()
    cur = con.execute("INSERT INTO notes(space_id, user_id, identity, title, content, timestamp) VALUES (?, ?, ?, ?, ?, ?)", (space["id"], user["id"], user["identity"], data.title, data.content, now_iso()))
    con.commit()
    row = row_dict(con.execute("SELECT * FROM notes WHERE id = ? AND space_id = ? AND user_id = ? AND identity = ?", (cur.lastrowid, space["id"], user["id"], user["identity"])).fetchone())
    con.close()
    return row or {}


@router.put("/api/notes/{note_id}")
def edit_note(note_id: int, data: NoteIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    con = db()
    con.execute("UPDATE notes SET title = ?, content = ?, timestamp = ? WHERE id = ? AND space_id = ? AND user_id = ? AND identity = ?", (data.title, data.content, now_iso(), note_id, space["id"], user["id"], user["identity"]))
    con.commit()
    row = row_dict(con.execute("SELECT * FROM notes WHERE id = ? AND space_id = ? AND user_id = ? AND identity = ?", (note_id, space["id"], user["id"], user["identity"])).fetchone())
    con.close()
    if not row:
        raise HTTPException(status_code=404, detail="没有找到这篇日记")
    return row


@router.delete("/api/notes/{note_id}")
def delete_note(note_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    user = space["user"]
    con = db()
    con.execute("DELETE FROM notes WHERE id = ? AND space_id = ? AND user_id = ? AND identity = ?", (note_id, space["id"], user["id"], user["identity"]))
    con.commit()
    con.close()
    return {"ok": True}
