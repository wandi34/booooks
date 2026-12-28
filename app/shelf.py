"""Searching, sorting and grouping the shelf.

This happens in Python and not in the database, so that accents and capital letters are
treated the same whatever the locale of the database is.
"""

import unicodedata
from calendar import month_name
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from itertools import groupby

from app.models import STATUSES, Book

# The categories next to the shelf, with their label and the books that belong to them
CATEGORIES: dict[str, tuple[str, Callable[[Book], bool]]] = {
    "all": ("All books", lambda book: True),
    "reading": (STATUSES["reading"], lambda book: book.status == "reading"),
    "want": (STATUSES["want"], lambda book: book.status == "want"),
    "read": (STATUSES["read"], lambda book: book.status == "read"),
    "ebook": ("Ebooks", lambda book: bool(book.files)),
    "print": ("In print", lambda book: book.owned_print),
}


def fold(text: str) -> str:
    """Künstliche -> kunstliche, Straße -> strasse"""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def by_title(book: Book) -> str:
    return fold(book.title)


def _by_surname(name: str) -> tuple[bool, str, str]:
    """A missing name comes last."""
    words = fold(name).split()
    return not words, words[-1] if words else "", " ".join(words)


def _by_author(book: Book) -> tuple[bool, str, str]:
    """By surname of the first author."""
    return _by_surname(book.authors[0] if book.authors else "")


def _by_read_date(book: Book) -> tuple[bool, int]:
    """Last read first, then read at an unknown date, then unread."""
    return book.status != "read", -(book.read_on or date.min).toordinal()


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
    _, wanted = CATEGORIES[show]
    found = [book for book in books if wanted(book) and _matches(book, words)]
    _, key = SORTS[sort]
    return sorted(found, key=key) if key else found


def by_author(books: Iterable[Book]) -> list[tuple[str, list[Book]]]:
    """Authors by surname with their books by title. The name is empty if there is none.

    A book with several authors appears under each of them.
    """
    names: dict[str, str] = {}
    groups: dict[str, list[Book]] = {}
    for book in sorted(books, key=by_title):
        for name in dict.fromkeys(book.authors) or [""]:
            key = " ".join(fold(name).split())
            names.setdefault(key, name)
            group = groups.setdefault(key, [])
            if book not in group:
                group.append(book)
    ordered = sorted(groups, key=lambda key: _by_surname(names[key]))
    return [(names[key], groups[key]) for key in ordered]


@dataclass
class Year:
    number: int
    months: list[tuple[str, list[Book]]]  # name of the month and its books

    @property
    def count(self) -> int:
        return sum(len(books) for _, books in self.months)


def timeline(books: Iterable[Book]) -> tuple[list[Year], list[Book]]:
    """Books by the date they were finished, latest first, and those with an unknown date."""
    finished = [book for book in books if book.status == "read"]
    dated = sorted(
        (book for book in finished if book.read_on), key=lambda book: book.read_on, reverse=True
    )
    years = []
    for number, in_year in groupby(dated, key=lambda book: book.read_on.year):
        months = groupby(in_year, key=lambda book: book.read_on.month)
        years.append(Year(number, [(month_name[month], list(group)) for month, group in months]))
    return years, sorted((book for book in finished if not book.read_on), key=by_title)
