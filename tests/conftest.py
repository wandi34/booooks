import os
import tempfile

import pytest

# The tests empty the tables, so never let them near a real database.
if not os.environ.get("PGDATABASE", "").endswith("_test"):
    pytest.exit("Set PGDATABASE to a database whose name ends in _test.", returncode=2)

os.environ["COVER_DIR"] = tempfile.mkdtemp(prefix="booooks-covers-")
os.environ["EBOOK_ROOT"] = tempfile.mkdtemp(prefix="booooks-ebooks-")

import httpx
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import covers, main
from app.db import SessionLocal
from app.metadata import web
from app.models import Book, EbookFile, User


@pytest.fixture(scope="session", autouse=True)
def schema():
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def online(monkeypatch):
    """Replaces the internet: a dict of URL prefix -> response body or status code.

    The longest matching prefix wins; unknown URLs cannot be reached.
    """
    responses: dict[str, bytes | int] = {}

    def answer(request):
        url = str(request.url)
        for prefix in sorted(responses, key=len, reverse=True):
            if url.startswith(prefix):
                body = responses[prefix]
                if isinstance(body, int):
                    return httpx.Response(body)
                return httpx.Response(200, content=body)
        raise httpx.ConnectError("unreachable", request=request)

    monkeypatch.setattr(web, "client", httpx.Client(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(web.RateLimit, "wait", lambda self: None)
    web.clear_cache()
    yield responses
    for file in covers.COVER_DIR.iterdir():
        file.unlink()


@pytest.fixture
def db():
    with SessionLocal() as session:
        session.execute(delete(User))
        session.execute(delete(EbookFile))
        session.execute(delete(Book))
        session.commit()
        yield session


@pytest.fixture
def client(db):
    main.throttle = main.auth.LoginThrottle()
    return TestClient(main.app, follow_redirects=False)


@pytest.fixture
def logged_in(client, db):
    main.auth.set_password(db, "andi", "correct horse")
    client.post("/login", data={"username": "andi", "password": "correct horse"})
    return client
