"""Tests for the scoring rules, using small made-up players."""

import copy
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from score import best_standing, build, card, leaders, pick_seasons, rarity_points, rarity_tier, season_titles, title_results

LEAGUE = json.loads((Path(__file__).parent.parent / "config" / "league.json").read_text())
# Fixed here, so tuning the real config doesn't break the tests.
LEAGUE["scoring"] = {
    "grind_max_per_game": 50,
    "connoisseur_best_season": 25,
    "connoisseur_best_month": 10,
    "rarity_floor_percent": 0.5,
    "finisher_milestones": [25, 50, 75, 100],
    "finisher_min_achievements": 10,
}
LEAGUE["badges"] = {
    "night_end_hour": 5, "night_min_unlocks": 25, "min_achievements": 10, "commitment_wait_days": 14,
    "commitment_min_games": 5, "work_start_hour": 9, "work_end_hour": 17,
    "work_min_unlocks": 25, "grass_min_unlocks": 10, "crew_max_percent": 1, "past_min_days": 7,
}
LEAGUE["rarity_tiers"] = {"legendary": 1, "epic": 5, "rare": 10}
LEAGUE["locked"], LEAGUE["late_days"] = False, 7
LEAGUE["seasons"] = {"2026": {"start": "2026-01-01", "end": "2026-12-31", "preseason": True},
                     "2027": {"start": "2027-01-01", "end": "2027-12-31"}}


