// Draws the page from data.json, or from data-2026.json for ?season=2026. All scoring happens in src/score.py, not here.
"use strict";

const ZONE = "America/Los_Angeles";
const DAY = 24 * 60 * 60;
const STALE_AFTER = 48 * 60 * 60;
const TITLES = [
  { id: "grind", name: "The Grind", unit: "unlock", about: "Most achievements unlocked" },
  { id: "connoisseur", name: "The Connoisseur", unit: "point", about: "Rarest achievements unlocked" },
  { id: "finisher", name: "The Finisher", unit: "milestone", about: "Most progress through games" },
];
// The medallion for each title: background color, then the drawing.
const MEDALLIONS = {
  grind: ["#ffc02e", '<path d="M38 82 74 40" stroke="#5b3417" stroke-width="8" stroke-linecap="round"/><path d="M44 32c18-8 38 2 44 26-10-12-20-17-30-17z" fill="#dfe7ee"/><path d="M44 32c18-8 38 2 44 26-6-14-20-24-44-26z" fill="#fff"/>'],
  connoisseur: ["#2440c4", '<path d="M36 50 48 34h28l12 16-26 36z" fill="#27b7d8"/><path d="M36 50h52L62 86z" fill="#1391b6"/><path d="M52 50h20L62 86z" fill="#5fdcf2"/><path d="M48 34h28l-4 16H52z" fill="#b5f3ff"/>'],
  finisher: ["#d92b4b", '<path d="M44 30v58" stroke="#5b3417" stroke-width="7" stroke-linecap="round"/><path d="M47 33c14-7 22 7 38 0v27c-16 7-24-7-38 0z" fill="#fff"/><path d="M47 33c5-2 9-2 13-1v13c-4-1-8-1-13 1zM73 36c4 1 8 0 12-3v14c-4 2-8 3-12 2zM60 45c4 1 8 3 13 4v13c-5 0-9-3-13-4z" fill="#21160e"/>'],
};

