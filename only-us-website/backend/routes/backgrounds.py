"""AI background references, generation, and selection."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/backgrounds")
def list_backgrounds(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    references = [
        background_reference_row(row)
        for row in con.execute(
            "SELECT * FROM background_references WHERE space_id = ? ORDER BY id DESC LIMIT 1",
            (space["id"],),
        )
    ]
    backgrounds = [
        background_row(row)
        for row in con.execute(
            "SELECT * FROM space_backgrounds WHERE space_id = ? ORDER BY is_current DESC, id DESC LIMIT ?",
            (space["id"], BACKGROUND_GENERATED_RETAIN_LIMIT),
        )
    ]
    jobs = [
        background_job_row(row)
        for row in con.execute(
            """
            SELECT *
            FROM background_generation_jobs
            WHERE space_id = ? AND status IN ('pending', 'running')
            ORDER BY id DESC
            LIMIT 5
            """,
            (space["id"],),
        )
    ]
    start, end = today_bounds()
    used_today = con.execute(
        """
        SELECT COUNT(*) AS total
        FROM background_generation_jobs
        WHERE space_id = ? AND created_at >= ? AND created_at < ?
        """,
        (space["id"], start, end),
    ).fetchone()["total"]
    con.close()
    used_today = int(used_today or 0)
    return {
        "references": references,
        "backgrounds": backgrounds,
        "jobs": jobs,
        "current": next((item for item in backgrounds if item.get("is_current")), None),
        "styles": [
            {"key": key, "label": BACKGROUND_STYLE_DISPLAY_LABELS.get(key, BACKGROUND_STYLES[key]["label"])}
            for key in ENABLED_BACKGROUND_STYLE_KEYS
            if key in BACKGROUND_STYLES
        ],
        "limits": {
            "referenceLimit": BACKGROUND_REFERENCE_LIMIT,
            "generationReferenceLimit": BACKGROUND_GENERATION_REFERENCE_LIMIT,
            "dailyGenerateLimit": BACKGROUND_GENERATE_DAILY_LIMIT,
            "retainedBackgroundLimit": BACKGROUND_GENERATED_RETAIN_LIMIT,
            "generatedToday": used_today,
            "remainingToday": max(0, BACKGROUND_GENERATE_DAILY_LIMIT - used_today),
            "singleLimit": PHOTO_SINGLE_LIMIT,
        },
    }


@router.post("/api/backgrounds/references")
async def upload_background_references(
    files: list[UploadFile] = File(...),
    space: dict[str, Any] = Depends(current_space),
) -> dict[str, Any]:
    user = space["user"]
    if not files:
        raise HTTPException(status_code=400, detail="请选择参考图")
    files = files[:1]
    con = db()
    existing_rows = con.execute(
        "SELECT * FROM background_references WHERE space_id = ?",
        (space["id"],),
    ).fetchall()
    prepared = []
    for file in files:
        content = await read_upload_limited(file, PHOTO_SINGLE_LIMIT, "单张参考图不能超过 10MB")
        size = len(content)
        if size <= 0:
            con.close()
            raise HTTPException(status_code=400, detail="不能上传空文件")
        if size > PHOTO_SINGLE_LIMIT:
            con.close()
            raise HTTPException(status_code=400, detail="单张参考图不能超过 10MB")
        detected = validate_image_content(content)
        if not detected:
            con.close()
            raise HTTPException(status_code=400, detail="只能上传 JPG、PNG、WEBP 或 GIF 图片")
        content_type, suffix = detected
        prepared.append((file.filename or "参考图", content_type, suffix, content, size))
    saved: list[dict[str, Any]] = []
    try:
        for row in existing_rows:
            con.execute("DELETE FROM background_references WHERE id = ? AND space_id = ?", (row["id"], space["id"]))
            (space_background_reference_dir(int(space["id"])) / row["filename"]).unlink(missing_ok=True)
        for original_name, content_type, suffix, content, size in prepared:
            filename = f"{uuid.uuid4().hex}{suffix}"
            path = space_background_reference_dir(int(space["id"])) / filename
            path.write_bytes(content)
            cur = con.execute(
                """
                INSERT INTO background_references(space_id, user_id, identity, filename, original_name, content_type, size, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (space["id"], user["id"], user["identity"], filename, original_name, content_type, size, now_iso()),
            )
            row = con.execute(
                "SELECT * FROM background_references WHERE id = ? AND space_id = ?",
                (cur.lastrowid, space["id"]),
            ).fetchone()
            if row:
                saved.append(background_reference_row(row))
        con.commit()
    except Exception:
        con.rollback()
        for item in saved:
            (space_background_reference_dir(int(space["id"])) / item["filename"]).unlink(missing_ok=True)
        con.close()
        raise
    con.close()
    return {"items": saved}


