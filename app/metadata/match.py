from dataclasses import dataclass, field


class SourceError(Exception):
    """A source could not be reached or sent something unusable."""


@dataclass
class Match:
    """A book found online. Field names match the columns of Book."""

    source: str
    source_id: str
    title: str
    subtitle: str | None = None
    authors: list[str] = field(default_factory=list)
    isbn13: str | None = None
    published_year: int | None = None
    first_published_year: int | None = None
    publisher: str | None = None
    language: str | None = None
    page_count: int | None = None
    description: str | None = None
    # Only used while searching
    cover_id: int | None = None
    work_id: str | None = None
    work_title: str | None = None
    edition_count: int = 0
    has_blurb: bool = False  # the DNB has a German description

    def cover_url(self, size: str) -> str | None:
        if not self.cover_id:
            return None
        return f"https://covers.openlibrary.org/b/id/{self.cover_id}-{size}.jpg?default=false"
