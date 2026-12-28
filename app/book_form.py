"""Turns the submitted book form into column values, or into error messages."""

import re
from collections.abc import Mapping

from app.isbn import to_isbn13
from app.models import Book

TEXT_FIELDS = ("title", "subtitle", "publisher", "language", "description")
NUMBER_FIELDS = {
    "published_year": "Enter a year, such as 1969.",
    "first_published_year": "Enter a year, such as 1969.",
    "page_count": "Enter a whole number, such as 304.",
}


def clean_text(form: Mapping[str, str], name: str) -> str:
    # Browsers send line breaks as CRLF; PostgreSQL cannot store NUL characters.
    return form.get(name, "").replace("\0", "").replace("\r\n", "\n").strip()


def parse(form: Mapping[str, str]) -> tuple[dict, dict[str, str]]:
    """Return (values, errors). The values are only complete without errors."""
    values: dict = {}
    errors: dict[str, str] = {}

    def text(name: str) -> str:
        return clean_text(form, name)

    for name in TEXT_FIELDS:
        values[name] = text(name) or None
    if not values["title"]:
        errors["title"] = "Enter a title."

    values["authors"] = [line.strip() for line in text("authors").split("\n") if line.strip()]
    values["owned_print"] = "owned_print" in form

    values["isbn13"] = to_isbn13(text("isbn13"))
    if text("isbn13") and values["isbn13"] is None:
        errors["isbn13"] = "This is not a valid ISBN. Please check the digits."

    for name, message in NUMBER_FIELDS.items():
        value = text(name)
        if not value:
            values[name] = None
        elif re.fullmatch(r"[0-9]{1,5}", value) and int(value) > 0:
            values[name] = int(value)
        else:
            errors[name] = message
    return values, errors


def from_book(book: Book) -> dict[str, str]:
    """The form contents for an existing book."""
    form = {
        name: str(getattr(book, name) or "") for name in (*TEXT_FIELDS, *NUMBER_FIELDS, "isbn13")
    }
    form["authors"] = "\n".join(book.authors)
    if book.owned_print:
        form["owned_print"] = "on"
    return form
