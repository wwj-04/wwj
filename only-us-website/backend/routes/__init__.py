"""Feature routers in registration order."""

from .system import router as system_router
from .notifications import router as notifications_router
from .accounts import router as accounts_router
from .weather import router as weather_router
from .memories import router as memories_router
from .interactions import router as interactions_router
from .reminders_notes import router as reminders_notes_router
from .backgrounds import router as backgrounds_router
from .media import router as media_router
from .shared import router as shared_router
from .websocket import router as websocket_router


ROUTERS = [
    system_router,
    notifications_router,
    accounts_router,
    weather_router,
    memories_router,
    interactions_router,
    reminders_notes_router,
    backgrounds_router,
    media_router,
    shared_router,
    websocket_router,
]
