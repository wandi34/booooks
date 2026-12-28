import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app import covers, metadata
from app.metadata import dnb, languages, openlibrary, web
from app.metadata.match import Match
from app.models import Book

FIXTURES = Path(__file__).parent / "fixtures"
OL = "https://openlibrary.org"
DNB = "https://services.dnb.de/sru/dnb"
COVER = "https://covers.openlibrary.org/b/id/"
JPEG = b"\xff\xd8\xff\xe0 test image"
GERMAN = {"accept-language": "de-DE,de;q=0.9,en;q=0.5"}
LEFT_HAND = {"source": "openlibrary", "id": "OL7525849M"}


def fixture(name):
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def sources(online):
    """Open Library and the DNB, answering with saved responses."""
    online[f"{OL}/search.json"] = fixture("ol_search.json")
    online[f"{OL}/search.json?q=key"] = fixture("ol_work_search.json")
    online[f"{OL}/books/OL7525849M.json"] = fixture("ol_edition.json")
    online[f"{OL}/works/OL59800W.json"] = fixture("ol_work.json")
    online[f"{OL}/works/OL59800W/editions.json"] = fixture("ol_editions.json")
    online[DNB] = fixture("dnb_search.xml")
    online[COVER] = JPEG
    return online


def work(key, title, language, **extra):
    edition = {"key": f"/books/OL{key}M", "title": title, "language": [language]}
    return {"key": f"/works/OL{key}W", "title": title, "editions": {"docs": [edition]}, **extra}


def search_response(*works):
    return json.dumps({"docs": works}).encode()


def test_search_combines_sources(sources):
    result = metadata.search("Vermessung der Welt, Kehlmann", "de")
    assert result.failed == []
    assert {match.source for match in result.matches} == {"openlibrary", "dnb"}
    first = result.matches[0]
    assert (first.title, first.authors, first.language) == (
        "Die Vermessung der Welt",
        ["Daniel Kehlmann"],
        "German",
    )
    from_dnb = next(m for m in result.matches if m.isbn13 == "9783499013225")
    assert from_dnb.title == "Die Vermessung der Welt"
    assert from_dnb.subtitle == "Roman"
    assert from_dnb.authors == ["Daniel Kehlmann"]
    assert (from_dnb.published_year, from_dnb.page_count) == (2023, 379)
    assert from_dnb.publisher == "Rowohlt Taschenbuch Verlag"


def test_isbn_search_merges_the_same_edition(online):
    online[f"{OL}/search.json"] = search_response(
        work(1, "Die linke Hand der Dunkelheit", "ger", author_name=["Ursula K. Le Guin"])
    )
    online[DNB] = fixture("dnb_isbn.xml")
    [match] = metadata.search("978-3-453-31594-5", "de").matches
    assert match.source == "openlibrary"
    assert match.publisher == "Heyne"  # only known to the DNB
    assert match.authors == ["Ursula K. Le Guin"]


@pytest.mark.parametrize("broken", [500, b"<html>", b"", b"[]"])
def test_one_source_down(logged_in, sources, broken):
    sources[DNB] = broken
    page = logged_in.get("/add?q=vermessung", headers=GERMAN)
    assert page.status_code == 200
    assert "No answer from: Deutsche Nationalbibliothek" in page.text
    assert "Die Vermessung der Welt" in page.text


def test_all_sources_down(logged_in):
    page = logged_in.get("/add?q=anything").text
    assert "No answer from: Open Library, Deutsche Nationalbibliothek" in page
    assert "No books found" not in page


def test_language_order():
    names = ["French", None, "English", "German"]
    assert sorted(names, key=lambda n: languages.rank(n, "de"))[:2] == ["German", "English"]
    assert sorted(names, key=lambda n: languages.rank(n, "en"))[0] == "English"
    assert languages.preferred("de-DE,de;q=0.9") == "de"
    assert languages.preferred("") == languages.preferred("*") == "en"


def test_english_edition_if_browser_language_is_missing(online):
    online[DNB] = 500
    # The parameters are sent in the order q, fields, limit, lang.
    base = openlibrary.BASE + "/search.json"
    german = search_response(work(1, "Momo", "chi"), work(2, "Momo zwei", "ger"))
    english = search_response(work(1, "Momo", "eng"), work(2, "Momo two", "eng"))

    def url(lang):
        params = {"q": "momo", "fields": openlibrary._SEARCH_FIELDS, "limit": "15", "lang": lang}
        return str(web.httpx.URL(base, params=params))

    online[url("de")], online[url("en")] = german, english
    matches = metadata.search("Momo", "de").matches
    assert [(m.title, m.language) for m in matches] == [
        ("Momo zwei", "German"),
        ("Momo", "English"),
    ]


def test_editions_in_browser_language_first(sources):
    found = [match.language for match in metadata.editions("OL59800W", "fr")]
    assert found[0] == "French"
    assert metadata.editions("OL59800W", "de")[0].language != "French"


def test_preview_and_save(logged_in, db, sources):
    page = logged_in.get("/add/preview", params={"source": "openlibrary", "id": "OL7525849M"})
    for text in ("The Left Hand of Darkness", "Ursula K. Le Guin", "1987", "1969", "Ace", "304"):
        assert text in page.text
    assert "/add/editions?work=OL59800W" in page.text

    response = logged_in.post("/add", data={**LEFT_HAND, "owned_print": "on"})
    book = db.scalar(select(Book))
    assert response.headers["location"] == f"/books/{book.id}"
    assert book.isbn13 == "9780441478125"
    assert (book.published_year, book.first_published_year) == (1987, 1969)
    assert (book.language, book.owned_print, book.source_id) == ("English", True, "OL7525849M")
    assert "](http" not in book.description and "\n>" not in book.description

    cover = logged_in.get(f"/books/{book.id}/cover")
    assert (cover.content, cover.headers["content-type"]) == (JPEG, "image/jpeg")
    assert book.cover_path in logged_in.get("/").text

    logged_in.post(f"/books/{book.id}/delete")
    assert list(covers.COVER_DIR.iterdir()) == []


