import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app import auth
from app.db import get_db
from app.ebooks import scanner
from app.routes import add, books, inbox, offline, reading, upload
from app.templating import templates

BASE_DIR = Path(__file__).parent
SESSION_COOKIE = "booooks_session"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").strip().lower() == "true"
# Every other route needs a login, including ones added later.
PUBLIC_PATHS = {"/login", "/healthz", "/sw.js"}

Db = Annotated[Session, Depends(get_db)]


class LoginRequired(Exception):
    pass


def require_login(request: Request, db: Db) -> None:
    if request.url.path in PUBLIC_PATHS:
        return
    user = auth.get_session_user(db, request.cookies.get(SESSION_COOKIE, ""))
    if user is None:
        raise LoginRequired
    request.state.user = user


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    scanner.start()
    yield


app = FastAPI(
    title="Booooks",
    lifespan=lifespan,
    dependencies=[Depends(require_login)],
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(books.router)
app.include_router(add.router)
app.include_router(upload.router)
app.include_router(reading.router)
app.include_router(inbox.router)
app.include_router(offline.router)
throttle = auth.LoginThrottle()


@app.exception_handler(LoginRequired)
def redirect_to_login(request: Request, exc: LoginRequired) -> Response:
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(404)
def not_found(request: Request, exc: HTTPException) -> Response:
    return templates.TemplateResponse(request, "not_found.html", status_code=404)


@app.get("/healthz")
def healthz() -> Response:
    return PlainTextResponse("ok")


@app.get("/login")
def login_page(request: Request, db: Db) -> Response:
    if auth.get_session_user(db, request.cookies.get(SESSION_COOKIE, "")):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html")


@app.post("/login")
def login(
    request: Request,
    db: Db,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
) -> Response:
    client = request.client.host if request.client else ""

    def failed(error: str, status_code: int) -> Response:
        context = {"error": error, "username": username}
        return templates.TemplateResponse(
            request, "login.html", context, status_code=status_code
        )

    if not throttle.allow(client):
        return failed("Too many attempts. Please wait a few minutes.", 429)
    user = auth.authenticate(db, username, password)
    if user is None:
        return failed("Wrong username or password.", 401)
    throttle.reset(client)

    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        auth.create_session(db, user),
        max_age=int(auth.SESSION_LIFETIME.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
    )
    return response


@app.post("/logout")
def logout(request: Request, db: Db) -> Response:
    auth.delete_session(db, request.cookies.get(SESSION_COOKIE, ""))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response
