"""Talks to Steam's Web API. Nothing in here ever prints or raises the API key."""

import os
import threading
import time
from pathlib import Path

import requests

API = "https://api.steampowered.com"
ROOT = Path(__file__).resolve().parent.parent


class SteamError(Exception):
    """A call failed. The message leaves out the URL, because the URL holds the key."""


class KeyRejected(SteamError):
    """Steam refused the API key, so no other call will work either."""


class NotPublic(SteamError):
    """The player's privacy settings hide what we asked for."""


def load_key():
    """Get the key from the environment (GitHub Actions) or from .env (this computer)."""
    key = os.environ.get("STEAM_API_KEY", "").strip()
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "STEAM_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise KeyRejected("No STEAM_API_KEY in the environment or in .env")
    return key


class Steam:
    def __init__(self, key, delay=0.1):
        self.key = key
        self.delay = delay  # polite wait before every call, in seconds
        self.calls = 0
        self.session = requests.Session()
        self.lock = threading.Lock()

    def get(self, path, needs_key=True, tries=4, **params):
        """Return (HTTP status, JSON). Retries network errors, 429 and 5xx with backoff."""
        if needs_key:
            params["key"] = self.key

        for attempt in range(tries):
            if attempt > 0:
                time.sleep(2**attempt)  # 2, 4, then 8 seconds
            time.sleep(self.delay)
            with self.lock:
                self.calls += 1

            try:
                reply = self.session.get(f"{API}/{path}/", params=params, timeout=30)
            except requests.RequestException as error:
                # Keep only the type of error: its text can include the full URL.
                problem = type(error).__name__
                continue

            if reply.status_code == 429 or reply.status_code >= 500:
                problem = f"HTTP {reply.status_code}"
                continue
            try:
                return reply.status_code, reply.json()
            except ValueError:
                return reply.status_code, None

        raise SteamError(f"{path} failed after {tries} tries: {problem}")

    def owned_games(self, steam_id, skip_junk=True):
        """Return {app ID: game}. Raises NotPublic if Steam hides the list.

        skip_junk leaves out games Steam labels "Profile Features Limited".
        """
        status, body = self.get(
            "IPlayerService/GetOwnedGames/v1",
            steamid=steam_id,
            include_appinfo=1,
            include_played_free_games=1,
            skip_unvetted_apps="true" if skip_junk else "false",
        )
        if status in (401, 403):
            raise KeyRejected(f"Steam rejected the API key (HTTP {status})")
        if status != 200 or not body:
            raise SteamError(f"GetOwnedGames returned HTTP {status}")
        games = body.get("response", {}).get("games")
        if games is None:
            raise NotPublic("game list is hidden")
        return {game["appid"]: game for game in games}

    def recent_games(self, steam_id):
        """Return {app ID: game} for the last two weeks. May include borrowed games."""
        status, body = self.get(
            "IPlayerService/GetRecentlyPlayedGames/v1", steamid=steam_id, count=0
        )
        if status != 200 or not body:
            raise SteamError(f"GetRecentlyPlayedGames returned HTTP {status}")
        return {game["appid"]: game for game in body.get("response", {}).get("games", [])}

    def achievements(self, steam_id, app_id):
        """Return a player's achievements in one game. Empty if the game has none."""
        path = "ISteamUserStats/GetPlayerAchievements/v1"
        params = {"steamid": steam_id, "appid": app_id, "l": "english"}
        try:
            status, body = self.get(path, tries=1, **params)
        except SteamError:
            # Games with stats but no achievements always answer HTTP 500, so ask
            # whether there is anything to fetch before trying again.
            if not self.has_achievements(app_id):
                return []
            status, body = self.get(path, **params)

        stats = (body or {}).get("playerstats") or {}
        if status == 200 and stats.get("success"):
            return stats.get("achievements") or []
        if status == 400 and stats.get("error") == "Requested app has no stats":
            return []
        if status == 403 and stats:
            raise NotPublic("achievements are hidden")
        raise SteamError(f"GetPlayerAchievements returned HTTP {status}")

    def has_achievements(self, app_id):
        status, body = self.get("ISteamUserStats/GetSchemaForGame/v2", appid=app_id)
        if status != 200 or body is None:
            raise SteamError(f"GetSchemaForGame returned HTTP {status}")
        stats = body.get("game", {}).get("availableGameStats") or {}
        return bool(stats.get("achievements"))

    def rarity(self, app_id):
        """Return {achievement ID: percent of players who have it}."""
        status, body = self.get(
            "ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2",
            needs_key=False,
            gameid=app_id,
        )
        if status != 200:
            raise SteamError(f"Rarity returned HTTP {status}")
        listed = ((body or {}).get("achievementpercentages") or {}).get("achievements") or []
        return {item["name"]: float(item["percent"]) for item in listed}
