import pytest
from sqlalchemy import select

from app.models import Book, Quote


@pytest.fixture
def url(logged_in):
    return logged_in.post("/books/new", data={"title": "Momo"}).headers["location"]


def reading(client, url, **form):
    return client.post(url + "/reading", data=form)


def current(db):
    db.expire_all()
    book = db.scalar(select(Book))
    return book.status, str(book.read_on or ""), book.rating, book.comments


def test_reading_data_can_be_added_changed_and_removed(logged_in, db, url):
    response = reading(
        logged_in, url, status="read", read_on="2026-12-24", rating="4", comments="A\r\nB"
    )
    assert response.headers["location"] == url + "?saved=1#reading"
    assert current(db) == ("read", "2026-12-24", 4, "A\nB")
    page = logged_in.get(url).text
    assert "24 December 2026" in page and 'value="2026-12-24"' in page
    shelf = logged_in.get("/").text
    assert ">★★★★</span>" in shelf and "Read</span>" in shelf

    reading(logged_in, url, status="read", read_on="", rating="5", comments="C")
    assert current(db) == ("read", "", 5, "C")
    assert "Read on" not in logged_in.get(url).text.split("My notes")[0]

    # Only a book that has been read has a date.
    reading(logged_in, url, status="reading", read_on="2026-12-24", comments="C")
    assert current(db) == ("reading", "", None, "C")
    assert ">Reading</span>" in logged_in.get("/").text

    reading(logged_in, url, read_on="2026-12-24", rating="", comments=" ")
    assert current(db) == (None, "", None, None)
    assert "Read</span>" not in logged_in.get("/").text


@pytest.mark.parametrize(
    "wrong", [{"read_on": "24.12.2026"}, {"read_on": "2026-02-30"}, {"rating": "6"}, {"status": "x"}]
)
def test_invalid_reading_data(logged_in, db, url, wrong):
    response = reading(logged_in, url, **{"status": "read", "comments": "Long text", **wrong})
    assert response.status_code == 422
    assert "Not saved" in response.text and "Long text</textarea>" in response.text
    assert current(db) == (None, "", None, None)


def test_editing_details_keeps_reading_data(logged_in, db, url):
    reading(logged_in, url, status="read", read_on="2026-12-24", rating="4", comments="A")
    logged_in.post(url + "/edit", data={"title": "Momo 2"})
    assert current(db) == ("read", "2026-12-24", 4, "A")


def test_quotes(logged_in, db, url):
    response = logged_in.post(url + "/quotes", data={"text": "First\r\nline", "page": "xii"})
    assert response.headers["location"] == url + "#quotes"
    logged_in.post(url + "/quotes", data={"text": "<b>Second</b>"})
    logged_in.post(url + "/quotes", data={"text": "  "})
    first, second = db.scalars(select(Quote).order_by(Quote.id)).all()
    assert (first.text, first.page, second.page) == ("First\nline", "xii", None)
    page = logged_in.get(url).text
    assert "Page xii" in page and "<b>Second" not in page

    logged_in.post(f"{url}/quotes/{first.id}", data={"text": "Changed", "page": ""})
    logged_in.post(f"{url}/quotes/{second.id}/delete")
    db.expire_all()
    [quote] = db.scalars(select(Quote)).all()
    assert (quote.text, quote.page) == ("Changed", None)

    logged_in.post(url + "/delete")
    assert db.scalars(select(Quote)).all() == []


def test_quote_of_another_book(logged_in, db, url):
    logged_in.post(url + "/quotes", data={"text": "Mine"})
    quote_id = db.scalar(select(Quote.id))
    other = logged_in.post("/books/new", data={"title": "Other"}).headers["location"]
    assert logged_in.post(f"{other}/quotes/{quote_id}/delete").status_code == 404
    assert logged_in.post(f"{url}/quotes/99999999999/delete").status_code == 404
    assert db.scalar(select(Quote.text)) == "Mine"