def at(*parts):
    return int(datetime(*parts, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp())


JUNE = at(2027, 6, 10)


class League:
    """Collects made-up facts, then scores them."""

    def __init__(self):
        self.unlocks, self.milestones, self.rarity, self.exclusions = [], [], [], []
        self.progress, self.extra = {}, {}

    def unlock(self, player, count=1, app_id=1, percent=50.0, when=JUNE):
        for _ in range(count):
            name = f"a{len(self.unlocks)}"
            self.unlocks.append({"player": player, "app_id": app_id, "achievement": name,
                                 "time": when, "name": name, "description": ""})
            if percent is not None:
                self.rarity.append({"season": "2027", "app_id": app_id, "achievement": name,
                                    "percent": percent})

    def milestone(self, player, percent, app_id=1, total=20, when=JUNE):
        self.milestones.append({"player": player, "app_id": app_id, "percent": percent,
                                "time": when, "total": total})

    def game(self, player, app_id, unlocked, total, first=JUNE):
        """A game's lifetime progress, plus the one unlock that started it."""
        self.unlock(player, app_id=app_id, when=first)
        self.progress.setdefault(player, {})[str(app_id)] = {
            "unlocked": unlocked, "total": total, "first": first}

    def badge(self, badge, **options):
        return self.result(**options)["badges"][badge]

    def result(self, now=at(2027, 12, 31), names=("Ann", "Bob"), season="2027"):
        players = [{"steam_id": name, "name": name, **self.extra.get(name, {})} for name in names]
        state = {"last_run": now, "players": {"Ann": {"status": "ok"}}}
        return build(LEAGUE, players, self.exclusions, self.unlocks, self.milestones,
                     self.rarity, {"1": "Game One"}, state, season, self.progress)

    def scores(self, player="Ann", **options):
        return next(p for p in self.result(**options)["players"] if p["name"] == player)["scores"]


@pytest.fixture
def league():
    return League()


@pytest.mark.parametrize("percent, points", [
    (90, 0.15), (50, 1.0), (10, 3.32), (2, 5.64), (0.5, 7.64), (0.1, 7.64), (0, 7.64), (None, 0),
])
def test_rarity_points_match_the_plan(percent, points):
    assert round(rarity_points(percent, 0.5), 2) == points


def test_season_edges_are_in_pacific_time(league):
    for when in (at(2027, 1, 1) - 1, at(2027, 1, 1), at(2028, 1, 1) - 1, at(2028, 1, 1)):
        league.unlock("Ann", when=when)
        league.milestone("Ann", 25, when=when)
    assert league.scores() == {"grind": 2, "connoisseur": 2.0, "finisher": 2}


def test_grind_cap_is_per_game_and_ignored_by_connoisseur(league):
    league.unlock("Ann", 60, app_id=1, percent=50)
    league.unlock("Ann", 5, app_id=2, percent=25)
    # Best 25: five worth 2 points, then twenty worth 1.
    assert league.scores() == {"grind": 55, "connoisseur": 30.0, "finisher": 0}


def test_missing_rarity_scores_nothing_but_still_counts_for_the_grind(league):
    league.unlock("Ann", 3, percent=None)
    assert league.scores() == {"grind": 3, "connoisseur": 0, "finisher": 0}
    assert league.result()["players"][0]["rarest"] == []


def test_rarity_from_another_season_is_not_used(league):
    league.unlock("Ann")
    league.rarity[0]["season"] = "2026"
    assert league.scores()["connoisseur"] == 0


def test_finisher_needs_ten_achievements(league):
    league.milestone("Ann", 100, app_id=1, total=9)
    league.milestone("Ann", 100, app_id=2, total=10)
    assert league.scores()["finisher"] == 1


def test_game_started_earlier_but_finished_in_season(league):
    for percent in (25, 50, 75):
        league.milestone("Ann", percent, when=at(2024, 5, 1))
    league.milestone("Ann", 100)
    assert league.scores()["finisher"] == 1
    assert league.result()["players"][0]["finished_count"] == 1


def test_excluded_games_count_for_nothing(league):
    league.unlock("Ann", 5, app_id=1)
    league.unlock("Ann", 2, app_id=2)
    league.milestone("Ann", 25, app_id=1)
    league.exclusions = [{"app_id": 1, "name": "Game One", "reason": "voted out"}]
    assert league.scores() == {"grind": 2, "connoisseur": 2.0, "finisher": 0}
    assert league.result()["months"][5]["scores"]["Ann"]["grind"] == 2


def test_months_use_best_ten_and_their_own_cap(league):
    league.unlock("Ann", 60, when=at(2027, 1, 31, 23, 59, 59))
    league.unlock("Ann", 60, when=at(2027, 2, 1))
    result = league.result()
    january, february = result["months"][:2]
    assert january["scores"]["Ann"] == february["scores"]["Ann"]
    assert january["scores"]["Ann"] == {"grind": 50, "connoisseur": 10.0, "finisher": 0}
    assert result["players"][0]["scores"]["grind"] == 50  # so months don't add up to the year
    assert len(result["months"]) == 12


def test_monthly_winners_ties_and_empty_months(league):
    league.unlock("Ann", 2, when=at(2027, 1, 5))
    league.unlock("Bob", 2, when=at(2027, 1, 6))
    result = league.result(now=at(2027, 2, 10))
    january, february = result["months"]
    assert january["winners"] == {"grind": ["Ann", "Bob"], "connoisseur": ["Ann", "Bob"],
                                  "finisher": []}
    assert january["finished"] and not february["finished"]
    assert february["winners"]["grind"] == []


def table(**players):
    return {name: dict(zip(("grind", "connoisseur", "finisher"), s)) for name, s in players.items()}


def test_one_title_each_most_decisive_lead_first():
    # Ann leads everything, by 100%, 10% and 50%. Then Bob leads by 50% and 25%.
    scores = table(Ann=(200, 99, 15), Bob=(100, 90, 10), Cat=(50, 60, 8))
    before = copy.deepcopy(scores)
    assert season_titles(scores) == {"grind": ["Ann"], "connoisseur": ["Bob"], "finisher": ["Cat"]}
    assert scores == before


def test_shared_title_uses_up_both_players():
    scores = table(Ann=(10, 0, 9), Bob=(10, 0, 9), Cat=(1, 0, 4))
    assert season_titles(scores) == {"grind": ["Ann", "Bob"], "connoisseur": [], "finisher": ["Cat"]}


def test_nobody_wins_with_zero():
    assert leaders(table(Ann=(0, 0, 0)), "grind") == []
    assert season_titles(table(Ann=(5, 5, 0))) == {"grind": ["Ann"], "connoisseur": [], "finisher": []}


def test_empty_season_works(league):
    for now in (0, at(2026, 12, 25), at(2027, 1, 1), at(2027, 1, 2)):
        result = league.result(now=now)
        assert all(not shown["winners"] for shown in result["titles"].values())
        assert all(not shown["rows"] for shown in result["badges"].values())
        assert len(result["months"]) == 1


def test_race_ends_on_the_season_total(league):
    league.unlock("Ann", 3, when=at(2027, 1, 3))
    league.unlock("Ann", 4, when=at(2027, 2, 20))
    result = league.result(now=at(2027, 2, 20))
    race = result["players"][0]["race"]["grind"]
    assert race[0] == 3 and race[-1] == 7 and race == sorted(race)
    assert len(race) == len(result["race_times"])


def test_player_who_is_not_updating_keeps_their_score(league):
    league.unlock("Bob", 4)
    bob = league.result()["players"][1]
    assert bob["scores"]["grind"] == 4 and not bob["updating"]


def test_page_data_has_no_steam_ids(league):
    league.unlock("76561190000000000")
    players = [{"steam_id": "76561190000000000", "name": "Ann"}]
    result = build(LEAGUE, players, [], league.unlocks, [], league.rarity, {},
                   {"last_run": JUNE, "players": {}}, "2027", {})
    assert result["players"][0]["scores"]["grind"] == 1
    assert "7656119" not in json.dumps(result)


# --- Title cards ---


def rows(shown):
    return [(row["rank"], row["name"]) for row in shown["rows"]]


def test_card_when_one_player_leads_everything(league):
    # Ann leads all three, but The Grind by the most.
    scores = table(Ann=(300, 100, 12), Bob=(100, 90, 10), Cat=(50, 80, 9), Dee=(40, 10, 1))
    awarded = season_titles(scores)
    assert awarded == {"grind": ["Ann"], "connoisseur": ["Bob"], "finisher": ["Cat"]}
    finisher = card(title_results(scores)["finisher"], awarded["finisher"])
    assert rows(finisher) == [(1, "Ann"), (2, "Bob"), (3, "Cat")]
    assert finisher["passed_over"] == ["Ann", "Bob"]
    assert card(title_results(scores)["grind"], ["Ann"])["passed_over"] == []


def test_triple_threat(league):
    league.unlock("Ann", 3)
    league.milestone("Ann", 25)
    assert league.result()["triple_threats"] == ["Ann"]
    league.milestone("Bob", 25)
    league.milestone("Bob", 50)
    assert league.result()["triple_threats"] == []


def test_tied_scores_share_a_rank_and_can_add_rows():
    results = {"Ann": (9, 0), "Bob": (5, 0), "Cat": (5, 0), "Dee": (4, 0), "Eve": (0, 0)}
    assert rows(card(results, ["Ann"])) == [(1, "Ann"), (2, "Bob"), (2, "Cat")]
    results = {"Ann": (9, 0), "Bob": (6, 0), "Cat": (5, 0), "Dee": (5, 0)}
    assert rows(card(results, ["Ann"])) == [(1, "Ann"), (2, "Bob"), (3, "Cat"), (3, "Dee")]


def test_a_big_tie_stops_at_five_rows_but_never_hides_the_winner():
    results = {name: (5, 0) for name in "ABCDEFG"}
    shown = card(results, list("AB"))
    assert len(shown["rows"]) == 5 and shown["more_tied"] == 2
    shown = card({**{name: (5, 0) for name in "ABCDEF"}, "Zed": (1, 0)}, ["Zed"])
    assert rows(shown)[-1] == (7, "Zed")


def test_phases(league, monkeypatch):
    assert league.result(now=at(2026, 12, 31))["phase"] == "not started"
    assert league.result(now=at(2027, 1, 1))["phase"] == "open"
    # Late unlocks can still arrive for a week after the last day.
    assert league.result(now=at(2028, 1, 8) - 1)["phase"] == "open"
    assert league.result(now=at(2028, 1, 8))["phase"] == "final"
    monkeypatch.setitem(LEAGUE, "locked", True)
    assert league.result()["phase"] == "final"


# --- Badges ---


def test_go_to_bed_edges_and_minimum(league):
    # 23:59 and 5:00 are out, midnight and 4:59 are in. Weekends count too.
    for when in ((6, 23, 59), (7, 0, 0), (12, 4, 59), (7, 5, 0)):
        league.unlock("Ann", 6, when=at(2027, 6, *when))
    assert league.badge("go_to_bed")["rows"] == []  # 24 unlocks, and 25 are needed
    league.unlock("Ann", when=at(2027, 6, 12, 12))
    row = league.badge("go_to_bed")["rows"][0]
    assert (row["value"], row["tiebreak"]) == (48, 12)


def test_go_to_bed_uses_the_players_own_timezone(league):
    league.unlock("Ann", 25, when=at(2027, 6, 7, 22))  # 22:00 Pacific is 1:00 in New York
    assert league.badge("go_to_bed")["rows"] == []
    league.extra["Ann"] = {"timezone": "America/New_York"}
    assert league.badge("go_to_bed")["winners"] == ["Ann"]


def test_go_to_bed_tiebreak_is_more_unlocks(league):
    league.unlock("Ann", 25, when=at(2027, 6, 7, 1))
    league.unlock("Bob", 26, when=at(2027, 6, 7, 1))
    assert rows(league.badge("go_to_bed")) == [(1, "Bob"), (2, "Ann")]


def test_excluded_games_do_not_count_for_badges(league):
    league.unlock("Ann", 25, app_id=5, when=at(2027, 6, 7, 1))
    league.exclusions = [{"app_id": 5, "name": "Five", "reason": "voted out"}]
    assert league.badge("go_to_bed")["rows"] == []


def test_commitment_minimums(league):
    for app_id in range(1, 5):
        league.game("Ann", app_id, 1, 20)
    league.game("Ann", 5, 1, 9)                           # too few achievements
    league.game("Ann", 6, 1, 20, first=at(2027, 12, 20))  # started 11 days ago
    league.unlock("Ann", app_id=7)                        # first unlock was years ago
    league.progress["Ann"]["7"] = {"unlocked": 2, "total": 20, "first": 0}
    assert league.badge("commitment")["rows"] == []       # four games, and five are needed
    league.game("Ann", 8, 6, 20)
    row = league.badge("commitment")["rows"][0]
    assert (row["value"], row["tiebreak"]) == (80, 4)


def test_commitment_waits_fourteen_days(league):
    for app_id in range(1, 6):
        league.game("Ann", app_id, 1, 20)
    assert league.badge("commitment", now=JUNE + 14 * 86400 - 1)["rows"] == []
    assert league.badge("commitment", now=JUNE + 14 * 86400)["winners"] == ["Ann"]


def test_commitment_tiebreak_is_more_dropped_games(league):
    for app_id in range(1, 6):
        league.game("Ann", app_id, 1, 20)
    for app_id in range(1, 7):
        league.game("Bob", app_id, 1, 20)
    assert rows(league.badge("commitment")) == [(1, "Bob"), (2, "Ann")]


def test_working_hours_edges_and_minimum(league):
    # Monday June 7, 2027. 8:59 and 17:00 are out, 9:00 and 16:59 are in. Saturday is out.
    for when in ((7, 8, 59), (7, 9, 0), (7, 16, 59), (7, 17, 0), (12, 12, 0)):
        league.unlock("Ann", 4 if when[0] == 12 else 5, when=at(2027, 6, *when))
    assert league.badge("working")["rows"] == []  # 24 unlocks, and 25 are needed
    league.unlock("Ann", when=at(2027, 6, 12, 12))
    row = league.badge("working")["rows"][0]
    assert (row["value"], row["tiebreak"]) == (40, 10)


def test_working_hours_use_the_players_own_timezone(league):
    league.unlock("Ann", 25, when=at(2027, 6, 7, 7))  # 7:00 Pacific is 10:00 in New York
    assert league.badge("working")["rows"] == []
    league.extra["Ann"] = {"timezone": "America/New_York"}
    assert league.badge("working")["rows"][0]["value"] == 100


def test_working_tiebreak_is_more_unlocks(league):
    league.unlock("Ann", 25, when=at(2027, 6, 7, 10))
    league.unlock("Bob", 26, when=at(2027, 6, 7, 10))
    assert league.badge("working")["winners"] == ["Bob"]


def test_touch_grass_needs_a_return_and_ten_unlocks(league):
    league.unlock("Ann", 8, when=at(2027, 2, 1))
    league.unlock("Ann", 1, when=at(2027, 2, 21))
    assert league.badge("touch_grass")["rows"] == []
    league.unlock("Ann", 1, when=at(2027, 2, 21))
    # The ten months since then don't count, because nothing has been unlocked since.
    assert league.badge("touch_grass")["rows"][0]["value"] == 20


def test_touch_grass_tiebreak_is_the_more_recent_gap(league):
    for player, month in (("Ann", 5), ("Bob", 8)):
        league.unlock(player, 9, when=at(2027, month, 1))
        league.unlock(player, 1, when=at(2027, month, 21))
    assert league.badge("touch_grass")["winners"] == ["Bob"]


def test_opting_out_removes_a_player_from_that_badge_only(league):
    league.unlock("Ann", 30, when=at(2027, 6, 7, 10))
    league.unlock("Bob", 30, when=at(2027, 6, 7, 10))
    league.unlock("Ann", when=at(2027, 7, 7, 10))
    league.extra["Ann"] = {"badge_opt_outs": ["working"]}
    badges = league.result()["badges"]
    assert rows(badges["working"]) == [(1, "Bob")]
    assert badges["touch_grass"]["winners"] == ["Ann"]


def test_one_player_can_hold_several_badges(league):
    league.unlock("Ann", 30, when=at(2027, 6, 7, 10))
    league.unlock("Bob", 5, when=at(2027, 6, 7, 20))
    badges = league.result()["badges"]
    assert badges["working"]["winners"] == badges["busy_day"]["winners"] == ["Ann"]


def test_busy_day_counts_any_24_hours_in_a_row(league):
    league.unlock("Ann", 3, when=at(2027, 6, 7, 20))
    league.unlock("Ann", 4, app_id=2, when=at(2027, 6, 8, 19))   # 23 hours later, so 7 together
    league.unlock("Ann", 2, when=at(2027, 6, 8, 20))              # exactly 24 hours: the first 3 drop off
    row = league.badge("busy_day")["rows"][0]
    assert (row["value"], row["tiebreak"]) == (7, at(2027, 6, 8, 19))


def test_busy_day_ignores_the_per_game_limit_and_breaks_ties_by_recency(league):
    league.unlock("Ann", 60, when=JUNE)
    league.unlock("Bob", 60, when=JUNE + 86400)
    card = league.badge("busy_day")
    assert card["rows"][0]["value"] == 60
    assert card["winners"] == ["Bob"]


def test_everyone_with_a_one_percent_unlock_joins_bernies_crew(league):
    names = ("Ann", "Bob", "Cat", "Dee", "Eve", "Fay", "Gus", "Hal")
    for i, name in enumerate(names[:6]):
        league.unlock(name, percent=1 - i / 10, when=JUNE + i)
    league.unlock("Gus", percent=1.1)
    league.unlock("Hal", percent=None)
    card = league.badge("bernies_crew", names=names)
    assert card["winners"] == ["Fay", "Eve", "Dee", "Cat", "Bob", "Ann"]
    assert [row["name"] for row in card["rows"]] == card["winners"]  # all six, though cards stop at 5
    assert card["more_tied"] == 0


@pytest.mark.parametrize("percent, tier", [
    (0, "legendary"), (1, "legendary"), (1.1, "epic"), (5, "epic"), (5.1, "rare"), (10, "rare"),
    (10.1, None), (None, None),
])
def test_rarity_tiers(percent, tier):
    assert rarity_tier(percent, LEAGUE["rarity_tiers"]) == tier


def test_legendary_unlocks_are_announced_for_a_week(league):
    league.unlock("Ann", percent=0.8, when=JUNE)
    league.unlock("Bob", percent=3, when=JUNE)
    assert [a["player"] for a in league.result(now=JUNE + 3600)["alerts"]] == ["Ann"]
    assert league.result(now=JUNE + 7 * 86400)["alerts"]
    assert league.result(now=JUNE + 7 * 86400 + 1)["alerts"] == []


def test_only_the_three_newest_announcements_show(league):
    for i in range(5):
        league.unlock("Ann", percent=0.8, when=JUNE + i)
    alerts = league.result(now=JUNE + 3600)["alerts"]
    assert [a["time"] for a in alerts] == [JUNE + 4, JUNE + 3, JUNE + 2]


def test_a_title_winner_can_also_hold_a_badge(league):
    league.unlock("Ann", 30, when=at(2027, 6, 7, 10))
    result = league.result()
    assert result["titles"]["grind"]["winners"] == ["Ann"]
    assert result["badges"]["working"]["winners"] == ["Ann"]


# --- Changing seasons ---


def test_the_new_season_takes_over_at_midnight_pacific():
    assert pick_seasons(LEAGUE, 0) == ("2026", [])
    assert pick_seasons(LEAGUE, at(2027, 1, 1) - 1) == ("2026", [])
    assert pick_seasons(LEAGUE, at(2027, 1, 1)) == ("2027", ["2026"])
    assert pick_seasons(LEAGUE, at(2029, 1, 1)) == ("2027", ["2026"])


def test_everyone_starts_from_zero_and_the_old_season_keeps_its_scores(league):
    league.unlock("Ann", 12, when=at(2026, 12, 31, 23, 59))
    league.milestone("Ann", 25, when=at(2026, 12, 31, 23, 59))
    now = at(2027, 1, 1, 2)
    new, old = league.result(now=now), league.result(now=now, season="2026")
    assert new["players"][0]["scores"] == {"grind": 0, "connoisseur": 0, "finisher": 0}
    assert new["players"][0]["unlock_count"] == 0 and new["next"] is None
    assert old["players"][0]["scores"]["grind"] == 12 and old["preseason"]
    assert old["next"]["season"] == "2027" and len(old["months"]) == 12


def test_later_unlocks_do_not_change_an_old_seasons_badges(league):
    for app_id in range(1, 6):
        league.game("Ann", app_id, 1, 20, first=at(2026, 6, 1))
    before = league.badge("commitment", season="2026", now=at(2026, 12, 31))["rows"]
    league.unlock("Ann", app_id=1, when=at(2027, 2, 1))
    league.progress["Ann"]["1"]["unlocked"] = 2
    assert league.badge("commitment", season="2026", now=at(2027, 3, 1))["rows"] == before


# --- Player pages ---


def page(league, name="Ann", **options):
    return next(p for p in league.result(**options)["players"] if p["name"] == name)


def test_a_badge_shows_when_it_was_won_and_who_had_it_before(league):
    league.unlock("Ann", 3, when=at(2027, 6, 1, 12))
    league.unlock("Bob", 5, when=at(2027, 6, 20, 12))
    now = at(2027, 6, 30, 12)
    held = {b["id"]: b["since"] for b in page(league, "Bob", now=now)["trophies"]["badges"]}
    assert held["busy_day"] == at(2027, 6, 21) - 1  # the end of June 20
    assert page(league, "Ann", now=now)["trophies"]["past_badges"] == [{"id": "busy_day", "days": 19}]


def test_winning_a_badge_back_starts_a_new_spell(league):
    for player, count, day in (("Ann", 3, 1), ("Bob", 5, 10), ("Ann", 7, 20)):
        league.unlock(player, count, when=at(2027, 6, day, 12))
    trophies = page(league, now=at(2027, 6, 30, 12))["trophies"]
    assert {b["id"]: b["since"] for b in trophies["badges"]}["busy_day"] == at(2027, 6, 21) - 1
    assert trophies["past_badges"] == []


def test_badges_held_for_less_than_a_week_are_left_out(league):
    league.unlock("Ann", 3, when=at(2027, 6, 1, 12))
    league.unlock("Bob", 5, when=at(2027, 6, 7, 12))
    assert page(league, now=at(2027, 6, 30))["trophies"]["past_badges"] == []


def test_only_finished_months_are_trophies(league):
    league.unlock("Ann", when=at(2027, 5, 30))
    league.unlock("Ann", when=JUNE)
    assert page(league, now=at(2027, 6, 12))["trophies"]["months"]["grind"] == ["2027-05"]


def test_best_standing():
    scores = table(Ann=(10, 0, 0), Bob=(8, 5, 0), Cat=(8, 9.5, 0), Dee=(0, 0, 0))
    assert best_standing("Ann", scores) == {"title": "grind", "rank": 1, "tied": False, "gap": 2}
    assert best_standing("Bob", scores) == {"title": "grind", "rank": 2, "tied": True, "gap": 2}
    assert best_standing("Cat", scores) == {"title": "connoisseur", "rank": 1, "tied": False, "gap": 4.5}
    assert best_standing("Dee", scores) is None


def test_someone_without_unlocks_still_gets_a_page(league):
    league.unlock("Ann")
    bob = page(league, "Bob")
    assert (bob["standing"], bob["best_day"], bob["closest"]) == (None, None, None)