// The badges. "holder" is the line on the card, "row" the small print in its top 3.
const BADGES = [
  {
    id: "go_to_bed", name: "Go to Bed", line: "One more run. It’s 4am.", color: "#7443c4",
    icon: '<path d="M80 24a17 17 0 1 0 14 25 15 15 0 0 1-14-25z" fill="#ffd45c"/><circle cx="50" cy="33" r="2.6" fill="#fff"/><circle cx="37" cy="44" r="2" fill="#fff"/><path d="M29 50v40M95 72v18" stroke="#21160e" stroke-width="6" stroke-linecap="round"/><path d="M29 72h66v11H29z" fill="#fff"/><rect x="34" y="61" width="18" height="11" rx="4" fill="#fff"/><path d="M54 72c0-8 5-11 12-11h18c7 0 11 4 11 11v5H54z" fill="#27b7d8"/>',
    value: (v) => `${Math.round(v)}%`,
    holder: (v) => `${Math.round(v)}% after midnight`,
    row: (row) => `${plural(row.tiebreak, "unlock")} after midnight`,
    rule: (r) => `The biggest share of unlocks earned between midnight and ${clock(r.night_end_hour)}, in the player’s own time zone. Needs ${r.night_min_unlocks} unlocks this season. Ties go to whoever has more late-night unlocks.`,
    needs: (r) => `Reach ${r.night_min_unlocks} unlocks, some after midnight`,
  },
  {
    id: "commitment", name: "Commitment Issues", line: "One achievement, then gone.", color: "#d63f86",
    icon: '<rect x="38" y="33" width="48" height="58" rx="6" fill="#fff"/><g fill="none" stroke="#21160e" stroke-width="3.5"><rect x="45" y="41" width="11" height="11" rx="2"/><rect x="45" y="57" width="11" height="11" rx="2"/><rect x="45" y="73" width="11" height="11" rx="2"/></g><path d="M62 47h17M62 63h17M62 79h11" stroke="#b9a99c" stroke-width="4" stroke-linecap="round"/><path d="m46 45 5 6 10-14" fill="none" stroke="#d63f86" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>',
    value: (v) => `${Math.round(v)}%`,
    holder: (v) => `${Math.round(v)}% of new games`,
    row: (row) => `${plural(row.tiebreak, "game")} left at one unlock`,
    rule: (r) => `The biggest share of new games still stuck on a single unlock. Needs ${r.commitment_min_games} new games with at least ${r.min_achievements} achievements each. A game counts ${r.commitment_wait_days} days after its first unlock. Ties go to whoever left more games behind.`,
    needs: (r) => `Start ${r.commitment_min_games} new games, then drop one`,
  },
  {
    id: "working", name: "Allegedly Working", line: "We won’t tell your boss.", color: "#0d8791",
    icon: '<path d="M42 46h40c10 0 16 10 18 24 2 13-10 18-17 8l-4-6H45l-4 6c-7 10-19 5-17-8 2-14 8-24 18-24z" fill="#fff"/><path d="M41 53v12M35 59h12" stroke="#21160e" stroke-width="4.5" stroke-linecap="round"/><circle cx="80" cy="55" r="3.4" fill="#21160e"/><circle cx="87" cy="62" r="3.4" fill="#21160e"/><path d="M55 34h14l-3 11h-8z" fill="#b3203c"/><path d="M58 45h8l6 36-10 11-10-11z" fill="#d92b4b"/><path d="m56 61 13 8M54 72l15 9" stroke="#fff" stroke-width="3"/>',
    value: (v) => `${Math.round(v)}%`,
    holder: (v) => `${Math.round(v)}% during work hours`,
    row: (row) => `${plural(row.tiebreak, "unlock")} on the clock`,
    rule: (r) => `The biggest share of unlocks earned Monday to Friday, ${clock(r.work_start_hour)} to ${clock(r.work_end_hour)}, in the player’s own time zone. Needs ${r.work_min_unlocks} unlocks this season. Ties go to whoever has more work-hours unlocks. Holidays and vacations count, and protesting is part of the fun.`,
    needs: (r) => `Reach ${r.work_min_unlocks} unlocks, some in work hours`,
  },
  {
    id: "touch_grass", name: "Touch Grass", line: "Went outside. Came back.", color: "#2f8a35",
    icon: '<path d="M27 92c9-7 61-7 70 0-9 8-61 8-70 0z" fill="#5b3417"/><path d="M58 90c-2-12-8-18-14-21 1 9 3 15 6 21zM66 90c-1-15 0-22 4-31 4 10 4 20 2 31zM76 90c1-11 6-17 13-20-1 9-3 14-6 20zM60 90c-1-9-1-15 1-22 4 7 5 14 5 22z" fill="#a5e05a"/><path d="M24 22 38 16l12 14-13 12z" fill="#2440c4"/><path d="M38 40 50 29l14 3c4 1 6 3 8 6l7 11c2 4-3 7-6 4l-7-8 3 13c1 5-5 6-7 2l-5-11 0 12c0 5-6 5-7 0l-2-13z" fill="#ffd2ad" stroke="#21160e" stroke-width="2" stroke-linejoin="round"/>',
    value: (v) => plural(v, "day"),
    holder: (v) => `${plural(v, "day")} away`,
    row: (row) => `back on ${shortDay(row.tiebreak)}`,
    rule: (r) => `The longest gap between two unlocks this season. It only counts once you come back. Needs ${r.grass_min_unlocks} unlocks this season. Ties go to the more recent gap.`,
    needs: (r) => `Reach ${r.grass_min_unlocks} unlocks, with a day off between two`,
  },
  {
    id: "busy_day", name: "Busy Day", line: "Plans were cancelled.", color: "#c2410c",
    icon: '<rect x="33" y="35" width="58" height="55" rx="7" fill="#fff"/><path d="M33 42a7 7 0 0 1 7-7h44a7 7 0 0 1 7 7v9H33z" fill="#21160e"/><path d="M47 29v12M77 29v12" stroke="#ffd45c" stroke-width="6" stroke-linecap="round"/><path d="M66 54 49 74h11l-4 13 19-21H63z" fill="#ffb01f" stroke="#21160e" stroke-width="2.5" stroke-linejoin="round"/>',
    value: (v) => String(v),
    holder: (v) => `${plural(v, "unlock")} in 24 hours`,
    row: (row) => shortDay(row.tiebreak),
    rule: () => "The most unlocks within any 24 hours. It can run past midnight, and there’s no limit per game. Ties go to the more recent run.",
    needs: () => "Unlock something",
  },
  {
    id: "bernies_crew", name: "Bernie’s Crew", line: "The only 1% he’d approve of.", color: "#2559b8",
    icon: '<path d="M43 74V48c0-11 7-18 18-18s18 7 18 18v5c4-6 9-9 14-6s4 9 1 14L82 74z" fill="#8a5a35" stroke="#21160e" stroke-width="2.5" stroke-linejoin="round"/><path d="m45 53 6-6 6 6 6-6 6 6 6-6 4 4M45 64l6-6 6 6 6-6 6 6 6-6 5 5" fill="none" stroke="#fff" stroke-width="3.5" stroke-linejoin="round"/><rect x="40" y="73" width="45" height="17" rx="5" fill="#fff" stroke="#21160e" stroke-width="2.5"/><path d="M50 78v7M58 78v7M66 78v7M74 78v7" stroke="#b9a99c" stroke-width="3" stroke-linecap="round"/>',
    // The score counts the players who don't have it, so turn it back around.
    value: (v) => `${+(100 - v).toFixed(2)}%`,
    holder: (v) => `Rarest unlock: ${+(100 - v).toFixed(2)}%`,
    row: (row) => shortDay(-row.tiebreak),
    rule: (r) => `Unlock an achievement that ${r.crew_max_percent}% or less of the game’s players on Steam have, and you’re in for the season. Everyone who does it gets the badge. The list starts with the rarest.`,
    needs: (r) => `Unlock something ${r.crew_max_percent}% or less have`,
  },
];

let data;
let openBadge = "";
let openSlot = "";
let raceTitle = TITLES[0].id;
let sortTitle = TITLES[0].id;
let shownPlayer = 0;

// --- Small helpers ----------------------------------------------------------

const $ = (id) => document.getElementById(id);

// Names come from Steam, so they always go through here before joining any HTML.
const safe = (text) => String(text).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");

const inZone = (time, options) =>
  new Intl.DateTimeFormat("en-US", { timeZone: ZONE, ...options }).format(time * 1000);
const shortDay = (time) => inZone(time, { month: "short", day: "numeric" });

const show = (value, title) => (title === "connoisseur" ? value.toFixed(1) : String(value));

const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
const clock = (hour) => `${hour % 12 || 12}:00${hour < 12 ? "am" : "pm"}`;

