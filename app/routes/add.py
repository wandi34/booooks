"""Finding a book online, to add it or to replace the details of an existing one."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import covers, metadata, reading_form
from app.metadata import languages
from app.metadata.match import Match, SourceError
from app.models import Book
from app.routes.books import Db, FormData, get_book
from app.templating import templates

router = APIRouter()

MATCH_FIELDS = (
    "source",
    "source_id",
    "title",
    "subtitle",
    "authors",
    "isbn13",
    "published_year",
    "first_published_year",
    "publisher",
    "language",
    "page_count",
    "description",
)


def book_to_replace(db: Db, book: int | None = None) -> Book | None:
    """The book given as ?book=..., if its details are to be replaced."""
    return None if book is None else get_book(book, db)


Replacing = Annotated[Book | None, Depends(book_to_replace)]


def browser_language(request: Request) -> str:
    return languages.preferred(request.headers.get("accept-language", ""))


def on_shelf(db: Session, matches: list[Match]) -> dict[str, Book]:
    """Books that are already on the shelf, by ISBN."""
    isbns = [match.isbn13 for match in matches if match.isbn13]
    return {book.isbn13: book for book in db.scalars(select(Book).where(Book.isbn13.in_(isbns)))}


def load_match(source: str, source_id: str) -> Match:
    match = metadata.get(source, source_id)
    if match is None:
        raise HTTPException(404)
    return match


def unavailable(request: Request, error: SourceError, replacing: Book | None) -> Response:
    context = {"source": str(error), "replacing": replacing}
    return templates.TemplateResponse(request, "unavailable.html", context, status_code=502)


def preview_page(
    request: Request, db: Session, match: Match, replacing: Book | None, status_code: int = 200
) -> Response:
    duplicate = on_shelf(db, [match]).get(match.isbn13)
    if duplicate and replacing and duplicate.id == replacing.id:
        duplicate = None
    context = {"match": match, "replacing": replacing, "duplicate": duplicate}
    return templates.TemplateResponse(request, "preview.html", context, status_code=status_code)


@router.get("/add")
def search(request: Request, db: Db, replacing: Replacing, q: str = "") -> Response:
    q = q.strip()[:200]
    result = metadata.search(q, browser_language(request)) if q else None
    context = {
        "q": q,
        "result": result,
        "on_shelf": on_shelf(db, result.matches) if result else {},
        "replacing": replacing,
    }
    return templates.TemplateResponse(request, "add.html", context)


@router.get("/add/editions")
def show_editions(request: Request, db: Db, replacing: Replacing, work: str) -> Response:
    try:
        matches = metadata.editions(work, browser_language(request))
    except SourceError as error:
        return unavailable(request, error, replacing)
    if not matches:
        raise HTTPException(404)
    context = {"matches": matches, "on_shelf": on_shelf(db, matches), "replacing": replacing}
    return templates.TemplateResponse(request, "editions.html", context)


@router.get("/add/preview")
def preview(request: Request, db: Db, replacing: Replacing, source: str, id: str) -> Response:
    try:
        match = load_match(source, id)
    except SourceError as error:
        return unavailable(request, error, replacing)
    return preview_page(request, db, match, replacing)


@router.post("/add")
def save_match(request: Request, db: Db, replacing: Replacing, form: FormData) -> Response:
    try:
        match = load_match(form.get("source", ""), form.get("id", ""))
    except SourceError as error:
        return unavailable(request, error, replacing)

    book = replacing
    if book is None:
        book = Book(authors=[], owned_print="owned_print" in form)
        try:
            read = reading_form.parse_read(form)
        except ValueError:
            return preview_page(request, db, match, replacing, status_code=422)
        book.is_read, book.read_on = read["is_read"], read["read_on"]
    for name in MATCH_FIELDS:
        # What the source does not know stays as it is.
        if value := getattr(match, name):
            setattr(book, name, value)

    cover_url = match.cover_url("L")
    new_cover = covers.download(cover_url) if cover_url else None
    old_cover = book.cover_path
    if new_cover:
        book.cover_path = new_cover
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        # The ISBN is the only value that has to be unique.
        db.rollback()
        covers.delete(new_cover)
        if match.isbn13 not in on_shelf(db, [match]):
            raise
        return preview_page(request, db, match, replacing, status_code=409)
    if new_cover:
        covers.delete(old_cover)
    notice = "?cover=failed" if cover_url and not new_cover else ""
    return RedirectResponse(f"/books/{book.id}{notice}", status_code=303)