def test_save_as_read(logged_in, db, sources):
    form = {**LEFT_HAND, "status": "read", "read_on": "not a date"}
    assert logged_in.post("/add", data=form).status_code == 422
    assert db.scalar(select(Book)) is None
    logged_in.post("/add", data={**form, "read_on": "2026-05-01"})
    book = db.scalar(select(Book))
    assert book.status == "read" and book.read_on.isoformat() == "2026-05-01"


@pytest.mark.parametrize("cover", [404, 500, b"<html>not an image"])
def test_save_without_cover(logged_in, db, sources, cover):
    sources[COVER] = cover
    response = logged_in.post("/add", data=LEFT_HAND)
    book = db.scalar(select(Book))
    assert book.cover_path is None
    assert "cover could not be downloaded" in logged_in.get(response.headers["location"]).text
    assert logged_in.get(f"/books/{book.id}/cover").status_code == 404


def test_save_from_dnb(logged_in, db, online):
    online[DNB] = fixture("dnb_isbn.xml")
    response = logged_in.post("/add", data={"source": "dnb", "id": "1044715499"})
    assert response.status_code == 303
    book = db.scalar(select(Book))
    assert (book.title, book.authors) == ("Die linke Hand der Dunkelheit", ["Ursula K. Le Guin"])


def test_duplicate(logged_in, db, sources):
    logged_in.post("/add", data=LEFT_HAND)
    response = logged_in.post("/add", data=LEFT_HAND)
    assert response.status_code == 409
    assert "already on your shelf" in response.text
    assert len(db.scalars(select(Book)).all()) == 1
    assert len(list(covers.COVER_DIR.iterdir())) == 1


def test_replace_details(logged_in, db, sources):
    form = {"title": "left hand", "subtitle": "My copy", "owned_print": "on"}
    url = logged_in.post("/books/new", data=form).headers["location"]
    book_id = url.rsplit("/", 1)[-1]

    preview = logged_in.get("/add/preview", params={**LEFT_HAND, "book": book_id}).text
    assert "Use these details" in preview
    for _ in range(2):  # the second time replaces the cover
        response = logged_in.post(f"/add?book={book_id}", data=LEFT_HAND)
        assert response.headers["location"] == url
    [book] = db.scalars(select(Book)).all()
    assert (book.title, book.subtitle) == ("The Left Hand of Darkness", "My copy")
    assert book.owned_print
    assert [file.name for file in covers.COVER_DIR.iterdir()] == [book.cover_path]


def test_source_down_while_saving(logged_in, db):
    response = logged_in.post("/add", data=LEFT_HAND)
    assert response.status_code == 502
    assert "Nothing was saved" in response.text
    assert db.scalar(select(Book)) is None


@pytest.mark.parametrize(
    "path",
    [
        "/add/preview?source=openlibrary&id=../x",
        "/add/preview?source=dnb&id=1 or 1",
        "/add/preview?source=other&id=1",
        "/add/editions?work=x",
        "/add?book=999",
        "/add?book=-99999999999",
    ],
)
def test_bad_addresses(logged_in, sources, path):
    assert logged_in.get(path).status_code == 404


def test_results_are_cached(online):
    online[OL] = b"{}"
    assert web.fetch(OL) == b"{}"
    del online[OL]
    assert web.fetch(OL) == b"{}"


BLURB = "https://services.dnb.de/plus/idn/"
BLURB_PAGE = """<html><body><div><p>Auf&#160;dem Planeten <b>Winter</b>.</p><br/>Zweiter Absatz<br/>
<br/>Quelle/Source: <a href="https://buchhandel.de/">buchhandel.de</a></div></body></html>""".encode()


def test_german_description(online):
    online[DNB] = fixture("dnb_isbn.xml")
    online[BLURB + "1044715499"] = BLURB_PAGE
    match = metadata.get("dnb", "1044715499", "en")
    assert match.description == (
        "Auf dem Planeten Winter.\n\nZweiter Absatz\n\nQuelle: buchhandel.de"
    )


def test_german_description_from_another_edition(online):
    online[DNB] = fixture("dnb_isbn.xml")
    online[BLURB] = BLURB_PAGE
    book = Match("openlibrary", "OL1M", "Die linke Hand der Dunkelheit: Roman", isbn13="1")
    book.authors = ["Ursula K. Le Guin"]
    assert dnb.german_description(book).startswith("Auf dem Planeten")
    book.authors = ["Somebody Else"]
    assert dnb.german_description(book) is None
    book.title, book.authors = "Winter", ["Ursula K. Le Guin"]
    assert dnb.german_description(book) is None


@pytest.mark.parametrize("answer", [404, 500, b"<html></html>"])
def test_description_is_kept_without_a_german_one(sources, answer):
    sources[DNB] = fixture("dnb_isbn.xml")
    sources[BLURB] = answer
    match = metadata.get("openlibrary", "OL7525849M", "de")
    assert "Kim Stanley Robinson" in match.description
