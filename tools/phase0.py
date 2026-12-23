"""Phase 0: check how Steam's Web API really behaves. Throwaway code, reads only.

Save your key first (hidden input, stored in .env):
    .venv/bin/python tools/phase0.py --set-key

Then run the test:
    .venv/bin/python tools/phase0.py --profile https://steamcommunity.com/id/you \
        --games "Portal 2" "Hades" 620

Games can be a name, a store link or an app ID. A borrowed game usually needs its
store link, because it may not be in your library list.

Add --private-profile <link> to see what a private profile looks like.
"""

import argparse
import getpass
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
RESULTS_FILE = ROOT / "private" / "phase0-results.json"

API = "https://api.steampowered.com"
PACIFIC = ZoneInfo("America/Los_Angeles")
YEAR_START = datetime(2026, 1, 1, tzinfo=PACIFIC).timestamp()
YEAR_END = datetime(2027, 1, 1, tzinfo=PACIFIC).timestamp()


class SteamError(Exception):
    """A failed call. The message never contains the URL, because the URL has the key."""


class Steam:
    """Makes the API calls, waits politely between them, and counts them."""

    def __init__(self, key, delay):
        self.key = key
        self.delay = delay
        self.calls = 0
        self.session = requests.Session()

    def get(self, path, needs_key=True, **params):
        """Return (HTTP status, decoded JSON). JSON is None if the reply wasn't JSON."""
        if needs_key:
            params["key"] = self.key

        for attempt in range(4):
            time.sleep(self.delay)
            self.calls += 1
            problem = None
            try:
                reply = self.session.get(f"{API}/{path}/", params=params, timeout=30)
            except requests.RequestException as error:
                # Keep only the error's type: its text can include the full URL.
                problem = type(error).__name__

            if problem is None:
                if reply.status_code != 429 and reply.status_code < 500:
                    try:
                        return reply.status_code, reply.json()
                    except ValueError:
                        return reply.status_code, None
                problem = f"HTTP {reply.status_code}"

            if attempt < 3:
                time.sleep(2 ** (attempt + 1))  # 2, 4, then 8 seconds

        raise SteamError(f"{path} failed after 4 tries: {problem}")


# --- The key ---------------------------------------------------------------


def save_key():
    key = getpass.getpass("Paste your Steam API key (it stays hidden), then Enter: ").strip()
    if not re.fullmatch(r"[0-9A-Fa-f]{32}", key):
        sys.exit("That doesn't look like a Steam key (32 letters and numbers). Nothing saved.")
    # Create the file readable by this user only.
    ENV_FILE.unlink(missing_ok=True)
    handle = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w") as file:
        file.write(f"STEAM_API_KEY={key}\n")
    print("Saved to .env, which git ignores.")


def load_key():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "STEAM_API_KEY" and value.strip():
                return value.strip().strip("\"'")
    sys.exit("No key yet. Run: .venv/bin/python tools/phase0.py --set-key")


# --- Small helpers ---------------------------------------------------------


def heading(text):
    print(f"\n=== {text} ===")


def pacific(timestamp):
    return datetime.fromtimestamp(timestamp, PACIFIC).strftime("%Y-%m-%d %H:%M %Z")


def resolve_profile(steam, text):
    """Turn a profile link, custom name or SteamID64 into a SteamID64."""
    text = text.strip().rstrip("/")
    match = re.search(r"steamcommunity\.com/(?:id|profiles)/([^/?#]+)", text)
    name = match.group(1) if match else text
    if re.fullmatch(r"7656\d{13}", name):
        return name
    status, body = steam.get("ISteamUser/ResolveVanityURL/v1", vanityurl=name)
    if status in (401, 403):
        sys.exit(f"Steam rejected the API key (HTTP {status}). Run --set-key again.")
    steam_id = ((body or {}).get("response") or {}).get("steamid")
    if not steam_id:
        sys.exit(f"Steam found no profile for: {name}")
    return steam_id


