"""Request payload models shared by the API routes."""

from typing import Any

from pydantic import BaseModel


class RegisterIn(BaseModel):
    phone: str | None = None
    username: str | None = None
    password: str
    sms_code: str = ""
    display_name: str = ""
    invite_code: str = ""
    male_name: str = ""
    female_name: str = ""
    male_location: str = ""
    female_location: str = ""
    space_name: str = "我们的空间"
    together_date: str | None = None
    anniversary_day: int = 0


class LoginIn(BaseModel):
    name: str | None = None
    username: str | None = None
    password: str


class SmsCodeIn(BaseModel):
    phone: str
    purpose: str = "register"


class PushSubscribeIn(BaseModel):
    subscription: dict[str, Any]
    device_type: str = "desktop"


class ResetPasswordIn(BaseModel):
    phone: str
    sms_code: str
    password: str


class IdentityIn(BaseModel):
    identity: str


class SpaceIn(BaseModel):
    name: str
    identity: str = "male"
    display_name: str = ""
    met_date: str | None = None
    together_date: str | None = None
    anniversary_day: int = 0


class JoinSpaceIn(BaseModel):
    code: str
    display_name: str = ""


class ProfileIn(BaseModel):
    display_name: str


class SpaceDateIn(BaseModel):
    together_date: str


class SpaceSettingsIn(BaseModel):
    name: str
    male_name: str = ""
    female_name: str = ""
    male_location: str = ""
    female_location: str = ""


class WeatherLocationIn(BaseModel):
    latitude: float
    longitude: float
    accuracy_m: float = 0


class InvitationIn(BaseModel):
    days: int = 7


class TextIn(BaseModel):
    content: str


class NoteIn(BaseModel):
    title: str
    content: str


class EventIn(BaseModel):
    title: str
    date: str
    type: str = "anniversary"


class NextMeetingIn(BaseModel):
    date: str


class TimeBottleIn(BaseModel):
    title: str
    content: str
    unlock_at: str
    password: str = ""


class TimeBottleOpenIn(BaseModel):
    password: str = ""


class ActivityIn(BaseModel):
    category: str = "一起做过的事情"
    title: str
    description: str = ""
    status: str = "已完成"


class BoardIn(BaseModel):
    board_type: str
    content: str


class ReminderIn(BaseModel):
    content: str
    remind_at: str


class VisitIn(BaseModel):
    path: str = "/"
    space_id: int | None = None


class BackgroundGenerateIn(BaseModel):
    style_key: str = "sketchbook"
    reference_ids: list[int] = []


class BackgroundSettingIn(BaseModel):
    is_current: bool | None = None
    motion_enabled: bool | None = None


class QuickInteractionIn(BaseModel):
    kind: str
    target_identity: str = ""
    city: str | int | float | None = ""
    condition: str | int | float | None = ""
    temperature: str | int | float | None = ""
