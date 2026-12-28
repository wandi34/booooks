import hashlib
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import STATUSES, EbookFile
from app.shelf import CATEGORIES

APP_DIR = Path(__file__).parent
STATIC_DIR = APP_DIR / "static"


def _content_version() -> str:
    """Changes with every release, so browsers load the current files after an update."""
    digest = hashlib.sha256()
    for directory in (STATIC_DIR, APP_DIR / "templates"):
        for path in sorted(directory.iterdir()):
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


STATIC_VERSION = _content_version()


def inbox_count(request: Request) -> dict[str, int]:
    """The number next to "Inbox" in the page header."""
    if getattr(request.state, "user", None) is None:
        return {}
    with SessionLocal() as db:
        waiting = select(func.count()).select_from(EbookFile).where(EbookFile.in_inbox)
        return {"inbox_count": db.scalar(waiting)}


templates = Jinja2Templates(
    directory=APP_DIR / "templates", context_processors=[inbox_count]
)
templates.env.globals["statuses"] = STATUSES
templates.env.globals["categories"] = {key: label for key, (label, _) in CATEGORIES.items()}
templates.env.globals["static_version"] = STATIC_VERSION
