"""Authentication, users, invitations, and couple spaces."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.post("/api/register")
async def register(data: RegisterIn, request: Request) -> dict[str, Any]:
    username = normalize_phone(data.phone or data.username or "")
    check_rate_limit(f"register-ip:{request_ip(request)}", 8, 60 * 60, "注册尝试过于频繁，请稍后再试")
    check_rate_limit(f"register-user:{username}", 4, 60 * 60, "这个账号注册尝试过于频繁")
    password = validate_password_value(data.password)
    display_name = (data.display_name or data.male_name or data.female_name or username).strip()[:40] or username
    invite_code = (data.invite_code or "").strip().upper()
    space_name = (data.space_name or "").strip() or "Our space"
    anniversary_day = int(data.anniversary_day or 0)
    if anniversary_day < 0 or anniversary_day > 31:
        raise HTTPException(status_code=400, detail="Invalid anniversary day")
    together_date = data.together_date or None
    validate_not_future(together_date, "Together date")
    con = db()
    try:
        if REQUIRE_SMS_VERIFICATION:
            verify_phone_code(con, username, "register", data.sms_code)
        cur = con.execute(
            "INSERT INTO users(username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, hash_password(password), now_iso()),
        )
        user_id = int(cur.lastrowid)
        if invite_code:
            invitation = con.execute(
                "SELECT * FROM invitations WHERE code = ? AND used_at IS NULL",
                (invite_code,),
            ).fetchone()
            if not invitation:
                raise HTTPException(status_code=404, detail="Invite code is invalid or already used")
            if invitation["expires_at"] and dt.fromisoformat(invitation["expires_at"]) < dt.now(timezone.utc):
                raise HTTPException(status_code=400, detail="Invite code has expired")
            count = con.execute(
                "SELECT COUNT(*) AS total FROM couple_members WHERE space_id = ?",
                (invitation["space_id"],),
            ).fetchone()["total"]
            if count >= 2:
                raise HTTPException(status_code=400, detail="This space already has two members")
            used_identities = {
                str(row["identity"])
                for row in con.execute(
                    "SELECT identity FROM couple_members WHERE space_id = ?",
                    (invitation["space_id"],),
                )
            }
            identity = "female" if "male" in used_identities else "male"
            con.execute(
                "INSERT INTO couple_members(space_id, user_id, identity, role, display_name, joined_at) VALUES (?, ?, ?, 'partner', ?, ?)",
                (invitation["space_id"], user_id, identity, display_name, now_iso()),
            )
            column = "female_name" if identity == "female" else "male_name"
            con.execute(
                f"UPDATE couple_spaces SET {column} = ? WHERE id = ? AND COALESCE({column}, '') = ''",
                (display_name, invitation["space_id"]),
            )
            con.execute(
                "UPDATE invitations SET used_by = ?, used_at = ? WHERE id = ?",
                (user_id, now_iso(), invitation["id"]),
            )
        else:
            cur = con.execute(
                """
                INSERT INTO couple_spaces(name, met_date, anniversary_day, male_name, female_name, owner_id, created_at)
                VALUES (?, ?, ?, ?, '', ?, ?)
                """,
                (space_name, together_date, anniversary_day, display_name, user_id, now_iso()),
            )
            space_id = int(cur.lastrowid)
            con.execute(
                "INSERT INTO couple_members(space_id, user_id, identity, role, display_name, joined_at) VALUES (?, ?, 'male', 'owner', ?, ?)",
                (space_id, user_id, display_name, now_iso()),
            )
            if together_date:
                con.execute(
                    "INSERT INTO events(space_id, title, date, type) VALUES (?, ?, ?, 'met')",
                    (space_id, "Together date", together_date),
                )
        con.commit()
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(status_code=400, detail="手机号已被注册或邀请码已被使用") from exc
    except HTTPException:
        con.rollback()
        raise
    finally:
        con.close()
    return {"ok": True}


@router.post("/api/login")
async def login(data: LoginIn, request: Request) -> dict[str, Any]:
    username = normalize_phone(data.username or data.name or "")
    password = validate_password_value(data.password)
    check_rate_limit(f"login-ip:{request_ip(request)}", 30, 10 * 60, "登录尝试过于频繁，请稍后再试")
    check_rate_limit(f"login-user:{username}", 10, 10 * 60, "这个账号登录失败次数过多，请稍后再试")
    check_rate_limit(f"login:{request_ip(request)}:{username}", 8, 10 * 60, "登录尝试太频繁，请稍后再试")
    con = db()
    try:
        user = con.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if not user or not verify_password(password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="账号或密码不对")
        if password_needs_rehash(user["password_hash"]):
            con.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), user["id"]))
        session = create_user_session(con, int(user["id"]))
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"token": session["token"], "expires_at": session["expires_at"], "user": public_user(user)}


@router.post("/api/password/reset")
def reset_password(data: ResetPasswordIn) -> dict[str, bool]:
    phone = normalize_phone(data.phone)
    password = validate_password_value(data.password)
    if len(data.password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    con = db()
    try:
        user = con.execute("SELECT id FROM users WHERE username = ?", (phone,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="这个手机号还没有注册")
        verify_phone_code(con, phone, "reset", data.sms_code)
        con.execute(
            "UPDATE users SET password_hash = ?, session_id = '' WHERE id = ?",
            (hash_password(password), user["id"]),
        )
        revoke_user_sessions(con, int(user["id"]))
        con.commit()
    finally:
        con.close()
    return {"ok": True}


@router.post("/api/session/identity")
async def choose_identity(data: IdentityIn, response: Response, payload: dict[str, Any] = Depends(current_payload)) -> dict[str, Any]:
    identity = clean_identity(data.identity)
    user = authenticated_user_from_payload(payload)
    con = db()
    try:
        revoked_session_ids = revoke_identity_sessions(con, int(user["id"]), identity, str(payload["session_id"]))
        con.execute(
            """
            UPDATE user_sessions
            SET identity = ?, last_seen_at = ?
            WHERE user_id = ? AND session_id = ? AND revoked_at IS NULL
            """,
            (identity, now_iso(), user["id"], payload["session_id"]),
        )
        con.commit()
    finally:
        con.close()
    for session_id in revoked_session_ids:
        await hub.send_session(
            int(user["id"]),
            session_id,
            {
                "type": "session_revoked",
                "payload": {"reason": "这个身份已在其他设备登录"},
            },
        )
    selected = {**user, "identity": identity}
    next_token = sign({"id": user["id"], "session_id": payload["session_id"], "identity": identity, "exp": payload["exp"]})
    expires_at = dt.fromisoformat(str(payload["exp"]).replace("Z", "+00:00"))
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    response.set_cookie(
        MEDIA_COOKIE_NAME,
        next_token,
        max_age=max(0, int((expires_at - dt.now(timezone.utc)).total_seconds())),
        secure=IS_PRODUCTION,
        httponly=True,
        samesite="strict",
        path="/api",
    )
    return {
        "token": next_token,
        "expires_at": payload["exp"],
        "user": selected,
    }


@router.post("/api/logout")
def logout(payload: dict[str, Any] = Depends(current_payload)) -> dict[str, bool]:
    user = authenticated_user_from_payload(payload)
    con = db()
    con.execute(
        "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND session_id = ? AND revoked_at IS NULL",
        (now_iso(), user["id"], payload["session_id"]),
    )
    con.commit()
    con.close()
    return {"ok": True}


@router.get("/api/me")
def me(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"user": user}


@router.get("/api/spaces")
def list_spaces(user: dict[str, Any] = Depends(current_user)) -> list[dict[str, Any]]:
    con = db()
    rows = con.execute(
        """
        SELECT s.*, m.role, m.identity, m.display_name,
            (SELECT COUNT(*) FROM couple_members cm WHERE cm.space_id = s.id) AS member_count
        FROM couple_spaces s
        JOIN couple_members m ON m.space_id = s.id
        WHERE m.user_id = ?
        ORDER BY s.id DESC
        """,
        (user["id"],),
    ).fetchall()
    con.close()
    return [space_payload(row) for row in rows]


@router.post("/api/spaces")
def create_space(data: SpaceIn, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    name = data.name.strip() or "我们的空间"
    identity = clean_identity(data.identity or user.get("identity"))
    display_name = data.display_name.strip() or identity_name({}, identity)
    anniversary_day = int(data.anniversary_day or 0)
    if anniversary_day < 0 or anniversary_day > 31:
        raise HTTPException(status_code=400, detail="纪念日日期不正确")
    together_date = data.together_date or data.met_date
    validate_not_future(together_date, "在一起时间")
    male_name = display_name if identity == "male" else ""
    female_name = display_name if identity == "female" else ""
    con = db()
    cur = con.execute(
        """
        INSERT INTO couple_spaces(name, met_date, anniversary_day, male_name, female_name, owner_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (name, together_date or None, anniversary_day, male_name, female_name, user["id"], now_iso()),
    )
    space_id = cur.lastrowid
    con.execute(
        "INSERT INTO couple_members(space_id, user_id, identity, role, display_name, joined_at) VALUES (?, ?, ?, 'owner', ?, ?)",
        (space_id, user["id"], identity, display_name, now_iso()),
    )
    if together_date:
        con.execute(
            "INSERT INTO events(space_id, title, date, type) VALUES (?, ?, ?, 'met')",
            (space_id, "在一起的日子", together_date),
        )
    con.commit()
    space = require_space_member(con, int(user["id"]), int(space_id))
    con.close()
    return space


