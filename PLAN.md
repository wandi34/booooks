# Booooks: Plan

A minimalist, responsive digital bookshelf for one person. It shows the ebooks you own, tracks the books you have read in any format, and keeps your ratings, comments and favourite quotes.

## 1. Scope

**In the first version**

- Shelf of book covers, usable on phone and desktop
- Ebooks picked up from a mounted directory, or uploaded in the browser
- Adding any book (e.g. a printed one) by title, author or ISBN through an online search
- List of possible matches to choose from; the chosen book's metadata and cover are saved
- Marking a book as read, with an editable date
- Rating from 1 to 5 stars, comments and quotes per book
- Search, filter and sort on the shelf

**Not in the first version**

- Reading ebooks in the browser (they can be downloaded)
- Separate shelves per user, or a history of repeated reads
- Import from Goodreads, Calibre etc.

## 2. Decisions

| Topic | Choice | Reason |
|---|---|---|
| Backend | Python, FastAPI | Good libraries for EPUB, PDF and HTTP |
| Frontend | Server-rendered Jinja templates, one plain CSS file, very little plain JavaScript | Interactive enough, with no separate frontend app or Node build |
| Database | PostgreSQL, with SQLAlchemy and Alembic migrations | As you suggested |
| Deployment | Compose file (Podman or Docker) with two services: `app` and `db` | One command to start; ebook directory is a simple mount |
| Metadata | Open Library first, DNB second | See section 5 |
| Login | Username and password; accounts are managed with the `manage-user` script in the container | Simple, and no public sign-up page. The port is bound to `127.0.0.1` by default; use HTTPS before exposing it |

## 3. Screens

**Shelf (`/`)**
- Cover grid: 2 columns on a phone, more as the width grows
- Under each cover: title, author, stars and a small "read" mark
- Categories on the left (a strip on phones): all books, reading, want to read, read, ebooks, in print, and authors with their books
- Timeline: finished books along a vertical line by year and month, latest first, with the years to jump to; read books without a date come last
- Text search; sort by date added, date read, title, author or rating
- Books without a cover get a plain tile with title and author

**Add a book (`/add`)**
1. One search field for title, author or ISBN.
2. A list of matches with cover, title, author, year, publisher, language and ISBN.
3. Choosing one opens a preview, where a different edition can be picked.
4. Saving, optionally with "I own it in print" and "I have read it".

If nothing matches, the book can be entered by hand.

**Book page (`/books/{id}`)**
- Cover, title, subtitle, authors, publication year, publisher, pages, language, ISBN and description
- Read switch: turning it on sets today's date, which can be changed or cleared if unknown
- Stars, comments, and a list of quotes with optional page number
- Download button for each ebook file
- Edit metadata, search for a different match, delete

**Inbox (`/inbox`)**
- Ebook files that are not linked to a book yet, each with suggested matches
- Actions: confirm a match, link to an existing book, enter by hand, ignore
- "Scan now" button

## 4. Data model

**books**

| Column | Notes |
|---|---|
| id | |
| title, subtitle | |
| authors | text array, in order |
| isbn13 | unique, may be empty; ISBN-10 is converted |
| published_year | year of this edition |
| first_published_year | year of the original work |
| publisher, language, page_count, description | |
| cover_path | local copy of the cover |
| source, source_id | e.g. `openlibrary`, `OL7525849M` |
| owned_print | boolean |
| status | `want`, `reading`, `read` or empty |
| read_on | date, may be empty; only allowed when the status is `read` |
| rating | 1 to 5, may be empty; enforced by the database |
| comments | text |
| created_at, updated_at | |

**quotes**: id, book_id, text, page (optional), created_at

**ebook_files**: id, book_id (empty while in the inbox), path (relative, unique), size, modified_ns, sha256, embedded title / authors / ISBN, missing, ignored, created_at

A book counts as an owned ebook when a file is linked to it. One book can have several files (EPUB and PDF) and also be owned in print.

## 5. Metadata search

I tested the sources with real requests on 2026-12-28:

| Source | Key needed | Result | Role |
|---|---|---|---|
| Open Library | No | Worked for title and ISBN search, including a German edition with its cover | Main source |
| Deutsche Nationalbibliothek (DNB) | No | ISBN lookup worked; returned publisher, year and pages as XML | Second source for German books |
| Google Books | Yes, in practice | Without a key: HTTP 429, daily quota of 0 | Not used |

How it works:

