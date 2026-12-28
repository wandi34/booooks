"""Deutsche Nationalbibliothek: https://www.dnb.de/sru (MARC 21 records)"""

import re
from xml.etree import ElementTree

from app.isbn import to_isbn13
from app.metadata import languages, web
from app.metadata.match import Match, SourceError

SOURCE = "dnb"
URL = "https://services.dnb.de/sru/dnb"
MAX_RESULTS = 30

_SRW = "{http://www.loc.gov/zing/srw/}"
_MARC = "{http://www.loc.gov/MARC21/slim}"
# Invisible marks around leading articles
_NON_SORTING = {0x98: None, 0x9C: None}


def _query(query: str) -> list[Match]:
    body = web.fetch(
        URL,
        {
            "version": "1.1",
            "operation": "searchRetrieve",
            "query": query,
            "recordSchema": "MARC21-xml",
            "maximumRecords": str(MAX_RESULTS),
        },
    )
    root = ElementTree.fromstring(body or b"")
    if root.find(f"{_SRW}diagnostics") is not None:
        raise SourceError("The DNB rejected the query.")
    records = (_from_record(record) for record in root.iter(f"{_MARC}record"))
    return [match for match in records if match]


def _from_record(record: ElementTree.Element) -> Match | None:
    def subfields(tag: str) -> list[dict[str, str]]:
        """One dict per field; for repeated codes the first value counts."""
        result = []
        for field in record.iterfind(f"{_MARC}datafield[@tag='{tag}']"):
            values: dict[str, str] = {}
            for part in field.iterfind(f"{_MARC}subfield"):
                text = (part.text or "").translate(_NON_SORTING).strip()
                values.setdefault(part.get("code", ""), text)
            result.append(values)
        return result

    def first(tag: str, code: str) -> str | None:
        return next((values[code] for values in subfields(tag) if values.get(code)), None)

    title = first("245", "a")
    record_id = record.findtext(f"{_MARC}controlfield[@tag='001']")
    if not title or not record_id:
        return None

    authors = []
    for person in subfields("100") + subfields("700"):
        if person.get("4") == "aut" and "t" not in person and person.get("a"):
            family, _, given = person["a"].partition(", ")
            name = f"{given} {family}".strip()
            if name not in authors:
                authors.append(name)

    year = re.search(r"1[0-9]{3}|20[0-9]{2}", first("264", "c") or "")
    pages = re.search(r"([0-9]{1,5}) (?:ungezählte )?(?:Seiten|S\.)", first("300", "a") or "")
    isbns = (to_isbn13(values.get("a", "")) for values in subfields("020"))
    return Match(
        source=SOURCE,
        source_id=record_id,
        title=title,
        subtitle=(first("245", "b") or "").removeprefix("=").strip() or None,
        authors=authors,
        isbn13=next((isbn for isbn in isbns if isbn), None),
        published_year=int(year[0]) if year else None,
        publisher=first("264", "b"),
        language=languages.name(first("041", "a")),
        page_count=int(pages[1]) if pages and int(pages[1]) else None,
    )


def search_words(words: list[str], language: str) -> list[Match]:
    # The DNB sorts by date and also collects translations into many languages, which
    # would crowd out the rest. German is always included, as it is what the DNB is for.
    codes = dict.fromkeys([languages.library_code(language), "eng", "ger"])
    wanted = " or ".join(f"spr={code}" for code in codes if code)
    terms = " and ".join(f'WOE="{word}"' for word in words)
    return _query(f"{terms} and mat=books and ({wanted})")


def search_isbn(isbn: str) -> list[Match]:
    matches = _query(f"NUM={isbn}")
    return [match for match in matches if match.isbn13 == isbn]


def get(record_id: str) -> Match | None:
    if not re.fullmatch(r"[0-9]{1,12}[0-9X]", record_id):
        return None
    return next((match for match in _query(f"IDN={record_id}")), None)
