"""Posts a summary of the past week to Discord, once a week.

    .venv/bin/python src/weekly.py --preview              # print it, send nothing
    .venv/bin/python src/weekly.py --preview 2026-12-21   # as it would look on that day

The nightly update runs this every time. The first run on or after a Monday posts, and
data/weekly.json remembers it, so a late or failed Monday is caught up the next day and no
week is posted twice. The webhook link is a secret, so it's never printed.
"""

import argparse
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from collect import read_json, write_json
from score import EVERYONE_WINS, ROOT, TITLES, at_moment, build, load, pick_seasons, rarity_tier

ORANGE = 0xFF7A33
TITLE_NAMES = {"grind": "The Grind", "connoisseur": "The Connoisseur", "finisher": "The Finisher"}
UNITS = {"grind": "unlock", "connoisseur": "point", "finisher": "milestone"}
# Each badge's name, and how to put its winning result into words.
BADGE_WORDS = {
    "go_to_bed": ("Go to Bed", lambda v: f"{v:.0f}% after midnight"),
    "commitment": ("Commitment Issues", lambda v: f"{v:.0f}% of new games"),
    "working": ("Allegedly Working", lambda v: f"{v:.0f}% during work hours"),
    "touch_grass": ("Touch Grass", lambda v: f"{plural(v, 'day')} away"),
    "busy_day": ("Busy Day", lambda v: f"{plural(v, 'unlock')} in 24 hours"),
    "bernies_crew": ("Bernie\u2019s Crew", lambda v: f"{100 - v:.3g}% rarity"),
}


def plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


def safe(text):
    """Keep a name from turning into Discord formatting."""
    return re.sub(r"([\\\\*_~`|>\[\]<#@:-])", r"\\\1", str(text))


