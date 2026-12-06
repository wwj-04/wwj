"""Photo and music storage endpoints."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.get("/api/photos")
def list_photos(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    rows = [
        photo_row(r)
        for r in con.execute(
            """
            SELECT photos.*
            FROM photos
            WHERE photos.space_id = ? ORDER BY photos.id DESC
            """,
            (space["id"],),
        )
    ]
    for row in rows:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
    usage = photo_usage(con, int(space["id"]))
    con.close()
    return {"items": rows, "usage": usage}


@router.post("/api/photos")
async def upload_photos(files: list[UploadFile] = File(...), location: str = Form(""), space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    require_time_machine_enabled()
    user = space["user"]
    if not files:
        raise HTTPException(status_code=400, detail="请选择要上传的照片")
    if len(files) > PHOTO_BATCH_LIMIT:
        raise HTTPException(status_code=400, detail=f"一次最多上传 {PHOTO_BATCH_LIMIT} 张")
    prepared = []
    batch_size = 0
    for file in files:
        content = await read_upload_limited(file, PHOTO_SINGLE_LIMIT, "单张照片不能超过 10MB")
        size = len(content)
        if size <= 0:
            raise HTTPException(status_code=400, detail="不能上传空文件")
        detected = validate_image_content(content)
        if not detected:
            raise HTTPException(status_code=400, detail="只能上传 JPG、PNG、WEBP 或 GIF 图片")
        content_type, suffix = detected
        if size > PHOTO_SINGLE_LIMIT:
            raise HTTPException(status_code=400, detail="单张照片不能超过 10MB")
        batch_size += size
        prepared.append((file.filename or "照片", content_type, suffix, content, size))
    con = db()
    usage = photo_usage(con, int(space["id"]))
    if usage["used"] + batch_size > PHOTO_TOTAL_LIMIT:
        con.close()
        raise HTTPException(status_code=400, detail="相册容量已接近 1GB，请先删除一些照片")
    saved = []
    try:
        for original_name, content_type, suffix, content, size in prepared:
            filename = f"{uuid.uuid4().hex}{suffix}"
            path = space_photo_dir(int(space["id"])) / filename
            path.write_bytes(content)
            cur = con.execute(
                "INSERT INTO photos(space_id, user_id, identity, filename, original_name, content_type, size, location, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (space["id"], user["id"], user["identity"], filename, original_name, content_type, size, location.strip() or "", now_iso()),
            )
            row = con.execute(
                """
                SELECT photos.*
                FROM photos
                WHERE photos.id = ? AND photos.space_id = ?
                """,
                (cur.lastrowid, space["id"]),
            ).fetchone()
            if row:
                item = photo_row(row)
                item["user_name"] = identity_name(space, item.get("identity", "male"))
                saved.append(item)
        con.commit()
    except Exception:
        con.rollback()
        for item in saved:
            (space_photo_dir(int(space["id"])) / item["filename"]).unlink(missing_ok=True)
        con.close()
        raise
    usage = photo_usage(con, int(space["id"]))
    con.close()
    await hub.broadcast_space(int(space["id"]), {"type": "photo", "payload": {"action": "upload", "items": saved}})
    return {"items": saved, "usage": usage}


@router.get("/api/photos/file/{filename}")
def photo_file(filename: str, request: Request, token: str = "", download: bool = False, authorization: str = Header("")) -> FileResponse:
    user = current_media_user(request, token, authorization)
    if "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="没有找到这张照片")
    con = db()
    row = con.execute("SELECT * FROM photos WHERE filename = ?", (filename,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这张照片")
    require_space_member(con, int(user["id"]), int(row["space_id"]))
    con.close()
    path = space_photo_dir(int(row["space_id"])) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="没有找到这张照片")
    disposition = "attachment" if download else "inline"
    return FileResponse(path, media_type=row["content_type"], filename=row["original_name"], content_disposition_type=disposition)


@router.delete("/api/photos/{photo_id}")
async def delete_photo(photo_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    con = db()
    row = con.execute("SELECT * FROM photos WHERE id = ? AND space_id = ?", (photo_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这张照片")
    con.execute("DELETE FROM photos WHERE id = ? AND space_id = ?", (photo_id, space["id"]))
    con.commit()
    usage = photo_usage(con, int(space["id"]))
    con.close()
    (space_photo_dir(int(space["id"])) / row["filename"]).unlink(missing_ok=True)
    await hub.broadcast_space(int(space["id"]), {"type": "photo", "payload": {"action": "delete", "id": photo_id}})
    return {"ok": True, "usage": usage}


@router.get("/api/music")
def list_music(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    con = db()
    rows = [
        music_row(r)
        for r in con.execute(
            """
            SELECT music_tracks.*
            FROM music_tracks
            WHERE music_tracks.space_id = ? ORDER BY music_tracks.id DESC
            """,
            (space["id"],),
        )
    ]
    con.close()
    for row in rows:
        row["user_name"] = identity_name(space, row.get("identity", "male"))
    return rows


@router.post("/api/music")
async def upload_music(request: Request, file: UploadFile = File(...), space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    check_rate_limit(f"music-upload:{user['id']}:{request_ip(request)}", 10, 60 * 60, "音乐上传过于频繁")
    content = await read_upload_limited(file, MUSIC_SINGLE_LIMIT, "单首音乐不能超过 50MB")
    size = len(content)
    if size <= 0:
        raise HTTPException(status_code=400, detail="不能上传空文件")
    detected = detect_music_file(content)
    if not detected:
        raise HTTPException(status_code=400, detail="只能上传 MP3、WAV、M4A、AAC、OGG 或 FLAC 音乐")
    content_type, suffix = detected
    if size > MUSIC_SINGLE_LIMIT:
        raise HTTPException(status_code=400, detail="单首音乐不能超过 50MB")
    filename = f"{uuid.uuid4().hex}{suffix}"
    path = space_music_dir(int(space["id"])) / filename
    con = db()
    try:
        usage = con.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(size), 0) AS used FROM music_tracks WHERE space_id = ?",
            (space["id"],),
        ).fetchone()
        if int(usage["total"]) >= MUSIC_TRACK_LIMIT or int(usage["used"]) + size > MUSIC_TOTAL_LIMIT:
            raise HTTPException(status_code=400, detail="音乐数量或总容量已达到上限，请先删除一些音乐")
        path.write_bytes(content)
        cur = con.execute(
            "INSERT INTO music_tracks(space_id, user_id, identity, filename, original_name, content_type, size, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (space["id"], user["id"], user["identity"], filename, file.filename or "音乐", content_type or "audio/mpeg", size, now_iso()),
        )
        row = con.execute(
            """
            SELECT music_tracks.*
            FROM music_tracks
            WHERE music_tracks.id = ? AND music_tracks.space_id = ?
            """,
            (cur.lastrowid, space["id"]),
        ).fetchone()
        con.commit()
    except Exception:
        con.rollback()
        path.unlink(missing_ok=True)
        raise
    finally:
        con.close()
    item = music_row(row)
    item["user_name"] = identity_name(space, item.get("identity", "male"))
    await hub.broadcast_space(int(space["id"]), {"type": "music", "payload": {"action": "upload", "item": item}})
    return item


@router.get("/api/music/file/{filename}")
def music_file(filename: str, request: Request, token: str = "", authorization: str = Header("")) -> FileResponse:
    user = current_media_user(request, token, authorization)
    if "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="没有找到这首音乐")
    con = db()
    row = con.execute("SELECT * FROM music_tracks WHERE filename = ?", (filename,)).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这首音乐")
    require_space_member(con, int(user["id"]), int(row["space_id"]))
    con.close()
    path = space_music_dir(int(row["space_id"])) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="没有找到这首音乐")
    return FileResponse(path, media_type=row["content_type"], filename=row["original_name"], content_disposition_type="inline")


@router.delete("/api/music/{track_id}")
async def delete_music(track_id: int, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    con = db()
    row = con.execute("SELECT * FROM music_tracks WHERE id = ? AND space_id = ?", (track_id, space["id"])).fetchone()
    if not row:
        con.close()
        raise HTTPException(status_code=404, detail="没有找到这首音乐")
    con.execute("DELETE FROM music_tracks WHERE id = ? AND space_id = ?", (track_id, space["id"]))
    con.commit()
    con.close()
    (space_music_dir(int(space["id"])) / row["filename"]).unlink(missing_ok=True)
    await hub.broadcast_space(int(space["id"]), {"type": "music", "payload": {"action": "delete", "id": track_id}})
    return {"ok": True}
