"""Events, time bottles, and daily check-ins."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


def birthday_celebration_for(space: dict[str, Any], user: dict[str, Any], today_date) -> dict[str, Any] | None:
    today = today_date.isoformat()
    birthday_column = "female_birthday" if user["identity"] == "female" else "male_birthday"
    con = db()
    birthday_row = con.execute(
        f"SELECT {birthday_column} AS birthday FROM couple_spaces WHERE id = ?",
        (space["id"],),
    ).fetchone()
    con.close()
    birthday = str(birthday_row["birthday"] or "") if birthday_row else ""
    preview_for_user = bool(BIRTHDAY_PREVIEW_USER_ID and BIRTHDAY_PREVIEW_DATE) and (
        today == BIRTHDAY_PREVIEW_DATE
        and hmac.compare_digest(str(user.get("id") or ""), BIRTHDAY_PREVIEW_USER_ID)
    )
    if birthday != today_date.strftime("%m-%d") and not preview_for_user:
        return None

    name = identity_name(space, user["identity"], user.get("display_name") or "")
    title = f"{name}，生日快乐"
    message = "愿新一岁的每一天，都有好心情、好运气，也一直有人认真地爱着你。"
    signature = "来自最爱你的那个人"
    return {
        "kind": "birthday",
        "name": name,
        "title": title,
        "eyebrow": f"{today_date.month} 月 {today_date.day} 日 · 只属于你的今天",
        "message": message,
        "signature": signature,
        "date": today,
        "preview": preview_for_user,
    }


@router.get("/api/events")
def list_events(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    rows = [dict(r) for r in con.execute("SELECT * FROM events WHERE space_id = ? ORDER BY date", (space["id"],))]
    con.close()
    if space.get("met_date") and not any(row["type"] == "met" for row in rows):
        rows.insert(0, {"id": 0, "space_id": space["id"], "title": "在一起的日子", "date": space["met_date"], "type": "met"})
    return rows


@router.post("/api/events")
def add_event(data: EventIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    cur = con.execute("INSERT INTO events(space_id, title, date, type) VALUES (?, ?, ?, ?)", (space["id"], data.title, data.date, data.type))
    con.commit()
    row = row_dict(con.execute("SELECT * FROM events WHERE id = ? AND space_id = ?", (cur.lastrowid, space["id"])).fetchone())
    con.close()
    return row or {}


@router.get("/api/time-bottles")
def list_time_bottles(space: dict[str, Any] = Depends(current_space)) -> dict[str, list[dict[str, Any]]]:
    viewer_identity = clean_identity(space["user"].get("identity"))
    con = db()
    rows = con.execute(
        """
        SELECT *
        FROM time_bottles
        WHERE space_id = ?
          AND (author_identity = ? OR target_identity = ?)
        ORDER BY id DESC
        """,
        (space["id"], viewer_identity, viewer_identity),
    ).fetchall()
    con.close()
    items = [time_bottle_payload(row, space, viewer_identity) for row in rows]
    return {
        "sent": [item for item in items if item["author_identity"] == viewer_identity],
        "received": [item for item in items if item["target_identity"] == viewer_identity],
    }


@router.post("/api/time-bottles")
async def create_time_bottle(data: TimeBottleIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    require_time_machine_enabled()
    user = space["user"]
    author_identity = clean_identity(user.get("identity"))
    target_identity = other_identity(author_identity)
    title = clean_bottle_title(data.title)
    content = clean_bottle_content(data.content)
    unlock_at = parse_iso_datetime(data.unlock_at, "打开时间")
    password_hash = hash_password(clean_bottle_password(data.password))
    con = db()
    cur = con.execute(
        """
        INSERT INTO time_bottles(
            space_id, author_user_id, author_identity, target_identity,
            title, content, unlock_at, password_hash, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            space["id"],
            user["id"],
            author_identity,
            target_identity,
            title,
            content,
            unlock_at,
            password_hash,
            now_iso(),
            now_iso(),
        ),
    )
    row = con.execute("SELECT * FROM time_bottles WHERE id = ? AND space_id = ?", (cur.lastrowid, space["id"])).fetchone()
    con.commit()
    con.close()
    item = time_bottle_payload(row, space, author_identity, include_content=True)
    await hub.broadcast_space(int(space["id"]), {"type": "time_bottle", "payload": {"action": "create", "item": item}})
    return item


