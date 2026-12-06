"""Quick interactions, miss-you signals, and messages."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/miss-you/count")
def miss_you_count(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    row = con.execute("SELECT COUNT(*) AS total FROM miss_you WHERE space_id = ?", (space["id"],)).fetchone()
    con.close()
    return {"total": row["total"] if row else 0}


@router.post("/api/miss-you")
async def miss_you(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    check_rate_limit(f"miss:{space['id']}:{user['id']}:{user['identity']}", 10, 60, "想你发送太频繁，请稍后再试")
    con = db()
    try:
        target_identity = other_identity(user["identity"])
        target_user_ids = other_member_ids(con, int(space["id"]), int(user["id"]))
        target_user_id = target_user_ids[0] if target_user_ids else int(user["id"])
        cur = con.execute(
            "INSERT INTO miss_you(space_id, from_user, from_identity, to_user, to_identity, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
            (space["id"], user["id"], user["identity"], target_user_id, target_identity, now_iso()),
        )
        con.commit()
        row = row_dict(con.execute("SELECT * FROM miss_you WHERE id = ? AND space_id = ?", (cur.lastrowid, space["id"])).fetchone())
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    payload = {"type": "miss_you", "space_id": space["id"], "payload": {"from": identity_name(space, user["identity"], user["name"]), **(row or {})}}
    for target_id in target_user_ids:
        await hub.send_user(target_id, payload)
    await hub.send_user(int(user["id"]), {"type": "miss_you_sent", "space_id": space["id"], "payload": row})
    push_data = push_payload(
        "想你提醒",
        f"{identity_name(space, user['identity'], user['name'])} 想你了",
        f"miss-you-{space['id']}",
    )
    for target_id in target_user_ids:
        queue_push_to_user(int(space["id"]), target_id, push_data)
    return row or {}


@router.get("/api/miss-you")
def miss_history(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    rows = [
        dict(r)
        for r in con.execute(
            """
            SELECT miss_you.*
            FROM miss_you
            WHERE miss_you.space_id = ? ORDER BY miss_you.id DESC LIMIT 30
            """,
            (space["id"],),
        )
    ]
    con.close()
    for row in rows:
        row["from_name"] = identity_name(space, row.get("from_identity", "male"))
        row["to_name"] = identity_name(space, row.get("to_identity") or other_identity(row.get("from_identity", "male")))
    return rows


@router.get("/api/interactions")
def quick_interaction_history(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    try:
        rows = con.execute(
            "SELECT * FROM quick_interactions WHERE space_id = ? ORDER BY id DESC LIMIT 80",
            (space["id"],),
        ).fetchall()
        return [quick_interaction_row(space, row) for row in rows]
    finally:
        con.close()


@router.get("/api/interactions/counts")
def quick_interaction_counts(space: dict[str, Any] = Depends(current_space)) -> dict[str, int]:
    counts = {kind: 0 for kind in QUICK_INTERACTION_LABELS}
    con = db()
    try:
        for row in con.execute(
            "SELECT kind, COUNT(*) AS total FROM quick_interactions WHERE space_id = ? GROUP BY kind",
            (space["id"],),
        ):
            kind = str(row["kind"] or "")
            if kind in counts:
                counts[kind] = int(row["total"] or 0)
        miss_row = con.execute(
            "SELECT COUNT(*) AS total FROM miss_you WHERE space_id = ?",
            (space["id"],),
        ).fetchone()
        counts["miss_you"] = int(miss_row["total"] if miss_row else counts["miss_you"])
        return counts
    finally:
        con.close()


@router.post("/api/interactions")
async def create_quick_interaction(
    data: QuickInteractionIn,
    space: dict[str, Any] = Depends(current_space),
) -> dict[str, Any]:
    user = space["user"]
    kind = (data.kind or "").strip().lower()
    if kind not in QUICK_INTERACTION_LABELS:
        raise HTTPException(status_code=400, detail="互动类型不正确")
    own_identity = clean_identity(user["identity"])
    requested_target = clean_identity(data.target_identity)
    cooldown_scope = f"weather:{requested_target}" if kind == "weather" else "quick-buttons"
    check_rate_limit(
        f"quick-interaction:{space['id']}:{user['id']}:{cooldown_scope}",
        1,
        QUICK_INTERACTION_COOLDOWN_SECONDS,
        f"先等 {QUICK_INTERACTION_COOLDOWN_SECONDS} 秒，再发送下一条吧",
    )
    context = {
        "city": re.sub(r"\s+", " ", str(data.city or "").strip())[:40],
        "condition": re.sub(r"\s+", " ", str(data.condition or "").strip())[:40],
        "temperature": re.sub(r"\s+", " ", str(data.temperature or "").strip())[:16],
    }
    start, end = today_bounds()
    con = db()
    try:
        notify_partner = not (kind == "weather" and requested_target == own_identity)
        if notify_partner:
            target = other_member(con, int(space["id"]), int(user["id"]))
            target_user_id = int(target["user_id"])
            target_identity = clean_identity(target["identity"])
        else:
            target_user_id = int(user["id"])
            target_identity = own_identity
        sender_name = identity_name(space, own_identity, user.get("name", ""))
        receiver_name = identity_name(space, target_identity)
        weather_ai_pool: list[str] = []
        weather_ai_pool_start_count = 0
        weather_city_request_count = 0
        if kind == "weather":
            weather_rows = con.execute(
                """
                SELECT ai_text, context_json
                FROM quick_interactions
                WHERE space_id = ? AND from_user = ? AND to_identity = ?
                  AND kind = 'weather' AND timestamp >= ? AND timestamp < ?
                ORDER BY id ASC
                """,
                (space["id"], user["id"], target_identity, start, end),
            ).fetchall()
            for weather_row in weather_rows:
                try:
                    saved_context = json.loads(weather_row["context_json"] or "{}")
                except Exception:
                    saved_context = {}
                if str(saved_context.get("city") or "") != context["city"]:
                    continue
                weather_city_request_count += 1
                saved_variants = saved_context.get("weather_ai_variants")
                if not weather_ai_pool and isinstance(saved_variants, list):
                    weather_ai_pool = [
                        str(item).strip()[:24]
                        for item in saved_variants
                        if str(item).strip()
                    ][:WEATHER_AI_VARIANTS_PER_DAY]
                    try:
                        weather_ai_pool_start_count = max(
                            0,
                            int(saved_context.get("weather_ai_start_count") or 0),
                        )
                    except (TypeError, ValueError):
                        weather_ai_pool_start_count = 0
        sequence_row = con.execute(
            "SELECT COUNT(*) AS total FROM quick_interactions WHERE space_id = ? AND kind = ?",
            (space["id"], kind),
        ).fetchone()
        sequence = int(sequence_row["total"] or 0) if sequence_row else 0
        fallback = quick_interaction_fallback(
            kind,
            sender_name,
            receiver_name,
            context,
            sequence,
            notify_partner,
        )
        timestamp = now_iso()
        cur = con.execute(
            """
            INSERT INTO quick_interactions(
                space_id, from_user, from_identity, to_user, to_identity,
                kind, ai_text, context_json, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                space["id"], user["id"], own_identity, target_user_id, target_identity,
                kind, fallback, json.dumps(context, ensure_ascii=False), timestamp,
            ),
        )
        interaction_id = int(cur.lastrowid)
        if kind == "miss_you" and notify_partner:
            con.execute(
                "INSERT INTO miss_you(space_id, from_user, from_identity, to_user, to_identity, timestamp) VALUES (?, ?, ?, ?, ?, ?)",
                (space["id"], user["id"], own_identity, target_user_id, target_identity, timestamp),
            )
        con.commit()
        row = con.execute(
            "SELECT * FROM quick_interactions WHERE id = ? AND space_id = ?",
            (interaction_id, space["id"]),
        ).fetchone()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    notification_map = {
        "miss_you": ("想你提醒", f"{sender_name} 想你了"),
        "what_doing": ("在干嘛", f"{sender_name} 想知道你在干嘛"),
        "drink_water": ("多喝水", f"{sender_name} 提醒你多喝水"),
        "unhappy": ("he~tui", f"{sender_name}he~tui向你吐了个口水"),
        "weather": (
            "天气提醒",
            f"{sender_name} 提醒你：{context['city'] or '你那边'}{context['condition'] or '天气有变化'}，出门照顾好自己",
        ),
    }
    notification_title, notification_body = notification_map[kind]
    if notify_partner:
        realtime_payload = {
            "type": "quick_interaction",
            "space_id": space["id"],
            "payload": {
                "id": interaction_id,
                "kind": kind,
                "from": sender_name,
                "from_identity": own_identity,
                "to": receiver_name,
                "to_identity": target_identity,
                "notification_title": notification_title,
                "notification_body": notification_body,
                "timestamp": row["timestamp"] if row else now_iso(),
            },
        }
        await hub.send_user(target_user_id, realtime_payload)
        queue_push_to_user(
            int(space["id"]),
            target_user_id,
            push_payload(
                notification_title,
                notification_body,
                f"quick-{kind}-{space['id']}-{interaction_id}",
                require_interaction=False,
            ),
        )

    ai_text = fallback
    ai_generated = False
    ai_reused = False
    if kind == "weather":
        if weather_ai_pool:
            replay_index = max(0, weather_city_request_count - weather_ai_pool_start_count)
            ai_text = weather_ai_pool[replay_index % len(weather_ai_pool)]
            context["weather_ai_reused"] = True
            ai_reused = True
        else:
            context["weather_ai_attempted"] = True
            context["weather_ai_start_count"] = weather_city_request_count
            weather_ai_pool, ai_generated = await generate_weather_interaction_variants(
                sender_name,
                receiver_name,
                context,
                notify_partner,
            )
            ai_text = weather_ai_pool[0] if weather_ai_pool else fallback
            context["weather_ai_variants"] = weather_ai_pool
            if ai_generated:
                context["weather_ai_generated"] = True
            else:
                context["weather_ai_fallback"] = True
        if notify_partner:
            context["weather_receiver_text"] = f"{ai_text}（来自{sender_name}的关心）"

    if kind == "weather":
        con = db()
        try:
            con.execute(
                "UPDATE quick_interactions SET ai_text = ?, context_json = ? WHERE id = ? AND space_id = ?",
                (ai_text, json.dumps(context, ensure_ascii=False), interaction_id, space["id"]),
            )
            con.commit()
            row = con.execute(
                "SELECT * FROM quick_interactions WHERE id = ? AND space_id = ?",
                (interaction_id, space["id"]),
            ).fetchone()
        finally:
            con.close()
    if notify_partner:
        await hub.send_user(
            target_user_id,
            {
                "type": "quick_interaction_danmaku",
                "space_id": space["id"],
                "payload": {
                    "id": interaction_id,
                    "kind": kind,
                    "ai_text": (
                        context.get("weather_receiver_text")
                        if kind == "weather"
                        else f"{ai_text}（来自{sender_name}）"
                    ),
                    "from": sender_name,
                    "from_identity": own_identity,
                    "timestamp": row["timestamp"] if row else now_iso(),
                },
            },
        )
    result = quick_interaction_row(space, row) if row else {
        "id": interaction_id,
        "kind": kind,
        "ai_text": ai_text,
        "timestamp": now_iso(),
    }
    result["ai_used"] = ai_generated
    result["ai_reused"] = ai_reused
    result["notified_partner"] = notify_partner
    if kind == "weather":
        result["sender_text"] = (
            f"{ai_text}（已发送给{receiver_name}你的关心）"
            if notify_partner
            else ai_text
        )
    return result


