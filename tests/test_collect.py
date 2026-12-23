"""Tests for the collector, using a pretend Steam. No network."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from collect import Collector, milestones_reached, read_lines
from steam import KeyRejected, NotPublic, SteamError

LEAGUE = json.loads((Path(__file__).parent.parent / "config" / "league.json").read_text())
ANN = {"steam_id": "1", "name": "Ann"}
BOB = {"steam_id": "2", "name": "Bob"}
DAY = 86400


def at(*parts):
    return int(datetime(*parts, tzinfo=ZoneInfo("America/Los_Angeles")).timestamp())


JUNE = at(2026, 6, 1)


def ach(name, when=None):
    """An achievement: locked if there is no time, undated if the time is 0."""
    return {"apiname": name, "achieved": int(when is not None), "unlocktime": when or 0,
            "name": name.title(), "description": "secret"}


class FakeSteam:
    def __init__(self):
        self.games = {}  # {steam_id: {app_id: minutes played}}
        self.recent = {}
        self.junk = set()
        self.lists = {}  # {(steam_id, app_id): achievements, or an error to raise}
        self.percents = {}
        self.scanned = []

    def owned_games(self, steam_id, skip_junk=True):
        games = self.games[steam_id]
        if isinstance(games, Exception):
            raise games
        return {a: {"appid": a, "name": f"Game {a}", "playtime_forever": m}
                for a, m in games.items() if not (skip_junk and a in self.junk)}

    def recent_games(self, steam_id):
        return {a: {"appid": a, "name": f"Game {a}", "playtime_forever": m}
                for a, m in self.recent.get(steam_id, {}).items()}

    def achievements(self, steam_id, app_id):
        self.scanned.append(app_id)
        result = self.lists.get((steam_id, app_id), [])
        if isinstance(result, Exception):
            raise result
        return result

    def rarity(self, app_id):
        result = self.percents.get(app_id, {})
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def steam():
    fake = FakeSteam()
    fake.games["1"] = {10: 100, 20: 50}
    fake.lists["1", 10] = [ach("a", JUNE), ach("b", JUNE + 5), ach("c"), ach("d")]
    fake.percents[10] = {"a": 40.0, "b": 5.0}
    return fake


def run(steam, folder, players=(ANN,), now=JUNE + DAY, full=False):
    collector = Collector(steam, LEAGUE, folder, now=now)
    steam.scanned.clear()
    collector.run(list(players), full)
    return collector.state["players"]


def names(folder):
    return [u["achievement"] for u in read_lines(folder / "unlocks.jsonl")]


def test_second_run_adds_nothing(steam, tmp_path):
    run(steam, tmp_path)
    files = ["unlocks.jsonl", "milestones.jsonl", "rarity.jsonl"]
    before = [(tmp_path / f).read_text() for f in files]
    assert names(tmp_path) == ["a", "b"]
    run(steam, tmp_path)
    assert steam.scanned == []  # playtime hasn't changed
    run(steam, tmp_path, full=True)
    assert sorted(steam.scanned) == [10, 20]
    assert [(tmp_path / f).read_text() for f in files] == before


def test_only_games_with_new_playtime_are_scanned(steam, tmp_path):
    run(steam, tmp_path)
    steam.games["1"][10] = 130
    steam.lists["1", 10][2] = ach("c", JUNE + DAY)
    run(steam, tmp_path)
    assert steam.scanned == [10]
    assert names(tmp_path) == ["a", "b", "c"]


def test_full_scan_happens_weekly(steam, tmp_path):
    run(steam, tmp_path, now=JUNE)
    run(steam, tmp_path, now=JUNE + 6 * DAY)
    assert steam.scanned == []
    run(steam, tmp_path, now=JUNE + 7 * DAY)
    assert sorted(steam.scanned) == [10, 20]


def test_season_edges_are_pacific_and_undated_unlocks_are_skipped(steam, tmp_path):
    start, end = at(2026, 1, 1), at(2028, 1, 1)
    steam.lists["1", 10] = [ach("early", start - 1), ach("first", start), ach("last", end - 1),
                            ach("late", end), ach("undated", 0)]
    run(steam, tmp_path)
    assert names(tmp_path) == ["first", "last"]


def test_failed_game_is_tried_again(steam, tmp_path):
    steam.lists["1", 20] = SteamError("HTTP 500")
    state = run(steam, tmp_path)["1"]
    assert state["status"] == "ok" and state["failed_games"] == [20]
    assert names(tmp_path) == ["a", "b"]
    steam.lists["1", 20] = [ach("x", JUNE)]
    run(steam, tmp_path)
    assert steam.scanned == [20]
    assert names(tmp_path) == ["a", "b", "x"]


def test_failure_in_a_full_scan_is_retried_though_playtime_is_unchanged(steam, tmp_path):
    run(steam, tmp_path)
    good = steam.lists["1", 10]
    steam.lists["1", 10] = SteamError("HTTP 500")
    run(steam, tmp_path, full=True)
    steam.lists["1", 10] = good
    run(steam, tmp_path)
    assert steam.scanned == [10]


@pytest.mark.parametrize("error", [NotPublic("game list is hidden"), SteamError("HTTP 503"),
                                   RuntimeError("https://example/?key=SECRET")])
def test_one_players_failure_keeps_data_and_others_continue(steam, tmp_path, capsys, error):
    run(steam, tmp_path)
    steam.games["1"] = error
    steam.games["2"] = {10: 5}
    steam.lists["2", 10] = [ach("a", JUNE)]
    state = run(steam, tmp_path, [ANN, BOB])
    assert state["1"]["status"] == "not updating" and state["2"]["status"] == "ok"
    assert names(tmp_path) == ["a", "b", "a"]
    assert "SECRET" not in capsys.readouterr().out + (tmp_path / "state.json").read_text()


def test_hidden_achievements_stop_early_then_recover(steam, tmp_path):
    steam.games["1"] = {n: 1000 - n for n in range(1, 50)}
    steam.lists.update({("1", n): NotPublic("achievements are hidden") for n in range(1, 50)})
    assert run(steam, tmp_path)["1"]["status"] == "not updating"
    assert len(steam.scanned) == 1
    steam.lists.update({("1", n): [ach("a", JUNE)] for n in range(1, 50)})
    assert run(steam, tmp_path)["1"]["status"] == "ok"
    assert len(names(tmp_path)) == 49


def test_hidden_playtime_scans_everything_but_keeps_unplayed_games_private(steam, tmp_path):
    steam.games["1"] = {10: 0, 20: 0}
    steam.lists["1", 20] = [ach("x"), ach("y")]
    state = run(steam, tmp_path)["1"]
    assert state["status"] == "ok" and state["games"] == {}
    assert names(tmp_path) == ["a", "b"]
    for file in ("games.json", "progress.json"):
        text = (tmp_path / file).read_text()
        assert '"10"' in text and '"20"' not in text
    # New unlocks are found the next night, though the playtime still says 0.
    steam.lists["1", 20][0] = ach("x", JUNE + DAY)
    run(steam, tmp_path, now=JUNE + 2 * DAY)
    assert sorted(steam.scanned) == [10, 20] and names(tmp_path) == ["a", "b", "x"]


def test_showing_playtime_again_goes_back_to_quick_scans(steam, tmp_path):
    steam.games["1"] = {10: 0, 20: 0}
    run(steam, tmp_path)
    steam.games["1"] = {10: 100, 20: 0}
    run(steam, tmp_path)
    run(steam, tmp_path)
    assert steam.scanned == []
    assert names(tmp_path) == ["a", "b"]


def test_rejected_key_stops_everything(steam, tmp_path):
    steam.games["1"] = KeyRejected("no")
    with pytest.raises(KeyRejected):
        run(steam, tmp_path)


def test_junk_games_are_left_out_and_borrowed_games_kept(steam, tmp_path):
    steam.junk = {20}
    steam.recent["1"] = {20: 50, 77: 9}  # 20 is owned junk, 77 is not owned at all
    run(steam, tmp_path)
    assert sorted(steam.scanned) == [10, 77]


def test_rarity_is_frozen_shared_and_retried(steam, tmp_path):
    steam.percents[10] = SteamError("HTTP 503")
    run(steam, tmp_path)
    assert read_lines(tmp_path / "rarity.jsonl") == []
    steam.percents[10] = {"a": 40.0, "b": 5.0}
    run(steam, tmp_path)
    steam.percents[10] = {"a": 80.0, "b": 9.0}
    steam.games["2"] = {10: 5}
    steam.lists["2", 10] = [ach("a", JUNE), ach("b", at(2027, 2, 1))]
    run(steam, tmp_path, [ANN, BOB])
    rows = {(r["season"], r["achievement"]): r["percent"]
            for r in read_lines(tmp_path / "rarity.jsonl")}
    # 2026 stays frozen for everyone. 2027 is measured afresh.
    assert rows == {("2026", "a"): 40.0, ("2026", "b"): 5.0, ("2027", "b"): 9.0}


def test_milestones_round_up_and_count_undated_as_old():
    times = [0, 0] + list(range(100, 106))
    items = [ach(str(n), t) for n, t in enumerate(times)] + [ach(f"x{n}") for n in range(22)]
    assert len(items) == 30  # 25% of 30 is 7.5, so 8 are needed
    assert milestones_reached(items, [25, 50]) == [(25, 105)]
    assert milestones_reached(items[1:], [25]) == []  # 7 of 29, and 8 are needed
    assert milestones_reached([], [25]) == []


def test_finished_game_keeps_its_milestones_when_achievements_are_added(steam, tmp_path):
    old = at(2020, 1, 1)
    steam.lists["1", 10] = [ach("a", old), ach("b", old)]
    run(steam, tmp_path)
    steam.lists["1", 10] = [ach("a", old), ach("b", old), ach("c", JUNE), ach("d", JUNE)]
    run(steam, tmp_path, full=True)
    rows = read_lines(tmp_path / "milestones.jsonl")
    assert [(r["percent"], r["time"]) for r in rows] == [(p, old) for p in (25, 50, 75, 100)]


def test_lifetime_progress_is_kept_for_every_game(steam, tmp_path):
    old = at(2020, 1, 1)
    steam.lists["1", 10] = [ach("a", JUNE), ach("b", old), ach("c")]
    steam.lists["1", 20] = [ach("x", 0), ach("y", JUNE)]  # undated counts as long ago
    run(steam, tmp_path)
    progress = json.loads((tmp_path / "progress.json").read_text())
    assert progress == {"1": {"10": {"unlocked": 2, "total": 3, "first": old},
                              "20": {"unlocked": 2, "total": 2, "first": 0}}}


def test_missing_progress_forces_one_full_scan(steam, tmp_path):
    run(steam, tmp_path)
    (tmp_path / "progress.json").unlink()
    run(steam, tmp_path)
    assert sorted(steam.scanned) == [10, 20]
    run(steam, tmp_path)
    assert steam.scanned == []
