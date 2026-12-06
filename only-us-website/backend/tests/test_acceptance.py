"""End-to-end API checks against an isolated temporary database."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_ROOT = Path(tempfile.mkdtemp(prefix="couple-acceptance-"))
sys.path.insert(0, str(BACKEND_DIR))

os.environ["LOVE_APP_ENV"] = "development"
os.environ["LOVE_APP_SECRET"] = "acceptance-only-secret-change-before-production"
os.environ["LOVE_DB_PATH"] = str(TEST_ROOT / "acceptance.db")
os.environ["LOVE_UPLOAD_DIR"] = str(TEST_ROOT / "uploads")
os.environ["LOVE_REDIS_URL"] = "disabled"
os.environ["LOVE_DEEPSEEK_API_KEY"] = ""
os.environ["LOVE_IMAGE_API_KEY"] = ""
os.environ["LOVE_REQUIRE_SMS_VERIFICATION"] = "0"

from fastapi.testclient import TestClient

from app import app
import routes.memories as memories_routes
from runtime import (
    CHINA_TZ,
    city_from_common_coords,
    cleanup_background_references_after_job,
    cleanup_background_references_on_startup,
    db,
    now_iso,
    space_background_reference_dir,
)


class CoupleWebsiteAcceptanceTest(unittest.TestCase):
    password = "LocalTest-716"

    @classmethod
    def setUpClass(cls) -> None:
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()
        cls._prepare_users()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client_context.__exit__(None, None, None)

    @classmethod
    def _post_ok(cls, path: str, **kwargs):
        response = cls.client.post(path, **kwargs)
        if response.status_code >= 400:
            raise AssertionError(f"{path} failed: {response.status_code} {response.text}")
        return response

    @classmethod
    def _login(cls, phone: str) -> tuple[str, dict]:
        payload = cls._post_ok(
            "/api/login",
            json={"username": phone, "password": cls.password},
        ).json()
        return payload["token"], payload["user"]

    @classmethod
    def _auth(cls, token: str, space_id: int | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {token}"}
        if space_id is not None:
            headers["X-Space-Id"] = str(space_id)
        return headers

    @classmethod
    def _prepare_users(cls) -> None:
        cls._post_ok(
            "/api/register",
            json={
                "phone": "18800001001",
                "password": cls.password,
                "display_name": "测试甲",
                "space_name": "验收小屋",
                "together_date": "2026-01-01",
            },
        )
        cls.token_a, cls.user_a = cls._login("18800001001")
        spaces = cls.client.get("/api/spaces", headers=cls._auth(cls.token_a)).json()
        cls.space_id = int(spaces[0]["id"])
        invitation = cls._post_ok(
            f"/api/spaces/{cls.space_id}/invitations",
            headers=cls._auth(cls.token_a),
            json={"days": 7},
        ).json()

        cls._post_ok(
            "/api/register",
            json={
                "phone": "18800001002",
                "password": cls.password,
                "display_name": "测试乙",
                "invite_code": invitation["code"],
            },
        )
        cls.token_b, cls.user_b = cls._login("18800001002")

        cls._post_ok(
            "/api/register",
            json={
                "phone": "18800001003",
                "password": cls.password,
                "display_name": "旁观者",
                "space_name": "另一个空间",
            },
        )
        cls.token_outsider, cls.user_outsider = cls._login("18800001003")

    def test_01_health_and_security_headers(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(200, response.status_code)
        self.assertEqual({"ok": True}, response.json())
        self.assertEqual("nosniff", response.headers.get("x-content-type-options"))
        self.assertEqual("DENY", response.headers.get("x-frame-options"))
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        permissions = response.headers.get("permissions-policy", "")
        self.assertIn("geolocation=(self)", permissions)
        self.assertIn("camera=()", permissions)

    def test_01b_administrator_api_is_not_included(self) -> None:
        response = self.client.post(
            "/api/admin/login",
            json={"password": "not-used"},
        )
        self.assertEqual(404, response.status_code)

    def test_01a_identity_selection_sets_a_valid_media_cookie(self) -> None:
        token, _ = self._login("18800001001")
        response = self.client.post(
            "/api/session/identity",
            headers=self._auth(token),
            json={"identity": "male"},
        )
        self.assertEqual(200, response.status_code, response.text)
        self.assertIn("love_media_session=", response.headers.get("set-cookie", ""))
        self.assertGreater(int(response.cookies["love_media_session"] != ""), 0)


    def test_02_accounts_are_bound_to_one_space(self) -> None:
        spaces_a = self.client.get("/api/spaces", headers=self._auth(self.token_a)).json()
        spaces_b = self.client.get("/api/spaces", headers=self._auth(self.token_b)).json()
        self.assertEqual(self.space_id, int(spaces_a[0]["id"]))
        self.assertEqual(self.space_id, int(spaces_b[0]["id"]))
        self.assertEqual(2, int(spaces_a[0]["member_count"]))

        settings_a = self.client.put(
            f"/api/spaces/{self.space_id}/settings",
            headers=self._auth(self.token_a),
            json={"name": "验收小屋", "male_location": "深圳", "female_location": "伪造城市"},
        )
        self.assertEqual(200, settings_a.status_code, settings_a.text)
        settings_b = self.client.put(
            f"/api/spaces/{self.space_id}/settings",
            headers=self._auth(self.token_b),
            json={"name": "验收小屋", "male_location": "伪造城市", "female_location": "大连"},
        )
        self.assertEqual(200, settings_b.status_code, settings_b.text)
        space = self.client.get("/api/spaces", headers=self._auth(self.token_a)).json()[0]
        self.assertEqual("深圳", space["male_location"])
        self.assertEqual("大连", space["female_location"])

    def test_02b_new_spaces_have_no_bundled_music_and_nickname_is_editable(self) -> None:
        music = self.client.get(
            "/api/music",
            headers=self._auth(self.token_a, self.space_id),
        )
        self.assertEqual(200, music.status_code)
        self.assertEqual([], music.json())

        profile = self.client.put(
            f"/api/spaces/{self.space_id}/profile",
            headers=self._auth(self.token_a, self.space_id),
            json={"display_name": "Nickname A"},
        )
        self.assertEqual(200, profile.status_code)
        self.assertEqual("Nickname A", profile.json()["male_name"])

    def test_02c_common_city_weather_locations_resolve(self) -> None:
        shangqiu = city_from_common_coords("商丘市")
        suzhou = city_from_common_coords("江苏省苏州市")
        self.assertIsNotNone(shangqiu)
        self.assertIsNotNone(suzhou)
        self.assertEqual("商丘", shangqiu["name"])
        self.assertEqual("苏州", suzhou["name"])

    def test_02d_weather_location_is_private_and_space_scoped(self) -> None:
        saved = self.client.post(
            "/api/weather/location",
            headers=self._auth(self.token_a, self.space_id),
            json={"latitude": 22.543096, "longitude": 114.057865, "accuracy_m": 18.6},
        )
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertTrue(saved.json()["enabled"])
        self.assertEqual("深圳", saved.json()["label"])
        self.assertNotIn("latitude", saved.json())
        self.assertNotIn("longitude", saved.json())

        partner_status = self.client.get(
            "/api/weather/location",
            headers=self._auth(self.token_b, self.space_id),
        )
        self.assertEqual(200, partner_status.status_code, partner_status.text)
        self.assertFalse(partner_status.json()["enabled"])

        outsider = self.client.post(
            "/api/weather/location",
            headers=self._auth(self.token_outsider, self.space_id),
            json={"latitude": 22.54, "longitude": 114.06, "accuracy_m": 20},
        )
        self.assertEqual(403, outsider.status_code)

        con = db()
        try:
            row = con.execute(
                "SELECT latitude, longitude, accuracy_m FROM weather_locations WHERE space_id = ? AND user_id = ?",
                (self.space_id, self.user_a["id"]),
            ).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(row)
        self.assertEqual(22.54, row["latitude"])
        self.assertEqual(114.06, row["longitude"])
        self.assertEqual(19, row["accuracy_m"])

        removed = self.client.delete(
            "/api/weather/location",
            headers=self._auth(self.token_a, self.space_id),
        )
        self.assertEqual(200, removed.status_code, removed.text)
        self.assertFalse(removed.json()["enabled"])

    def test_03_unauthorized_and_cross_space_access_is_blocked(self) -> None:
        missing_login = self.client.get("/api/messages", headers={"X-Space-Id": str(self.space_id)})
        self.assertEqual(401, missing_login.status_code)

        outsider = self.client.get(
            "/api/messages",
            headers=self._auth(self.token_outsider, self.space_id),
        )
        self.assertEqual(403, outsider.status_code)

    def test_04_message_and_checkin_flow(self) -> None:
        created = self._post_ok(
            "/api/messages",
            headers=self._auth(self.token_a, self.space_id),
            json={"content": "这是一条本地验收悄悄话"},
        ).json()
        messages = self.client.get(
            "/api/messages",
            headers=self._auth(self.token_b, self.space_id),
        )
        self.assertEqual(200, messages.status_code, messages.text)
        self.assertTrue(any(item["id"] == created["id"] for item in messages.json()))

        birthday = datetime.now(CHINA_TZ).strftime("%m-%d")
        con = db()
        try:
            con.execute(
                "UPDATE couple_spaces SET female_birthday = ? WHERE id = ?",
                (birthday, self.space_id),
            )
            con.commit()
        finally:
            con.close()

        public_space = self.client.get("/api/spaces", headers=self._auth(self.token_b)).json()[0]
        self.assertNotIn("female_birthday", public_space)
        self.assertNotIn("male_birthday", public_space)

        checkin_a = self._post_ok(
            "/api/checkins",
            headers=self._auth(self.token_a, self.space_id),
        ).json()
        checkin_b = self._post_ok(
            "/api/checkins",
            headers=self._auth(self.token_b, self.space_id),
        ).json()
        self.assertNotEqual(checkin_a["identity"], checkin_b["identity"])
        self.assertNotIn("birthday_celebration", checkin_a)
        self.assertEqual("birthday", checkin_b["birthday_celebration"]["kind"])
        self.assertEqual(checkin_b["date"], checkin_b["birthday_celebration"]["date"])

        repeated_checkin = self._post_ok(
            "/api/checkins",
            headers=self._auth(self.token_b, self.space_id),
        ).json()
        self.assertNotIn("birthday_celebration", repeated_checkin)
        mutual = self.client.get(
            "/api/checkins/mutual",
            headers=self._auth(self.token_a, self.space_id),
        ).json()
        self.assertTrue(mutual["all_checked"])

    def test_04b_birthday_surprise_only_appears_on_configured_date(self) -> None:
        con = db()
        try:
            con.execute(
                "UPDATE couple_spaces SET female_birthday = ? WHERE id = ?",
                ("03-14", self.space_id),
            )
            con.commit()
        finally:
            con.close()

        def check_in_at(year: int, month: int, day: int) -> dict:
            fixed_time = datetime(year, month, day, 9, 10, tzinfo=CHINA_TZ)

            class FixedDateTime(datetime):
                @classmethod
                def now(cls, tz=None):
                    return fixed_time if tz else fixed_time.replace(tzinfo=None)

            with patch.object(memories_routes, "dt", FixedDateTime):
                return self._post_ok(
                    "/api/checkins",
                    headers=self._auth(self.token_b, self.space_id),
                ).json()

        day_before = check_in_at(2026, 3, 13)
        birthday = check_in_at(2026, 3, 14)
        repeated_birthday = check_in_at(2026, 3, 14)
        birthday_time = datetime(2026, 3, 14, 9, 20, tzinfo=CHINA_TZ)

        class BirthdayDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return birthday_time if tz else birthday_time.replace(tzinfo=None)

        with patch.object(memories_routes, "dt", BirthdayDateTime):
            restored_birthday = self.client.get(
                "/api/checkins",
                headers=self._auth(self.token_b, self.space_id),
            ).json()
        day_after = check_in_at(2026, 3, 15)

        self.assertNotIn("birthday_celebration", day_before)
        self.assertEqual("birthday", birthday["birthday_celebration"]["kind"])
        self.assertNotIn("birthday_celebration", repeated_birthday)
        self.assertEqual("birthday", restored_birthday["birthday_celebration"]["kind"])
        self.assertNotIn("birthday_celebration", day_after)

        preview_time = datetime(2026, 3, 16, 9, 10, tzinfo=CHINA_TZ)

        class PreviewDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return preview_time if tz else preview_time.replace(tzinfo=None)

        with (
            patch.object(memories_routes, "dt", PreviewDateTime),
            patch.object(memories_routes, "BIRTHDAY_PREVIEW_USER_ID", str(self.user_b["id"])),
            patch.object(memories_routes, "BIRTHDAY_PREVIEW_DATE", "2026-03-16"),
        ):
            preview = self._post_ok(
                "/api/checkins",
                headers=self._auth(self.token_b, self.space_id),
            ).json()
            restored_preview = self.client.get(
                "/api/checkins",
                headers=self._auth(self.token_b, self.space_id),
            ).json()

        self.assertEqual("测试乙，生日快乐", preview["birthday_celebration"]["title"])
        self.assertEqual("来自最爱你的那个人", preview["birthday_celebration"]["signature"])
        self.assertEqual("3 月 16 日 · 只属于你的今天", preview["birthday_celebration"]["eyebrow"])
        self.assertTrue(preview["birthday_celebration"]["preview"])
        self.assertEqual("测试乙，生日快乐", restored_preview["birthday_celebration"]["title"])

    def test_05_interaction_reaches_partner_websocket(self) -> None:
        ws_url = f"/ws?token={self.token_b}&space_id={self.space_id}&device_type=mobile"
        with self.client.websocket_connect(ws_url) as websocket:
            interaction = self._post_ok(
                "/api/interactions",
                headers=self._auth(self.token_a, self.space_id),
                json={"kind": "drink_water"},
            ).json()
            event = websocket.receive_json()
        self.assertEqual("quick_interaction", event["type"])
        self.assertEqual(interaction["id"], event["payload"]["id"])
        self.assertEqual(int(self.user_b["id"]), int(interaction["to_user"]))

    def test_06_reminder_create_list_and_cancel(self) -> None:
        remind_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(timespec="seconds")
        item = self._post_ok(
            "/api/reminders",
            headers=self._auth(self.token_a, self.space_id),
            json={"content": "五分钟后记得喝水", "remind_at": remind_at},
        ).json()
        self.assertEqual("pending", item["status"])
        self.assertEqual(int(self.user_a["id"]), int(item["creator_user_id"]))
        self.assertEqual(int(self.user_b["id"]), int(item["receiver_user_id"]))

        partner_items = self.client.get(
            "/api/reminders?status=pending",
            headers=self._auth(self.token_b, self.space_id),
        ).json()["items"]
        self.assertTrue(any(row["id"] == item["id"] for row in partner_items))

        partner_cancel = self.client.post(
            f"/api/reminders/{item['id']}/cancel",
            headers=self._auth(self.token_b, self.space_id),
        )
        self.assertEqual(404, partner_cancel.status_code)
        cancelled = self._post_ok(
            f"/api/reminders/{item['id']}/cancel",
            headers=self._auth(self.token_a, self.space_id),
        ).json()
        self.assertEqual("cancelled", cancelled["status"])

        past = self.client.post(
            "/api/reminders",
            headers=self._auth(self.token_a, self.space_id),
            json={"content": "过去的提醒", "remind_at": "2020-01-01T00:00:00+00:00"},
        )
        self.assertEqual(400, past.status_code)

    def test_07_logout_revokes_only_current_session(self) -> None:
        token, _ = self._login("18800001001")
        response = self._post_ok("/api/logout", headers=self._auth(token))
        self.assertTrue(response.json()["ok"])
        expired = self.client.get("/api/me", headers=self._auth(token))
        self.assertEqual(401, expired.status_code)
        still_active = self.client.get("/api/me", headers=self._auth(self.token_a))
        self.assertEqual(200, still_active.status_code)

    def test_08_background_references_are_temporary_and_concurrency_safe(self) -> None:
        con = db()
        filenames = ["acceptance-reference-a.png", "acceptance-reference-b.png"]
        reference_ids = []
        job_ids = []
        try:
            for filename in filenames:
                path = space_background_reference_dir(self.space_id) / filename
                path.write_bytes(b"temporary-reference")
                cur = con.execute(
                    """
                    INSERT INTO background_references(
                        space_id, user_id, identity, filename, original_name, content_type, size, created_at
                    ) VALUES (?, ?, 'male', ?, ?, 'image/png', ?, ?)
                    """,
                    (self.space_id, self.user_a["id"], filename, filename, path.stat().st_size, now_iso()),
                )
                reference_ids.append(int(cur.lastrowid))

            for status, ids in (("succeeded", reference_ids), ("pending", [reference_ids[1]])):
                cur = con.execute(
                    """
                    INSERT INTO background_generation_jobs(
                        space_id, user_id, identity, status, style_key, style_label,
                        reference_ids, created_at, updated_at
                    ) VALUES (?, ?, 'male', ?, 'soft_photo', '柔光写真', ?, ?, ?)
                    """,
                    (self.space_id, self.user_a["id"], status, json.dumps(ids), now_iso(), now_iso()),
                )
                job_ids.append(int(cur.lastrowid))
            con.commit()
        finally:
            con.close()

        removed = cleanup_background_references_after_job(self.space_id, reference_ids, job_ids[0])
        self.assertEqual([reference_ids[0]], removed)
        self.assertFalse((space_background_reference_dir(self.space_id) / filenames[0]).exists())
        self.assertTrue((space_background_reference_dir(self.space_id) / filenames[1]).exists())

        con = db()
        try:
            con.execute("UPDATE background_generation_jobs SET status = 'failed' WHERE id = ?", (job_ids[1],))
            con.commit()
        finally:
            con.close()
        removed = cleanup_background_references_after_job(self.space_id, [reference_ids[1]], job_ids[1])
        self.assertEqual([reference_ids[1]], removed)
        self.assertFalse((space_background_reference_dir(self.space_id) / filenames[1]).exists())

        stale_filename = "acceptance-reference-stale.png"
        stale_path = space_background_reference_dir(self.space_id) / stale_filename
        stale_path.write_bytes(b"stale-temporary-reference")
        con = db()
        try:
            cur = con.execute(
                """
                INSERT INTO background_references(
                    space_id, user_id, identity, filename, original_name, content_type, size, created_at
                ) VALUES (?, ?, 'male', ?, ?, 'image/png', ?, ?)
                """,
                (
                    self.space_id,
                    self.user_a["id"],
                    stale_filename,
                    stale_filename,
                    stale_path.stat().st_size,
                    now_iso(),
                ),
            )
            stale_reference_id = int(cur.lastrowid)
            cur = con.execute(
                """
                INSERT INTO background_generation_jobs(
                    space_id, user_id, identity, status, style_key, style_label,
                    reference_ids, created_at, updated_at
                ) VALUES (?, ?, 'male', 'running', 'soft_photo', '柔光写真', ?, ?, ?)
                """,
                (
                    self.space_id,
                    self.user_a["id"],
                    json.dumps([stale_reference_id]),
                    now_iso(),
                    now_iso(),
                ),
            )
            stale_job_id = int(cur.lastrowid)
            con.commit()
        finally:
            con.close()

        self.assertEqual(1, cleanup_background_references_on_startup())
        self.assertFalse(stale_path.exists())
        con = db()
        try:
            stale_job = con.execute(
                "SELECT status, error_message FROM background_generation_jobs WHERE id = ?",
                (stale_job_id,),
            ).fetchone()
        finally:
            con.close()
        self.assertEqual("failed", stale_job["status"])
        self.assertIn("临时参考图已清理", stale_job["error_message"])



if __name__ == "__main__":
    unittest.main(verbosity=2)
