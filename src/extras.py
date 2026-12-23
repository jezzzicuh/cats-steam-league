"""Asks a separate program for extra badges. The page has slots for them.

The program lives outside this repo, in the folder named by EXTRAS_DIR. It gets the season's
facts and answers with only what is ready to show. If anything goes wrong, the badges
already on the page stay, and the log says no more than "extras failed".
"""

import json
import os
import subprocess
import sys

TEXT = ("name", "line", "rule", "color", "icon")


def gather(league, players, exclusions, unlocks, milestones, rarity, games, state, season, progress, shown):
    """Return the facts the program works from. Excluded games are left out."""
    from score import DAY, season_ranges

    start, end = season_ranges(league)[season]
    updated = state.get("last_run", 0)
    excluded = {game["app_id"] for game in exclusions}
    percents = {(r["app_id"], r["achievement"]): r["percent"] for r in rarity if r["season"] == season}
    return {
        "season": season, "start": int(start), "end": int(end), "now": updated,
        "final": league["locked"] or updated >= end + league["late_days"] * DAY,
        "timezone": league["timezone"],
        "players": [
            {"steam_id": p["steam_id"], "name": p["name"], "timezone": p.get("timezone", league["timezone"])}
            for p in players
        ],
        "unlocks": [
            {**u, "percent": percents.get((u["app_id"], u["achievement"]))}
            for u in unlocks if u["app_id"] not in excluded
        ],
        "milestones": [m for m in milestones if m["app_id"] not in excluded],
        "progress": progress, "games": games, "shown": shown,
    }


def tidy(badge):
    """Keep only what the page uses, and fail if any of it is missing."""
    return {
        **{key: str(badge[key]) for key in TEXT},
        "revealed": int(badge["revealed"]),
        "closed": bool(badge["closed"]),
        "entries": [
            {"time": int(e["time"]), "who": [str(name) for name in e["who"]], "text": str(e["text"])}
            for e in badge["entries"]
        ],
    }


def run_extras(facts, slots, folder=None):
    """Return the badges to show. Without a program to ask, that's the ones already shown."""
    folder = folder or os.environ.get("EXTRAS_DIR")
    if not folder:
        return facts["shown"]
    try:
        # A program of its own, so nothing it prints or crashes with can reach the public log.
        done = subprocess.run(
            [sys.executable, "main.py"], cwd=folder, input=json.dumps(facts),
            capture_output=True, text=True, timeout=60, check=True,
        )
        return [tidy(badge) for badge in json.loads(done.stdout)][:slots]
    except Exception:
        print("extras failed")
        return facts["shown"]
