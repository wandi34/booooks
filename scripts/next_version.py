"""Works out the next version from the conventional commits since the last release.

A breaking change raises the first number, "feat" the second, everything else the third.
Prints the version and writes the release notes to the file given as an argument, if any.
"""

import re
import subprocess
import sys
from pathlib import Path

TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
HEADER = re.compile(r"(?P<type>\w+)(?:\((?P<scope>[^)]*)\))?(?P<breaking>!)?: +(?P<text>.+)")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
SECTIONS = ("Breaking changes", "Features", "Fixes", "Other changes")

Version = tuple[int, int, int]
Commit = tuple[str, str, str]  # short hash, subject, body


def section(subject: str, body: str) -> str:
    header = HEADER.fullmatch(subject)
    if (header and header["breaking"]) or BREAKING_FOOTER.search(body):
        return "Breaking changes"
    kind = header["type"].lower() if header else ""
    return {"feat": "Features", "fix": "Fixes"}.get(kind, "Other changes")


def next_version(last: Version, commits: list[Commit]) -> Version:
    """All commits together raise the version once, by the most important one."""
    major, minor, patch = last
    found = {section(subject, body) for _, subject, body in commits}
    if "Breaking changes" in found:
        return major + 1, 0, 0
    if "Features" in found:
        return major, minor + 1, 0
    return major, minor, patch + 1


def notes(commits: list[Commit]) -> str:
    parts = []
    for title in SECTIONS:
        lines = []
        for commit, subject, body in commits:
            if section(subject, body) == title:
                header = HEADER.fullmatch(subject)
                scope = f"**{header['scope']}:** " if header and header["scope"] else ""
                lines.append(f"- {scope}{header['text'] if header else subject} ({commit})")
        if lines:
            parts.append(f"## {title}\n\n" + "\n".join(lines) + "\n")
    return "\n".join(parts)


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True).stdout


def last_version() -> Version | None:
    tags = (TAG.fullmatch(tag) for tag in git("tag", "--merged", "HEAD").split())
    return max((tuple(map(int, tag.groups())) for tag in tags if tag), default=None)


def commits_since(version: Version | None) -> list[Commit]:
    span = "v{}.{}.{}..HEAD".format(*version) if version else "HEAD"
    log = git("log", "--no-merges", "--format=%h%x00%s%x00%b%x1e", span)
    return [tuple(entry.strip("\n").split("\0")) for entry in log.split("\x1e") if entry.strip()]


def main() -> None:
    last = last_version()
    commits = commits_since(last)
    if not commits:
        sys.exit("There is nothing new since the last release.")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(notes(commits), encoding="utf-8")
    print("{}.{}.{}".format(*next_version(last or (0, 0, 0), commits)))


if __name__ == "__main__":
    main()
