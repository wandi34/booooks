![Booooks – a minimalist digital bookshelf](docs/banner.png)

# Booooks

A minimalist digital bookshelf. The full plan is in [PLAN.md](PLAN.md).

Find books online or enter them by hand, link your ebooks, and keep a reading status, dates, ratings, comments and quotes. A timeline shows when you finished which book. Works on phones and desktops, and can be installed as an app on Android.

## Start

You need Podman with `podman-compose`. Docker with the Compose plugin should work too: replace `podman` with `docker` in all commands.

1. Create your configuration:

   ```sh
   cp .env.example .env
   ```

   Open `.env` and set `POSTGRES_PASSWORD`, for example to the output of `openssl rand -hex 24`. This is only for the internal database; it is not your login. Changing it later in `.env` does not change it in an existing database.

2. Build and start:

   ```sh
   podman compose up -d --build
   ```

3. Create your login (see below), then open <http://localhost:8000>.

## Username and password

There is no default account. Logins are managed with the `manage-user` script inside the running `app` container.

**Create a user, or change a password:**

```sh
podman compose exec app manage-user set andi
```

The script asks for the password twice and does not show it. It needs at least 8 characters. Changing a password logs that user out on all devices.

**List users:**

```sh
podman compose exec app manage-user list
```

**Delete a user:**

```sh
podman compose exec app manage-user delete andi
```

**Without a prompt**, e.g. from another script (`-T` is required here):

```sh
podman compose exec -T app manage-user set andi --password-stdin < password.txt
```

Good to know:

- Usernames are not case-sensitive. Passwords are.
- All users share the same shelf.
- You stay logged in for 30 days.
- After 10 failed logins from one address, further attempts are blocked for up to 5 minutes. Restarting the app (`podman compose restart app`) lifts the block. With rootless Podman, all visitors count as one address, unless you use the Traefik setup below.

## Finding books online

**Add book** searches Open Library and the Deutsche Nationalbibliothek by title, author or ISBN. The first language set in your browser is preferred, then English, then all others.

Descriptions come from Open Library, where most are English. If the book or your browser is German, a German text from the Deutsche Nationalbibliothek is used when there is one. To get it for a book that is already on your shelf, use **Find details online** on its page.

Your search words are sent to both services. While you choose a book, your browser loads the cover previews directly from Open Library; covers of saved books are stored in the app. If you set `METADATA_CONTACT` in `.env`, it is sent to Open Library with every request, which allows more requests per second.

For a book you entered by hand, **Find details online** on its page fetches the cover and other details.

## Ebooks

Set `EBOOK_DIR` in `.env` to the absolute path of your ebooks, then run `podman compose down` and `podman compose up -d`. Without it, the `ebooks` directory of this project is used.

The app looks for EPUB, PDF, MOBI, AZW and AZW3 files, including in subdirectories: at start, every hour (`SCAN_INTERVAL_MINUTES`) and when you press **Scan now** in the **Inbox**. It never changes, replaces or deletes the files in it.

### Uploading

**Add book** also lets you upload an ebook of up to 500 MB. It is stored in your ebook directory. For this, the app needs permission to write there, which you give once:

```sh
chmod g+ws ebooks    # or the directory in EBOOK_DIR
```

Without it, everything except uploading works. With Docker, or Podman as root, also set `EBOOK_GROUP` in `.env` to the group of the directory (`stat -c %g ebooks`).

Uploaded files belong to a user of the container. You can still read, change, move and delete them.

### New files

If a new file contains an ISBN and the book found online has the same title, it is added to your shelf automatically. For this, the ISBN is sent to Open Library and the Deutsche Nationalbibliothek. If you unlink the file or delete the book afterwards, it is not added automatically again.

All other files wait in the inbox until you decide which book they belong to:

- **Find online** searches for the book and links the file to the match you choose.
- **Link to …** appears if a book on your shelf seems to fit.
- **More options** lets you choose any book on your shelf, add a book from the details stored in the file, or ignore the file.

The page of a book then offers the file for download. A book can have several files, for example an EPUB and a PDF.

Good to know:

- Renamed and moved files stay linked. If a file disappears, the book and your notes stay.
- If the whole directory is empty or unreadable, nothing is changed.
- Hidden files, symbolic links and names that are not valid UTF-8 are skipped.
- Choose a directory that only contains books. On systems with SELinux, its files are relabelled so the container may read them.
- The files must be readable for all users. If some are not: `chmod -R o+rX /path/to/your/ebooks`

## Access from other devices

