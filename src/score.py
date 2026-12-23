"""Turns the facts in data/ into scores for the page. Never talks to Steam.

    .venv/bin/python src/score.py

It picks the season by date, so a new one takes over on its first day.

Everything is worked out from scratch each time, so changing a rule in
config/league.json and running this again is all it takes. Writes site/data.json for the
current season, and site/data-2026.json and so on for the ones before it.
"""

import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from collect import read_json, read_lines, season_ranges, write_json
from extras import gather, run_extras

ROOT = Path(__file__).resolve().parent.parent
TITLES = ["grind", "connoisseur", "finisher"]
DAY = 24 * 60 * 60
WEEK = 7 * DAY
ALERTS_SHOWN = 3


# --- The three titles ------------------------------------------------------
# An unlock is {"time", "app_id", "percent", ...}. A milestone is {"time", "app_id", ...}.


def rarity_points(percent, floor):
    """Each halving of the unlock rate is worth one more point. Unknown rarity scores 0."""
    if percent is None:
        return 0.0
    return math.log2(100 / max(percent, floor))


def grind(unlocks, max_per_game):
    """Count unlocks, but only the first so many in any one game."""
    per_game = Counter(unlock["app_id"] for unlock in unlocks)
    return sum(min(count, max_per_game) for count in per_game.values())


def connoisseur(unlocks, best, floor):
    """Add up the rarest unlocks, to one decimal place. That rounded number is the score."""
    points = sorted((rarity_points(u["percent"], floor) for u in unlocks), reverse=True)
    return math.floor(sum(points[:best]) * 10 + 0.5) / 10


def score(unlocks, milestones, rules, best):
    return {
        "grind": grind(unlocks, rules["grind_max_per_game"]),
        "connoisseur": connoisseur(unlocks, best, rules["rarity_floor_percent"]),
        "finisher": len(milestones),
    }


# --- The badges ------------------------------------------------------------
# Each returns (value, tiebreak), or None if the player doesn't qualify. Higher is better.
# "games" is lifetime progress: {app ID: {"unlocked", "total", "first"}}.


def go_to_bed(unlocks, games, rules, now, zone):
    """Percentage of unlocks earned after midnight, on the player's own clock."""
    if len(unlocks) < rules["night_min_unlocks"]:
        return None
    late = sum(
        datetime.fromtimestamp(unlock["time"], zone).hour < rules["night_end_hour"] for unlock in unlocks
    )
    return late / len(unlocks) * 100, late


def commitment(unlocks, games, rules, now, zone):
    """Percentage of this season's new games that never got a second unlock."""
    first_this_season = {}
    for unlock in unlocks:  # oldest first
        first_this_season.setdefault(unlock["app_id"], unlock["time"])
    new = [
        games[app_id]
        for app_id, first in first_this_season.items()
        if app_id in games
        and games[app_id]["first"] == first  # so nothing was unlocked in an earlier year
        and games[app_id]["total"] >= rules["min_achievements"]
        and first <= now - rules["commitment_wait_days"] * DAY
    ]
    if len(new) < rules["commitment_min_games"]:
        return None
    dropped = sum(game["unlocked"] == 1 for game in new)
    return dropped / len(new) * 100, dropped


def working(unlocks, games, rules, now, zone):
    """Percentage of unlocks earned in office hours, on the player's own clock."""
    if len(unlocks) < rules["work_min_unlocks"]:
        return None
    times = [datetime.fromtimestamp(unlock["time"], zone) for unlock in unlocks]
    at_work = sum(
        t.weekday() < 5 and rules["work_start_hour"] <= t.hour < rules["work_end_hour"] for t in times
    )
    return at_work / len(unlocks) * 100, at_work