@router.get("/api/messages")
def messages(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    rows = [
        dict(r)
        for r in con.execute(
            """
            SELECT messages.*
            FROM messages
            WHERE messages.space_id = ? ORDER BY messages.id DESC LIMIT 80
            """,
            (space["id"],),
        )
    ]
    con.close()
    for row in rows:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
        row["avatar_url"] = space.get("female_avatar_url" if row.get("identity") == "female" else "male_avatar_url", "")
    return list(reversed(rows))


@router.post("/api/messages")
async def add_message(data: TextIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    check_rate_limit(f"message:{space['id']}:{user['id']}", 20, 60, "留言发送太频繁，请稍后再试")
    content = data.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Message is required")
    if len(content) > 99:
        raise HTTPException(status_code=400, detail="Message is too long")
    con = db()
    try:
        target_user_ids = other_member_ids(con, int(space["id"]), int(user["id"]))
        cur = con.execute("INSERT INTO messages(space_id, user_id, identity, content, timestamp) VALUES (?, ?, ?, ?, ?)", (space["id"], user["id"], user["identity"], content, now_iso()))
        con.commit()
        row = row_dict(
            con.execute(
                """
                SELECT messages.*
                FROM messages
                WHERE messages.id = ? AND messages.space_id = ?
                """,
                (cur.lastrowid, space["id"]),
            ).fetchone()
        )
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    if row:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
        row["avatar_url"] = space.get("female_avatar_url" if row.get("identity") == "female" else "male_avatar_url", "")
    await hub.broadcast_space(int(space["id"]), {"type": "message", "payload": row})
    if row:
        push_data = push_payload(
            "新悄悄话",
            f"{identity_name(space, user['identity'], user['name'])}：{content}",
            f"message-{space['id']}",
        )
        for target_id in target_user_ids:
            queue_push_to_user(int(space["id"]), target_id, push_data)
    return row or {}


@router.post("/api/messages/{message_id}/insight")
async def message_insight(message_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    check_rate_limit(
        f"message-insight-minute:{space['id']}:{user['id']}",
        MESSAGE_INSIGHT_MINUTE_LIMIT,
        MESSAGE_INSIGHT_WINDOW_SECONDS,
        "等会儿再试试吧~",
    )
    check_rate_limit(
        f"message-insight-daily:{space['id']}",
        MESSAGE_INSIGHT_DAILY_AI_LIMIT,
        24 * 60 * 60,
        "今天小屋读悄悄话有点多了，明天再继续吧",
    )
    con = db()
    try:
        row = con.execute(
            "SELECT * FROM messages WHERE id = ? AND space_id = ?",
            (message_id, space["id"]),
        ).fetchone()
        context_rows = con.execute(
            "SELECT * FROM messages WHERE space_id = ? ORDER BY id DESC LIMIT 10",
            (space["id"],),
        ).fetchall()
    finally:
        con.close()
    if not row:
        raise HTTPException(status_code=404, detail="没有找到这条悄悄话")
    content = re.sub(r"\s+", " ", str(row["content"] or "")).strip()[:200]
    sender_name = identity_name(space, row["identity"])
    viewer_name = identity_name(space, user["identity"], user.get("name", ""))
    context_items = []
    for context_row in reversed(context_rows or []):
        context_items.append(
            {
                "user_name": identity_name(space, context_row["identity"]),
                "content": re.sub(r"\s+", " ", str(context_row["content"] or "")).strip()[:200],
            }
        )
    fallback = message_insight_fallback(sender_name, viewer_name, content)
    text = await generate_message_insight_text(sender_name, viewer_name, content, fallback, context_items)
    return {"id": message_id, "text": text, "ai_used": bool(DEEPSEEK_API_KEY) and text != fallback}


@router.delete("/api/messages/{message_id}")
async def delete_message(message_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    row = con.execute("SELECT id FROM messages WHERE id = ? AND space_id = ?", (message_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这条留言")
    con.execute("DELETE FROM messages WHERE id = ? AND space_id = ?", (message_id, space["id"]))
    con.commit()
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "message_delete", "payload": {"id": message_id}})
    return {"ok": True}