@router.patch("/api/time-bottles/{bottle_id}")
async def update_time_bottle(bottle_id: int, data: TimeBottleIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    require_time_machine_enabled()
    viewer_identity = clean_identity(space["user"].get("identity"))
    con = db()
    row = con.execute("SELECT * FROM time_bottles WHERE id = ? AND space_id = ?", (bottle_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这个时光瓶")
    if row["author_identity"] != viewer_identity:
        con.close()
        raise HTTPException(status_code=403, detail="只能修改自己写的时光瓶")
    title = clean_bottle_title(data.title)
    content = clean_bottle_content(data.content)
    unlock_at = parse_iso_datetime(data.unlock_at, "打开时间")
    password = clean_bottle_password(data.password, required=False)
    if password:
        con.execute(
            """
            UPDATE time_bottles
            SET title = ?, content = ?, unlock_at = ?, password_hash = ?, updated_at = ?
            WHERE id = ? AND space_id = ?
            """,
            (title, content, unlock_at, hash_password(password), now_iso(), bottle_id, space["id"]),
        )
    else:
        con.execute(
            """
            UPDATE time_bottles
            SET title = ?, content = ?, unlock_at = ?, updated_at = ?
            WHERE id = ? AND space_id = ?
            """,
            (title, content, unlock_at, now_iso(), bottle_id, space["id"]),
        )
    con.commit()
    updated = con.execute("SELECT * FROM time_bottles WHERE id = ? AND space_id = ?", (bottle_id, space["id"])).fetchone()
    con.close()
    item = time_bottle_payload(updated, space, viewer_identity, include_content=True)
    await hub.broadcast_space(int(space["id"]), {"type": "time_bottle", "payload": {"action": "update", "item": item}})
    return item


@router.post("/api/time-bottles/{bottle_id}/open")
def open_time_bottle(bottle_id: int, data: TimeBottleOpenIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    require_time_machine_enabled()
    viewer_identity = clean_identity(space["user"].get("identity"))
    con = db()
    row = con.execute(
        """
        SELECT *
        FROM time_bottles
        WHERE id = ? AND space_id = ?
          AND (author_identity = ? OR target_identity = ?)
        """,
        (bottle_id, space["id"], viewer_identity, viewer_identity),
    ).fetchone()
    con.close()
    if not row:
        raise HTTPException(status_code=404, detail="没有找到这个时光瓶")
    unlocked = is_time_reached(row["unlock_at"])
    is_author = row["author_identity"] == viewer_identity
    if not is_author and not unlocked:
        if not verify_password(data.password or "", row["password_hash"]):
            raise HTTPException(status_code=403, detail="还没到打开时间，提前打开需要正确密码")
    return time_bottle_payload(row, space, viewer_identity, include_content=True)


@router.delete("/api/time-bottles/{bottle_id}")
async def delete_time_bottle(bottle_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    viewer_identity = clean_identity(space["user"].get("identity"))
    con = db()
    row = con.execute("SELECT * FROM time_bottles WHERE id = ? AND space_id = ?", (bottle_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这个时光瓶")
    if row["author_identity"] != viewer_identity:
        con.close()
        raise HTTPException(status_code=403, detail="只能删除自己写的时光瓶")
    con.execute("DELETE FROM time_bottles WHERE id = ? AND space_id = ?", (bottle_id, space["id"]))
    con.commit()
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "time_bottle", "payload": {"action": "delete", "id": bottle_id}})
    return {"ok": True}


@router.get("/api/checkins")
def list_checkins(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    today_date = dt.now(CHINA_TZ).date()
    con = db()
    rows = [dict(r) for r in con.execute("SELECT * FROM checkins WHERE space_id = ? AND user_id = ? AND identity = ? ORDER BY date DESC", (space["id"], user["id"], user["identity"]))]
    all_rows = [dict(r) for r in con.execute("SELECT * FROM checkins WHERE space_id = ? ORDER BY date DESC, timestamp DESC, id DESC", (space["id"],))]
    days = {r["date"] for r in rows}
    streak = 0
    cursor = today_date
    while cursor.isoformat() in days:
        streak += 1
        cursor -= timedelta(days=1)
    members = [
        {"identity": "male", "name": identity_name(space, "male"), "avatar_url": space.get("male_avatar_url", "")},
        {"identity": "female", "name": identity_name(space, "female"), "avatar_url": space.get("female_avatar_url", "")},
    ]
    grouped: dict[str, dict[str, Any]] = {}
    for row in all_rows:
        day = row["date"]
        bucket = grouped.setdefault(day, {"date": day, "users": []})
        bucket["users"].append({
            "identity": row["identity"],
            "timestamp": row["timestamp"],
        })
    calendar = [grouped[day] for day in sorted(grouped.keys(), reverse=True)]
    con.close()
    result = {"items": rows, "calendar": calendar, "members": members, "streak": streak, "today": today_date.isoformat()}
    if today_date.isoformat() in days:
        celebration = birthday_celebration_for(space, user, today_date)
        if celebration:
            result["birthday_celebration"] = celebration
    return result


@router.post("/api/checkins")
async def checkin(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    today_date = dt.now(CHINA_TZ).date()
    today = today_date.isoformat()
    con = db()
    inserted = con.execute(
        "INSERT OR IGNORE INTO checkins(space_id, user_id, identity, date, timestamp) VALUES (?, ?, ?, ?, ?)",
        (space["id"], user["id"], user["identity"], today, now_iso()),
    ).rowcount == 1
    con.commit()
    row = row_dict(con.execute("SELECT * FROM checkins WHERE space_id = ? AND user_id = ? AND identity = ? AND date = ?", (space["id"], user["id"], user["identity"], today)).fetchone())
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "checkin", "payload": row})
    result = row or {}
    celebration = birthday_celebration_for(space, user, today_date) if inserted else None
    if celebration:
        result["birthday_celebration"] = celebration
    return result


@router.get("/api/checkins/mutual")
def mutual_checkin(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    today_date = dt.now(CHINA_TZ).date()
    today = today_date.isoformat()
    con = db()
    members = [
        {"id": "male", "identity": "male", "name": identity_name(space, "male"), "role": "male", "avatar_url": space.get("male_avatar_url", "")},
        {"id": "female", "identity": "female", "name": identity_name(space, "female"), "role": "female", "avatar_url": space.get("female_avatar_url", "")},
    ]
    result = {"today": today, "users": []}
    for u in members:
        row = con.execute("SELECT * FROM checkins WHERE space_id = ? AND identity = ? AND date = ?", (space["id"], u["identity"], today)).fetchone()
        result["users"].append({"id": u["id"], "identity": u["identity"], "name": u["name"], "role": u["role"], "avatar_url": u["avatar_url"], "checked": row is not None, "timestamp": row["timestamp"] if row else None})
    all_checked = bool(result["users"]) and all(u["checked"] for u in result["users"])
    result["all_checked"] = all_checked
    if all_checked:
        streak = 0
        cursor = today_date
        while True:
            ok = True
            for u in members:
                r = con.execute("SELECT 1 FROM checkins WHERE space_id = ? AND identity = ? AND date = ?", (space["id"], u["identity"], cursor.isoformat())).fetchone()
                if not r:
                    ok = False
                    break
            if ok:
                streak += 1
                cursor -= timedelta(days=1)
            else:
                break
        result["mutual_streak"] = streak
    con.close()
    return result
