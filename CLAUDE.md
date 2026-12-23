# Steam Achievement League

A leaderboard page for a few friends competing on Steam achievements. This repo will be
public, so nothing personal goes in it. The full plan and handoff are in `private/`
(git-ignored): read `private/HANDOFF.md`, then `private/PLAN.md`.

Work one phase at a time and stop at each "Done when". Prefer plain, commented Python.
Do not commit or push unless asked.

## Commands

    .venv/bin/python src/collect.py                     # collect; add --full to scan every game
    .venv/bin/python src/score.py                       # score data/ into site/data.json
    /usr/bin/python3 -m http.server 8097 --directory site   # see the page at localhost:8097
    .venv/bin/python -m pytest -q                       # run the tests
    .venv/bin/python tools/check_public.py              # run before every push
    .venv/bin/python tools/phase0.py --set-key          # save the Steam key, hidden input
    .venv/bin/python tools/phase0.py --profile <link>   # run the API test

## Scoring rules (draft until the group locks them)

Numbers live in `config/league.json`; voted-out games go in `config/exclusions.json` as
`{"app_id": 1, "name": "...", "reason": "..."}`. Times are America/Los_Angeles.

- **The Grind:** count of unlocks, max 75 per game per player (the earliest 75).
- **The Connoisseur:** sum of rarity points for a player's best 25 unlocks (best 10 for a
  month). Points = `log2(100 / global_percent)`, with a floor of 0.5%. The per-game cap does not apply.
- **The Finisher:** one point per milestone (25, 50, 75, 100% of a game's achievements, rounded up)
  whose reaching unlock was in the season. Games need at least 10 achievements.
- **One season title per person:** repeatedly award the title with the biggest percentage lead among
  the titles and players left. Standings still show the real leaders. Months have no such limit.
- **Badges:** Go to Bed, Commitment Issues, Allegedly Working, Touch Grass, Busy Day (most
  unlocks in any 24 hours) and Bernie's Crew (everyone with an unlock at 1% or less). A player can hold any
  number of badges, whatever titles they have. Limits are under `badges` in `config/league.json`;
  each rule is a small function in `src/score.py`. Work and late-night hours use the player's own `timezone`.
- **Rarity tiers:** Legendary 1% or less, Epic 5%, Rare 10% (`rarity_tiers`). The three newest Legendary
  unlocks from the last week are announced at the top of the feed.
- **Extra slots:** a season with `extra_slots` shows that many "???" slots. `src/extras.py` asks a separate private
  program what to put in them, and saves what's shown in `data/extras.json`. Never write anything about what
  hasn't been shown yet in this repo, its commit messages or its logs.
- **Trophies on player pages:** who held each badge is worked out again for every day of the season, always under the
  current rules, so nothing about it is saved. Past badges show once held for `past_min_days` in total.
- **Weekly summary:** `src/weekly.py` posts to Discord on the first update of each week (Monday, Pacific) and remembers
  it in `data/weekly.json`. `--preview 2026-12-21` prints one without sending. The webhook is the secret
  `DISCORD_WEBHOOK`: never print it, and never say which extra slot opened.
- Rarity is frozen once per season per achievement, for the whole group. Missing rarity
  scores 0 and is retried.
- Ties share the title. Excluded games count for nothing.

2026 is the preseason; 2027 is the first real season. Seasons are in `config/league.json` and change by date:
a new one takes over the main page on its first day, and earlier ones move to `?season=2026`. A season is
final `late_days` after it ends (or when `locked` is true, which also stops collecting).

## Never do

- Never commit, print or publish the API key. It travels in the URL and `requests` puts URLs
  in its errors, so strip it from every log and exception.
- Never call Steam from the browser.
- Never rewrite or delete recorded unlocks without asking.
- Never publish real names, in files or in commits. Display names only.
- Never commit `data/`, `site/data.json` or `config/players.json` until every player in them has agreed.
