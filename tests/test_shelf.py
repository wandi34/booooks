import re
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Book, EbookFile
from app.shelf import by_author


@pytest.fixture
def titles(logged_in, db):
    """Fills the shelf; returns a function that lists the titles shown for some parameters."""
    rows = [
        dict(title="Zorn", status="want", authors=["Émile Zola"], rating=3, owned_print=True),
        dict(title="Äpfel", authors=["Daniel Kehlmann"], status="read", read_on=date(2026, 1, 2)),
        dict(title="Künstliche Straße", authors=[], status="read", isbn13="9783159626024"),
        dict(title="momo", authors=["Michael Ende"], status="read", read_on=date(2026, 5, 1), rating=5),
        dict(title="100% Baum", status="reading", subtitle="Ein Wald", authors=["Anna Zimmer", "B Ende"]),
    ]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for number, row in enumerate(rows):
        row = {"owned_print": False, **row}
        db.add(Book(**row, created_at=start + timedelta(days=number)))
    db.flush()
    file = EbookFile(
        path="a.epub", size=1, modified_ns=1, sha256="x", authors=[], missing=False, ignored=False
    )
    momo = db.scalar(select(Book).where(Book.title == "momo"))
    momo.files.append(file)
    db.commit()

    def get(**params):
        page = logged_in.get("/", params=params)
        assert page.status_code == 200
        return re.findall(r'class="cover-title">(.*?)</h2>', page.text)

    return get


def test_newest_first(titles):
    assert titles() == ["100% Baum", "momo", "Künstliche Straße", "Äpfel", "Zorn"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("KUNSTLICHE strasse", ["Künstliche Straße"]),
        ("künst", ["Künstliche Straße"]),
        ("ende", ["100% Baum", "momo"]),
        ("ende momo", ["momo"]),
        ("wald", ["100% Baum"]),
        ("zola", ["Zorn"]),
        ("978-3-15-962602-4", ["Künstliche Straße"]),
        ("%", ["100% Baum"]),
        ("nothing", []),
    ],
)
def test_search(titles, query, expected):
    assert titles(q=query) == expected


@pytest.mark.parametrize(
    ("show", "expected"),
    [
        ("read", ["momo", "Künstliche Straße", "Äpfel"]),
        ("want", ["Zorn"]),
        ("reading", ["100% Baum"]),
        ("ebook", ["momo"]),
        ("print", ["Zorn"]),
    ],
)
def test_categories(titles, show, expected):
    assert titles(show=show) == expected


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("title", ["100% Baum", "Äpfel", "Künstliche Straße", "momo", "Zorn"]),
        ("author", ["momo", "Äpfel", "100% Baum", "Zorn", "Künstliche Straße"]),
        ("read", ["momo", "Äpfel", "Künstliche Straße", "100% Baum", "Zorn"]),
        ("rating", ["momo", "Zorn", "100% Baum", "Künstliche Straße", "Äpfel"]),
    ],
)
def test_sorting(titles, sort, expected):
    assert titles(sort=sort) == expected


def test_choices_are_combined_and_kept(titles, logged_in):
    assert titles(q="ende", show="read", sort="title") == ["momo"]
    page = logged_in.get("/?q=a%26b&show=read&sort=title").text
    assert 'href="/?q=a%26b&amp;show=read&amp;sort=author"' in page
    # Another category starts without the search, but keeps the order.
    assert 'href="/?show=want&amp;sort=title"' in page
    assert '<input type="hidden" name="sort" value="title">' in page
    assert "0 of 5 books" in page
    assert "Your shelf is empty" not in page


def test_unknown_choices_are_ignored(titles):
    assert len(titles(show="x", sort="y")) == 5


def test_authors(titles, logged_in):
    page = logged_in.get("/authors").text
    rows = re.findall(r'<h2>(.*?) <span|class="cover-title">(.*?)</h3>', page)
    assert [author or "- " + title for author, title in rows] == [
        "B Ende",
        "- 100% Baum",
        "Michael Ende",
        "- momo",
        "Daniel Kehlmann",
        "- Äpfel",
        "Anna Zimmer",
        "- 100% Baum",
        "Émile Zola",
        "- Zorn",
        "Unknown author",
        "- Künstliche Straße",
    ]


def test_same_author_in_different_spellings():
    books = [
        Book(title="B", authors=["amélie  nothomb"]),
        Book(title="A", authors=["Amélie Nothomb", "Amélie Nothomb"]),
    ]
    [(name, found)] = by_author(books)
    assert (name, [book.title for book in found]) == ("Amélie Nothomb", ["A", "B"])


def test_timeline(titles, logged_in, db):
    db.add(Book(title="Alt", authors=[], owned_print=False, status="read", read_on=date(2024, 12, 31)))
    db.add(Book(title="Mai", authors=[], owned_print=False, status="read", read_on=date(2026, 5, 9)))
    db.commit()
    page = logged_in.get("/timeline").text
    rows = re.findall(r"<h2>(\S+ ?\S*?) <span|<h3>(\w+)</h3>|cover-title\">(.*?)</h|(\d+ \w+)</time>", page)
    assert ["".join(row) for row in rows] == [
        *["2026", "May", "Mai", "9 May", "momo", "1 May", "January", "Äpfel", "2 Jan"],
        *["2024", "December", "Alt", "31 Dec", "Date unknown", "Künstliche Straße"],
    ]
    assert 'href="#y2024"' in page


def test_empty_timeline(logged_in):
    assert "Books appear here" in logged_in.get("/timeline").text
