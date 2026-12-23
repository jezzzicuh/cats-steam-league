"""Tests for the API client: retries, odd replies, and never leaking the key."""

import pytest
import requests
import steam as steam_module
from steam import KeyRejected, NotPublic, Steam, SteamError

KEY = "SECRETKEY"


class Reply:
    def __init__(self, status, body):
        self.status_code, self.body = status, body

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


@pytest.fixture
def client(monkeypatch):
    """A client whose replies come from client.replies, matched by part of the URL."""
    monkeypatch.setattr(steam_module.time, "sleep", lambda seconds: None)
    made = Steam(KEY)
    made.replies = {}

    def get(url, params, timeout):
        for part, queue in made.replies.items():
            if part in url:
                reply = queue.pop(0) if len(queue) > 1 else queue[0]
                if isinstance(reply, Exception):
                    raise reply
                return reply
        raise AssertionError(url)

    monkeypatch.setattr(made.session, "get", get)
    return made


def player_reply(**stats):
    return {"playerstats": stats}


def test_errors_never_contain_the_key(client):
    client.replies["Owned"] = [requests.ConnectionError(f"https://x/?key={KEY}")]
    with pytest.raises(SteamError) as caught:
        client.owned_games("1")
    assert KEY not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__context__ is None


def test_retries_until_it_works(client):
    good = Reply(200, {"response": {"games": [{"appid": 5}]}})
    client.replies["Owned"] = [Reply(429, None), Reply(503, None), good]
    assert list(client.owned_games("1")) == [5]
    assert client.calls == 3


def test_hidden_list_and_rejected_key_are_different(client):
    client.replies["Owned"] = [Reply(200, {"response": {}})]
    with pytest.raises(NotPublic):
        client.owned_games("1")
    client.replies["Owned"] = [Reply(403, None)]
    with pytest.raises(KeyRejected):
        client.owned_games("1")


@pytest.mark.parametrize("reply", [
    Reply(400, player_reply(error="Requested app has no stats", success=False)),
    Reply(200, player_reply(success=True)),
])
def test_games_without_achievements(client, reply):
    client.replies["PlayerAch"] = [reply]
    assert client.achievements("1", 5) == []


def test_500_is_only_a_failure_if_the_game_has_achievements(client):
    client.replies["PlayerAch"] = [Reply(500, player_reply(success=False))]
    client.replies["Schema"] = [Reply(200, {"game": {"availableGameStats": {"stats": [{}]}}})]
    assert client.achievements("1", 5) == []
    listed = {"game": {"availableGameStats": {"achievements": [{}]}}}
    client.replies["Schema"] = [Reply(200, listed)]
    with pytest.raises(SteamError):
        client.achievements("1", 5)


def test_private_achievements(client):
    client.replies["PlayerAch"] = [Reply(403, player_reply(error="Profile is not public"))]
    with pytest.raises(NotPublic):
        client.achievements("1", 5)


def test_rarity_text_becomes_numbers(client):
    listed = [{"name": "a", "percent": "4.2"}]
    client.replies["Global"] = [Reply(200, {"achievementpercentages": {"achievements": listed}})]
    assert client.rarity(5) == {"a": 4.2}
