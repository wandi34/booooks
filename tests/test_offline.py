import json
import re

from app.templating import STATIC_DIR


def test_files_for_installing_are_public(client):
    worker = client.get("/sw.js")
    assert worker.headers["content-type"].startswith("text/javascript")
    version = re.match(r'const VERSION = "(\w+)";', worker.text)[1]
    assert f"/static/app.css?v={version}" in client.get("/login").text
    manifest = json.loads((STATIC_DIR / "manifest.webmanifest").read_text())
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"
    assert client.get("/static/offline.html").status_code == 200


def test_sync_lists_pages_that_exist(logged_in):
    url = logged_in.post("/books/new", data={"title": "Momo"}).headers["location"]
    pages = logged_in.get("/sync").json()["pages"]
    assert url in pages and "/authors" in pages and "/?show=want" in pages
    for page in pages:
        assert logged_in.get(page).status_code == 200


def test_sync_versions_follow_the_content(logged_in):
    first = logged_in.post("/books/new", data={"title": "One"}).headers["location"]
    second = logged_in.post("/books/new", data={"title": "Two"}).headers["location"]

    def pages():
        return logged_in.get("/sync").json()["pages"]

    before = pages()
    assert pages() == before
    logged_in.post(first + "/quotes", data={"text": "A quote"})
    after = pages()
    assert after[first] != before[first] and after["/"] != before["/"]
    assert after[second] == before[second]
    logged_in.post(second + "/reading", data={"status": "want"})
    assert pages()[second] != after[second]