- Input with a valid ISBN checksum triggers an ISBN lookup, anything else a text search.
- Sources are queried in parallel with a short timeout. If one fails, results from the others still appear, with a notice.
- Results are normalised to one format and merged by ISBN-13.
- Open Library groups editions under a "work" (the test book had 92). The match list shows the best edition of each work; the preview loads the others on request.
- Covers are downloaded once and stored locally, so the shelf also works offline.
- Language preference: the browser's language first, then English, then all others. It decides which edition is shown and the order of equally good matches.
- Results are cached briefly. Open Library documents 1 request per second, or 3 with contact details in the User-Agent. Contact details are only sent if you configure them.
- Metadata edited by hand is never overwritten automatically.

## 6. Ebook directory

- Mounted at `/ebooks`. The app only adds uploaded files; it never changes, moves, replaces or deletes existing ones.
- **Upload** on "Add book": stored under its own name in the ebook directory, then handled like any new file.
- Scanned recursively at startup, on a configurable interval and with "Scan now".
- Formats: EPUB (embedded metadata and cover), PDF (embedded metadata, often poor), MOBI / AZW3 (file name only).
- New files with an ISBN are added automatically if the online match has the same ISBN and a fitting title. This is tried once per file, so undoing it is respected.
- All other files go to the inbox. An embedded ISBN or title and author is used to prepare suggestions, but you confirm the match.
- Renamed or moved files are recognised by their hash and stay linked.
- Vanished files are marked as missing; the book, rating and notes stay. If the whole directory is unavailable or unexpectedly empty, the scan stops without changing anything.
- Downloads are served by file id, never by a path from the browser. Broken or oversized EPUBs are skipped with a logged reason.

## 7. Configuration

`.env`, with a committed `.env.example`:

```
EBOOK_DIR=/path/to/your/ebooks   # optional, default ./ebooks
POSTGRES_PASSWORD=change-me
APP_PORT=8000
SCAN_INTERVAL_MINUTES=60
METADATA_CONTACT=            # optional, sent to Open Library if set
```

Persistent volumes: one for the database, one for covers. A backup is a `pg_dump` plus the covers volume; the README will include backup and restore commands.

## 8. Project layout

```
booooks/
├── compose.yaml
├── Dockerfile
├── docker/manage-user   # login script
├── .env.example
├── requirements.txt
├── migrations/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── db.py
│   ├── models.py
│   ├── auth.py
│   ├── manage_user.py
│   ├── routes/        # shelf, books, add, inbox
│   ├── metadata/      # openlibrary, dnb, languages
│   ├── ebooks/        # scanner, epub, pdf
│   ├── templates/
│   └── static/        # app.css, app.js
└── tests/
```

## 9. Milestones

Each one ends with something usable.

1. **Foundation** (built): Compose setup, database, migrations, login, base layout.
   *Done when* `podman compose up` shows an empty shelf and data survives a restart.
2. **Books by hand** (built): create, edit and delete books; shelf grid; book page.
   *Done when* a manually entered book appears correctly on phone and desktop widths.
3. **Online search** (built): Open Library and DNB, match list, edition choice, local covers.
   *Done when* a book can be added by title, by author and by ISBN, and one source being down does not break the search.
4. **Reading data** (built): read switch and date, stars, comments, quotes.
   *Done when* all of them can be added, changed and removed.
5. **Ebooks** (built): scanner, inbox, linking, download.
   *Done when* new, renamed and removed files each behave as described in section 6.
6. **Finish** (built): shelf search, filters and sorting, dark mode, keyboard and accessibility check, README with backup steps. Google Books was left out, as it needs an API key and the other sources are enough.
7. **Android app (PWA)** (built, not yet tried on a phone): web app manifest, icons and service worker; offline reading of the shelf, book pages, notes and quotes; scanning a book's barcode with the camera to look up its ISBN.
   *Done when* the app can be installed on an Android phone, opens without a connection, and a scanned book leads to its search result.
   *Needs* HTTPS, provided by Traefik with your own domain (`compose.traefik.yaml`). Editing while offline is not included.

**Tests**: pytest for ISBN handling, result merging, EPUB parsing and the scanner. Metadata sources are tested against saved responses, so tests need no network.

## 10. Open questions

The plan works with the assumptions below; tell me if one is wrong.

1. **Where will it run?** Assumed: one machine at home, opened locally or through your own reverse proxy.
2. **Is one read date per book enough?** Assumed: yes. Tracking repeated reads would need a separate table, which is easiest to add before milestone 4.
