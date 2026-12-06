"""FastAPI assembly entrypoint."""

from runtime import *
from routes import ROUTERS


for feature_router in ROUTERS:
    app.include_router(feature_router)