def owned_games(steam, steam_id, free, skip_unvetted):
    """Return {app ID: game}, or None if Steam sent no list (a private profile does this)."""
    status, body = steam.get(
        "IPlayerService/GetOwnedGames/v1",
        steamid=steam_id,
        include_appinfo=1,
        include_played_free_games=int(free),
        skip_unvetted_apps="true" if skip_unvetted else "false",
    )
    if status != 200 or not body:
        raise SteamError(f"GetOwnedGames returned HTTP {status}")
    response = body.get("response") or {}
    if "games" not in response:
        return None
    return {game["appid"]: game for game in response["games"]}


def achievements(steam, steam_id, app_id):
    return steam.get(
        "ISteamUserStats/GetPlayerAchievements/v1", steamid=steam_id, appid=app_id, l="english"
    )


def achievement_list(status, body):
    """Return the list of achievements, or None if the reply has none."""
    if status != 200 or not body:
        return None
    return (body.get("playerstats") or {}).get("achievements") or None


def find_game(text, known):
    """Turn a store link, app ID or part of a name into an app ID."""
    match = re.search(r"/app/(\d+)", text) or re.fullmatch(r"(\d+)", text.strip())
    if match:
        return int(match.group(1))
    wanted = text.strip().lower()
    names = {app_id: game.get("name", "").lower() for app_id, game in known.items()}
    exact = [app_id for app_id, name in names.items() if name == wanted]
    partial = [app_id for app_id, name in names.items() if wanted in name]
    matches = exact or partial
    if len(matches) == 1:
        return matches[0]
    if matches:
        print(f"'{text}' matches several games. Use an app ID:")
        for app_id in matches[:10]:
            print(f"  {app_id}  {known[app_id].get('name')}")
    else:
        print(f"'{text}' isn't in your library list. Try its store link.")
    return None


def show_games(label, app_ids, games):
    print(f"{label}: {len(app_ids)}")
    for app_id in sorted(app_ids, key=lambda a: -games[a].get("playtime_forever", 0))[:15]:
        game = games[app_id]
        hours = game.get("playtime_forever", 0) / 60
        print(f"  {app_id:>8}  {game.get('name', '?')}  ({hours:.1f} h)")
    if len(app_ids) > 15:
        print(f"  ...and {len(app_ids) - 15} more")


# --- The tests -------------------------------------------------------------


