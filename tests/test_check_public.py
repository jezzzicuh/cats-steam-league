"""Tests for the check that runs before anything is published."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from check_public import problems

ANN, BOB = "7656119" + "0000000011", "7656119" + "0000000022"  # split, so the check ignores this file


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for folder in ("config", "data", "site", "private"):
        (tmp_path / folder).mkdir()
    (tmp_path / ".gitignore").write_text("private/\n.env\nsite/data*.json\n")
    (tmp_path / "config/players.json").write_text(json.dumps([{"steam_id": ANN, "name": "Ann"}]))
    (tmp_path / "data/unlocks.jsonl").write_text(json.dumps({"player": ANN}) + "\n")
    (tmp_path / "private/notes.md").write_text("Realname SECRETKEY")
    return tmp_path


def check(repo):
    return problems(repo, "SECRETKEY", ["Realname"])


def test_a_clean_repo_passes(repo):
    assert check(repo) == []


@pytest.mark.parametrize("name, text, expected", [
    ("docs.md", "key=SECRETKEY", "docs.md contains the Steam key"),
    ("site/data.json", "SECRETKEY", "site/data.json contains the Steam key"),
    ("docs.md", "https://discord.com/api/" + "webhooks/123/abc", "docs.md contains a Discord webhook"),
    ("site/data-2026.json", ANN, "site/data-2026.json contains a Steam ID"),
    ("site/data.json", ANN, "site/data.json contains a Steam ID"),
    ("docs.md", "ask realname", "docs.md contains line 1 of private/never-publish.txt"),
    (".env.backup", "x", ".env.backup must never be published"),
    ("data/state.json", BOB, "data/state.json has 1 player(s) who aren't in config/players.json"),
])
def test_problems_are_found_without_repeating_them(repo, name, text, expected):
    (repo / name).write_text(text)
    assert check(repo) == [expected]


def test_private_files_are_caught_even_if_forced_in(repo):
    subprocess.run(["git", "add", "-f", "private/notes.md"], cwd=repo, check=True)
    assert "private/notes.md must never be published" in check(repo)


def test_personal_email_and_message_are_caught(repo):
    subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=me@example.com", "commit", "-q",
                    "--allow-empty", "-m", "Hi Realname"], cwd=repo, check=True)
    assert len(check(repo)) == 2
