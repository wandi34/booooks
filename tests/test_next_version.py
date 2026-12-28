import subprocess

import pytest

from scripts import next_version as release


@pytest.mark.parametrize(
    ("subjects", "expected"),
    [
        (["fix: a"], (1, 2, 4)),
        (["docs: a", "Without a type"], (1, 2, 4)),
        (["fix: a", "feat: b", "feat(shelf): c"], (1, 3, 0)),
        (["feat: a", "fix!: b"], (2, 0, 0)),
        (["refactor(api)!: a"], (2, 0, 0)),
        (["feature: a", "fix: feat: b"], (1, 2, 4)),
    ],
)
def test_most_important_commit_decides(subjects, expected):
    commits = [("abc", subject, "") for subject in subjects]
    assert release.next_version((1, 2, 3), commits) == expected


@pytest.mark.parametrize(
    ("body", "breaking"),
    [
        ("Text\n\nBREAKING CHANGE: new format", True),
        ("BREAKING-CHANGE: new format", True),
        ("This is not a BREAKING CHANGE: really", False),
    ],
)
def test_breaking_footer(body, breaking):
    assert (release.section("fix: a", body) == "Breaking changes") == breaking


def test_notes():
    commits = [("a1", "fix(inbox): b", ""), ("a2", "feat: a", ""), ("a3", "Hello", "")]
    assert release.notes(commits) == (
        "## Features\n\n- a (a2)\n\n## Fixes\n\n- **inbox:** b (a1)\n\n"
        "## Other changes\n\n- Hello (a3)\n"
    )


def test_repository(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)

    def git(*arguments):
        identity = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
        unsigned = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        subprocess.run(["git", *identity, *unsigned, *arguments], check=True, capture_output=True)

    def version():
        monkeypatch.setattr("sys.argv", ["next_version.py", "notes.md"])
        release.main()
        return capsys.readouterr().out.strip()

    git("init")
    git("commit", "--allow-empty", "-m", "feat: first")
    assert version() == "0.1.0"
    # 0.10.0 is newer than 0.9.0, and other tags do not count.
    for tag in ("v0.9.0", "v0.10.0", "v1", "test"):
        git("tag", tag)
    with pytest.raises(SystemExit, match="nothing new"):
        version()
    git("commit", "--allow-empty", "-m", "fix: second", "-m", "With a body")
    assert version() == "0.10.1"
    assert "first" not in (tmp_path / "notes.md").read_text()
    git("commit", "--allow-empty", "-m", "feat: third", "-m", "BREAKING CHANGE: x")
    assert version() == "1.0.0"
