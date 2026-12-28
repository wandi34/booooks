"""Book search across several online sources."""

import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields

from app.isbn import to_isbn13
from app.metadata import dnb, languages, openlibrary
from app.metadata.match import Match, SourceError

logger = logging.getLogger(__name__)

SOURCE_NAMES = {openlibrary.SOURCE: "Open Library", dnb.SOURCE: "Deutsche Nationalbibliothek"}


@dataclass
class SearchResult:
    matches: list[Match]
    failed: list[str]  # names of the sources that did not answer


def search(query: str, language: str) -> SearchResult:
    """Search by ISBN if the query is one, otherwise by words from title and author."""
    words: list[str] = []
    if isbn := to_isbn13(query):
        searches: dict[str, Callable[[], list[Match]]] = {
            openlibrary.SOURCE: lambda: openlibrary.search_isbn(isbn, language),
            dnb.SOURCE: lambda: dnb.search_isbn(isbn),
        }
    else:
        # Plain words only, so nothing is read as search syntax.
        words = re.findall(r"\w+", query.lower())
        if not words:
            return SearchResult([], [])
        searches = {
            openlibrary.SOURCE: lambda: openlibrary.search_words(words, language),
            dnb.SOURCE: lambda: dnb.search_words(words, language),
        }

    matches: list[Match] = []
    failed = []
    with ThreadPoolExecutor(len(searches)) as pool:
        futures = {source: pool.submit(run) for source, run in searches.items()}
    for source, future in futures.items():
        try:
            matches += future.result()
        except Exception:
            # One broken source must not hide the results of the others.
            logger.warning("Search in %s failed", SOURCE_NAMES[source], exc_info=True)
            failed.append(SOURCE_NAMES[source])

    # Best fit first: books whose title and authors contain the words, and among those
    # the preferred languages. Otherwise the order of the sources is kept.
    def order(match: Match) -> tuple[int, int]:
        text = " ".join([match.title, match.work_title or "", *match.authors]).lower()
        missing = sum(word not in text for word in words)
        return missing, languages.rank(match.language, language)

    return SearchResult(sorted(merge(matches), key=order), failed)


def merge(matches: list[Match]) -> list[Match]:
    """Combine matches with the same ISBN; the first one wins, gaps are filled."""
    merged: list[Match] = []
    by_isbn: dict[str, Match] = {}
    for match in matches:
        known = by_isbn.get(match.isbn13) if match.isbn13 else None
        if known is None:
            merged.append(match)
            if match.isbn13:
                by_isbn[match.isbn13] = match
            continue
        for field in fields(Match):
            if not getattr(known, field.name):
                setattr(known, field.name, getattr(match, field.name))
    return merged


def get(source: str, source_id: str, language: str) -> Match | None:
    """All details of one match. None if there is no such book."""
    if source == openlibrary.SOURCE:
        load = openlibrary.get
    elif source == dnb.SOURCE:
        load = dnb.get
    else:
        return None
    try:
        match = load(source_id)
    except Exception as error:
        logger.warning("Loading %s from %s failed", source_id, source, exc_info=True)
        raise SourceError(SOURCE_NAMES[source]) from error

    # The DNB has no covers; Open Library may know the same edition.
    if match and match.isbn13 and not match.cover_id:
        try:
            for other in openlibrary.search_isbn(match.isbn13, ""):
                match.cover_id = other.cover_id
                match.work_id = match.work_id or other.work_id
                match.first_published_year = (
                    match.first_published_year or other.first_published_year
                )
        except Exception:
            logger.warning("Looking up a cover failed", exc_info=True)

    # Descriptions in Open Library are mostly English, whatever the edition.
    if match and (language == "de" or match.language == "German"):
        try:
            match.description = dnb.german_description(match) or match.description
        except Exception:
            logger.warning("Looking up a German description failed", exc_info=True)
    return match


def editions(work_id: str, language: str) -> list[Match]:
    """The editions of an Open Library work, those in the given language first."""
    try:
        return openlibrary.editions(work_id, language)
    except Exception as error:
        logger.warning("Loading editions of %s failed", work_id, exc_info=True)
        raise SourceError(SOURCE_NAMES[openlibrary.SOURCE]) from error