def people(names):
    names = [safe(name) for name in names]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def last_monday(when, zone):
    """Return the latest Monday, 12:00am, at or before a moment."""
    day = datetime.fromtimestamp(when, zone)
    return (day - timedelta(days=day.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def month_name(month):
    return datetime.strptime(month, "%Y-%m").strftime("%B")


def month_lines(month):
    lines = []
    for title in TITLES:
        names = month["winners"][title]
        if names:
            score = month["scores"][names[0]][title]
            lines.append(f"{TITLE_NAMES[title]}: **{people(names)}** ({score})")
    return lines or ["Nobody has scored yet."]


def title_lines(now, before):
    lines = []
    for title in TITLES:
        card = now["titles"][title]
        names = card["winners"]
        if not names:
            lines.append(f"{TITLE_NAMES[title]}: wide open")
            continue
        score = next(row["value"] for row in card["rows"] if row["name"] == names[0])
        was = before["titles"][title]["winners"] if before else []
        change = f", was {people(was)}" if was and was != names else ""
        lines.append(f"{TITLE_NAMES[title]}: **{people(names)}** ({plural(score, UNITS[title])}){change}")
    return lines


def badge_lines(now, before):
    lines = []
    for badge, (name, words) in BADGE_WORDS.items():
        card = now["badges"][badge]
        names, was = card["winners"], before["badges"][badge]["winners"] if before else []
        if set(names) == set(was):
            continue
        if badge in EVERYONE_WINS:
            joined = [n for n in names if n not in was]
            if joined:
                lines.append(f"{name}: **{people(joined)}** joined")
            continue
        if not names:
            lines.append(f"{name}: up for grabs again")
            continue
        value = next(row["value"] for row in card["rows"] if row["name"] == names[0])
        lines.append(f"{name}: {people(was) + ' \u2192 ' if was else ''}**{people(names)}** ({words(value)})")
    return lines or ["No badges changed hands."]


def summary(league, players, facts, progress, extras, when):
    """Return the Discord message for the last full week before a moment."""
    zone = ZoneInfo(league["timezone"])
    monday = last_monday(when, zone)
    first = int((monday - timedelta(days=7)).timestamp())
    end = int(monday.timestamp())  # the week is everything from "first" up to, but not including, this

    def standings(moment, season=None):
        then, lifetime = at_moment(facts, progress, moment)
        name = season or pick_seasons(league, moment)[0]
        return build(league, players, *then, name, lifetime)

    now, before = standings(end - 1), standings(first - 1)
    new_season = before["season"] != now["season"]
    before_season = standings(end - 1, before["season"]) if new_season else None
    if new_season:
        before = None

    fields = []
    # A season that became final this week comes first.
    for name in pick_seasons(league, end - 1)[1]:
        old = standings(end - 1, name)
        if first <= old["final_on"] < end:
            champions = [
                f"{TITLE_NAMES[t]}: **{people(old['titles'][t]['winners'])}**" for t in TITLES if old["titles"][t]["winners"]
            ]
            what = f"{name} preseason champions" if old["preseason"] else f"{name} champions"
            fields.append((what, champions or ["Nobody scored."]))

    fields.append((f"On track for {now['season']}" + (" preseason" if now["preseason"] else ""), title_lines(now, before)))
    # Months that ended this week, then the one being played.
    months = (before_season["months"] if new_season else []) + now["months"]
    for month in months:
        year, number = map(int, month["month"].split("-"))
        ended = datetime(year + number // 12, number % 12 + 1, 1, tzinfo=zone).timestamp()
        if first < ended <= end:
            fields.append((f"{month_name(month['month'])} winners", month_lines(month)))
        elif ended > end:
            fields.append((f"{month_name(month['month'])} so far", month_lines(month)))
    fields.append(("Badges" if before is None else "Badges that changed hands", badge_lines(now, before)))

    # The rarest unlock of the week, from either season.
    rarity = {(r["season"], r["app_id"], r["achievement"]): r["percent"] for r in facts[3]}
    excluded = {game["app_id"] for game in facts[0]}
    names = {player["steam_id"]: player["name"] for player in players}
    finds = []
    for u in facts[1]:
        if first <= u["time"] < end and u["app_id"] not in excluded and u["player"] in names:
            percent = rarity.get((pick_seasons(league, u["time"])[0], u["app_id"], u["achievement"]))
            if percent is not None:
                finds.append((percent, u["time"], u))
    if finds:
        percent, _, find = min(finds, key=lambda f: f[:2])
        tier = rarity_tier(percent, league["rarity_tiers"])
        game = facts[4].get(str(find["app_id"]), "a game")
        label = f", {tier.title()}" if tier else ""
        fields.append(("Rarest find of the week", [f"**{safe(names[find['player']])}**: {safe(find['name'])} in {safe(game)} ({percent:g}%{label})"]))

    # Never says which one, so the page keeps its surprise.
    opened = sum(first <= badge["revealed"] < end for season in extras.values() for badge in season)
    if opened:
        fields.append(("Something happened", [f"{'One' if opened == 1 else opened} of the ??? slots opened. Go and look."]))

    day = datetime.fromtimestamp(first, zone)
    return {
        "allowed_mentions": {"parse": []},  # a name can never ping anyone
        "embeds": [{
            "title": f"Achievement League: week of {day:%B} {day.day}",
            "url": league["site"],
            "color": ORANGE,
            "fields": [{"name": name, "value": "\n".join(lines)[:1024]} for name, lines in fields],
            "footer": {"text": "Tap the title for the full standings."},
        }],
    }


def send(message, webhook):
    """Post to Discord. Returns True if it worked, and never says anything about the link."""
    try:
        reply = requests.post(webhook, json=message, timeout=20)
    except requests.RequestException as error:
        print(f"The weekly post failed: {type(error).__name__}. The next update tries again.")
        return False
    if not reply.ok:
        print(f"The weekly post failed: Discord answered {reply.status_code}. The next update tries again.")
    return reply.ok


def run(league, players, facts, progress, data, webhook, now_please=False):
    """Post if a new week is due. With now_please, post anyway, and don't count it."""
    monday = last_monday(facts[-1].get("last_run", 0), ZoneInfo(league["timezone"])).strftime("%Y-%m-%d")
    posted = read_json(data / "weekly.json", {}).get("posted", "")
    due = monday > posted and monday >= league["first_weekly_post"]
    if not webhook:
        print("No Discord webhook, so no weekly post.")
    elif not due and not now_please:
        print("No weekly post due.")
    elif send(summary(league, players, facts, progress, read_json(data / "extras.json", {}), facts[-1]["last_run"]), webhook):
        print("Posted the weekly summary.")
        if due and not now_please:
            write_json(data / "weekly.json", {"posted": monday})


def main():
    parser = argparse.ArgumentParser(description="Post the weekly summary to Discord.")
    parser.add_argument("--preview", nargs="?", const="", metavar="DATE", help="print it, and send nothing")
    parser.add_argument("--now", action="store_true", help="post even if this week's is done, as a test")
    options = parser.parse_args()
    league, players, facts, progress = load()
    if options.preview is None:
        run(league, players, facts, progress, ROOT / "data", os.environ.get("DISCORD_WEBHOOK"), options.now)
        return
    when = facts[-1].get("last_run", 0)
    if options.preview:
        when = datetime.fromisoformat(options.preview).replace(hour=12, tzinfo=ZoneInfo(league["timezone"])).timestamp()
    embed = summary(league, players, facts, progress, read_json(ROOT / "data/extras.json", {}), when)["embeds"][0]
    print(f"{embed['title']}\n")
    for field in embed["fields"]:
        print(f"{field['name']}\n{field['value']}\n")


if __name__ == "__main__":
    main()
