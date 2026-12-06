"""Weather lookup and privacy-preserving browser location endpoints."""

import time
from math import isfinite

from fastapi import APIRouter

from runtime import *


router = APIRouter()


def clear_space_weather_cache(space_id: int) -> None:
    for key in list(WEATHER_CACHE):
        if key and int(key[0]) == int(space_id):
            WEATHER_CACHE.pop(key, None)


def own_weather_location(space: dict[str, Any]) -> dict[str, Any]:
    user = space["user"]
    con = db()
    try:
        row = con.execute(
            "SELECT updated_at FROM weather_locations WHERE space_id = ? AND user_id = ?",
            (space["id"], user["id"]),
        ).fetchone()
    finally:
        con.close()
    identity = clean_identity(user.get("identity"))
    fallback = (space.get(f"{identity}_location") or "").strip()
    return {
        "enabled": bool(row),
        "label": fallback or ("当前位置" if row else "尚未设置"),
        "fallback_city": fallback,
        "updated_at": row["updated_at"] if row else "",
    }


@router.get("/api/weather/location")
async def weather_location_status(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    return own_weather_location(space)


@router.post("/api/weather/location")
async def save_weather_location(
    payload: WeatherLocationIn,
    request: Request,
    space: dict[str, Any] = Depends(current_space),
) -> dict[str, Any]:
    user = space["user"]
    values = (payload.latitude, payload.longitude, payload.accuracy_m)
    if not all(isfinite(value) for value in values):
        raise HTTPException(status_code=400, detail="定位信息不正确，请重新获取")
    if not -90 <= payload.latitude <= 90 or not -180 <= payload.longitude <= 180:
        raise HTTPException(status_code=400, detail="定位信息不正确，请重新获取")
    if payload.accuracy_m < 0 or payload.accuracy_m > 100000:
        raise HTTPException(status_code=400, detail="定位精度不正确，请重新获取")
    check_rate_limit(
        f"weather-location:{space['id']}:{user['id']}:{request_ip(request)}",
        12,
        60 * 60,
        "定位更新太频繁，请稍后再试",
    )

    # Two decimals are roughly one kilometre: enough for weather without
    # retaining the phone's precise position.
    latitude = round(payload.latitude, 2)
    longitude = round(payload.longitude, 2)
    accuracy = round(payload.accuracy_m)
    con = db()
    try:
        con.execute(
            """
            INSERT INTO weather_locations(
                space_id, user_id, identity, latitude, longitude, accuracy_m, source, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'browser', ?)
            ON CONFLICT(space_id, user_id) DO UPDATE SET
                identity = excluded.identity,
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                accuracy_m = excluded.accuracy_m,
                source = excluded.source,
                updated_at = excluded.updated_at
            """,
            (
                space["id"], user["id"], clean_identity(user.get("identity")),
                latitude, longitude, accuracy, now_iso(),
            ),
        )
        con.commit()
    finally:
        con.close()
    clear_space_weather_cache(int(space["id"]))
    return own_weather_location(space)


@router.delete("/api/weather/location")
async def delete_weather_location(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    user = space["user"]
    con = db()
    try:
        con.execute(
            "DELETE FROM weather_locations WHERE space_id = ? AND user_id = ?",
            (space["id"], user["id"]),
        )
        con.commit()
    finally:
        con.close()
    clear_space_weather_cache(int(space["id"]))
    return own_weather_location(space)


def stored_locations(space_id: int) -> dict[str, dict[str, Any]]:
    con = db()
    try:
        rows = con.execute(
            """SELECT identity, latitude, longitude, updated_at
               FROM weather_locations WHERE space_id = ?""",
            (space_id,),
        ).fetchall()
    finally:
        con.close()
    return {
        clean_identity(row["identity"]): {
            "lat": float(row["latitude"]),
            "lon": float(row["longitude"]),
            "updated_at": row["updated_at"],
        }
        for row in rows
    }


@router.get("/api/weather")
async def weather(space: dict[str, Any] = Depends(current_space)) -> dict[str, Any]:
    code_map = {
        0: "晴", 1: "大部晴朗", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
        51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
        61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
        71: "小雪", 73: "中雪", 75: "大雪", 77: "米雪",
        80: "阵雨", 81: "阵雨", 82: "强阵雨", 85: "阵雪", 86: "强阵雪",
        95: "雷雨", 96: "雷雨伴冰雹", 99: "强雷雨伴冰雹",
    }
    weather_icons = {
        0: "sunny", 1: "mostly-sunny", 2: "cloudy", 3: "overcast", 45: "fog", 48: "fog",
        51: "drizzle", 53: "drizzle", 55: "drizzle", 56: "drizzle", 57: "drizzle",
        61: "rain", 63: "rain", 65: "rain", 66: "rain", 67: "rain",
        71: "snow", 73: "snow", 75: "snow", 77: "snow",
        80: "shower", 81: "shower", 82: "shower", 85: "snow", 86: "snow",
        95: "thunderstorm", 96: "thunderstorm", 99: "thunderstorm",
    }
    automatic = stored_locations(int(space["id"]))
    cache_key = (
        space.get("id") or 0,
        (space.get("male_location") or "").strip(),
        (space.get("female_location") or "").strip(),
        automatic.get("male", {}).get("lat"), automatic.get("male", {}).get("lon"),
        automatic.get("female", {}).get("lat"), automatic.get("female", {}).get("lon"),
    )
    now_ts = time.time()
    cached_weather = WEATHER_CACHE.get(cache_key)
    if cached_weather and now_ts - cached_weather["saved_at"] < WEATHER_CACHE_TTL_SECONDS:
        return cached_weather["data"]

    results = []
    slots = [
        {"identity": "male", "location": (space.get("male_location") or "").strip()},
        {"identity": "female", "location": (space.get("female_location") or "").strip()},
    ]
    resolved_by_identity = {}
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        for slot in slots:
            identity = slot["identity"]
            location = slot["location"]
            stored = automatic.get(identity)
            city = None
            if stored:
                city = {"name": location or "当前位置", "lat": stored["lat"], "lon": stored["lon"]}
            elif location:
                city = await geocode_city(client, location)
            if not city:
                results.append({
                    "identity": identity,
                    "city": location,
                    "temperature": "--",
                    "condition": "地点暂时无法识别" if location else "开启定位后显示天气",
                    "icon": "unknown" if location else "cloudy",
                    "wind": "--",
                    "source": "离线占位" if location else "尚未设置位置",
                    "forecast": [],
                })
                continue
            resolved_by_identity[identity] = city
            try:
                res = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": city["lat"], "longitude": city["lon"],
                        "current": "temperature_2m,weather_code,wind_direction_10m",
                        "daily": "temperature_2m_max,temperature_2m_min,weather_code",
                        "forecast_days": 6, "timezone": "Asia/Shanghai",
                    },
                )
                data = res.raise_for_status().json()
                cur = data["current"]
                daily = data.get("daily", {})
                forecasts = []
                for i in range(min(len(daily.get("time", [])), 5)):
                    code = daily["weather_code"][i]
                    forecasts.append({
                        "date": daily["time"][i],
                        "high": round(daily["temperature_2m_max"][i]),
                        "low": round(daily["temperature_2m_min"][i]),
                        "condition": code_map.get(code, "天气变化中"),
                        "icon": weather_icons.get(code, "rain"),
                        "weekday": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][dt.strptime(daily["time"][i], "%Y-%m-%d").weekday()],
                    })
                results.append({
                    "identity": identity, "city": city["name"],
                    "temperature": round(cur["temperature_2m"]),
                    "condition": code_map.get(cur["weather_code"], "天气变化中"),
                    "icon": weather_icons.get(cur["weather_code"], "rain"),
                    "wind": wind_direction(cur["wind_direction_10m"]),
                    "source": "Open-Meteo", "forecast": forecasts,
                })
            except Exception:
                fallback_weather = await fetch_wttr_weather(client, city)
                if fallback_weather:
                    fallback_weather["identity"] = identity
                    results.append(fallback_weather)
                else:
                    results.append({
                        "identity": identity, "city": city["name"], "temperature": "--",
                        "condition": "暂时获取失败", "icon": "unknown", "wind": "--",
                        "source": "离线占位", "forecast": [],
                    })
    male_city = resolved_by_identity.get("male")
    female_city = resolved_by_identity.get("female")
    payload = {
        "cities": results,
        "distance_km": distance_km(male_city, female_city) if male_city and female_city else "--",
    }
    has_live_weather = all(item.get("temperature") != "--" for item in results)
    if has_live_weather:
        WEATHER_CACHE[cache_key] = {"saved_at": now_ts, "data": payload}
    elif cached_weather and now_ts - cached_weather["saved_at"] < WEATHER_CACHE_STALE_SECONDS:
        stale_payload = dict(cached_weather["data"])
        stale_payload["stale"] = True
        return stale_payload
    return payload