function list(names) {
  if (names.length < 2) return names.join("");
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

const player = (name) => data.players.find((p) => p.name === name);
const ranked = (title) => [...data.players].sort((a, b) => b.scores[title] - a.scores[title]);
const dot = (p) => `<i class="dot" style="background:${p.color}"></i>`;
const nameTag = (name) => `<span class="name">${dot(player(name))}<span>${safe(name)}</span></span>`;
const isFinal = () => data.phase === "final";
const longDay = (time) => inZone(time, { month: "long", day: "numeric" });
const opening = () => longDay(data.start);
const seasonName = () => `${data.season}${data.preseason ? " preseason" : ""}`;

// --- Top of the page --------------------------------------------------------

function drawTop() {
  $("season").textContent = `Achievement League ${seasonName()}`;
  document.title = `Achievement League ${seasonName()}`;

  const ahead = [...new Set(TITLES.flatMap((t) => data.leaders[t.id]))];
  let headline;
  if (data.phase === "not started") headline = `The ${data.season} season opens ${opening()}`;
  else if (!ahead.length) headline = `The ${data.season} race is wide open`;
  else if (isFinal()) headline = `The ${seasonName()} titles are settled`;
  else if (ahead.length === 1) headline = `${ahead[0]} leads every race`;
  else if (ahead.length <= 3) headline = `${list(ahead)} are out in front`;
  else headline = "It’s crowded at the top";
  $("headline").textContent = headline;

  if (isFinal()) $("updated").textContent = "These results are final.";
  else if (data.updated) {
    $("updated").textContent = "Last updated " + inZone(data.updated, {
      month: "long", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
    });
  }
  drawNotice();
  // A locked season is meant to stop updating, so it never counts as stale.
  const age = Date.now() / 1000 - data.updated;
  if (!isFinal() && !data.snapshot && age > STALE_AFTER) {
    $("stale").hidden = false;
    $("stale").textContent = data.updated
      ? `These scores are ${Math.floor(age / DAY)} days old. The nightly update may have stopped, so newer unlocks are missing.`
      : "The scores have never been updated.";
  }

  $("titles").innerHTML = TITLES.map(titleCard).join("");
  $("badge-section").hidden = false;
  drawBadges();
  drawSlots();
}

// Points to the season before or after this one.
function drawNotice() {
  const notices = [];
  if (data.current && data.current !== data.season) {
    if (!isFinal()) notices.push(`The season is over. Results are final on ${longDay(data.final_on)}, once late unlocks are in.`);
    notices.push(`<a href="./">Go to the ${safe(data.current)} season</a>`);
  } else if (data.next) {
    const what = data.preseason ? "This is the preseason. " : "";
    notices.push(`${what}The ${safe(data.next.season)} season opens ${longDay(data.next.start)}, and everyone starts from zero.`);
  }
  for (const old of data.earlier || []) {
    notices.push(`<a href="?season=${encodeURIComponent(old.season)}">See the ${safe(old.season)}${old.preseason ? " preseason" : ""} results</a>`);
  }
  $("notice").innerHTML = notices.join("<br>");
  $("notice").hidden = !notices.length;
}

// The top 3, or a little more when there are ties. "note" adds small print under a name.
function topRows(card, format, pill, note = () => "") {
  const rows = card.rows.map((row) => {
    const won = card.winners.includes(row.name);
    return `<li class="${row.rank === 1 ? "first" : ""}${won ? " winner" : ""}"><span class="place">${row.rank}</span><span class="who">${safe(row.name)}${won && pill ? ` <span class="pill">${pill}</span>` : ""}${note(row)}</span><span class="value">${format(row.value)}</span></li>`;
  });
  const more = card.more_tied ? `<p class="aside">And ${card.more_tied} more tied</p>` : "";
  return `<ol class="top">${rows.join("")}</ol>${more}`;
}

// Explains why whoever is ahead isn't the winner.
function passedOver(card) {
  const names = card.passed_over;
  if (!names.length || !card.winners.length) return "";
  const one = names.length === 1;
  const who = safe(list(names));
  if (isFinal()) return `<p class="aside">${who} won ${one ? "another title" : "other titles"}.</p>`;
  return `<p class="aside">${who} ${one ? "is on track for another title" : "are on track for other titles"}.</p>`;
}

// Who is ahead in the month being played. Months have their own scores, and no one-title limit.
function monthSoFar(title) {
  const month = data.months[data.months.length - 1];
  if (isFinal() || !month || month.finished) return "";
  const [year, number] = month.month.split("-");
  const label = inZone(Date.UTC(year, number - 1, 15) / 1000, { month: "long" });
  const names = month.winners[title.id];
  const who = names.length > 2 ? `${names.length}-way tie` : names.length ? safe(list(names)) : "Nobody yet";
  const score = names.length ? show(month.scores[names[0]][title.id], title.id) : "";
  return `<div class="month"><p>${label} so far</p><p><b>${who}</b><b>${score}</b></p></div>`;
}

function medallion(title) {
  const [color, drawing] = MEDALLIONS[title.id];
  return `<svg viewBox="0 0 124 124" aria-hidden="true"><circle cx="62" cy="65" r="56" fill="#21110a" opacity=".22"/><circle cx="62" cy="61" r="56" fill="#f4dfb0"/><circle cx="62" cy="61" r="49" fill="${color}"/><path d="M22 41a45 45 0 0 1 80 0 60 60 0 0 0-80 0z" fill="#fff" opacity=".25"/>${drawing}</svg>`;
}

function titleCard(title) {
  const top = `${medallion(title)}<h2>${title.name}</h2><p>${title.about}</p>`;
  if (data.phase === "not started") return `<article class="title">${top}<p class="soon">Opens ${opening()}</p></article>`;

  const card = data.titles[title.id];
  const full = `<p class="full"><button data-title="${title.id}">See full standings</button></p>`;
  if (!card.rows.length) {
    const message = isFinal() ? "Nobody scored" : `The first ${title.unit} takes the lead`;
    return `<article class="title">${top}<p class="soon">${message}</p>${full}</article>`;
  }
  let champion = "";
  if (isFinal()) {
    const won = card.winners;
    champion = won.length
      ? `<p class="big">${safe(list(won))}</p><p class="champion">${data.season} ${data.preseason ? "Preseason " : ""}Champion${won.length > 1 ? "s" : ""}</p>`
      : '<p class="big">No champion</p>';
  }
  const rows = topRows(card, (value) => show(value, title.id), isFinal() ? "" : "On track");
  return `<article class="title">${top}${champion}<p class="unit">${title.unit}s</p>${rows}${passedOver(card)}${monthSoFar(title)}${full}</article>`;
}

// --- Badges -----------------------------------------------------------------

function scalloped(badge) {
  const bumps = Array.from({ length: 16 }, (_, i) => {
    const angle = (i / 16) * 2 * Math.PI;
    return `<circle cx="${(62 + 48 * Math.cos(angle)).toFixed(1)}" cy="${(62 + 48 * Math.sin(angle)).toFixed(1)}" r="11"/>`;
  }).join("");
  return `<svg viewBox="0 0 124 124" aria-hidden="true"><g fill="${badge.color}">${bumps}<circle cx="62" cy="62" r="50"/></g><circle cx="62" cy="62" r="47" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="2"/>${badge.icon}</svg>`;
}

// Which line of the grid something sits on, with three badges to a row, or two on a phone.
// The open badge's details take the even numbers, to land right under its row.
const place = (index, extra) =>
  `style="--wide:${Math.floor(index / 3) * 2 + extra};--slim:${Math.floor(index / 2) * 2 + extra}"`;

// --- Extra slots ------------------------------------------------------------

const extras = () => (data.extras ? data.extras.shown : []);
const winners = (extra) => [...new Set(extra.entries.flatMap((entry) => entry.who))];

function drawSlots() {
  $("slots").hidden = !data.extras;
  if (!data.extras) return;
  const waiting = unseen().map((extra) => extra.name);
  const slots = Array.from({ length: data.extras.slots }, (_, i) => {
    const extra = extras()[i];
    if (!extra || waiting.includes(extra.name)) return '<div class="slot">???</div>';
    return `<button class="slot open" data-slot="${i}" aria-expanded="${String(i) === openSlot}">${scalloped(extra)}<span>${safe(extra.name)}</span></button>`;
  });
  const extra = extras()[openSlot];
  let detail = "";
  if (extra && !waiting.includes(extra.name)) {
    const rows = extra.entries.map((entry) => `<li><span class="right">${shortDay(entry.time)}</span><b>${safe(list(entry.who))}</b><br><small>${safe(entry.text)}</small></li>`);
    const nobody = isFinal() ? "Nobody found this one." : "Nobody yet.";
    detail = `<div class="slot-detail"><h3>${safe(extra.name)}</h3><p>${safe(extra.line)}</p><p>${safe(extra.rule)}${extra.closed && !isFinal() ? " <b>Closed for the season.</b>" : ""}</p><ul class="log">${rows.join("") || `<li>${nobody}</li>`}</ul>${rows.length ? `<button data-replay="${openSlot}">Replay the reveal</button>` : ""}</div>`;
  }
  $("slots").innerHTML = slots.join("") + detail;
}

// Each browser remembers which reveals it has played. If it can't, the slots are just open.
const seenKey = () => `seen-${data.season}`;
let justSeen = [];
function unseen() {
  try {
    const seen = JSON.parse(localStorage.getItem(seenKey())) || [];
    localStorage.setItem(seenKey(), JSON.stringify(seen));
    return extras().filter((extra) => extra.entries.length && ![...seen, ...justSeen].includes(extra.name));
  } catch {
    return [];
  }
}
function markSeen(name) {
  justSeen.push(name);
  try {
    const seen = JSON.parse(localStorage.getItem(seenKey())) || [];
    localStorage.setItem(seenKey(), JSON.stringify([...new Set([...seen, name])]));
  } catch { /* It plays again next time. */ }
}

let queue = [];
let finished; // the timer that swaps Skip for Close
function playReveal() {
  const extra = queue[0];
  const dialog = $("reveal");
  const names = winners(extra);
  $("reveal-icon").innerHTML = scalloped(extra);
  $("reveal-name").textContent = extra.name;
  $("reveal-line").textContent = extra.line;
  $("reveal-who").textContent = names.length > 4 ? `${names.length} players found it` : `Found by ${list(names)}`;
  dialog.classList.remove("done", "playing");
  if (!dialog.open) dialog.showModal();
  void dialog.offsetWidth; // so the animation starts over
  dialog.classList.add("playing");
  $("reveal-button").textContent = "Skip";
  clearTimeout(finished);
  finished = setTimeout(endReveal, 2600);
}
function endReveal() {
  clearTimeout(finished);
  $("reveal").classList.add("done");
  $("reveal-button").textContent = queue.length > 1 ? "Next" : "Close";
}
$("reveal-button").addEventListener("click", () => {
  if (!$("reveal").classList.contains("done")) return endReveal();
  markSeen(queue.shift().name);
  if (queue.length) playReveal();
  else $("reveal").close();
});
$("reveal").addEventListener("close", () => {
  // Escape closes everything that was waiting.
  clearTimeout(finished);
  queue.forEach((extra) => markSeen(extra.name));
  queue = [];
  drawSlots();
  drawPlayer();
});

function drawBadges() {
  const limits = data.badge_rules;
  const cards = BADGES.map((badge, i) => {
    const { winners, rows } = data.badges[badge.id];
    const best = rows.find((row) => winners.includes(row.name));
    const holder = !best ? "Up for grabs" : winners.length > 3 ? `${winners.length} players` : safe(list(winners));
    const stat = best ? badge.holder(best.value, limits) : badge.needs(limits);
    return `<button class="badge" ${place(i, 1)} data-badge="${badge.id}" aria-expanded="${badge.id === openBadge}">${scalloped(badge)}<span class="label">${badge.name}</span><span class="holder">${holder}</span><span class="stat">${stat}</span><span class="line">${badge.line}</span></button>`;
  }).join("");

  let detail = "";
  const index = BADGES.findIndex((badge) => badge.id === openBadge);
  if (index >= 0) {
    const badge = BADGES[index];
    const card = data.badges[badge.id];
    const rows = card.rows.length
      ? topRows(card, badge.value, isFinal() ? "Winner" : "Holder", (row) => `<small>${badge.row(row)}</small>`)
      : '<p class="aside">Nobody qualifies yet.</p>';
    detail = `<div id="badge-detail" ${place(index, 2)}><h3>${badge.name}</h3><p>${badge.rule(limits)}</p>${rows}</div>`;
  }
  $("badges").innerHTML = cards + detail;
}

// --- Race chart -------------------------------------------------------------

const svg = document.querySelector("#chart svg");
let chart; // sizes from the last drawing, used by the pointer

function raceNote() {
  const rules = data.rules;
  return {
    grind: `Achievements unlocked, up to ${rules.grind_max_per_game} per game.`,
    connoisseur: `Points for each player’s ${rules.connoisseur_best_season} rarest unlocks.`,
    finisher: "Milestones reached on the way to finishing games.",
  }[raceTitle];
}

function drawChart() {
  // Someone Steam has never let us read has no line to draw.
  const players = data.players.filter((p) => p.last_success || p.unlock_count);
  const top = Math.max(0, ...players.map((p) => p.scores[raceTitle]));
  $("race-empty").hidden = top > 0;
  $("chart").hidden = top === 0;
  $("race-empty").textContent = "Nobody has scored here yet. The lines start with the first one.";
  if (top === 0) return;

  // Every line starts at 0 on the first day of the season.
  const times = [data.start, ...data.race_times];
  const values = (p) => [0, ...p.race[raceTitle]];
  const last = times[times.length - 1];
  const until = Math.min(data.end, Math.max(last, data.start + 28 * DAY));

  const width = svg.clientWidth, height = svg.clientHeight;
  const left = 38, right = 146, above = 12, below = 28;
  const max = top * 1.05;
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500].find((s) => max / s <= 6) || 1000;
  const x = (time) => left + ((time - data.start) / (until - data.start)) * (width - left - right);
  const y = (value) => height - below - (value / max) * (height - above - below);
  let out = "";

  for (let value = 0; value <= max; value += step) {
    out += `<line x1="${left}" x2="${width - right}" y1="${y(value)}" y2="${y(value)}" stroke="var(--line)"/><text x="${left - 8}" y="${y(value) + 5}" text-anchor="end">${value}</text>`;
  }
  // Month names along the bottom, skipping some when they would touch.
  const months = [];
  const year = new Date((data.start + DAY) * 1000).getUTCFullYear();
  for (let m = 0; m < 24; m++) {
    const time = Date.UTC(year, m, 1, 8) / 1000;
    if (time >= data.start - DAY && time < until) months.push(time);
  }
  const every = Math.ceil(months.length / Math.max(1, Math.floor((width - left - right) / 44)));
  months.forEach((time, i) => {
    if (i % every === 0) out += `<text x="${x(time)}" y="${height - 6}">${inZone(time + DAY, { month: "short" })}</text>`;
  });

  for (const p of players) {
    const points = values(p).map((v, i) => `${x(times[i]).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    out += `<polyline fill="none" stroke="${p.color}" stroke-width="2.5" stroke-linejoin="round" points="${points}"/>`;
  }

  // Names at the line ends, pushed apart so they never overlap.
  const ends = players.map((p) => ({ p, y: y(p.scores[raceTitle]) })).sort((a, b) => a.y - b.y);
  ends.forEach((end, i) => { end.label = i ? Math.max(end.y, ends[i - 1].label + 18) : end.y; });
  let limit = height - below;
  for (const end of [...ends].reverse()) {
    end.label = Math.min(end.label, limit);
    limit = end.label - 18;
  }
  const edge = x(last);
  for (const end of ends) {
    const name = end.p.name.length > 16 ? end.p.name.slice(0, 15) + "…" : end.p.name;
    out += `<circle cx="${edge}" cy="${end.y}" r="4.5" fill="${end.p.color}" stroke="var(--bg)" stroke-width="2"/><path d="M${edge + 6} ${end.y}L${edge + 15} ${end.label}" stroke="${end.p.color}" stroke-width="1.5"/><text class="end" x="${edge + 19}" y="${end.label + 5}">${safe(name)}</text>`;
  }
  svg.innerHTML = out + `<line id="hair" stroke="var(--dim)" y1="${above}" y2="${height - below}" visibility="hidden"/>`;
  chart = { players, times, values, x, width };
}

function showTip(event) {
  if (!chart) return;
  const pointer = event.clientX - svg.getBoundingClientRect().left;
  let nearest = 0;
  chart.times.forEach((time, i) => {
    if (Math.abs(chart.x(time) - pointer) < Math.abs(chart.x(chart.times[nearest]) - pointer)) nearest = i;
  });
  const at = chart.x(chart.times[nearest]);
  $("hair").setAttribute("x1", at);
  $("hair").setAttribute("x2", at);
  $("hair").setAttribute("visibility", "visible");
  const rows = chart.players.map((p) => [p, chart.values(p)[nearest]]).sort((a, b) => b[1] - a[1]);
  const tip = $("tip");
  tip.hidden = false;
  tip.innerHTML = `<b>${shortDay(chart.times[nearest])}</b>` + rows.map(([p, value]) => `<div>${dot(p)}<span>${safe(p.name)}</span><span>${show(value, raceTitle)}</span></div>`).join("");
  tip.style.left = (at > chart.width / 2 ? at - tip.offsetWidth - 12 : at + 12) + "px";
}

function hideTip() {
  $("tip").hidden = true;
  if ($("hair")) $("hair").setAttribute("visibility", "hidden");
}

function drawRace() {
  $("race-tabs").innerHTML = TITLES.map((t) => `<button data-title="${t.id}" aria-pressed="${t.id === raceTitle}">${t.name}</button>`).join("");
  $("race-note").textContent = raceNote();
  hideTip();
  drawChart();
}

// --- Standings and months ---------------------------------------------------

function statusNote(p) {
  if (p.updating || isFinal()) return "";
  return p.last_success ? `Not updating since ${shortDay(p.last_success)}` : "Waiting for Steam settings";
}

function drawStandings() {
  const heads = TITLES.map((t) => `<th class="num"${t.id === sortTitle ? ' aria-sort="descending"' : ""}><button data-title="${t.id}">${t.name.slice(4)}</button></th>`).join("");
  const rows = ranked(sortTitle).map((p) => {
    const note = statusNote(p);
    const cells = TITLES.map((t) => {
      const value = show(p.scores[t.id], t.id);
      return `<td class="num">${t.id === sortTitle ? `<b>${value}</b>` : value}</td>`;
    }).join("");
    return `<tr><td><button class="name" data-player="${data.players.indexOf(p)}">${dot(p)}<span>${safe(p.name)}${data.triple_threats.includes(p.name) ? ' <span class="pill">Triple threat</span>' : ""}${note ? `<span class="tag">${note}</span>` : ""}</span></button></td>${cells}</tr>`;
  }).join("");
  $("standings").innerHTML = `<thead><tr><th>Player</th>${heads}</tr></thead><tbody>${rows}</tbody>`;
}

function drawMonths() {
  const rows = [...data.months].reverse().map((month) => {
    const [year, number] = month.month.split("-");
    const label = inZone(Date.UTC(year, number - 1, 15) / 1000, { month: "short" });
    const cells = TITLES.map((t) => {
      const names = month.winners[t.id];
      if (!names.length) return '<td><span class="tag">Nobody</span></td>';
      const who = names.length > 2 ? `<span class="name">${names.length}-way tie</span>` : names.map(nameTag).join("");
      return `<td>${who}<span class="tag">${show(month.scores[names[0]][t.id], t.id)}</span></td>`;
    }).join("");
    return `<tr><td>${label}${month.finished ? "" : '<span class="tag">so far</span>'}</td>${cells}</tr>`;
  }).join("");
  $("months").innerHTML = `<thead><tr><th>Month</th>${TITLES.map((t) => `<th>${t.name.slice(4)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody>`;
}

// --- Unlock lists and player pages ------------------------------------------

const tierTag = (tier) => (tier ? `<b class="tier ${tier}">${tier}</b> ` : "");

// A rare find gets a card of its own at the top of the feed.
function alertRow(alert) {
  const text = `<span>${tierTag(alert.tier)}</span><strong>${safe(alert.player)} ${isFinal() ? "got" : "just got"} a ${alert.percent}% achievement</strong><span>${safe(alert.name)}</span><br><small>${safe(alert.game)}, ${shortDay(alert.time)}</small>`;
  if (!alert.description) return `<li class="alert">${text}</li>`;
  return `<li class="alert"><details><summary>${text}</summary><p>${safe(alert.description)}</p></details></li>`;
}

function unlockRow(unlock, who) {
  const rarity = unlock.percent === null ? "rarity to come" : `${unlock.percent}% have it`;
  const line = `<span class="right">${tierTag(unlock.tier)}${rarity}</span>${safe(unlock.name)}<br><small>${who ? safe(who) + " in " : ""}${safe(unlock.game)}, ${shortDay(unlock.time)}</small>`;
  // Descriptions can spoil a story, so they wait behind a tap.
  if (!unlock.description) return `<li>${line}</li>`;
  return `<li><details><summary>${line}</summary><p>${safe(unlock.description)}</p></details></li>`;
}

const rowsOr = (rows, message) => rows.join("") || `<li class="empty">${message}</li>`;

function drawFeed() {
  const all = data.players.flatMap((p) => p.recent.map((unlock) => ({ unlock, name: p.name })));
  all.sort((a, b) => b.unlock.time - a.unlock.time);
  const alerted = ({ unlock, name }) =>
    data.alerts.some((a) => a.player === name && a.time === unlock.time && a.game === unlock.game && a.name === unlock.name);
  const rows = all.filter((row) => !alerted(row)).slice(0, 12 - data.alerts.length);
  $("tiers").innerHTML = Object.entries(data.tiers).sort((a, b) => b[1] - a[1]).map(([tier, limit]) => `<span>${tierTag(tier)}${limit}% or less</span>`).join("");
  $("feed").innerHTML = rowsOr([...data.alerts.map(alertRow), ...rows.map((row) => unlockRow(row.unlock, row.name))], "The first unlock of the season will show up here.");
}

const ordinal = (n) => n + (["th", "st", "nd", "rd"][n % 100 > 10 && n % 100 < 14 ? 0 : n % 10] || "th");
const titleOf = (id) => TITLES.find((title) => title.id === id);
const badgeOf = (id) => BADGES.find((badge) => badge.id === id);
const monthName = (month) => inZone(Date.UTC(month.slice(0, 4), month.slice(5) - 1, 15) / 1000, { month: "short" });

// Four good things about anyone, trophies or not.
function drawHighlights(p) {
  const { standing, best_day: day, rarest, top_games: games } = p;
  const cards = [];
  if (standing) {
    const title = titleOf(standing.title);
    const gap = `${show(standing.gap, title.id)} ${title.unit}${standing.gap === 1 ? "" : "s"}`;
    const how = standing.tied ? "tied" : standing.rank > 1 ? `${gap} from moving up` : `${gap} ahead`;
    cards.push(["Best standing", ordinal(standing.rank), `in ${title.name}, ${how}`]);
  }
  if (day) cards.push(["Best day", plural(day.unlocks, "unlock"), `in 24 hours, ${shortDay(day.time)}`]);
  if (rarest.length) cards.push(["Rarest unlock", `${rarest[0].percent}%`, `${rarest[0].name} in ${rarest[0].game}`]);
  if (games.length) cards.push(["Signature game", games[0].game, plural(games[0].unlocks, "unlock")]);
  $("highlights").innerHTML = cards.map(([label, big, small]) => `<div><span>${label}</span><strong>${safe(big)}</strong><span>${safe(small)}</span></div>`).join("");
}

const trophy = (icon, name, note, faded) =>
  `<li${faded ? ' class="faded"' : ""}>${icon}<span><b>${safe(name)}</b><small>${safe(note)}</small></span></li>`;

function monthTrophies(months, name = (title) => title.name) {
  return TITLES.filter((title) => months[title.id].length).map((title) => {
    const won = months[title.id];
    return trophy(medallion(title), `${name(title)}${won.length > 1 ? ` × ${won.length}` : ""}`, won.map(monthName).join(", "));
  });
}

function drawShelf(p) {
  const { titles, badges, past_badges: past, months } = p.trophies;
  const titleTrophies = (ids, final) => ids.map((id) => trophy(medallion(titleOf(id)), titleOf(id).name, final ? "Champion" : "On track"));
  // A hidden badge stays off the shelf until this visitor has seen it open.
  const waiting = unseen().map((extra) => extra.name);
  const found = extras().filter((extra) => !waiting.includes(extra.name) && winners(extra).includes(p.name));
  const groups = [
    ["Season title", titleTrophies(titles, isFinal())],
    ["Badges", [
      ...badges.map((b) => trophy(scalloped(badgeOf(b.id)), badgeOf(b.id).name, isFinal() ? "Winner" : `Since ${shortDay(b.since)}`)),
      ...found.map((extra) => trophy(scalloped(extra), extra.name, "Found it")),
    ]],
    ["Monthly wins", monthTrophies(months)],
    ["Used to hold", past.map((b) => trophy(scalloped(badgeOf(b.id)), badgeOf(b.id).name, `For ${plural(b.days, "day")}`, true))],
    ...(p.earlier || []).map((old) => [
      `${old.season}${old.preseason ? " preseason" : ""}`,
      [
        ...titleTrophies(old.titles, old.final),
        ...old.badges.map((b) => trophy(scalloped(badgeOf(b.id)), badgeOf(b.id).name, old.final ? "Winner" : "Holder")),
        ...monthTrophies(old.months, (title) => `Monthly ${title.name.slice(4)}`),
      ],
    ]),
  ].filter(([, items]) => items.length);

  let next = "";
  if (![titles, badges, found, ...Object.values(months)].some((won) => won.length) && !isFinal()) {
    const c = p.closest;
    const prize = c && (c.kind === "badge" ? badgeOf(c.id) : titleOf(c.id));
    const value = (v) => (c.kind === "badge" ? prize.value(v) : `${show(v, c.id)} ${prize.unit}s`);
    next = c ? `<p class="next">Closest to winning: <b>${prize.name}</b>, with ${value(c.value)}. The leader has ${value(c.best)}.</p>` : '<p class="next">The shelf is ready. The first unlock gets things started.</p>';
  }
  $("shelf").innerHTML = next + groups.map(([name, items]) => `<div><h4>${safe(name)}</h4><ul>${items.join("")}</ul></div>`).join("");
}

function drawPlayer() {
  const p = data.players[shownPlayer];
  $("player-tabs").innerHTML = data.players.map((q, i) => `<button data-player="${i}" aria-pressed="${i === shownPlayer}">${dot(q)}${safe(q.name)}</button>`).join("");

  $("player-status").hidden = p.updating || isFinal();
  $("player-status").textContent = p.last_success
    ? `New unlocks aren’t coming through since ${shortDay(p.last_success)}. Everything recorded before then still counts.`
    : "Steam isn’t sharing this player’s achievements yet. In Steam’s privacy settings, “Game details” needs to be Public.";

  $("player-count").textContent = `${plural(p.unlock_count, "unlock")} in ${plural(p.game_count, "game")} this season${p.finished_count ? `, with ${plural(p.finished_count, "game")} finished` : ""}.`;
  drawHighlights(p);
  drawShelf(p);
  $("recent").innerHTML = rowsOr(p.recent.slice(0, 10).map((u) => unlockRow(u)), "Nothing yet this season.");
  $("rarest").innerHTML = rowsOr(p.rarest.map((u) => unlockRow(u)), "Nothing yet this season.");
  const most = p.top_games.length ? p.top_games[0].unlocks : 1;
  $("games").innerHTML = p.top_games.map((g) => `<div class="bar"><span>${safe(g.game)}</span><i style="width:${(g.unlocks / most) * 100}%;background:${p.color}"></i><b>${g.unlocks}</b></div>`).join("") || '<p class="empty">Nothing yet this season.</p>';
  $("milestones").innerHTML = rowsOr(p.milestones.slice(0, 8).map((m) => `<li><span class="right">${shortDay(m.time)}</span>${m.percent === 100 ? "Finished" : m.percent + "% of"} ${safe(m.game)}</li>`), "None yet this season.");
}

function drawRules() {
  const r = data.rules;
  const marks = r.finisher_milestones.map((m) => m + "%");
  // The same sum as rarity_points() in score.py, for the examples.
  const worth = (percent) => +Math.log2(100 / percent).toFixed(1);
  const rare = r.rarity_floor_percent;
  const rules = [
    ["The Grind", `Unlock the most achievements. Each one is worth 1 point, and any one game can give you up to ${r.grind_max_per_game}.`],
    ["The Connoisseur", `Unlock the rarest achievements. Rarity is Steam’s own number: the share of everyone on Steam with the game who has that achievement, not just us. The rarer it is, the more it’s worth: ${worth(50)} point if 50% have it, ${worth(10)} if 10% do, ${worth(1)} if 1% do, and ${worth(rare)} at most (${rare}% or fewer). Your ${r.connoisseur_best_season} rarest of the season are added up, or your ${r.connoisseur_best_month} rarest for a monthly win.`],
    ["The Finisher", `Get furthest through your games. You earn 1 point each time you reach ${marks.slice(0, -1).join(", ")} or ${marks[marks.length - 1]} of a game’s achievements. Progress from earlier years helps you get there, but only milestones reached this season score. The game needs at least ${r.finisher_min_achievements} achievements.`],
    ["One title each", "Nobody can win two season titles. If you lead more than one, you get the one where your lead over second place is biggest, by percentage. The others go to the best of the remaining players. Ties share the title, and you can win as many months as you like."],
    ["Badges", "These are for fun and don’t affect the titles. Tap a badge at the top of the page to see how to win it. You can hold as many as you like."],
    ["What counts", "Achievements unlocked from January 1 to December 31, Pacific time. Scores update once a day."],
  ];
  $("rules").innerHTML = rules.map(([name, text]) => `<div><h3>${name}</h3><p>${text}</p></div>`).join("");
  if (data.excluded.length) {
    $("excluded").innerHTML = "<h3>Games that don’t count</h3>" + data.excluded.map((g) => `<p>${safe(g.game)}: ${safe(g.reason)}</p>`).join("");
  }
}

// --- Clicks -----------------------------------------------------------------

function onButton(id, action) {
  $(id).addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    action(button.dataset);
    // Redrawing replaces the button, so put the keyboard focus back on the new one.
    const key = Object.keys(button.dataset)[0];
    const again = $(id).querySelector(`[data-${key}="${button.dataset[key]}"]`);
    if (again) again.focus({ preventScroll: true });
  });
}

onButton("slots", ({ slot, replay }) => {
  if (replay) {
    queue = [extras()[replay]];
    playReveal();
  } else {
    openSlot = slot === openSlot ? "" : slot;
    drawSlots();
  }
});
onButton("badges", ({ badge }) => { openBadge = badge === openBadge ? "" : badge; drawBadges(); });
$("titles").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  sortTitle = button.dataset.title;
  drawStandings();
  $("full-standings").scrollIntoView();
});
onButton("race-tabs", ({ title }) => { raceTitle = title; drawRace(); });
onButton("player-tabs", ({ player: index }) => { shownPlayer = Number(index); drawPlayer(); });
onButton("standings", ({ title, player: index }) => {
  if (title) {
    sortTitle = title;
    drawStandings();
  } else {
    shownPlayer = Number(index);
    drawPlayer();
    $("player").scrollIntoView();
  }
});
svg.addEventListener("pointermove", showTip);
svg.addEventListener("pointerdown", showTip);
svg.addEventListener("pointerleave", hideTip);

