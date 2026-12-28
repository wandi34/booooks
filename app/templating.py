import time
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import STATUSES, EbookFile
from app.shelf import CATEGORIES


def inbox_count(request: Request) -> dict[str, int]:
    """The number next to "Inbox" in the page header."""
    if getattr(request.state, "user", None) is None:
        return {}
    with SessionLocal() as db:
        waiting = select(func.count()).select_from(EbookFile).where(EbookFile.in_inbox)
        return {"inbox_count": db.scalar(waiting)}


templates = Jinja2Templates(
    directory=Path(__file__).parent / "templates", context_processors=[inbox_count]
)
templates.env.globals["statuses"] = STATUSES
templates.env.globals["categories"] = {key: label for key, (label, _) in CATEGORIES.items()}
# Changes with every start, so browsers load the current CSS and JavaScript after an update.
templates.env.globals["static_version"] = int(time.time())