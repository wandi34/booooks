"""Ebook files: the inbox of files without a book, linking and downloads."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import covers
from app.ebooks import metadata, scanner
from app.models import Book, EbookFile
from app.routes.books import MAX_ID, Db, FormData, get_book
from app.shelf import by_title
from app.templating import templates

router = APIRouter()
PAGE_SIZE = 50


def get_file(file_id: int, db: Db) -> EbookFile:
    file = db.get(EbookFile, file_id) if 0 < file_id <= MAX_ID else None
    if file is None:
        raise HTTPException(404)
    return file


CurrentFile = Annotated[EbookFile, Depends(get_file)]


@dataclass
class Entry:
    """A file in the inbox, with the book on the shelf it probably belongs to."""

    file: EbookFile
    suggestion: Book | None


def with_suggestions(db: Session, files: list[EbookFile]) -> list[Entry]:
    isbns = [file.isbn13 for file in files if file.isbn13]
    titles = [file.title.lower() for file in files if file.title]
    books = db.scalars(
        select(Book).where(or_(Book.isbn13.in_(isbns), func.lower(Book.title).in_(titles)))
    ).all()
    by_isbn = {book.isbn13: book for book in books if book.isbn13}
    by_title = {book.title.lower(): book for book in books}
    # The same file in a second place
    by_content = dict(
        db.execute(
            select(EbookFile.sha256, Book)
            .join(Book, Book.id == EbookFile.book_id)
            .where(EbookFile.sha256.in_([file.sha256 for file in files]))
        ).all()
    )
    return [
        Entry(
            file,
            by_content.get(file.sha256)
            or by_isbn.get(file.isbn13)
            or by_title.get((file.title or "").lower()),
        )
        for file in files
    ]


def file_page(
    request: Request, db: Session, file: EbookFile, error: str = "", status_code: int = 200
) -> Response:
    [entry] = with_suggestions(db, [file])
    context = {
        "file": file,
        "suggestion": entry.suggestion,
        "books": sorted(db.scalars(select(Book)), key=by_title),
        "error": error,
    }
    return templates.TemplateResponse(request, "file.html", context, status_code=status_code)


def linked(book: Book) -> Response:
    """Back to the inbox, for the next file."""
    return RedirectResponse(f"/inbox?linked={book.id}", status_code=303)


@router.get("/inbox")
def inbox(request: Request, db: Db, linked: int | None = None) -> Response:
    waiting = select(EbookFile).where(EbookFile.in_inbox).order_by(EbookFile.path)
    files = db.scalars(waiting.limit(PAGE_SIZE)).all()
    context = {
        "entries": with_suggestions(db, files),
        "ignored": db.scalars(
            select(EbookFile)
            .where(EbookFile.ignored, ~EbookFile.missing, EbookFile.book_id.is_(None))
            .order_by(EbookFile.path)
        ).all(),
        "status": scanner.status,
        "linked": db.get(Book, linked) if linked and 0 < linked <= MAX_ID else None,
    }
    return templates.TemplateResponse(request, "inbox.html", context)


@router.post("/inbox/scan")
def scan_now() -> Response:
    scanner.request_scan()
    return RedirectResponse("/inbox", status_code=303)


@router.get("/inbox/{file_id:int}")
def show_file(request: Request, db: Db, file: CurrentFile) -> Response:
    if file.book_id:
        return RedirectResponse(f"/books/{file.book_id}", status_code=303)
    return file_page(request, db, file)


@router.post("/inbox/{file_id:int}/link")
def link_file(db: Db, file: CurrentFile, form: FormData) -> Response:
    book_id = form.get("book", "")
    book = get_book(int(book_id) if book_id.isdecimal() else 0, db)
    file.book_id, file.ignored = book.id, False
    db.commit()
    return linked(book)


@router.post("/inbox/{file_id:int}/add")
def add_from_file(request: Request, db: Db, file: CurrentFile) -> Response:
    """Create a book from what the file says about itself."""
    path = file.location(scanner.ROOT)
    if path is None:
        return file_page(request, db, file, "The file is not there any more.", 409)
    info = metadata.read(path)
    book = Book(
        title=info.title or path.stem,
        authors=info.authors,
        isbn13=info.isbn13,
        published_year=info.published_year,
        publisher=info.publisher,
        language=info.language,
        description=info.description,
        owned_print=False,
        source="file",
    )
    db.add(book)
    try:
        db.flush()
    except IntegrityError:
        # The ISBN is the only value that has to be unique.
        db.rollback()
        return file_page(request, db, file, "A book with this ISBN is already on your shelf.", 409)
    image = metadata.read_cover(path)
    book.cover_path = covers.store(image) if image else None
    file.book_id, file.ignored = book.id, False
    db.commit()
    return linked(book)


@router.post("/inbox/{file_id:int}/ignore")
def ignore_file(db: Db, file: CurrentFile) -> Response:
    file.ignored = True
    db.commit()
    return RedirectResponse("/inbox", status_code=303)


@router.post("/inbox/{file_id:int}/restore")
def restore_file(db: Db, file: CurrentFile) -> Response:
    file.ignored = False
    db.commit()
    return RedirectResponse("/inbox", status_code=303)


@router.post("/files/{file_id:int}/unlink")
def unlink_file(db: Db, file: CurrentFile) -> Response:
    book_id, file.book_id = file.book_id, None
    db.commit()
    return RedirectResponse(f"/books/{book_id}" if book_id else "/inbox", status_code=303)


@router.get("/files/{file_id:int}/download")
def download_file(file: CurrentFile) -> Response:
    path = file.location(scanner.ROOT)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type=metadata.FORMATS[path.suffix.lower()], filename=path.name)
