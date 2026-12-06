"""FastAPI application construction and HTTP-wide policies."""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app_config import (
    ALLOWED_ORIGINS,
    IS_PRODUCTION,
    MEDIA_COOKIE_NAME,
    USER_SESSION_HOURS,
)


def create_application() -> FastAPI:
    application = FastAPI(
        title="Couple Spaces API",
        docs_url=None if IS_PRODUCTION else "/docs",
        redoc_url=None if IS_PRODUCTION else "/redoc",
        openapi_url=None if IS_PRODUCTION else "/openapi.json",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        authorization = request.headers.get("authorization", "")
        if path == "/api/logout":
            response.delete_cookie(
                MEDIA_COOKIE_NAME,
                path="/api",
                secure=IS_PRODUCTION,
                httponly=True,
                samesite="strict",
            )
        elif (
            authorization.startswith("Bearer ")
            and "set-cookie" not in response.headers
        ):
            response.set_cookie(
                MEDIA_COOKIE_NAME,
                authorization.removeprefix("Bearer ").strip(),
                max_age=max(300, USER_SESSION_HOURS * 3600),
                path="/api",
                secure=IS_PRODUCTION,
                httponly=True,
                samesite="strict",
            )
        if path.startswith("/api/users/avatar/") or (
            path.startswith("/api/spaces/") and "/avatar/" in path
        ):
            response.headers["Cache-Control"] = "public, max-age=86400, immutable"
        elif path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
        if IS_PRODUCTION:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    return application


app = create_application()
