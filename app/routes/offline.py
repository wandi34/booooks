"""What the service worker (static/sw.js) needs to keep the shelf readable offline."""

import hashlib

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import shelf
from app.models import Book
from app.routes.books import Db
from app.templating import STATIC_DIR, STATIC_VERSION

router = APIRouter()


def _version(*values: object) -> str:
    return hashlib.sha256(repr(values).encode()).hexdigest()[:16]


@router.get("/sw.js")
def service_worker() -> Response:
    """Served from the top, as a service worker only controls pages below its own address."""
    code = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
    return Response(
        f'const VERSION = "{STATIC_VERSION}";\n{code}',
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/sync")
def sync(db: Db) -> Response:
    """All pages to keep on the device, with a version that changes with their content."""
    books = db.scalars(
        select(Book).options(selectinload(Book.files), selectinload(Book.quotes)).order_by(Book.id)
    ).all()
    pages = {
        f"/books/{book.id}": _version(
            book.updated_at,
            [(quote.id, quote.text, quote.page) for quote in book.quotes],
            [(file.id, file.path, file.size, file.missing) for file in book.files],
        )
        for book in books
    }
    whole_shelf = _version(pages)
    pages["/"] = pages["/authors"] = pages["/timeline"] = whole_shelf
    for category in shelf.CATEGORIES:
        if category != "all":
            pages[f"/?show={category}"] = whole_shelf
    covers = [f"/books/{book.id}/cover?v={book.cover_path}" for book in books if book.cover_path]
    return JSONResponse(
        {"pages": pages, "covers": covers}, headers={"Cache-Control": "no-store"}
    )