def run(args):
    steam = Steam(load_key(), args.delay)
    results = {}

    heading("Profile")
    steam_id = resolve_profile(steam, args.profile)
    status, body = steam.get("ISteamUser/GetPlayerSummaries/v2", steamids=steam_id)
    if status in (401, 403):
        sys.exit(f"Steam rejected the API key (HTTP {status}). Run --set-key again.")
    players = ((body or {}).get("response") or {}).get("players") or []
    if not players:
        sys.exit("Steam returned no profile for that ID.")
    visible = players[0].get("communityvisibilitystate")
    print(f"Found: {players[0].get('personaname')}")
    print(f"Profile visibility: {visible} (3 means public)")

    # Questions 2 and 3: free games, and the "Profile Features Limited" filter.
    normal = owned_games(steam, steam_id, free=True, skip_unvetted=True)
    if normal is None:
        sys.exit("Steam sent no game list. Set 'Game details' to Public and try again.")

    # Your own key can list your games even when "Game details" is private, so a game
    # list proves nothing. Check that achievements are readable before scanning.
    for app_id in sorted(normal, key=lambda a: -normal[a].get("playtime_forever", 0))[:5]:
        status, body = achievements(steam, steam_id, app_id)
        error = ((body or {}).get("playerstats") or {}).get("error", "")
        if status == 403:
            sys.exit(f"Steam won't share achievements (HTTP 403: {error}).\n"
                     "Set 'Game details' to Public in Steam's privacy settings, then try again.")
    print("Achievements are readable.")

    no_free = owned_games(steam, steam_id, free=False, skip_unvetted=True) or {}
    everything = owned_games(steam, steam_id, free=True, skip_unvetted=False) or {}

    heading("Question 2: free-to-play games")
    free_only = set(normal) - set(no_free)
    show_games("Games that appear only when free games are included", free_only, normal)

    heading("Question 3: the junk-game filter")
    filtered = set(everything) - set(normal)
    show_games("Games that skip_unvetted_apps removes", filtered, everything)
    print("Check a few store pages: do they say 'Profile Features Limited'?")

    heading("Question 4: borrowed (Steam Family) games")
    status, body = steam.get("IPlayerService/GetRecentlyPlayedGames/v1", steamid=steam_id, count=0)
    recent = {g["appid"]: g for g in ((body or {}).get("response") or {}).get("games") or []}
    print(f"Recently played: {len(recent)} games")
    not_owned = set(recent) - set(everything)
    show_games("Recently played but not in the owned list", not_owned, recent)
    if not not_owned:
        print("Only means something if you played a borrowed game in the last two weeks.")

    # Question 1: details to compare with the Steam app by eye.
    heading("Question 1: known games (compare these with Steam)")
    known = {**everything, **recent}
    checked = []
    for text in args.games:
        app_id = find_game(text, known)
        if app_id is None:
            continue
        status, body = achievements(steam, steam_id, app_id)
        items = achievement_list(status, body)
        name = known.get(app_id, {}).get("name") or f"App {app_id}"
        where = "owned list" if app_id in everything else "recent list only"
        if app_id not in known:
            where = "NOT in the owned or recent lists"
        print(f"\n{name} ({app_id}), {where}")
        if items is None:
            print(f"  No achievements returned. HTTP {status}: {json.dumps(body)[:300]}")
            continue
        done = [a for a in items if a.get("achieved")]
        print(f"  {len(done)} of {len(items)} unlocked. Most recent:")
        for item in sorted(done, key=lambda a: -a.get("unlocktime", 0))[:5]:
            print(f"    {pacific(item.get('unlocktime', 0))}  {item.get('name') or item['apiname']}")
        checked.append({"app_id": app_id, "name": name, "unlocked": len(done), "total": len(items)})

    if args.private_profile:
        heading("Question 5: a private profile")
        private_id = resolve_profile(steam, args.private_profile)
        for path, params in [
            ("IPlayerService/GetOwnedGames/v1", {"steamid": private_id}),
            ("ISteamUserStats/GetPlayerAchievements/v1", {"steamid": private_id, "appid": 620}),
        ]:
            status, body = steam.get(path, **params)
            print(f"{path}\n  HTTP {status}: {json.dumps(body)[:300]}")

    results.update(
        steam_id=steam_id,
        owned=len(normal),
        free_only=sorted(free_only),
        filtered_as_unvetted=sorted(filtered),
        recent_not_owned=sorted(not_owned),
        known_games=checked,
    )
    if args.skip_scan:
        print("\nSkipped the full scan.")
    else:
        results["scan"] = full_scan(steam, steam_id, known, filtered)

    RESULTS_FILE.parent.mkdir(exist_ok=True)
    RESULTS_FILE.write_text(json.dumps(results, indent=2))
    print(f"\nTotal API calls: {steam.calls}")
    print(f"Details saved to {RESULTS_FILE.relative_to(ROOT)}, which git ignores.")


