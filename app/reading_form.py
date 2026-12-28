"""The form for the reader's own data: status, date, rating and comments."""

from collections.abc import Mapping
from datetime import date

from app.book_form import clean_text
from app.models import STATUSES, Book


def parse_status(form: Mapping[str, str]) -> dict:
    """Values for status and read_on. Raises ValueError if one is invalid."""
    status = clean_text(form, "status") or None
    if status and status not in STATUSES:
        raise ValueError("invalid status")
    read_on = clean_text(form, "read_on")
    return {
        "status": status,
        "read_on": date.fromisoformat(read_on) if status == "read" and read_on else None,
    }


def parse(form: Mapping[str, str]) -> dict:
    """All values. Raises ValueError for an invalid status, date or rating."""
    rating = clean_text(form, "rating")
    if rating not in ("", "1", "2", "3", "4", "5"):
        raise ValueError("invalid rating")
    return {
        **parse_status(form),
        "rating": int(rating) if rating else None,
        "comments": clean_text(form, "comments") or None,
    }


def from_book(book: Book) -> dict[str, str]:
    """The form contents for an existing book."""
    return {
        "status": book.status or "",
        "read_on": book.read_on.isoformat() if book.read_on else "",
        "rating": str(book.rating or ""),
        "comments": book.comments or "",
    }
