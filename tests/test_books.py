import pytest
from sqlalchemy import func, select

from app.isbn import to_isbn13
from app.models import Book

FULL = {
    "title": " The Left Hand of Darkness ",
    "subtitle": "A Novel",
    "authors": "Ursula K. Le Guin\r\n\r\n Second Author ",
    "isbn13": "0-441-47812-3",
    "published_year": "1987",
    "first_published_year": "1969",
    "publisher": "Ace",
    "language": "English",
    "page_count": "304",
    "description": "First line\r\nSecond line",
    "owned_print": "on",
}


def add(client, **form):
    response = client.post("/books/new", data=form)
    assert response.status_code == 303, response.text
    return response.headers["location"]


def count(db):
    return db.scalar(select(func.count()).select_from(Book))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("9780441478125", "9780441478125"),
        ("978-0-441-47812-5", "9780441478125"),
        ("978–0–441–47812–5", "9780441478125"),
        ("0441478123", "9780441478125"),
        ("080442957x", "9780804429573"),
        ("9780441478126", None),
        ("0441478124", None),
        ("1234567890123", None),
        ("", None),
    ],
)
def test_isbn(text, expected):
    assert to_isbn13(text) == expected


def test_create_and_show(logged_in, db):
    url = add(logged_in, **FULL)
    book = db.scalar(select(Book))
    assert book.title == "The Left Hand of Darkness"
    assert book.authors == ["Ursula K. Le Guin", "Second Author"]
    assert book.isbn13 == "9780441478125"
    assert book.description == "First line\nSecond line"
    assert book.owned_print

    page = logged_in.get(url).text
    for text in ("A Novel", "Second Author", "1987", "1969", "Ace", "304", "In print"):
        assert text in page
    assert f'href="{url}"' in logged_in.get("/").text


def test_title_is_enough(logged_in, db):
    first, second = add(logged_in, title="One"), add(logged_in, title="Two")
    assert "None" not in logged_in.get(first).text
    assert "None" not in logged_in.get(first + "/edit").text
    shelf = logged_in.get("/").text
    assert shelf.index(second) < shelf.index(first)


def test_edit(logged_in, db):
    url = add(logged_in, **FULL)
    form = logged_in.get(url + "/edit").text
    assert "Ursula K. Le Guin\nSecond Author</textarea>" in form
    assert "checked" in form

    # Saving the unchanged ISBN is not a duplicate; emptied fields are cleared.
    response = logged_in.post(url + "/edit", data={"title": "New", "isbn13": "9780441478125"})
    assert response.headers["location"] == url
    book = db.scalar(select(Book))
    assert (book.title, book.subtitle, book.authors, book.page_count) == ("New", None, [], None)
    assert not book.owned_print


def test_delete(logged_in, db):
    url = add(logged_in, title="Gone")
    keep = add(logged_in, title="Kept")
    assert logged_in.post(url + "/delete").headers["location"] == "/"
    assert logged_in.get(url).status_code == 404
    assert logged_in.get(keep).status_code == 200


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "  "),
        ("isbn13", "123"),
        ("published_year", "soon"),
        ("published_year", "-5"),
        ("page_count", "0"),
        ("page_count", "99999999999"),
    ],
)
def test_invalid_input_is_kept_but_not_saved(logged_in, db, field, value):
    response = logged_in.post("/books/new", data={"title": "T", "publisher": "Ace", field: value})
    assert response.status_code == 422
    assert f'aria-describedby="{field}-error"' in response.text
    assert f'id="{field}-error"' in response.text
    assert 'value="Ace"' in response.text and f'value="{value}"' in response.text
    assert count(db) == 0


def test_duplicate_isbn(logged_in, db):
    url = add(logged_in, title="Original", isbn13="9780441478125")
    copy = {"title": "Copy", "isbn13": "0441478123"}
    other = add(logged_in, title="Other")
    for path in ("/books/new", other + "/edit"):
        response = logged_in.post(path, data=copy)
        assert response.status_code == 422
        assert f'<a href="{url}">Original</a>' in response.text
        assert 'value="Copy"' in response.text
    assert sorted(db.scalars(select(Book.title))) == ["Original", "Other"]


def test_html_is_escaped(logged_in):
    evil = "<script>alert(1)</script>"
    url = add(logged_in, title=evil, authors=evil, description=evil)
    for path in ("/", url, url + "/edit"):
        assert evil not in logged_in.get(path).text


def test_nul_characters(logged_in, db):
    add(logged_in, title="A\0B")
    assert db.scalar(select(Book.title)) == "AB"


@pytest.mark.parametrize("path", ["/books/1", "/books/99999999999999", "/books/x", "/nothing"])
def test_not_found(logged_in, path):
    response = logged_in.get(path)
    assert response.status_code == 404
    assert "Back to the shelf" in response.text
