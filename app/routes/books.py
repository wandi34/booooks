"""The shelf, the book page and the forms to add and edit books."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import book_form, covers, reading_form, shelf
from app.db import get_db
from app.models import Book
from app.templating import templates

router = APIRouter()
MAX_ID = 2**31 - 1

Db = Annotated[Session, Depends(get_db)]


def get_book(book_id: int, db: Db) -> Book:
    book = db.get(Book, book_id) if 0 < book_id <= MAX_ID else None
    if book is None:
        raise HTTPException(404)
    return book


async def read_form(request: Request) -> dict[str, str]:
    form = await request.form()
    return {key: value for key, value in form.items() if isinstance(value, str)}


CurrentBook = Annotated[Book, Depends(get_book)]
FormData = Annotated[dict[str, str], Depends(read_form)]


def book_page(
    request: Request,
    book: Book,
    reading: dict[str, str] | None = None,
    status_code: int = 200,
    **context,
) -> Response:
    """The book page. `reading` is the submitted form if it could not be saved."""
    context |= {"book": book, "reading": reading or reading_form.from_book(book)}
    return templates.TemplateResponse(request, "book.html", context, status_code=status_code)


def form_page(
    request: Request,
    form: dict[str, str],
    book: Book | None = None,
    errors: dict[str, str] | None = None,
    duplicate: Book | None = None,
) -> Response:
    context = {"form": form, "book": book, "errors": errors or {}, "duplicate": duplicate}
    return templates.TemplateResponse(
        request, "book_form.html", context, status_code=422 if errors else 200
    )


def save(request: Request, db: Session, form: dict[str, str], book: Book | None) -> Response:
    """Create the book, or update the given one."""
    values, errors = book_form.parse(form)
    if errors:
        return form_page(request, form, book, errors)

    target = book or Book()
    for name, value in values.items():
        setattr(target, name, value)
    db.add(target)
    try:
        db.commit()
    except IntegrityError:
        # The ISBN is the only value that has to be unique.
        db.rollback()
        duplicate = db.scalar(select(Book).where(Book.isbn13 == values["isbn13"]))
        if duplicate is None:
            raise
        errors = {"isbn13": "This ISBN is already on your shelf:"}
        return form_page(request, form, book, errors, duplicate)
    return RedirectResponse(f"/books/{target.id}", status_code=303)


@router.get("/")
def show_shelf(
    request: Request, db: Db, q: str = "", show: str = "all", sort: str = "added"
) -> Response:
    q = q.strip()[:200]
    show = show if show in shelf.CATEGORIES else "all"
    sort = sort if sort in shelf.SORTS else "added"
    newest_first = select(Book).order_by(Book.created_at.desc(), Book.id.desc())
    books = db.scalars(newest_first.options(selectinload(Book.files))).all()

    def link(**changes: str) -> str:
        """The address of this page with some choices changed."""
        chosen = {"q": q, "show": show, "sort": sort} | changes
        defaults = {"q": "", "show": "all", "sort": "added"}
        params = {name: value for name, value in chosen.items() if value != defaults[name]}
        return "/?" + urlencode(params) if params else "/"

    context = {
        "books": shelf.arrange(books, q, show, sort),
        "total": len(books),
        "q": q,
        "category": show,
        "sort": sort,
        "sorts": {name: label for name, (label, _) in shelf.SORTS.items()},
        "link": link,
    }
    return templates.TemplateResponse(request, "shelf.html", context)


@router.get("/authors")
def show_authors(request: Request, db: Db) -> Response:
    context = {"authors": shelf.by_author(db.scalars(select(Book))), "category": "authors"}
    return templates.TemplateResponse(request, "authors.html", context)


@router.get("/timeline")
def show_timeline(request: Request, db: Db) -> Response:
    newest_first = select(Book).order_by(Book.created_at.desc(), Book.id.desc())
    years, undated = shelf.timeline(db.scalars(newest_first))
    context = {"years": years, "undated": undated, "category": "timeline"}
    return templates.TemplateResponse(request, "timeline.html", context)


@router.get("/books/new")
def new_book(request: Request) -> Response:
    return form_page(request, {})


@router.post("/books/new")
def create_book(request: Request, db: Db, form: FormData) -> Response:
    return save(request, db, form, None)


@router.get("/books/{book_id:int}")
def show_book(
    request: Request, book: CurrentBook, cover: str = "", saved: str = "", uploaded: str = ""
) -> Response:
    notices = {"cover_failed": cover == "failed", "saved": bool(saved), "uploaded": bool(uploaded)}
    return book_page(request, book, **notices)


@router.get("/books/{book_id:int}/cover")
def show_cover(book: CurrentBook) -> Response:
    path = covers.COVER_DIR / book.cover_path if book.cover_path else None
    if path is None or not path.is_file():
        raise HTTPException(404)
    # Pages link to a new address whenever the cover changes.
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/books/{book_id:int}/edit")
def edit_book(request: Request, book: CurrentBook) -> Response:
    return form_page(request, book_form.from_book(book), book)


@router.post("/books/{book_id:int}/edit")
def update_book(request: Request, db: Db, book: CurrentBook, form: FormData) -> Response:
    return save(request, db, form, book)


@router.post("/books/{book_id:int}/delete")
def delete_book(db: Db, book: CurrentBook) -> Response:
    cover = book.cover_path
    db.delete(book)
    db.commit()
    covers.delete(cover)
    return RedirectResponse("/", status_code=303)