// --- Start ------------------------------------------------------------------

async function start() {
  // The preview for friends carries its scores inside the page.
  const inside = $("scores");
  if (inside) return begin(JSON.parse(inside.textContent));
  const asked = (new URLSearchParams(location.search).get("season") || "").match(/^\d{4}$/);
  let scores;
  try {
    // "no-cache" asks the server for a newer copy each visit.
    let reply = await fetch(asked ? `data-${asked}.json` : "data.json", { cache: "no-cache" });
    // Only earlier seasons have a file of their own. Anything else goes to the main page.
    if (asked && reply.status === 404) reply = await fetch("data.json", { cache: "no-cache" });
    if (!reply.ok) throw new Error(`HTTP ${reply.status}`);
    scores = await reply.json();
  } catch (error) {
    $("headline").textContent = "The scores didn’t load";
    $("updated").textContent = "Check your connection and reload the page.";
    return;
  }
  begin(scores);
}

function begin(scores) {
  data = scores;
  data.players.forEach((p, i) => { p.color = `var(--c${i % 8})`; });
  $("main").hidden = false;
  drawTop();
  drawRace();
  drawStandings();
  drawMonths();
  drawFeed();
  drawPlayer();
  drawRules();
  new ResizeObserver(() => { hideTip(); drawChart(); }).observe(svg);
  queue = unseen();
  if (queue.length) playReveal();
}

start();