@router.post("/api/spaces/join")
def join_space(data: JoinSpaceIn, request: Request, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    code = data.code.strip().upper()
    check_rate_limit(f"join-ip:{request_ip(request)}", 20, 10 * 60, "邀请码尝试过于频繁，请稍后再试")
    check_rate_limit(f"join-user:{user['id']}", 20, 10 * 60, "邀请码尝试过于频繁，请稍后再试")
    con = db()
    invitation = con.execute(
        "SELECT * FROM invitations WHERE code = ? AND used_at IS NULL",
        (code,),
    ).fetchone()
    if not invitation:
        con.close()
        raise HTTPException(status_code=404, detail="邀请码不存在或已经使用")
    if invitation["expires_at"] and dt.fromisoformat(invitation["expires_at"]) < dt.now(timezone.utc):
        con.close()
        raise HTTPException(status_code=400, detail="邀请码已经过期")
    count = con.execute("SELECT COUNT(*) AS total FROM couple_members WHERE space_id = ?", (invitation["space_id"],)).fetchone()["total"]
    if count >= 2:
        con.close()
        raise HTTPException(status_code=400, detail="这个空间已经有两位成员")
    display_name = data.display_name.strip() or user["username"]
    used_identities = {
        str(row["identity"])
        for row in con.execute(
            "SELECT identity FROM couple_members WHERE space_id = ?",
            (invitation["space_id"],),
        )
    }
    identity = "female" if "male" in used_identities else "male"
    try:
        con.execute(
            "INSERT INTO couple_members(space_id, user_id, identity, role, display_name, joined_at) VALUES (?, ?, ?, 'partner', ?, ?)",
            (invitation["space_id"], user["id"], identity, display_name, now_iso()),
        )
        column = "female_name" if identity == "female" else "male_name"
        con.execute(f"UPDATE couple_spaces SET {column} = ? WHERE id = ? AND COALESCE({column}, '') = ''", (display_name, invitation["space_id"]))
        con.execute(
            "UPDATE invitations SET used_by = ?, used_at = ? WHERE id = ?",
            (user["id"], now_iso(), invitation["id"]),
        )
        con.commit()
    except sqlite3.IntegrityError as exc:
        con.rollback()
        raise HTTPException(status_code=400, detail="你已经在这个空间里了") from exc
    space = require_space_member(con, int(user["id"]), int(invitation["space_id"]))
    con.close()
    return space


@router.post("/api/spaces/{space_id}/invitations")
def create_invitation(
    space_id: int,
    data: InvitationIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    con = db()
    member_space = require_space_member(con, int(user["id"]), space_id)
    count = con.execute("SELECT COUNT(*) AS total FROM couple_members WHERE space_id = ?", (space_id,)).fetchone()["total"]
    if count >= 2:
        con.close()
        raise HTTPException(status_code=400, detail="这个空间已经有两位成员")
    code = uuid.uuid4().hex[:8].upper()
    expires_at = (dt.now(timezone.utc) + timedelta(days=max(1, min(data.days, 30)))).isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO invitations(space_id, code, created_by, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
        (space_id, code, user["id"], expires_at, now_iso()),
    )
    con.commit()
    con.close()
    return {"code": code, "expires_at": expires_at}


@router.put("/api/spaces/{space_id}/profile")
def update_space_profile(
    space_id: int,
    data: ProfileIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    display_name = data.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=400, detail="名字不能为空")
    con = db()
    space = require_space_member(con, int(user["id"]), space_id)
    identity = clean_identity(space.get("identity"))
    column = "female_name" if identity == "female" else "male_name"
    con.execute(f"UPDATE couple_spaces SET {column} = ? WHERE id = ?", (display_name, space_id))
    con.execute(
        "UPDATE couple_members SET display_name = ? WHERE space_id = ? AND user_id = ?",
        (display_name, space_id, user["id"]),
    )
    con.commit()
    space = require_space_member(con, int(user["id"]), space_id)
    con.close()
    return space


@router.put("/api/spaces/{space_id}/together-date")
def update_space_together_date(
    space_id: int,
    data: SpaceDateIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    together_date = data.together_date.strip()
    if not together_date:
        raise HTTPException(status_code=400, detail="\u5728\u4e00\u8d77\u65f6\u95f4\u4e0d\u80fd\u4e3a\u7a7a")
    validate_not_future(together_date, "\u5728\u4e00\u8d77\u65f6\u95f4")
    con = db()
    member_space = require_space_member(con, int(user["id"]), space_id)
    con.execute("UPDATE couple_spaces SET met_date = ? WHERE id = ?", (together_date, space_id))
    event = con.execute(
        "SELECT id FROM events WHERE space_id = ? AND type = 'met' ORDER BY id LIMIT 1",
        (space_id,),
    ).fetchone()
    if event:
        con.execute(
            "UPDATE events SET title = ?, date = ? WHERE id = ? AND space_id = ?",
            ("\u5728\u4e00\u8d77\u7684\u65e5\u5b50", together_date, event["id"], space_id),
        )
    else:
        con.execute(
            "INSERT INTO events(space_id, title, date, type) VALUES (?, ?, ?, 'met')",
            (space_id, "\u5728\u4e00\u8d77\u7684\u65e5\u5b50", together_date),
        )
    con.commit()
    space = require_space_member(con, int(user["id"]), space_id)
    con.close()
    return space


@router.put("/api/spaces/{space_id}/settings")
def update_space_settings(
    space_id: int,
    data: SpaceSettingsIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    name = data.name.strip() or "我们的空间"
    male_location = data.male_location.strip()[:80]
    female_location = data.female_location.strip()[:80]
    if len(name) > 60:
        raise HTTPException(status_code=400, detail="空间名字不能超过 60 个字")
    con = db()
    try:
        member_space = require_space_member(con, int(user["id"]), space_id)
        identity = clean_identity(member_space.get("identity"))
        if identity == "female":
            con.execute(
                "UPDATE couple_spaces SET name = ?, female_location = ? WHERE id = ?",
                (name, female_location, space_id),
            )
        else:
            con.execute(
                "UPDATE couple_spaces SET name = ?, male_location = ? WHERE id = ?",
                (name, male_location, space_id),
            )
        con.commit()
        space = require_space_member(con, int(user["id"]), space_id)
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return space


@router.get("/api/users")
def users(space: dict[str, Any] = Depends(current_space)) -> list[dict[str, Any]]:
    return [
        {
            "id": "male",
            "identity": "male",
            "name": identity_name(space, "male"),
            "role": "male",
            "avatar_url": space.get("male_avatar_url", ""),
        },
        {
            "id": "female",
            "identity": "female",
            "name": identity_name(space, "female"),
            "role": "female",
            "avatar_url": space.get("female_avatar_url", ""),
        },
    ]


@router.post("/api/users/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    x_space_id: str | None = Header(None, alias="X-Space-Id"),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    content = await read_upload_limited(file, 5 * 1024 * 1024, "Avatar must be 5MB or smaller")
    detected = detect_image_file(content)
    if not detected:
        raise HTTPException(status_code=400, detail="Only JPG/PNG/WEBP/GIF are supported")
    content, suffix, content_type = prepared_avatar_file(content)
    filename = f"avatar_{uuid.uuid4().hex[:12]}{suffix}"
    con = db()

    if x_space_id:
        try:
            space_id = int(x_space_id)
        except ValueError as exc:
            con.close()
            raise HTTPException(status_code=400, detail="Invalid space id") from exc
        member_space = require_space_member(con, int(user["id"]), space_id)
        identity = clean_identity(member_space.get("identity"))
        column = "female_avatar" if identity == "female" else "male_avatar"
        old = con.execute(f"SELECT {column} FROM couple_spaces WHERE id = ?", (space_id,)).fetchone()
        if old and old[column]:
            (space_avatar_dir(space_id) / old[column]).unlink(missing_ok=True)
        (space_avatar_dir(space_id) / filename).write_bytes(content)
        con.execute(f"UPDATE couple_spaces SET {column} = ? WHERE id = ?", (filename, space_id))
        con.commit()
        con.close()
        return {"ok": True, "avatar_url": f"/api/spaces/{space_id}/avatar/{identity}?v={quote(filename)}"}

    (user_avatar_dir(int(user["id"])) / filename).write_bytes(content)
    old = con.execute("SELECT avatar FROM users WHERE id = ?", (user["id"],)).fetchone()
    if old and old["avatar"]:
        (user_avatar_dir(int(user["id"])) / old["avatar"]).unlink(missing_ok=True)
    con.execute("UPDATE users SET avatar = ? WHERE id = ?", (filename, user["id"]))
    con.commit()
    con.close()
    return {"ok": True, "avatar_url": f"/api/users/avatar/{user['id']}?v={quote(filename)}"}


@router.get("/api/spaces/{space_id}/avatar/{identity}")
def get_space_avatar(space_id: int, identity: str) -> FileResponse:
    identity = clean_identity(identity)
    column = "female_avatar" if identity == "female" else "male_avatar"
    con = db()
    row = con.execute(f"SELECT {column} FROM couple_spaces WHERE id = ?", (space_id,)).fetchone()
    con.close()
    if not row or not row[column]:
        raise HTTPException(status_code=404)
    path = space_avatar_dir(space_id) / row[column]
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=avatar_media_type(path), headers={"Cache-Control": "public, max-age=86400, immutable"})


@router.get("/api/users/avatar/{user_id}")
def get_avatar(user_id: int) -> FileResponse:
    con = db()
    row = con.execute("SELECT avatar FROM users WHERE id = ?", (user_id,)).fetchone()
    con.close()
    if not row or not row["avatar"]:
        raise HTTPException(status_code=404)
    path = user_avatar_dir(user_id) / row["avatar"]
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=avatar_media_type(path), headers={"Cache-Control": "public, max-age=86400, immutable"})


@router.put("/api/spaces/{space_id}/next-meeting")
def update_next_meeting(
    space_id: int,
    data: NextMeetingIn,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    try:
        meeting_date = date.fromisoformat(data.date.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="\u4e0b\u6b21\u89c1\u9762\u65f6\u95f4\u683c\u5f0f\u4e0d\u6b63\u786e") from exc
    if meeting_date < date.today():
        raise HTTPException(status_code=400, detail="\u4e0b\u6b21\u89c1\u9762\u65f6\u95f4\u4e0d\u80fd\u65e9\u4e8e\u4eca\u5929")
    con = db()
    require_space_member(con, int(user["id"]), space_id)
    event = con.execute(
        "SELECT id FROM events WHERE space_id = ? AND type = 'next_meeting' ORDER BY id LIMIT 1",
        (space_id,),
    ).fetchone()
    if event:
        con.execute(
            "UPDATE events SET title = ?, date = ? WHERE id = ? AND space_id = ?",
            ("\u4e0b\u6b21\u89c1\u9762", meeting_date.isoformat(), event["id"], space_id),
        )
        event_id = event["id"]
    else:
        cur = con.execute(
            "INSERT INTO events(space_id, title, date, type) VALUES (?, ?, ?, 'next_meeting')",
            (space_id, "\u4e0b\u6b21\u89c1\u9762", meeting_date.isoformat()),
        )
        event_id = cur.lastrowid
    con.commit()
    row = row_dict(con.execute("SELECT * FROM events WHERE id = ? AND space_id = ?", (event_id, space_id)).fetchone())
    con.close()
    return row or {}