@router.delete("/api/backgrounds/references/{reference_id}")
def delete_background_reference(reference_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    row = con.execute(
        "SELECT * FROM background_references WHERE id = ? AND space_id = ?",
        (reference_id, space["id"]),
    ).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这张参考图")
    con.execute("DELETE FROM background_references WHERE id = ? AND space_id = ?", (reference_id, space["id"]))
    con.commit()
    con.close()
    (space_background_reference_dir(int(space["id"])) / row["filename"]).unlink(missing_ok=True)
    return {"ok": True}


@router.post("/api/backgrounds/generate")
async def queue_background_generation(data: BackgroundGenerateIn, request: Request, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    check_rate_limit(f"background-generate:{user['id']}:{request_ip(request)}", 10, 60 * 60, "背景生成请求过于频繁")
    reference_ids = validate_background_generation_request(data)
    con = db()
    start, end = today_bounds()
    try:
        con.execute("BEGIN IMMEDIATE")
        used_today = con.execute(
            """
            SELECT COUNT(*) AS total
            FROM background_generation_jobs
            WHERE space_id = ? AND created_at >= ? AND created_at < ?
            """,
            (space["id"], start, end),
        ).fetchone()["total"]
        global_generated = con.execute(
            """
            SELECT COUNT(*) AS total
            FROM background_generation_jobs
            WHERE created_at >= ? AND created_at < ?
            """,
            (start, end),
        ).fetchone()["total"]
        global_active = con.execute(
            "SELECT COUNT(*) AS total FROM background_generation_jobs WHERE status IN ('pending', 'running')",
        ).fetchone()["total"]
        if int(global_generated or 0) >= BACKGROUND_GENERATE_GLOBAL_DAILY_LIMIT:
            raise HTTPException(status_code=429, detail="今天的 AI 背景生成总额度已用完，请明天再试")
        if int(global_active or 0) >= BACKGROUND_GENERATE_GLOBAL_CONCURRENCY:
            raise HTTPException(status_code=429, detail="当前生成任务较多，请稍后再试")
        if int(used_today or 0) >= BACKGROUND_GENERATE_DAILY_LIMIT:
            raise HTTPException(status_code=429, detail=f"今天最多生成 {BACKGROUND_GENERATE_DAILY_LIMIT} 次，明天再来吧")
        placeholders = ",".join("?" for _ in reference_ids)
        rows = con.execute(
            f"SELECT id FROM background_references WHERE space_id = ? AND id IN ({placeholders})",
            (space["id"], *reference_ids),
        ).fetchall()
        if len(rows) != len(reference_ids):
            raise HTTPException(status_code=404, detail="有参考图不属于当前空间")
        style = background_style(data.style_key)
        timestamp = now_iso()
        cur = con.execute(
            """
            INSERT INTO background_generation_jobs(
                space_id, user_id, identity, status, style_key, style_label, reference_ids, created_at, updated_at
            )
            VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                space["id"],
                user["id"],
                user["identity"],
                data.style_key,
                style["label"],
                json.dumps(reference_ids),
                timestamp,
                timestamp,
            ),
        )
        job = con.execute(
            "SELECT * FROM background_generation_jobs WHERE id = ? AND space_id = ?",
            (cur.lastrowid, space["id"]),
        ).fetchone()
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    asyncio.create_task(process_background_generation_job(int(job["id"])))
    item = background_job_row(job)
    await hub.broadcast_space(int(space["id"]), {"type": "background", "payload": {"action": "job_update", "job": item}})
    return {"job": item, "message": "背景制作中~等会儿再来看看吧，可以先关闭页面。"}


@router.patch("/api/backgrounds/{background_id}")
async def update_background(background_id: int, data: BackgroundSettingIn, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    row = con.execute("SELECT * FROM space_backgrounds WHERE id = ? AND space_id = ?", (background_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这张背景")
    if data.is_current is True:
        con.execute("UPDATE space_backgrounds SET is_current = 0 WHERE space_id = ?", (space["id"],))
        con.execute("UPDATE space_backgrounds SET is_current = 1 WHERE id = ? AND space_id = ?", (background_id, space["id"]))
    if data.motion_enabled is not None:
        con.execute(
            "UPDATE space_backgrounds SET motion_enabled = ? WHERE id = ? AND space_id = ?",
            (1 if data.motion_enabled else 0, background_id, space["id"]),
        )
    con.commit()
    updated = con.execute("SELECT * FROM space_backgrounds WHERE id = ? AND space_id = ?", (background_id, space["id"])).fetchone()
    con.close()
    item = background_row(updated)
    await hub.broadcast_space(int(space["id"]), {"type": "background", "payload": {"action": "update", "item": item}})
    return item


@router.delete("/api/backgrounds/{background_id}")
async def delete_background(background_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    row = con.execute("SELECT * FROM space_backgrounds WHERE id = ? AND space_id = ?", (background_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这张背景")
    con.execute("DELETE FROM space_backgrounds WHERE id = ? AND space_id = ?", (background_id, space["id"]))
    con.commit()
    con.close()
    (space_background_dir(int(space["id"])) / row["filename"]).unlink(missing_ok=True)
    await hub.broadcast_space(int(space["id"]), {"type": "background", "payload": {"action": "delete", "id": background_id}})
    return {"ok": True}


@router.get("/api/backgrounds/file/{filename}")
def background_file(filename: str, request: Request, token: str = "", download: bool = False, authorization: str = Header("")) -> FileResponse:
    user = current_media_user(request, token, authorization)
    if "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="没有找到这张图片")
    con = db()
    row = con.execute("SELECT *, 'background' AS kind FROM space_backgrounds WHERE filename = ?", (filename,)).fetchone()
    if row:
        require_space_member(con, int(user["id"]), int(row["space_id"]))
        con.close()
        path = space_background_dir(int(row["space_id"])) / filename
    else:
        row = con.execute("SELECT *, 'reference' AS kind FROM background_references WHERE filename = ?", (filename,)).fetchone()
        if not row:
            con.close()
            raise HTTPException(status_code=404, detail="没有找到这张图片")
        require_space_member(con, int(user["id"]), int(row["space_id"]))
        con.close()
        path = space_background_reference_dir(int(row["space_id"])) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="没有找到这张图片")
    disposition = "attachment" if download else "inline"
    return FileResponse(
        path,
        media_type=row["content_type"],
        filename=row["original_name"],
        content_disposition_type=disposition,
        headers={"Cache-Control": "private, max-age=604800, immutable"},
    )
