"""Tests for the weekly Discord summary. Nothing here talks to Discord."""

import json

import pytest
import requests
import weekly
from test_score import LEAGUE, League, at

CONFIG = {**LEAGUE, "site": "https://example.com/", "first_weekly_post": "2027-01-04"}
MONDAY = at(2027, 6, 14, 3)  # so the week is June 7 to 13


@pytest.fixture
def league():
    return League()


def facts(league, now):
    return [league.exclusions, league.unlocks, league.milestones, league.rarity, {"1": "Game One"},
            {"last_run": now, "players": {}}]


def fields(league, now=MONDAY, extras=None, names=("Ann", "Bob")):
    players = [{"steam_id": n, "name": n} for n in names]
    message = weekly.summary(CONFIG, players, facts(league, now), league.progress, extras or {}, now)
    return {field["name"]: field["value"] for field in message["embeds"][0]["fields"]}


def test_badges_that_changed_hands(league):
    league.unlock("Ann", 3, when=at(2027, 6, 1))
    league.unlock("Bob", 5, when=at(2027, 6, 9))
    assert "Busy Day: Ann \u2192 **Bob** (5 unlocks in 24 hours)" in fields(league)["Badges that changed hands"]
    later = fields(league, now=at(2027, 6, 21, 3))
    assert later["Badges that changed hands"] == "No badges changed hands."


def test_only_the_finished_week_counts(league):
    league.unlock("Ann", 3, when=at(2027, 6, 13, 23))
    league.unlock("Bob", 9, when=at(2027, 6, 14, 1))  # this Monday, so next week's news
    shown = fields(league)
    assert "**Ann** (3 unlocks)" in shown["On track for 2027"]
    assert "Bob" not in json.dumps(shown)


def test_a_new_title_leader_names_the_last_one(league):
    league.unlock("Ann", 3, when=at(2027, 6, 1))
    league.unlock("Bob", 5, when=at(2027, 6, 9))
    assert "**Bob** (5 unlocks), was Ann" in fields(league)["On track for 2027"]


def test_a_finished_month_is_announced_once(league):
    league.unlock("Ann", when=at(2027, 6, 29))
    after = fields(league, at(2027, 7, 5, 3))
    assert "**Ann** (1)" in after["June winners"] and "July so far" in after
    assert "June winners" not in fields(league, at(2027, 7, 12, 3))


def test_the_first_week_of_a_season_covers_both(league):
    league.unlock("Ann", 4, when=at(2026, 12, 20))
    league.unlock("Bob", 2, when=at(2027, 1, 2))
    shown = fields(league, at(2027, 1, 4, 3))
    assert "**Ann** (4)" in shown["December winners"]
    assert "**Bob** (2 unlocks)" in shown["On track for 2027"]
    assert "Busy Day: **Bob** (2 unlocks in 24 hours)" in shown["Badges"]
    assert "2026 preseason champions" not in shown


def test_champions_are_announced_once_final(league):
    league.unlock("Ann", 4, when=at(2026, 12, 20))
    assert "**Ann**" in fields(league, at(2027, 1, 11, 3))["2026 preseason champions"]
    assert "2026 preseason champions" not in fields(league, at(2027, 1, 18, 3))


def test_the_rarest_find_and_odd_names(league):
    league.unlock("*A_n*", percent=20, when=at(2027, 6, 8))
    league.unlock("*A_n*", percent=0.8, when=at(2027, 6, 9))
    league.unlock("*A_n*", percent=0.1, when=at(2027, 6, 1))  # the week before
    find = fields(league, names=("*A_n*", "Bob"))["Rarest find of the week"]
    assert find == "**\\*A\\_n\\***: a1 in Game One (0.8%, Legendary)"


def test_an_opened_slot_is_never_named(league):
    extras = {"2027": [{"name": "Test Badge", "revealed": at(2027, 6, 9)}]}
    shown = json.dumps(fields(league, extras=extras))
    assert "One of the ??? slots opened" in shown and "Test Badge" not in shown
    assert "slots" not in json.dumps(fields(league, at(2027, 6, 21, 3), extras))


def test_an_empty_week_still_makes_a_message(league):
    assert "wide open" in fields(league)["On track for 2027"]


# --- When it posts ---


@pytest.fixture
def post(league, tmp_path, monkeypatch):
    """Runs a night, and returns how many messages have gone out so far."""
    sent = []
    outcome = {"ok": True}

    def night(now, webhook="link", ok=True, **options):
        outcome["ok"] = ok
        players = [{"steam_id": "Ann", "name": "Ann"}]
        weekly.run(CONFIG, players, facts(league, now), {}, tmp_path, webhook, **options)
        return len(sent)

    def fake(message, webhook):
        if outcome["ok"]:
            sent.append(message)
        return outcome["ok"]

    monkeypatch.setattr(weekly, "send", fake)
    return night


def test_posts_once_a_week(post):
    assert post(at(2027, 6, 14, 3)) == 1
    assert post(at(2027, 6, 14, 9)) == post(at(2027, 6, 20, 23)) == 1
    assert post(at(2027, 6, 21, 3)) == 2


def test_a_missed_monday_is_caught_up(post):
    assert post(at(2027, 6, 14, 3), ok=False) == 0
    assert post(at(2027, 6, 15, 3)) == 1
    assert post(at(2027, 6, 16, 3)) == 1


def test_nothing_posts_before_the_first_week_or_without_a_webhook(post):
    assert post(at(2026, 12, 28, 3)) == post(at(2027, 6, 14, 3), webhook=None) == 0
    assert post(at(2027, 1, 4, 3)) == 1


def test_a_test_post_does_not_use_up_the_week(post):
    assert post(at(2027, 6, 14, 3), now_please=True) == 1
    assert post(at(2027, 6, 14, 4)) == 2


def test_a_failure_never_shows_the_link(monkeypatch, capsys):
    def broken(url, **_):
        raise requests.ConnectionError(f"could not reach {url}")

    monkeypatch.setattr(requests, "post", broken)
    assert not weekly.send({}, "https://secret-link")
    out = capsys.readouterr()
    assert "secret-link" not in out.out + out.err


def test_nothing_can_ping_anyone(league):
    players = [{"steam_id": "Ann", "name": "@everyone"}]
    message = weekly.summary(CONFIG, players, facts(league, MONDAY), {}, {}, MONDAY)
    assert message["allowed_mentions"] == {"parse": []}