By default the app is only reachable on the machine it runs on. To open it from your phone, set `APP_BIND=0.0.0.0` in `.env`, run `podman compose down` and `podman compose up -d`, and open `http://<address-of-the-machine>:8000`.

This uses plain HTTP, so only do it in a network you trust. For access from the internet, use your own domain with HTTPS:

## Your own domain with Traefik

This expects a running Traefik on the same machine that reads container labels, with a container network it shares with its apps and a certificate resolver.

1. Point your domain to the machine and set in `.env`:

   ```sh
   APP_DOMAIN=books.example.com
   TRAEFIK_NETWORK=traefik            # the network Traefik is in
   TRAEFIK_ENTRYPOINT=websecure       # its HTTPS entry point
   TRAEFIK_CERTRESOLVER=letsencrypt   # its certificate resolver
   ```

   Leave `APP_BIND` at `127.0.0.1`, so that the app can only be reached through Traefik.

2. Start with both files:

   ```sh
   podman compose down
   podman compose -f compose.yaml -f compose.traefik.yaml up -d
   ```

   Use this `up` command from now on, also after updates. All other commands stay the same.

Traefik ends uploads that take longer than 60 seconds by default. For large ebooks over a slow connection, raise `respondingTimeouts.readTimeout` of its HTTPS entry point.

Login then only works over HTTPS. The app is open to the internet, so choose a long password.

If Traefik runs on another machine, it cannot see the labels. Then set `APP_BIND` to an address Traefik can reach and `COOKIE_SECURE=true`, use `compose.yaml` alone, and add the route to the configuration of Traefik.

## Android app

The app has to be reachable over HTTPS. Open it in Chrome on your phone, log in, and choose **Install app** or **Add to Home screen** in the menu.

- **Offline:** the shelf, all books and your notes are stored on the phone and refreshed whenever you open the shelf. Searching, saving and downloading ebooks need a connection.
- **Barcode:** **Add book** offers **Scan barcode** for the ISBN on the back of a book. It needs a browser that can read barcodes, such as Chrome on Android; elsewhere the button does not appear.
- Logging out removes the stored books from the phone.

## Everyday commands

```sh
podman compose logs -f app      # show logs
podman compose down             # stop; your data is kept
```

Apply an update or a change in `.env`. The `down` matters, because `podman-compose` can otherwise keep running the old version:

```sh
podman compose build
podman compose down
podman compose up -d
```

`podman compose down -v` also **deletes the database and the covers**.

To start the app again after a reboot with rootless Podman, run this once:

```sh
systemctl --user enable podman-restart.service
loginctl enable-linger
```

This applies to all your containers that have a restart policy.

Back up the database and the covers:

```sh
podman compose exec -T db pg_dump -U booooks --clean --if-exists booooks > backup.sql
podman compose exec -T app tar -C /data/covers -cf - . > covers.tar
```

Restore it, replacing the current contents:

```sh
podman compose stop app
podman compose exec -T db psql -U booooks -v ON_ERROR_STOP=1 --single-transaction booooks < backup.sql
podman compose start app
podman compose exec -T app tar -C /data/covers -xf - < covers.tar
```

## Tests

The tests need Python 3.14 and an empty PostgreSQL database whose name ends in `_test`:

```sh
podman run --rm -d --name booooks-test -p 127.0.0.1:5433:5432 \
  -e POSTGRES_PASSWORD=test -e POSTGRES_DB=booooks_test docker.io/library/postgres:17-alpine

python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
PGHOST=127.0.0.1 PGPORT=5433 PGUSER=postgres PGPASSWORD=test PGDATABASE=booooks_test \
  .venv/bin/python -m pytest

podman stop booooks-test
```

## Releases

On GitHub, open **Actions**, choose **Release** and press **Run workflow**, or run `gh workflow run release.yaml`. This tests the app, publishes it as a container image at `ghcr.io/wandi34/booooks`, and creates a tag and a release with notes.

The version follows from the [conventional commits](https://www.conventionalcommits.org) since the last release. The most important commit decides, and the version goes up once per release:

| Commit | Example | Version |
|---|---|---|
| Breaking change: `!` before the colon, or a `BREAKING CHANGE:` footer | `feat!: replace the login` | 1.4.2 → 2.0.0 |
| `feat` | `feat: add a wish list` | 1.4.2 → 1.5.0 |
| `fix` and all others | `fix: sort umlauts` | 1.4.2 → 1.4.3 |

To see the next version without releasing: `python3 scripts/next_version.py`