def full_scan(steam, steam_id, games, filtered):
    """Questions 5 and 6: scan every played game, time it, and preview 2026."""
    heading("Question 6: full scan of played games")
    played = [a for a, g in games.items() if g.get("playtime_forever", 0) > 0]
    print(f"Scanning {len(played)} games...")
    started = time.monotonic()
    first_call = steam.calls
    empty_replies = {}  # each distinct "no achievements" reply, with one example
    empty_count = 0
    failed = []
    no_time = 0  # unlocked, but Steam gives no date
    rarity_missing = 0
    unlocks = []
    completions = []

    for number, app_id in enumerate(played, 1):
        if number % 25 == 0:
            print(f"  {number} of {len(played)}")
        name = games[app_id].get("name", "?")
        try:
            status, body = achievements(steam, steam_id, app_id)
        except SteamError as error:
            failed.append({"app_id": app_id, "error": str(error)})
            continue
        items = achievement_list(status, body)
        if items is None:
            empty_count += 1
            stats = dict((body or {}).get("playerstats") or {})
            for personal in ("steamID", "gameName"):
                stats.pop(personal, None)
            shape = f"HTTP {status}: {json.dumps(stats)[:200]}"
            empty_replies.setdefault(shape, name)
            continue

        done = [a for a in items if a.get("achieved")]
        no_time += sum(1 for a in done if not a.get("unlocktime"))
        this_year = [a for a in done if YEAR_START <= a.get("unlocktime", 0) < YEAR_END]
        if not this_year:
            continue

        # Rarity needs no key. Steam sends the percentages as text, so convert them.
        rarity = {}
        try:
            _, reply = steam.get(
                "ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2",
                needs_key=False,
                gameid=app_id,
            )
            listed = ((reply or {}).get("achievementpercentages") or {}).get("achievements") or []
            rarity = {a["name"]: float(a["percent"]) for a in listed}
        except SteamError as error:
            failed.append({"app_id": app_id, "error": str(error)})

        for item in this_year:
            percent = rarity.get(item["apiname"])
            rarity_missing += percent is None
            unlocks.append(
                {
                    "app_id": app_id,
                    "game": name,
                    "achievement": item["apiname"],
                    "time": item["unlocktime"],
                    "percent": percent,
                    "unvetted": app_id in filtered,
                }
            )
        if len(done) == len(items):
            completions.append({"app_id": app_id, "game": name, "achievements": len(items)})

    seconds = time.monotonic() - started
    print(f"Took {seconds:.0f} seconds and {steam.calls - first_call} calls. Failures: {len(failed)}")
    for failure in failed[:5]:
        print(f"  {failure['app_id']}: {failure['error']}")

    heading("Question 5: games with no achievements")
    print(f"{empty_count} games. The different replies Steam sent:")
    for shape, example in empty_replies.items():
        print(f"  {shape}\n    example: {example}")

    heading("Preview of 2026")
    per_game = {}
    for unlock in unlocks:
        per_game[unlock["game"]] = per_game.get(unlock["game"], 0) + 1
    print(f"{len(unlocks)} unlocks in {len(per_game)} games, {len(completions)} finished")
    for game, count in sorted(per_game.items(), key=lambda pair: -pair[1])[:10]:
        print(f"  {count:>4}  {game}")
    print(f"Unlocks with no rarity: {rarity_missing}. Unlocked but undated, any year: {no_time}")

    return {
        "played_games": len(played),
        "seconds": round(seconds),
        "failed": failed,
        "no_achievements": empty_count,
        "empty_replies": empty_replies,
        "undated": no_time,
        "unlocks_2026": unlocks,
        "completions_2026": completions,
    }


def main():
    parser = argparse.ArgumentParser(description="Phase 0: test the Steam Web API.")
    parser.add_argument("--set-key", action="store_true", help="save your API key to .env")
    parser.add_argument("--profile", help="your Steam profile link")
    parser.add_argument("--games", nargs="*", default=[], help="games you know well")
    parser.add_argument("--private-profile", help="link to a private profile, to see its reply")
    parser.add_argument("--delay", type=float, default=0.1, help="seconds between calls")
    parser.add_argument("--skip-scan", action="store_true", help="leave out the full scan")
    args = parser.parse_args()

    if args.set_key:
        save_key()
    elif args.profile:
        try:
            run(args)
        except SteamError as error:
            sys.exit(f"Stopped: {error}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
