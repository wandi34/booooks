import io
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, update

from app import auth, main, manage_user
from app.models import LoginSession, User

PASSWORD = "correct horse"


@pytest.fixture
def user(db):
    auth.set_password(db, "Andi", PASSWORD)
    return db.scalar(select(User))


def log_in(client, username="andi", password=PASSWORD):
    return client.post("/login", data={"username": username, "password": password})


def run_cli(monkeypatch, *args, stdin=""):
    monkeypatch.setattr("sys.argv", ["manage-user", *args])
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    return manage_user.main()


def test_models_match_migrations():
    command.check(Config("alembic.ini"))


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/"),
        ("POST", "/logout"),
        ("GET", "/books/new"),
        ("POST", "/books/new"),
        ("GET", "/books/1"),
        ("GET", "/books/1/edit"),
        ("POST", "/books/1/edit"),
        ("POST", "/books/1/delete"),
        ("GET", "/books/1/cover"),
        ("POST", "/books/1/reading"),
        ("POST", "/books/1/quotes"),
        ("POST", "/books/1/quotes/1"),
        ("POST", "/books/1/quotes/1/delete"),
        ("GET", "/authors"),
        ("POST", "/add/upload"),
        ("GET", "/timeline"),
        ("GET", "/sync"),
        ("GET", "/inbox"),
        ("POST", "/inbox/scan"),
        ("GET", "/inbox/1"),
        ("POST", "/inbox/1/link"),
        ("POST", "/inbox/1/add"),
        ("POST", "/inbox/1/ignore"),
        ("POST", "/inbox/1/restore"),
        ("POST", "/files/1/unlink"),
        ("GET", "/files/1/download"),
        ("GET", "/add?q=x"),
        ("POST", "/add"),
        ("GET", "/add/preview?source=dnb&id=1"),
        ("GET", "/add/editions?work=OL1W"),
    ],
)
def test_pages_need_login(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_public_paths(client):
    assert client.get("/healthz").text == "ok"
    assert client.get("/login").status_code == 200
    assert client.get("/static/app.css").status_code == 200


def test_login_and_logout(client, db, user):
    response = log_in(client, " ANDI ")
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert client.get("/").status_code == 200

    token = client.cookies[main.SESSION_COOKIE]
    assert db.scalar(select(LoginSession.token_hash)) != token
    client.post("/logout")
    client.cookies.set(main.SESSION_COOKIE, token)
    assert client.get("/").status_code == 303


@pytest.mark.parametrize(
    ("username", "password"),
    [("andi", "wrong"), ("nobody", PASSWORD), ("", ""), ("a\0", "x"), ("andi", "x" * 2000)],
)
def test_rejected_logins(client, user, username, password):
    assert log_in(client, username, password).status_code == 401
    assert client.get("/").status_code == 303


def test_expired_session(client, db, user):
    log_in(client)
    db.execute(update(LoginSession).values(expires_at=datetime.now(UTC) - timedelta(1)))
    db.commit()
    assert client.get("/").status_code == 303


def test_throttle(client, user):
    for _ in range(10):
        assert log_in(client, password="wrong").status_code == 401
    assert log_in(client).status_code == 429


def test_cli(client, db, monkeypatch, capsys):
    new_password = "battery staple"
    assert run_cli(monkeypatch, "set", "andi", "--password-stdin", stdin="short\n") == 1
    assert run_cli(monkeypatch, "set", "andi", "--password-stdin", stdin=PASSWORD + "\n") == 0
    assert log_in(client).status_code == 303

    # Changing the password ends existing sessions and replaces the old password.
    assert run_cli(monkeypatch, "set", "andi", "--password-stdin", stdin=new_password) == 0
    assert client.get("/").status_code == 303
    assert log_in(client).status_code == 401
    assert log_in(client, password=new_password).status_code == 303

    capsys.readouterr()
    run_cli(monkeypatch, "list")
    assert capsys.readouterr().out == "andi\n"
    assert run_cli(monkeypatch, "delete", "andi") == 0
    assert client.get("/").status_code == 303
    assert run_cli(monkeypatch, "delete", "andi") == 1
