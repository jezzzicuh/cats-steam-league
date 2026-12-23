# Steam API notes (Phase 0, in progress)

Tested 2026-12-22 on seven accounts.

## Confirmed
- **Privacy:** `GetOwnedGames` can return a full library while `GetPlayerAchievements` refuses every
  game with HTTP 403 `{"playerstats": {"error": "Profile is not public", "success": false}}`. Seen
  with the key owner's own account and with one friend's. Likely reason: the game list follows what the
  key's owner may see (friends-only is enough), but achievements need "Game details" fully public.
  When the list itself is hidden, `GetOwnedGames` returns HTTP 200 `{"response": {}}`.
  Always test an achievement call.
- **Dates and totals** matched Steam for four games, one of them free-to-play.
- **Free-to-play:** `include_played_free_games=1` adds played free-to-play games.
- **Games with no achievements** answer in three ways. None of them is a real failure:
  - HTTP 400 `"Requested app has no stats"`
  - HTTP 200 `{"success": true}` with no `achievements` list
  - HTTP 500 `"Internal server error"`, every time, for games that have stats but no achievements
    (219740, 2868840). `GetSchemaForGame/v2` works for these and lists no achievements.
- **Junk filter works:** `skip_unvetted_apps=true` removed 9 different games across six libraries. All 7
  that still have a store page are labelled "Profile Features Limited". The other 2 have no store page.
- **Undated unlocks:** some old unlocks have `unlocktime` 0. All 85 found were in four old games.
- **Rarity:** `percent` arrives as text, not a number. Every 2026 unlock had one.
- **Speed:** 246 played games took 95 seconds and 266 calls, waiting 0.1 second between calls.

## What the collector must do
- On a repeated 500, check `GetSchemaForGame`. If it lists no achievements, treat the game as having
  none. Otherwise count it as a failure and retry the next night. Recheck now and then, since a game
  can add achievements later.
- Skip unlocks with no date.
- Report a 403 as "not updating" for that player.

## Still open
- Do Steam Family borrowed games appear?
- What does a fully private profile return? (Hidden game details are covered above.)
