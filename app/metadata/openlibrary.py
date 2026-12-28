"""Open Library: https://openlibrary.org/developers/api"""

import json
import re
from concurrent.futures import ThreadPoolExecutor

from app.isbn import to_isbn13
from app.metadata import languages, web
from app.metadata.match import Match

SOURCE = "openlibrary"
BASE = "https://openlibrary.org"
MAX_RESULTS = 15
MAX_EDITIONS = 200

# Documented: 1 request per second, or 3 with contact details in the User-Agent.
_limit = web.RateLimit(rate=3 if web.CONTACT else 1, burst=3)

_SEARCH_FIELDS = ",".join(
    ["key", "title", "author_name", "first_publish_year", "edition_count", "editions"]
    + [
        f"editions.{name}"
        for name in (
            "key title subtitle isbn publish_date publisher cover_i language".split()
        )
    ]
)


def _get_json(path: str, params: dict[str, str] | None = None) -> dict | None:
    body = web.fetch(BASE + path, params, _limit)
    return None if body is None else json.loads(body)


def _first(values):
    return values[0] if values else None


def _year(text: str | None) -> int | None:
    match = re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", text or "")
    return int(match[0]) if match else None


def _isbn(values: list[str]) -> str | None:
    return next((isbn for value in values if (isbn := to_isbn13(value))), None)


def _id(key: str) -> str:
    """/books/OL1M -> OL1M"""
    return key.rsplit("/", 1)[-1]


def _search(query: str, language: str, limit: int) -> list[Match]:
    params = {"q": query, "fields": _SEARCH_FIELDS, "limit": str(limit)}
    if language:
        params["lang"] = language
    matches = []
    for work in (_get_json("/search.json", params) or {}).get("docs", []):
        edition = _first(work.get("editions", {}).get("docs"))
        if not edition or not (edition.get("title") or work.get("title")):
            continue
        matches.append(
            Match(
                source=SOURCE,
                source_id=_id(edition["key"]),
                title=edition.get("title") or work["title"],
                subtitle=edition.get("subtitle"),
                authors=work.get("author_name", []),
                isbn13=_isbn(edition.get("isbn", [])),
                published_year=_year(_first(edition.get("publish_date"))),
                first_published_year=work.get("first_publish_year"),
                publisher=_first(edition.get("publisher")),
                language=languages.name(_first(edition.get("language"))),
                cover_id=edition.get("cover_i"),
                work_id=_id(work["key"]),
                work_title=work.get("title"),
                edition_count=work.get("edition_count", 0),
            )
        )
    return matches


def search_words(words: list[str], language: str) -> list[Match]:
    query = " ".join(words)
    if language == "en":
        return _search(query, "en", MAX_RESULTS)

    # Without an edition in the wanted language, Open Library picks any other one.
    # A second search tells which English edition to show instead.
    with ThreadPoolExecutor(2) as pool:
        wanted = pool.submit(_search, query, language, MAX_RESULTS)
        english = pool.submit(_search, query, "en", MAX_RESULTS)
    fallback = {match.work_id: match for match in english.result()}
    return [
        min(
            (match, fallback.get(match.work_id, match)),
            key=lambda candidate: languages.rank(candidate.language, language),
        )
        for match in wanted.result()
    ]


def search_isbn(isbn: str, language: str) -> list[Match]:
    matches = _search(f"isbn:{isbn}", language, 1)
    for match in matches:
        # The edition may list several ISBNs; keep the one that was asked for.
        match.isbn13 = isbn
    return matches


def _from_edition(edition: dict) -> Match:
    covers = [cover for cover in edition.get("covers", []) if cover and cover > 0]
    pages = edition.get("number_of_pages")
    return Match(
        source=SOURCE,
        source_id=_id(edition["key"]),
        title=edition.get("title") or "Untitled",
        subtitle=edition.get("subtitle"),
        isbn13=_isbn(edition.get("isbn_13", []) + edition.get("isbn_10", [])),
        published_year=_year(edition.get("publish_date")),
        publisher=_first(edition.get("publishers")),
        language=languages.name(_id(_first(edition.get("languages", [{}])).get("key", ""))),
        page_count=pages if isinstance(pages, int) and 0 < pages < 100_000 else None,
        description=_description(edition),
        cover_id=_first(covers),
        work_id=_id(_first(edition.get("works", [{}])).get("key", "")) or None,
    )


def _description(record: dict) -> str | None:
    value = record.get("description")
    if isinstance(value, dict):
        value = value.get("value")
    if not value:
        return None
    text = value.replace("\r\n", "\n")
    # Below a dashed line, editors list related works.
    text = re.split(r"\n\s*-{4,}", text)[0]
    # Markdown links and emphasis become plain text.
    text = re.sub(r"^> ?", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return text.replace("**", "").strip() or None


def get(edition_id: str) -> Match | None:
    if not re.fullmatch(r"OL[0-9]+M", edition_id):
        return None
    edition = _get_json(f"/books/{edition_id}.json")
    if edition and edition.get("type", {}).get("key") == "/type/redirect":
        edition = _get_json(f"/books/{_id(edition['location'])}.json")
    if not edition or edition.get("type", {}).get("key") != "/type/edition":
        return None

    match = _from_edition(edition)
    if match.work_id:
        with ThreadPoolExecutor(2) as pool:
            work = pool.submit(_get_json, f"/works/{match.work_id}.json")
            found = pool.submit(_search, f"key:/works/{match.work_id}", "", 1)
        match.description = match.description or _description(work.result() or {})
        for summary in found.result():
            match.authors = summary.authors
            match.first_published_year = summary.first_published_year
            match.edition_count = summary.edition_count
    return match


def editions(work_id: str, language: str) -> list[Match]:
    if not re.fullmatch(r"OL[0-9]+W", work_id):
        return []
    result = _get_json(f"/works/{work_id}/editions.json", {"limit": str(MAX_EDITIONS)}) or {}
    matches = [_from_edition(edition) for edition in result.get("entries", [])]
    matches.sort(
        key=lambda match: (
            languages.rank(match.language, language),
            match.cover_id is None,
            -(match.published_year or 0),
        )
    )
    return matches
