"""Push notification and SMS endpoints."""

from fastapi import APIRouter

from runtime import *


router = APIRouter()


@router.post("/api/push/subscribe")
def subscribe_push(data: PushSubscribeIn, request: Request, space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    user = space["user"]
    endpoint = validate_push_endpoint(str(data.subscription.get("endpoint") or "").strip())
    keys = data.subscription.get("keys") or {}
    device_type = clean_device_type(data.device_type)
    if not endpoint or not keys.get("p256dh") or not keys.get("auth"):
        raise HTTPException(status_code=400, detail="浏览器通知订阅不完整")
    if not push_enabled():
        raise HTTPException(status_code=400, detail="服务器还没有配置后台通知密钥")
    if len(str(keys.get("p256dh") or "")) > 512 or len(str(keys.get("auth") or "")) > 256:
        raise HTTPException(status_code=400, detail="通知订阅密钥格式不正确")
    subscription_json = json.dumps(data.subscription, ensure_ascii=False)
    if len(subscription_json.encode("utf-8")) > 8192:
        raise HTTPException(status_code=400, detail="通知订阅数据过大")
    check_rate_limit(f"push-subscribe:{user['id']}:{request_ip(request)}", 10, 10 * 60, "通知订阅操作过于频繁")
    now = now_iso()
    con = db()
    try:
        con.execute(
            """
            INSERT INTO push_subscriptions(user_id, space_id, identity, endpoint, subscription_json, device_type, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                user_id = excluded.user_id,
                space_id = excluded.space_id,
                identity = excluded.identity,
                subscription_json = excluded.subscription_json,
                device_type = excluded.device_type,
                updated_at = excluded.updated_at
            """,
            (
                user["id"],
                space["id"],
                user["identity"],
                endpoint,
                subscription_json,
                device_type,
                now,
                now,
            ),
        )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return {"ok": True}


@router.post("/api/push/unsubscribe")
def unsubscribe_push(
    data: dict[str, Any],
    request: Request,
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    subscription = data.get("subscription") or {}
    endpoint = validate_push_endpoint(str(subscription.get("endpoint") or "").strip())
    if not endpoint:
        raise HTTPException(status_code=400, detail="通知订阅地址不完整")
    check_rate_limit(
        f"push-unsubscribe:{user['id']}:{request_ip(request)}",
        10,
        10 * 60,
        "通知解绑操作过于频繁",
    )
    con = db()
    try:
        cur = con.execute(
            "DELETE FROM push_subscriptions WHERE endpoint = ? AND user_id = ?",
            (endpoint, user["id"]),
        )
        con.commit()
    finally:
        con.close()
    return {"ok": True, "removed": int(cur.rowcount or 0)}


@router.post("/api/push/test")
async def test_push(space: dict[str, Any] = Depends(current_space)) -> dict[str, bool]:
    user = space["user"]
    identity = clean_identity(user.get("identity"))
    if identity not in ("male", "female"):
        raise HTTPException(status_code=400, detail="请先选择身份")
    payload = {
        "title": "通知测试",
        "body": "这是一条服务器后台推送测试，换电脑也可以用它验证。",
        "tag": f"push-test-{space['id']}-{identity}",
        "url": "/",
        "force_notification": True,
    }
    queue_push_to_user(int(space["id"]), int(user["id"]), json.dumps(payload, ensure_ascii=False))
    return {"ok": True}


@router.post("/api/sms-code")
async def create_sms_code(data: SmsCodeIn, request: Request) -> dict[str, Any]:
    phone = normalize_phone(data.phone)
    purpose = validate_sms_purpose(data.purpose)
    check_rate_limit(f"sms-ip:{request_ip(request)}", 8, 60 * 60, "验证码请求过于频繁，请稍后再试")
    check_rate_limit(f"sms-phone:{phone}", 5, 60 * 60, "这个手机号请求验证码过于频繁")
    con = db()
    try:
        existing = con.execute("SELECT id FROM users WHERE username = ?", (phone,)).fetchone()
        if purpose == "register" and existing:
            raise HTTPException(status_code=400, detail="这个手机号已经注册")
        if purpose == "reset" and not existing:
            raise HTTPException(status_code=404, detail="这个手机号还没有注册")
        latest = con.execute(
            """
            SELECT created_at FROM phone_verification_codes
            WHERE phone = ? AND purpose = ?
            ORDER BY id DESC LIMIT 1
            """,
            (phone, purpose),
        ).fetchone()
        if latest:
            created_at = dt.fromisoformat(latest["created_at"])
            wait = SMS_CODE_COOLDOWN_SECONDS - int((dt.now(timezone.utc) - created_at).total_seconds())
            if wait > 0:
                raise HTTPException(status_code=429, detail=f"验证码已发送，请 {wait} 秒后再试")
        code = f"{random.SystemRandom().randint(0, 999999):06d}"
        await send_sms_code(phone, code, purpose)
        con.execute(
            """
            INSERT INTO phone_verification_codes(phone, purpose, code_hash, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                phone,
                purpose,
                hash_password(code),
                (dt.now(timezone.utc) + timedelta(minutes=SMS_CODE_TTL_MINUTES)).isoformat(timespec="seconds"),
                now_iso(),
            ),
        )
        con.commit()
    finally:
        con.close()
    result: dict[str, Any] = {"ok": True, "expires_in": SMS_CODE_TTL_MINUTES * 60}
    if APP_ENV not in {"production", "prod"} and not SMS_WEBHOOK_URL:
        result["dev_code"] = code
    return result