def touch_grass(unlocks, games, rules, now, zone):
    """Longest gap between two unlocks, in whole days. The tiebreak is when it ended."""
    if len(unlocks) < max(2, rules["grass_min_unlocks"]):
        return None
    times = [unlock["time"] for unlock in unlocks]
    return max(((after - before) // DAY, after) for before, after in zip(times, times[1:]))


def busy_day(unlocks, games, rules, now, zone):
    """Most unlocks within any 24 hours. The tiebreak is when that run ended."""
    best, first = None, 0
    for last, unlock in enumerate(unlocks):  # oldest first
        while unlock["time"] - unlocks[first]["time"] >= DAY:
            first += 1
        best = max(best or (0, 0), (last - first + 1, unlock["time"]))
    return best


def bernies_crew(unlocks, games, rules, now, zone):
    """How rare the player's rarest unlock is, if it's rare enough to join. Everyone who joins wins.

    The value is the share of players who don't have it, so higher is rarer. The tiebreak
    puts whoever got there first on top.
    """
    known = [unlock for unlock in unlocks if unlock["percent"] is not None]
    rarest = min(known, key=lambda unlock: unlock["percent"], default=None)
    if rarest is None or rarest["percent"] > rules["crew_max_percent"]:
        return None
    return round(100 - rarest["percent"], 2), -rarest["time"]


BADGES = {
    "go_to_bed": go_to_bed,
    "commitment": commitment,
    "working": working,
    "touch_grass": touch_grass,
    "busy_day": busy_day,
    "bernies_crew": bernies_crew,
}
EVERYONE_WINS = {"bernies_crew"}  # a list to get onto, not a race


# --- Winners ---------------------------------------------------------------
# Titles and badges both use {name: (value, tiebreak)}. Titles have no tiebreak, so theirs
# is always 0. A player can win one title, but can hold any number of badges.


def rank(results):
    """Return [(rank, name, value, tiebreak)], best first. Equal results share a rank."""
    scored = sorted(
        ((result, name) for name, result in results.items() if result and result[0] > 0),
        key=lambda row: row[0],
        reverse=True,
    )
    rows = []
    for place, (result, name) in enumerate(scored, 1):
        shared = rows and rows[-1][2:] == result
        rows.append((rows[-1][0] if shared else place, name, *result))
    return rows


def lead_ratio(ranking):
    """How decisive the lead is: 1.5 means 50% ahead of second place. A tie is 1."""
    return ranking[0][2] / ranking[1][2] if len(ranking) > 1 else math.inf


def give_out(prizes):
    """Give out the prizes, at most one per person. Takes {prize: {name: (value, tiebreak)}}.

    The most decisive lead is awarded first. That prize and its winners are then set
    aside, and the rest is worked out again among whoever is left.
    """
    awarded = {prize: [] for prize in prizes}
    waiting, taken = list(prizes), set()
    while waiting:
        rankings = {
            prize: rank({n: r for n, r in prizes[prize].items() if n not in taken})
            for prize in waiting
        }
        open_prizes = [prize for prize in waiting if rankings[prize]]
        if not open_prizes:
            break
        # On an equal lead, max() keeps the first, so the listed order decides.
        prize = max(open_prizes, key=lambda p: lead_ratio(rankings[p]))
        awarded[prize] = [name for place, name, *_ in rankings[prize] if place == 1]
        waiting.remove(prize)
        taken.update(awarded[prize])
    return awarded


def title_results(scores):
    return {title: {name: (s[title], 0) for name, s in scores.items()} for title in TITLES}


def leaders(scores, title):
    """Return everyone with the top score. Nobody leads with 0."""
    return [row[1] for row in rank(title_results(scores)[title]) if row[0] == 1]


def season_titles(scores):
    return give_out(title_results(scores))


def badge_holders(badge, results):
    """Return whoever is first, or everyone who qualifies if the badge works that way."""
    return [row[1] for row in rank(results) if row[0] == 1 or badge in EVERYONE_WINS]


def holders_of(badge_results):
    return {badge: badge_holders(badge, results) for badge, results in badge_results.items()}


def rarity_tier(percent, tiers):
    """Return "legendary", "epic", "rare", or None for anything more common or unknown."""
    fits = [name for name, limit in tiers.items() if percent is not None and percent <= limit]
    return min(fits, key=tiers.get, default=None)


def card(results, winners):
    """What a title or badge card shows: the top 3, or up to 5 when a tie makes it longer."""
    ranking = rank(results)
    top = [row for row in ranking if row[0] <= 3]
    shown = top[:5]
    # Only big ties can push a winner out of the top rows. Show them anyway.
    shown += [row for row in ranking if row[1] in winners and row not in shown]
    winning_rank = min((row[0] for row in ranking if row[1] in winners), default=0)
    return {
        "rows": [dict(zip(("rank", "name", "value", "tiebreak"), row)) for row in shown],
        "more_tied": len([row for row in top if row not in shown]),
        "winners": winners,
        # Everyone above the winner already has another title.
        "passed_over": [row[1] for row in ranking if row[0] < winning_rank],
    }


# --- Which season ----------------------------------------------------------


def pick_seasons(league, updated):
    """Return (current season, [earlier seasons, newest first]) at the time of the last update."""
    ranges = season_ranges(league)
    order = sorted(ranges, key=lambda name: ranges[name][0])
    started = [name for name in order if ranges[name][0] <= updated] or order[:1]
    return started[-1], started[-2::-1]


def next_opening(league, season):
    """Return the season after this one, or None if it isn't in the config."""
    ranges = season_ranges(league)
    later = [name for name in ranges if ranges[name][0] > ranges[season][0]]
    if not later:
        return None
    name = min(later, key=lambda n: ranges[n][0])
    return {"season": name, "start": int(ranges[name][0])}


# --- Player pages ----------------------------------------------------------


def day_ends(start, now, zone):
    """Return the last second of each day from the start of the season until now."""
    ends = []
    day = datetime.fromtimestamp(start, zone)
    while True:
        day = (day + timedelta(days=1)).replace(hour=0)
        if day.timestamp() > now:
            return ends
        ends.append(int(day.timestamp()) - 1)


def badge_record(name, badge, history):
    """Return (when this spell of holding it began, or None, and total days held)."""
    held = [name in holders[badge] for _, holders in history]
    since = None
    for (when, _), has in zip(reversed(history), reversed(held)):
        if not has:
            break
        since = when
    return since, sum(held)


def best_standing(name, totals):
    """Return the title where the player ranks highest, and how far off the next score is."""
    options = []
    for title in TITLES:
        mine = totals[name][title]
        others = [scores[title] for n, scores in totals.items() if n != name]
        if not mine:
            continue
        above = [score for score in others if score > mine]
        tied = mine in others
        nearest = min(above) if above else max(others, default=0)
        place = {
            "title": title, "rank": len(above) + 1, "tied": tied,
            "gap": round(abs(mine - nearest), 1),
        }
        # On the same rank, the bigger lead or the smaller gap is the better one to show.
        options.append((-place["rank"], mine / nearest if nearest else math.inf, place))
    return max(options, key=lambda option: option[:2])[2] if options else None


def closest_prize(name, titles, badge_results):
    """Return the title or badge the player is nearest to taking, for someone with none."""
    prizes = [("title", t, r) for t, r in titles.items()]
    prizes += [("badge", b, r) for b, r in badge_results.items() if b not in EVERYONE_WINS]
    options = []
    for kind, prize, results in prizes:
        ranking = rank(results)
        mine = next((value for _, n, value, _ in ranking if n == name), 0)
        if mine:
            best = ranking[0][2]
            options.append((mine / best, {"kind": kind, "id": prize, "value": mine, "best": best}))
    return max(options, key=lambda option: option[0])[1] if options else None


# --- Putting the season together -------------------------------------------


def month_starts(start, end, zone):
    """Return [(label, first second, first second of the next month)] for the season."""
    months = []
    day = datetime.fromtimestamp(start, zone)
    while day.timestamp() < end:
        year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
        following = datetime(year, month, 1, tzinfo=zone)
        last = min(following.timestamp(), end)
        months.append((day.strftime("%Y-%m"), day.timestamp(), last))
        day = following
    return months


def build(league, players, exclusions, unlocks, milestones, rarity, games, state, season, progress):
    """Return everything the page needs, as one dictionary."""
    rules = league["scoring"]
    zone = ZoneInfo(league["timezone"])
    start, end = season_ranges(league)[season]
    updated = state.get("last_run", 0)
    now = max(start, min(updated, end - 1))
    excluded = {game["app_id"] for game in exclusions}
    percents = {(r["app_id"], r["achievement"]): r["percent"] for r in rarity if r["season"] == season}

    def counts(row):
        return start <= row["time"] < end and row["app_id"] not in excluded

    def during(rows, first, last):
        return [row for row in rows if first <= row["time"] < last]

    # Gather each player's facts for this season, oldest first.
    facts = {}
    for player in players:
        steam_id = player["steam_id"]
        mine = [
            {**u, "percent": percents.get((u["app_id"], u["achievement"]))}
            for u in unlocks
            if u["player"] == steam_id and counts(u)
        ]
        reached = [
            m
            for m in milestones
            if m["player"] == steam_id
            and counts(m)
            and m["percent"] in rules["finisher_milestones"]
            and m["total"] >= rules["finisher_min_achievements"]
        ]
        by_time = lambda row: row["time"]
        facts[player["name"]] = (sorted(mine, key=by_time), sorted(reached, key=by_time))

    def scores_between(first, last, best):
        return {
            name: score(during(mine, first, last), during(reached, first, last), rules, best)
            for name, (mine, reached) in facts.items()
        }

    def badge_results_at(when):
        """Everyone's badge results at a moment. An opted-out player is left out completely."""
        results = {badge: {} for badge in BADGES}
        for player in players:
            steam_id = player["steam_id"]
            mine = [u for u in facts[player["name"]][0] if u["time"] <= when]
            # Progress is always today's, so take off anything unlocked since.
            later = Counter(app_id for time, app_id in times[steam_id] if time > when)
            lifetime = {
                int(a): {**g, "unlocked": g["unlocked"] - later[int(a)]}
                for a, g in progress.get(steam_id, {}).items()
            }
            own_zone = ZoneInfo(player.get("timezone", league["timezone"]))
            for badge, measure in BADGES.items():
                if badge not in player.get("badge_opt_outs", []):
                    result = measure(mine, lifetime, league["badges"], when, own_zone)
                    results[badge][player["name"]] = result
        return results

    times = {player["steam_id"]: [] for player in players}
    for unlock in unlocks:
        if unlock["player"] in times:
            times[unlock["player"]].append((unlock["time"], unlock["app_id"]))
    badge_results = badge_results_at(now)
    holders = holders_of(badge_results)

    # Who held each badge at the end of every day, worked out again under today's rules.
    days = [day for day in day_ends(start, now, zone)]
    history = [(day, holders_of(badge_results_at(day))) for day in days] + [(now, holders)]

    best_season = rules["connoisseur_best_season"]
    totals = scores_between(start, end, best_season)

    months = []
    for label, first, last in month_starts(start, end, zone):
        if first > now:
            break
        scores = scores_between(first, last, rules["connoisseur_best_month"])
        months.append(
            {
                "month": label,
                "finished": last <= updated,
                "scores": scores,
                "winners": {title: leaders(scores, title) for title in TITLES},
            }
        )

    # The race chart: everyone's running total, once a week and at the latest update.
    weeks = list(range(int(start) + WEEK, int(now), WEEK)) + [int(now) + 1]
    race = {name: {title: [] for title in TITLES} for name in facts}
    for week in weeks:
        for name, scores in scores_between(start, week, best_season).items():
            for title in TITLES:
                race[name][title].append(scores[title])

    def game_name(app_id):
        return games.get(str(app_id), f"Game {app_id}")

    def unlock_for_page(unlock):
        return {
            "time": unlock["time"],
            "game": game_name(unlock["app_id"]),
            "name": unlock["name"],
            "description": unlock["description"],
            "percent": unlock["percent"],
            "tier": rarity_tier(unlock["percent"], league["rarity_tiers"]),
        }

    # The newest legendary unlocks stay at the top of the feed for a week.
    alerts = [
        {"player": name, **unlock_for_page(unlock)}
        for name, (mine, _) in facts.items()
        for unlock in during(mine, now - WEEK, now + 1)
    ]
    alerts = [alert for alert in alerts if alert["tier"] == "legendary"]
    alerts.sort(key=lambda alert: alert["time"], reverse=True)

    titles, awarded = title_results(totals), season_titles(totals)
    pages = []
    for player in players:
        name = player["name"]
        mine, reached = facts[name]
        info = state["players"].get(player["steam_id"], {})
        known = [u for u in mine if u["percent"] is not None]
        per_game = Counter(u["app_id"] for u in mine)
        busiest = busy_day(mine, {}, {}, now, zone)
        records = {badge: badge_record(name, badge, history) for badge in BADGES}
        trophies = {
            "titles": [title for title in TITLES if name in awarded[title]],
            "badges": [{"id": b, "since": since} for b, (since, _) in records.items() if since],
            "past_badges": [
                {"id": b, "days": held}
                for b, (since, held) in records.items()
                if not since and held >= league["badges"]["past_min_days"]
            ],
            "months": {
                title: [m["month"] for m in months if m["finished"] and name in m["winners"][title]]
                for title in TITLES
            },
        }
        pages.append(
            {
                "name": name,
                "updating": info.get("status") == "ok",
                "last_success": info.get("last_success"),
                "scores": totals[name],
                "race": race[name],
                "unlock_count": len(mine),
                "game_count": len(per_game),
                "finished_count": sum(m["percent"] == 100 for m in reached),
                "trophies": trophies,
                "standing": best_standing(name, totals),
                "best_day": {"unlocks": busiest[0], "time": busiest[1]} if busiest else None,
                "closest": closest_prize(name, titles, badge_results),
                "recent": [unlock_for_page(u) for u in reversed(mine[-20:])],
                "rarest": [
                    unlock_for_page(u) for u in sorted(known, key=lambda u: u["percent"])[:5]
                ],
                "top_games": [
                    {"game": game_name(app_id), "unlocks": count}
                    for app_id, count in per_game.most_common(8)
                ],
                "milestones": [
                    {"time": m["time"], "game": game_name(m["app_id"]), "percent": m["percent"]}
                    for m in reversed(reached)
                ],
            }
        )

    first = {title: leaders(totals, title) for title in TITLES}
    # Offline play can reach Steam late, so results wait a few days before they are final.
    if league["locked"] or updated >= end + league["late_days"] * DAY:
        phase = "final"
    else:
        phase = "open" if updated >= start else "not started"

    return {
        "season": season,
        "phase": phase,
        "preseason": league["seasons"][season].get("preseason", False),
        "final_on": int(end + league["late_days"] * DAY),
        "next": next_opening(league, season),
        "start": int(start),
        "end": int(end),
        "updated": updated,
        "rules": rules,
        "badge_rules": league["badges"],
        "tiers": league["rarity_tiers"],
        "alerts": alerts[:ALERTS_SHOWN],
        "excluded": [{"game": game["name"], "reason": game["reason"]} for game in exclusions],
        "leaders": first,
        "titles": {title: card(titles[title], awarded[title]) for title in TITLES},
        "triple_threats": [n for n in totals if all(n in first[title] for title in TITLES)],
        "badges": {badge: card(badge_results[badge], holders[badge]) for badge in BADGES},
        "months": months,
        "race_times": weeks,
        "players": pages,
    }


def at_moment(facts, progress, when):
    """Return (facts, progress) as they stood at a moment in the past, for build()."""
    exclusions, unlocks, milestones, rarity, games, state = facts
    later = Counter((u["player"], str(u["app_id"])) for u in unlocks if u["time"] > when)
    before = {
        player: {a: {**g, "unlocked": g["unlocked"] - later[player, a]} for a, g in theirs.items()}
        for player, theirs in progress.items()
    }
    unlocks = [u for u in unlocks if u["time"] <= when]
    milestones = [m for m in milestones if m["time"] <= when]
    return [exclusions, unlocks, milestones, rarity, games, {**state, "last_run": when}], before


def load():
    """Return (league, players, facts, progress) from config/ and data/."""
    config, data = ROOT / "config", ROOT / "data"
    league = read_json(config / "league.json", None)
    players = read_json(config / "players.json", None)
    if not league or not players:
        sys.exit("config/league.json and config/players.json are both needed.")
    if len({player["name"] for player in players}) != len(players):
        sys.exit("Two players have the same display name in config/players.json.")

    for player in players:
        unknown = set(player.get("badge_opt_outs", [])) - set(BADGES)
        if unknown:
            sys.exit(f"{player['name']} opts out of unknown badges {unknown}. Use {list(BADGES)}.")

    facts = [
        read_json(config / "exclusions.json", []),
        read_lines(data / "unlocks.jsonl"),
        read_lines(data / "milestones.jsonl"),
        read_lines(data / "rarity.jsonl"),
        read_json(data / "games.json", {}),
        read_json(data / "state.json", {"players": {}}),
    ]
    return league, players, facts, read_json(data / "progress.json", {})


def main():
    data = ROOT / "data"
    league, players, facts, progress = load()
    season, earlier = pick_seasons(league, facts[-1].get("last_run", 0))
    site = ROOT / "site"
    site.mkdir(exist_ok=True)

    stored = read_json(data / "extras.json", {})

    def add_extras(page):
        """Fill the page's extra slots, if the season has any. What's shown is saved in data/."""
        slots = league["seasons"][page["season"]].get("extra_slots", 0)
        if slots:
            shown = stored.get(page["season"], [])
            asked = gather(league, players, *facts, page["season"], progress, shown)
            stored[page["season"]] = run_extras(asked, slots)
            page["extras"] = {"slots": slots, "shown": stored[page["season"]]}
            write_json(data / "extras.json", stored)

    result = build(league, players, *facts, season, progress)
    add_extras(result)
    result["current"] = season
    result["earlier"] = [
        {"season": s, "preseason": league["seasons"][s].get("preseason", False)} for s in earlier
    ]
    for name in earlier:
        old = build(league, players, *facts, name, progress)
        add_extras(old)
        write_json(site / f"data-{name}.json", {**old, "current": season, "earlier": []})
        # Trophies from earlier seasons stay on the player's page.
        for page, before in zip(result["players"], old["players"]):
            page.setdefault("earlier", []).append({
                "season": name, "preseason": old["preseason"], "final": old["phase"] == "final",
                **before["trophies"],
            })
        print(f"{name} is {old['phase']}, on its own page")
    write_json(site / "data.json", result)

    print(f"{season:<18}{'Grind':>8}{'Connoisseur':>13}{'Finisher':>10}")
    for player in sorted(result["players"], key=lambda p: -p["scores"]["grind"]):
        s = player["scores"]
        note = "" if player["updating"] else "  (not updating)"
        print(f"{player['name']:<18}{s['grind']:>8}{s['connoisseur']:>13}{s['finisher']:>10}{note}")
    for title in TITLES:
        ahead = " & ".join(result["leaders"][title]) or "nobody"
        home = " & ".join(result["titles"][title]["winners"]) or "nobody"
        print(f"{title.title()}: led by {ahead}, would go to {home}")
    for badge, shown in result["badges"].items():
        rows = ", ".join(f"{r['name']} {r['value']:.4g}" for r in shown["rows"]) or "nobody qualifies"
        print(f"{badge}: held by {' & '.join(shown['winners']) or 'nobody'} ({rows})")


if __name__ == "__main__":
    main()
