"""Collects achievements from Steam into data/. It only records facts: score.py does the scoring.

    .venv/bin/python src/collect.py          scan games played since the last run
    .venv/bin/python src/collect.py --full   scan every played game

Files in data/:
    unlocks.jsonl     one line per unlock. Only ever added to.
    milestones.jsonl  one line per 25/50/75/100% reached, any year. Only ever added to.
    rarity.jsonl      one line per season and achievement, frozen. Only ever added to.
    games.json        game names
    progress.json     each player's lifetime progress in every game scanned, for the badges
    state.json        last-seen playtimes and each player's status
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from steam import KeyRejected, NotPublic, Steam, SteamError, load_key

ROOT = Path(__file__).resolve().parent.parent
WORKERS = 6  # games scanned at the same time
DAY = 24 * 60 * 60


# --- Reading and writing files ---------------------------------------------


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, value):
    """Write to a temporary file first, so a crash can't leave half a file behind."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    temporary.replace(path)


def read_lines(path):
    if not path.exists():
        return []
    # Split on "\n" only: splitlines() also breaks on odd characters inside game text.
    return [json.loads(line) for line in path.read_text().split("\n") if line]


def add_lines(path, rows):
    if rows:
        with path.open("a") as file:
            file.write("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


# --- Seasons ---------------------------------------------------------------


def season_ranges(league):
    """Return {season: (first second, first second after it ends)}."""
    zone = ZoneInfo(league["timezone"])
    ranges = {}
    for name, dates in league["seasons"].items():
        start = datetime.fromisoformat(dates["start"]).replace(tzinfo=zone)
        end = datetime.fromisoformat(dates["end"]).replace(tzinfo=zone) + timedelta(days=1)
        ranges[name] = (start.timestamp(), end.timestamp())
    return ranges


def season_of(timestamp, ranges):
    for name, (start, end) in ranges.items():
        if start <= timestamp < end:
            return name
    return None


# --- Milestones ------------------------------------------------------------


def milestones_reached(achievements, percents):
    """Return [(percent, time reached)] for one game.

    Undated unlocks have time 0, so they sort first and count as long ago.
    """
    times = sorted(a.get("unlocktime", 0) for a in achievements if a.get("achieved"))
    total = len(achievements)
    reached = []
    for percent in percents:
        needed = -(-total * percent // 100)  # whole-number division, rounded up
        if total and len(times) >= needed:
            reached.append((percent, times[needed - 1]))
    return reached


def lifetime_progress(achievements):
    """Return the lifetime unlocked count, the total, and when the first unlock ever happened.

    An undated unlock makes the first one 0, meaning "long ago", because it can't be ruled out.
    """
    times = [a.get("unlocktime", 0) for a in achievements if a.get("achieved")]
    return {"unlocked": len(times), "total": len(achievements), "first": min(times, default=None)}


# --- The collector ---------------------------------------------------------


class Collector:
    def __init__(self, steam, league, data_dir, now=None):
        self.steam = steam
        self.league = league
        self.data = Path(data_dir)
        self.data.mkdir(exist_ok=True)
        self.now = int(now or time.time())
        self.ranges = season_ranges(league)
        self.state = read_json(self.data / "state.json", {"players": {}})
        self.names = read_json(self.data / "games.json", {})
        self.progress = read_json(self.data / "progress.json", {})
        self.unlocks = read_lines(self.data / "unlocks.jsonl")
        # What is already recorded, so nothing is ever written twice.
        self.seen_unlocks = {(u["player"], u["app_id"], u["achievement"]) for u in self.unlocks}
        self.seen_milestones = {
            (m["player"], m["app_id"], m["percent"])
            for m in read_lines(self.data / "milestones.jsonl")
        }

    def save_state(self):
        write_json(self.data / "games.json", self.names)
        write_json(self.data / "progress.json", self.progress)
        write_json(self.data / "state.json", self.state)

    def run(self, players, full=False):
        """Collect every player. One player's failure doesn't stop the others."""
        for player in players:
            info = self.state["players"].setdefault(player["steam_id"], {"games": {}})
            try:
                message = self.collect_player(player["steam_id"], info, full)
            except KeyRejected:
                raise  # nobody else would work either
            except NotPublic as error:
                info["status"], info["problem"] = "not updating", str(error)
                message = f"NOT UPDATING: {error}"
            except Exception as error:
                # SteamError text is safe to show. For anything else, show only its type.
                text = str(error) if isinstance(error, SteamError) else type(error).__name__
                info["status"], info["problem"] = "not updating", text
                message = f"NOT UPDATING: {text}"
            self.save_state()
            print(f"{player['name']}: {message}", flush=True)

        self.collect_rarity()
        self.state["last_run"] = self.now
        self.save_state()

    def collect_player(self, steam_id, info, full):
        games = self.games_played(steam_id)
        # With playtime hidden, nothing says which games changed, so scan the whole library
        # every time. Only games with an unlock are written down, because the library also
        # holds games that were never played, and those are nobody's business.
        hidden = bool(games) and not any(game.get("playtime_forever") for game in games.values())

        # A full scan once a week catches offline play that reached Steam late.
        due = self.now - info.get("last_full_scan", 0) >= (
            self.league["full_scan_every_days"] * DAY - DAY // 2
        )
        # Someone with no progress recorded yet needs every game looked at once.
        full = full or due or hidden or steam_id not in self.progress
        saved = info["games"]
        to_scan = [
            app_id
            for app_id, game in games.items()
            if full or saved.get(str(app_id)) != game["playtime_forever"]
        ]

        # Scan one at a time until a game shows whether achievements are readable, so a
        # private profile costs a few calls and not hundreds. Then do the rest together.
        results = {}
        waiting = sorted(to_scan, key=lambda a: -games[a]["playtime_forever"])
        while waiting and not any(results.values()):
            app_id = waiting.pop(0)
            results[app_id] = self.scan(steam_id, app_id)
            if isinstance(results[app_id], NotPublic):
                raise results[app_id]
            if isinstance(results[app_id], SteamError):
                break
        with ThreadPoolExecutor(WORKERS) as pool:
            replies = pool.map(lambda app_id: self.scan(steam_id, app_id), waiting)
            results.update(zip(waiting, replies))

        new_unlocks, new_milestones, failed = [], [], []
        for app_id, result in results.items():
            if isinstance(result, SteamError):
                failed.append(app_id)
                saved.pop(str(app_id), None)  # forget the playtime, so it's tried again
                continue
            if hidden and not any(item.get("achieved") for item in result):
                continue
            if games[app_id].get("name"):
                self.names[str(app_id)] = games[app_id]["name"]
            self.record(steam_id, app_id, result, new_unlocks, new_milestones)
            if result:
                self.progress.setdefault(steam_id, {})[str(app_id)] = lifetime_progress(result)
            if not hidden:
                saved[str(app_id)] = games[app_id]["playtime_forever"]

        # Save the facts before the playtimes. If this stops halfway, the next run
        # scans the same games again, and duplicates are skipped.
        new_unlocks.sort(key=lambda row: row["time"])
        new_milestones.sort(key=lambda row: row["time"])
        add_lines(self.data / "unlocks.jsonl", new_unlocks)
        add_lines(self.data / "milestones.jsonl", new_milestones)
        self.unlocks += new_unlocks

        self.progress.setdefault(steam_id, {})
        if results and len(failed) == len(results):
            raise SteamError(f"all {len(failed)} scans failed")
        info["status"], info["problem"] = "ok", None
        info["last_success"] = self.now
        info["failed_games"] = failed
        if full:
            info["last_full_scan"] = self.now
        return (
            f"scanned {len(results)} of {len(games)} games, {len(new_unlocks)} new unlocks, "
            f"{len(new_milestones)} new milestones, {len(failed)} failed"
        )

    def games_played(self, steam_id):
        """Return {app ID: game} for played games, without the ones Steam calls limited.

        If the player hides their playtime, that's every game they own.
        """
        owned = self.steam.owned_games(steam_id)
        everything = self.steam.owned_games(steam_id, skip_junk=False)
        recent = self.steam.recent_games(steam_id)
        # Recently played but not owned at all: probably borrowed through Steam Family.
        borrowed = {a: game for a, game in recent.items() if a not in everything}
        played = {
            app_id: game
            for app_id, game in {**owned, **borrowed}.items()
            if game.get("playtime_forever", 0) > 0
        }
        return played or owned

    def scan(self, steam_id, app_id):
        """Return the achievements, or the error, so one bad game can't stop the rest."""
        try:
            return self.steam.achievements(steam_id, app_id)
        except SteamError as error:
            return error

    def record(self, steam_id, app_id, achievements, new_unlocks, new_milestones):
        """Add whatever isn't recorded yet to the two lists."""
        for item in achievements:
            when = item.get("unlocktime", 0)
            key = (steam_id, app_id, item["apiname"])
            if not item.get("achieved") or not season_of(when, self.ranges):
                continue  # locked, undated, or outside every season
            if key in self.seen_unlocks:
                continue
            self.seen_unlocks.add(key)
            new_unlocks.append(
                {
                    "player": steam_id,
                    "app_id": app_id,
                    "achievement": item["apiname"],
                    "time": when,
                    "name": item.get("name") or item["apiname"],
                    "description": item.get("description", ""),
                }
            )

        # Milestones from every year are kept. Otherwise a game finished in 2020 could
        # earn its milestones again after the developer adds achievements.
        percents = self.league["scoring"]["finisher_milestones"]
        for percent, when in milestones_reached(achievements, percents):
            key = (steam_id, app_id, percent)
            if key in self.seen_milestones:
                continue
            self.seen_milestones.add(key)
            new_milestones.append(
                {
                    "player": steam_id,
                    "app_id": app_id,
                    "percent": percent,
                    "time": when,
                    "total": len(achievements),
                }
            )

    def collect_rarity(self):
        """Freeze the rarity of any achievement that has none yet for its season.

        Anything Steam doesn't answer for stays missing, so the next run tries again.
        """
        path = self.data / "rarity.jsonl"
        frozen = {(r["season"], r["app_id"], r["achievement"]) for r in read_lines(path)}
        missing = {
            (season_of(u["time"], self.ranges), u["app_id"], u["achievement"])
            for u in self.unlocks
        } - frozen
        # A season removed from the config leaves unlocks with no season. Skip those.
        missing = {key for key in missing if key[0]}

        def fetch(app_id):
            try:
                return self.steam.rarity(app_id)
            except (SteamError, ValueError, KeyError):
                return {}

        app_ids = sorted({app_id for _, app_id, _ in missing})
        with ThreadPoolExecutor(WORKERS) as pool:
            percents = dict(zip(app_ids, pool.map(fetch, app_ids)))

        rows = [
            {
                "season": season,
                "app_id": app_id,
                "achievement": achievement,
                "percent": percents[app_id][achievement],
                "measured": self.now,
            }
            for season, app_id, achievement in sorted(missing)
            if achievement in percents[app_id]
        ]
        add_lines(path, rows)
        print(f"Rarity: {len(rows)} new, {len(missing) - len(rows)} still missing")


def main():
    parser = argparse.ArgumentParser(description="Collect achievements from Steam.")
    parser.add_argument("--full", action="store_true", help="scan every played game")
    args = parser.parse_args()

    league = read_json(ROOT / "config" / "league.json", None)
    players = read_json(ROOT / "config" / "players.json", None)
    if not league or not players:
        sys.exit("config/league.json and config/players.json are both needed.")
    if league["locked"]:
        print("The season is locked, so nothing was collected.")
        return

    started = time.monotonic()
    try:
        steam = Steam(load_key())
        collector = Collector(steam, league, ROOT / "data")
        collector.run(players, args.full)
    except KeyRejected as error:
        sys.exit(f"Stopped: {error}")
    print(f"Done in {time.monotonic() - started:.0f} seconds, {steam.calls} calls")

    statuses = [collector.state["players"][p["steam_id"]]["status"] for p in players]
    if "ok" not in statuses:
        sys.exit("No player could be updated.")


if __name__ == "__main__":
    main()
