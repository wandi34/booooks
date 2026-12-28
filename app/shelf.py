"""Searching, filtering and sorting the shelf.

This happens in Python and not in the database, so that accents and capital letters are
treated the same whatever the locale of the database is.
"""

import unicodedata
from collections.abc import Callable, Iterable
from datetime import date

from app.models import Book

FILTERS: dict[str, tuple[str, Callable[[Book], bool]]] = {
    "all": ("All", lambda book: True),
    "read": ("Read", lambda book: book.is_read),
    "unread": ("Unread", lambda book: not book.is_read),
    "ebook": ("Ebook", lambda book: bool(book.files)),
    "print": ("Print", lambda book: book.owned_print),
}


def fold(text: str) -> str:
    """Künstliche -> kunstliche, Straße -> strasse"""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def by_title(book: Book) -> str:
    return fold(book.title)


def _by_author(book: Book) -> tuple[bool, str, str]:
    """By surname of the first author; books without an author come last."""
    name = fold(book.authors[0]) if book.authors else ""
    return not name, name.split()[-1] if name.split() else "", name


def _by_read_date(book: Book) -> tuple[bool, int]:
    """Last read first, then read at an unknown date, then unread."""
    return not book.is_read, -(book.read_on or date.min).toordinal()


SORTS: dict[str, tuple[str, Callable[[Book], object] | None]] = {
    "added": ("Newest", None),
    "read": ("Last read", _by_read_date),
    "title": ("Title", by_title),
    "author": ("Author", _by_author),
    "rating": ("Rating", lambda book: -(book.rating or 0)),
}


def _matches(book: Book, words: list[str]) -> bool:
    text = fold(" ".join([book.title, book.subtitle or "", *book.authors, book.isbn13 or ""]))
    return all(word in text for word in words)


def arrange(books: Iterable[Book], query: str, show: str, sort: str) -> list[Book]:
    """The books to show. They must be given newest first; that order decides ties."""
    words = fold(query).split()
    # An ISBN may be typed with hyphens.
    if query.replace("-", "").replace(" ", "").isdecimal():
        words = [query.replace("-", "").replace(" ", "")]
    _, wanted = FILTERS[show]
    found = [book for book in books if wanted(book) and _matches(book, words)]
    _, key = SORTS[sort]
    return sorted(found, key=key) if key else found
