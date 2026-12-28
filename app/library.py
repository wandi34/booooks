"""Turning a match found online into a book."""

from app import covers
from app.ebooks import metadata as file_metadata
from app.metadata.match import Match
from app.models import Book, EbookFile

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


def apply_match(book: Book, match: Match) -> None:
    for name in MATCH_FIELDS:
        # What the source does not know stays as it is.
        if value := getattr(match, name):
            setattr(book, name, value)


def fetch_cover(match: Match, file: EbookFile | None) -> str | None:
    """Store the cover of the match, or else the one inside the ebook file."""
    url = match.cover_url("L")
    cover = covers.download(url) if url else None
    if cover or file is None:
        return cover
    path = file.location(file_metadata.ROOT)
    image = file_metadata.read_cover(path) if path else None
    return covers.store(image) if image else None
