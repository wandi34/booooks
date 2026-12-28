"""Command line tool to manage login accounts."""

import argparse
import getpass
import sys

from sqlalchemy import delete, select

from app import auth
from app.db import SessionLocal
from app.models import User


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise ValueError("The passwords do not match.")
    return password


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="manage-user", description="Manage Booooks login accounts."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    set_parser = commands.add_parser("set", help="create a user or change their password")
    set_parser.add_argument("username")
    set_parser.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )
    commands.add_parser("list", help="list all users")
    delete_parser = commands.add_parser("delete", help="delete a user")
    delete_parser.add_argument("username")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.command == "set":
            try:
                password = read_password(args.password_stdin)
                created = auth.set_password(db, args.username, password)
            except ValueError as error:
                print(f"Error: {error}", file=sys.stderr)
                return 1
            name = auth.normalize_username(args.username)
            print(f"User '{name}' created." if created else f"Password of '{name}' changed.")
        elif args.command == "list":
            for name in db.scalars(select(User.username).order_by(User.username)):
                print(name)
        elif args.command == "delete":
            name = auth.normalize_username(args.username)
            deleted = db.execute(delete(User).where(User.username == name)).rowcount
            db.commit()
            if not deleted:
                print(f"Error: There is no user '{name}'.", file=sys.stderr)
                return 1
            print(f"User '{name}' deleted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
