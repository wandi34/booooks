"""Finding a book online, to add it or to replace the details of an existing one."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import covers, metadata, reading_form
from app.ebooks import metadata as file_metadata
from app.ebooks import scanner
from app.metadata import languages
from app.metadata.match import Match, SourceError
from app.models import Book, EbookFile
from app.routes.books import Db, FormData, get_book
from app.routes.inbox import get_file, linked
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


@dataclass
class Target:
    """What to do with the chosen match, besides adding it as a new book."""

    replacing: Book | None = None  # ?book=... replace the details of this book
    file: EbookFile | None = None  # ?file=... link the new book to this ebook

    @property
    def params(self) -> dict[str, int]:
        """For links and forms that lead to the next step."""
        if self.replacing:
            return {"book": self.replacing.id}
        return {"file": self.file.id} if self.file else {}


def get_target(db: Db, book: int | None = None, file: int | None = None) -> Target:
    return Target(
        replacing=None if book is None else get_book(book, db),
        file=None if file is None else get_file(file, db),
    )


CurrentTarget = Annotated[Target, Depends(get_target)]


def browser_language(request: Request) -> str:
    return languages.preferred(request.headers.get("accept-language", ""))


def on_shelf(db: Session, matches: list[Match]) -> dict[str, Book]:
    """Books that are already on the shelf, by ISBN."""
    isbns = [match.isbn13 for match in matches if match.isbn13]
    return {book.isbn13: book for book in db.scalars(select(Book).where(Book.isbn13.in_(isbns)))}


def load_match(request: Request, source: str, source_id: str) -> Match:
    match = metadata.get(source, source_id, browser_language(request))
    if match is None:
        raise HTTPException(404)
    return match


def unavailable(request: Request, error: SourceError, target: Target) -> Response:
    context = {"source": str(error), "target": target}
    return templates.TemplateResponse(request, "unavailable.html", context, status_code=502)


def preview_page(
    request: Request, db: Session, match: Match, target: Target, status_code: int = 200
) -> Response:
    duplicate = on_shelf(db, [match]).get(match.isbn13)
    if duplicate and duplicate is target.replacing:
        duplicate = None
    context = {"match": match, "target": target, "duplicate": duplicate}
    return templates.TemplateResponse(request, "preview.html", context, status_code=status_code)


@router.get("/add")
def search(request: Request, db: Db, target: CurrentTarget, q: str = "") -> Response:
    q = q.strip()[:200]
    result = metadata.search(q, browser_language(request)) if q else None
    context = {
        "q": q,
        "result": result,
        "on_shelf": on_shelf(db, result.matches) if result else {},
        "target": target,
    }
    return templates.TemplateResponse(request, "add.html", context)


@router.get("/add/editions")
def show_editions(request: Request, db: Db, target: CurrentTarget, work: str) -> Response:
    try:
        matches = metadata.editions(work, browser_language(request))
    except SourceError as error:
        return unavailable(request, error, target)
    if not matches:
        raise HTTPException(404)
    context = {"matches": matches, "on_shelf": on_shelf(db, matches), "target": target}
    return templates.TemplateResponse(request, "editions.html", context)


@router.get("/add/preview")
def preview(request: Request, db: Db, target: CurrentTarget, source: str, id: str) -> Response:
    try:
        match = load_match(request, source, id)
    except SourceError as error:
        return unavailable(request, error, target)
    return preview_page(request, db, match, target)


@router.post("/add")
def save_match(request: Request, db: Db, target: CurrentTarget, form: FormData) -> Response:
    try:
        match = load_match(request, form.get("source", ""), form.get("id", ""))
    except SourceError as error:
        return unavailable(request, error, target)

    book = target.replacing
    if book is None:
        book = Book(authors=[], owned_print="owned_print" in form)
        try:
            reading = reading_form.parse_status(form)
        except ValueError:
            return preview_page(request, db, match, target, status_code=422)
        book.status, book.read_on = reading["status"], reading["read_on"]
    for name in MATCH_FIELDS:
        # What the source does not know stays as it is.
        if value := getattr(match, name):
            setattr(book, name, value)

    cover_url = match.cover_url("L")
    new_cover = covers.download(cover_url) if cover_url else None
    if target.file and not new_cover:
        path = target.file.location(scanner.ROOT)
        image = file_metadata.read_cover(path) if path else None
        new_cover = covers.store(image) if image else None
    old_cover = book.cover_path
    if new_cover:
        book.cover_path = new_cover
    if target.file:
        target.file.ignored = False
        book.files.append(target.file)
    db.add(book)
    try:
        db.commit()
    except IntegrityError:
        # The ISBN is the only value that has to be unique.
        db.rollback()
        covers.delete(new_cover)
        if match.isbn13 not in on_shelf(db, [match]):
            raise
        return preview_page(request, db, match, target, status_code=409)
    if new_cover:
        covers.delete(old_cover)
    if target.file:
        return linked(book)
    notice = "?cover=failed" if cover_url and not new_cover else ""
    return RedirectResponse(f"/books/{book.id}{notice}", status_code=303)
