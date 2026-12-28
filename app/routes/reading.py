"""The reader's own data on the book page: reading, rating, comments and quotes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from app import reading_form
from app.book_form import clean_text
from app.models import Quote
from app.routes.books import MAX_ID, CurrentBook, Db, FormData, book_page

router = APIRouter(prefix="/books/{book_id:int}")


def get_quote(quote_id: int, book: CurrentBook, db: Db) -> Quote:
    quote = db.get(Quote, quote_id) if 0 < quote_id <= MAX_ID else None
    if quote is None or quote.book_id != book.id:
        raise HTTPException(404)
    return quote


CurrentQuote = Annotated[Quote, Depends(get_quote)]


def back_to_quotes(book_id: int) -> Response:
    return RedirectResponse(f"/books/{book_id}#quotes", status_code=303)


@router.post("/reading")
def save_reading(request: Request, db: Db, book: CurrentBook, form: FormData) -> Response:
    try:
        values = reading_form.parse(form)
    except ValueError:
        return book_page(request, book, reading=form, reading_failed=True, status_code=422)
    for name, value in values.items():
        setattr(book, name, value)
    db.commit()
    return RedirectResponse(f"/books/{book.id}?saved=1#reading", status_code=303)


@router.post("/quotes")
def add_quote(db: Db, book: CurrentBook, form: FormData) -> Response:
    if text := clean_text(form, "text"):
        book.quotes.append(Quote(text=text, page=clean_text(form, "page") or None))
        db.commit()
    return back_to_quotes(book.id)


@router.post("/quotes/{quote_id:int}")
def update_quote(db: Db, quote: CurrentQuote, form: FormData) -> Response:
    # An emptied text is ignored; there is a button to delete a quote.
    if text := clean_text(form, "text"):
        quote.text = text
        quote.page = clean_text(form, "page") or None
        db.commit()
    return back_to_quotes(quote.book_id)


@router.post("/quotes/{quote_id:int}/delete")
def delete_quote(db: Db, quote: CurrentQuote) -> Response:
    book_id = quote.book_id
    db.delete(quote)
    db.commit()
    return back_to_quotes(book_id)
