"""Checks that nothing private is about to be published. Run it before every push.

    .venv/bin/python tools/check_public.py

It looks at every file git would include, plus the page's data. It never prints what it
finds, only where. Words to keep out go in private/never-publish.txt, one per line.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from steam import KeyRejected, load_key

WEBHOOK = re.compile(r"discord(?:app)?\.com/api/webhooks/\d+")
STEAM_ID = re.compile(r"7656119\d{10}")
HAS_STEAM_IDS = ("data/", "config/players.json")  # the only places they belong


def git(root, *command):
    done = subprocess.run(["git", *command], cwd=root, capture_output=True, text=True)
    return done.stdout.split("\n") if done.returncode == 0 else []


def problems(root, key, words):
    """Return a list of plain sentences, one for each problem."""
    found = []
    files = {f for f in git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")[0].split("\0") if f}
    page_data = {f"site/{path.name}" for path in (root / "site").glob("data*.json")}
    files = sorted(f for f in files | page_data if (root / f).is_file())
    patterns = [re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE) for word in words]

    for name in files:
        if name.startswith("private/") or Path(name).name.startswith(".env"):
            found.append(f"{name} must never be published")
        text = (root / name).read_bytes().decode("utf-8", "ignore")
        if key and key in text:
            found.append(f"{name} contains the Steam key")
        if WEBHOOK.search(text):
            found.append(f"{name} contains a Discord webhook")
        ids = {i for i in STEAM_ID.findall(text) if not i.endswith("000000000")}  # made-up ones
        if ids and not name.startswith(HAS_STEAM_IDS):
            found.append(f"{name} contains a Steam ID")
        # Game text in data/ can hold any name by chance, so words are only checked elsewhere.
        if not name.startswith(("data/", "site/data")):
            for number, pattern in enumerate(patterns, 1):
                if pattern.search(text):
                    found.append(f"{name} contains line {number} of private/never-publish.txt")

    # Data about someone who isn't in the league must not be published either.
    players_file = root / "config/players.json"
    players = json.loads(players_file.read_text()) if players_file.exists() else []
    allowed = {player["steam_id"] for player in players}
    for path in sorted((root / "data").glob("*")):
        strangers = set(STEAM_ID.findall(path.read_text())) - allowed
        if strangers:
            found.append(f"data/{path.name} has {len(strangers)} player(s) who aren't in config/players.json")

    for line in git(root, "log", "--format=%ae%n%ce"):
        if line and not line.endswith(("@users.noreply.github.com", "noreply@github.com")):
            found.append("a commit uses an email that isn't a GitHub no-reply address")
            break
    messages = "\n".join(git(root, "log", "--format=%B"))
    if any(pattern.search(messages) for pattern in patterns):
        found.append("a commit message contains a word from private/never-publish.txt")
    return found


def main():
    try:
        key = load_key()
    except KeyRejected:
        sys.exit("The Steam key is missing, so this can't check for it.")
    words_file = ROOT / "private" / "never-publish.txt"
    lines = words_file.read_text().splitlines() if words_file.exists() else []
    found = problems(ROOT, key, [line.strip() for line in lines if line.strip()])
    if found:
        sys.exit("Do not publish yet:\n- " + "\n- ".join(found))
    print("Nothing private found.")


if __name__ == "__main__":
    main()
