# Booooks

A minimalist digital bookshelf. The full plan is in [PLAN.md](PLAN.md).

**Current state:** books can be found online or entered by hand and have a read date, rating, comments and quotes (milestone 4). Ebooks come next.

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
- After 10 failed logins from one address, further attempts are blocked for up to 5 minutes. Restarting the app (`podman compose restart app`) lifts the block. With rootless Podman or behind a reverse proxy, all visitors count as one address.

## Finding books online

**Add book** searches Open Library and the Deutsche Nationalbibliothek by title, author or ISBN. The first language set in your browser is preferred, then English, then all others.

Your search words are sent to both services. While you choose a book, your browser loads the cover previews directly from Open Library; covers of saved books are stored in the app. If you set `METADATA_CONTACT` in `.env`, it is sent to Open Library with every request, which allows more requests per second.

For a book you entered by hand, **Find details online** on its page fetches the cover and other details.

## Ebook directory

Set `EBOOK_DIR` in `.env` to the absolute path of your ebooks. It is mounted read-only at `/ebooks`. **The app does not use it yet**; ebooks will appear on the shelf with milestone 5.

Apply the change and check that the app sees your files:

```sh
podman compose down
podman compose up -d
podman compose exec app ls -l /ebooks
```

- Choose a directory that only contains books. On systems with SELinux, its files are relabelled so the container may read them.
- The files must be readable for all users. If they are not: `chmod -R o+rX /path/to/your/ebooks`

## Access from other devices

By default the app is only reachable on the machine it runs on. To open it from your phone, set `APP_BIND=0.0.0.0` in `.env`, run `podman compose down` and `podman compose up -d`, and open `http://<address-of-the-machine>:8000`.

This uses plain HTTP, so only do it in a network you trust. For access from the internet, keep `APP_BIND=127.0.0.1`, put a reverse proxy with HTTPS in front, and set `COOKIE_SECURE=true`.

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
