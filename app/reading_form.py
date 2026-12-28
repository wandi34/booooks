"""The form for the reader's own data: read, date, rating and comments."""

from collections.abc import Mapping
from datetime import date

from app.book_form import clean_text
from app.models import Book


def parse_read(form: Mapping[str, str]) -> dict:
    """Values for is_read and read_on. Raises ValueError for an invalid date."""
    is_read = "is_read" in form
    read_on = clean_text(form, "read_on")
    return {
        "is_read": is_read,
        "read_on": date.fromisoformat(read_on) if is_read and read_on else None,
    }


def parse(form: Mapping[str, str]) -> dict:
    """All values. Raises ValueError for an invalid date or rating."""
    rating = clean_text(form, "rating")
    if rating not in ("", "1", "2", "3", "4", "5"):
        raise ValueError("invalid rating")
    return {
        **parse_read(form),
        "rating": int(rating) if rating else None,
        "comments": clean_text(form, "comments") or None,
    }


def from_book(book: Book) -> dict[str, str]:
    """The form contents for an existing book."""
    form = {
        "read_on": book.read_on.isoformat() if book.read_on else "",
        "rating": str(book.rating or ""),
        "comments": book.comments or "",
    }
    if book.is_read:
        form["is_read"] = "on"
    return form
