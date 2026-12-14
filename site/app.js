import {
  h, pct, outcomeBar, outcomeLegend, lineChart, groupedColumns, horizontalBars,
  calibrationChart, sparkline, tableView, withTip, hideTip,
} from "./charts.js";

const REPO = "https://github.com/brandonsam18/match-outcome-predictor";
let DATA;
let TEAMS = {};

// ------------------------------------------------------------------ helpers

const LABELS = ["H", "D", "A"];
const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" });
const longFmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });

function luminance(hex) {
  const n = parseInt(hex.slice(1), 16);
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

function badge(name, size = "") {
  const t = TEAMS[name] || { short: name.slice(0, 3).toUpperCase(), color: "#666666" };
  return h("span", {
    class: `badge ${size} ${luminance(t.color) > 0.45 ? "light-ink" : ""}`,
    style: { "--c": t.color }, "aria-hidden": "true", text: t.short,
  });
}

function formPills(form) {
  return h("span", { class: "form", "aria-label": `Last ${form.length}: ${form.map((f) => f.result).join(" ")}` },
    form.map((f) => withTip(h("span", { class: f.result, text: f.result }),
      `GW${f.gameweek} · ${f.venue === "H" ? "vs" : "at"} ${f.opponent}`,
      [{ label: "Score", value: f.score }])));
}

function pickName(fx, pick = fx.pick) {
  return pick === "H" ? fx.home : pick === "A" ? fx.away : "Draw";
}

function confidence(p) {
  const m = Math.max(...p);
  if (m >= 0.6) return h("span", { class: "chip accent", text: "Strong favourite" });
  if (m >= 0.45) return h("span", { class: "chip", text: "Favourite" });
  return h("span", { class: "chip", text: "Toss-up" });
}

const ordinal = (n) => n + (["th", "st", "nd", "rd"][((n % 100) - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
const signed = (v, d = 0) => {
  const r = +v.toFixed(d);
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${Math.abs(r).toFixed(d)}`;
};

function pageHead(title, sub, ...extra) {
  return h("div", { class: "page-head" },
    h("div", {}, h("h1", { text: title }), sub ? h("p", { text: sub }) : null), ...extra);
}

function section(title, sub, ...children) {
  return h("section", { class: "section" },
    h("div", { class: "section-head" }, h("h2", { text: title }), sub ? h("p", { text: sub }) : null),
    ...children);
}

// ------------------------------------------------------------------ Predictions

function fixtureCard(fx) {
  const ko = new Date(fx.kickoff);
  const home = TEAMS[fx.home], away = TEAMS[fx.away];
  const p = fx.p;
  const pickP = p[LABELS.indexOf(fx.pick)];

  const details = h("div", { class: "fixture-details", hidden: true });
  const detailRow = (label, l, r) => h("div", { class: "detail-row" }, h("div", {}, l), h("div", { class: "label", text: label }), h("div", {}, r));
  details.append(
    detailRow("Form", formPills(home.form), formPills(away.form)),
    detailRow("Elo rating", h("span", { class: "tnum", text: Math.round(home.elo) }), h("span", { class: "tnum", text: Math.round(away.elo) })),
    detailRow("League position", ordinal(home.position), ordinal(away.position)),
    detailRow("Output missing", pct(fx.home_missing), pct(fx.away_missing)),
  );
  const abs = (t) => (t.absences.length ? t.absences.slice(0, 3).map((a) => `${a.player} (${pct(a.chance)})`).join(", ") : "None of note");
  details.append(
    h("div", { class: "absences" }, h("strong", { text: `${fx.home} out: ` }), abs(home)),
    h("div", { class: "absences" }, h("strong", { text: `${fx.away} out: ` }), abs(away)),
    h("a", { href: `#match-lab?home=${encodeURIComponent(fx.home)}&away=${encodeURIComponent(fx.away)}`, class: "muted", style: { fontSize: "13px" }, text: "Compare in Match Lab →", onclick: (e) => e.stopPropagation() }),
  );

  const card = h("article", { class: "card fixture", tabindex: "0", role: "button", "aria-expanded": "false",
    "aria-label": `${fx.home} vs ${fx.away}. Show details` },
    h("div", { class: "meta" },
      h("span", { text: `${dayFmt.format(ko)} · ${timeFmt.format(ko)}` }),
      confidence(p)),
    h("div", { class: "teams" },
      h("div", { class: "team" }, badge(fx.home), h("div", {}, h("div", { class: "name", text: fx.home }), h("div", { class: "small", text: `${ordinal(home.position)} · ${home.points} pts` }))),
      h("span", { class: "vs", text: "vs" }),
      h("div", { class: "team away" }, badge(fx.away), h("div", {}, h("div", { class: "name", text: fx.away }), h("div", { class: "small", text: `${ordinal(away.position)} · ${away.points} pts` })))),
    outcomeBar(p, { home: fx.home, away: fx.away }),
    h("div", { class: "pick-row" },
      h("span", { class: "pick" }, "Pick: ", h("strong", { text: pickName(fx) }), ` · ${pct(pickP)}`),
      fx.market ? h("span", { class: "muted", style: { fontSize: "12px" }, text: `Bookmakers: ${pickName(fx, LABELS[fx.market.indexOf(Math.max(...fx.market))])} ${pct(Math.max(...fx.market))}` }) : null),
    fx.market ? h("div", { class: "market" }, h("span", { text: "Market" }), outcomeBar(fx.market, { home: fx.home, away: fx.away, size: "thin" })) : null,
    details,
  );
  const toggle = () => {
    details.hidden = !details.hidden;
    card.setAttribute("aria-expanded", String(!details.hidden));
  };
  card.addEventListener("click", toggle);
  card.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === card) { e.preventDefault(); toggle(); } });
  return card;
}

function seasonTiles() {
  const t = DATA.tracking.totals;
  const acc = t.all.correct / t.all.matches;
  const bookAcc = t.all.book_matches ? t.all.book_correct / t.all.book_matches : null;
  const live = t.live;
  const next = DATA.fixtures[0];
  return h("div", { class: "tiles" },
    h("div", { class: "card tile hero" },
      h("div", { class: "value", text: pct(acc, 1) }),
      h("div", {},
        h("div", { class: "label", text: `Correct picks this season` }),
        h("div", { class: "sub", text: `${t.all.correct} of ${t.all.matches} matches · random guessing: 33%` }),
        bookAcc != null ? h("div", { class: "sub", text: `Bookmakers' favourite: ${pct(bookAcc, 1)}` }) : null)),
    h("div", { class: "card tile" },
      h("div", { class: "label", text: "Live record" }),
      h("div", { class: "value", text: live.matches ? `${live.correct}/${live.matches}` : "–" }),
      h("div", { class: "sub", text: "Logged before kickoff" })),
    h("div", { class: "card tile" },
      h("div", { class: "label", text: "Next kickoff" }),
      h("div", { class: "value", text: next ? timeFmt.format(new Date(next.kickoff)) : "–" }),
      h("div", { class: "sub", text: next ? `${dayFmt.format(new Date(next.kickoff))} · ${next.home} v ${next.away}` : "No fixtures scheduled" })),
  );
}

function renderPredictions() {
  const gws = [...new Set(DATA.fixtures.map((f) => f.gameweek))];
  const view = [
    pageHead(gws.length ? `Gameweek ${gws[0]} predictions` : "Predictions",
      `Win, draw and loss probabilities for every upcoming Premier League match, from an XGBoost model trained on ${DATA.performance.training.matches.toLocaleString()} matches and adjusted for current injuries.`,
      outcomeLegend()),
    seasonTiles(),
  ];
  if (!gws.length) view.push(h("p", { class: "muted section", text: "No upcoming fixtures. Check back when the next round is scheduled." }));
  for (const gw of gws) {
    const fx = DATA.fixtures.filter((f) => f.gameweek === gw);
    view.push(
      h("div", { class: "gw-head" }, h("h2", { text: `Gameweek ${gw}` }), h("span", { class: "muted", text: `${fx.length} match${fx.length === 1 ? "" : "es"} · tap a match for team news and form` })),
      h("div", { class: "fixtures" }, fx.map(fixtureCard)),
    );
  }
  return view;
}

// ------------------------------------------------------------------ Match Lab

function renderMatchLab(params) {
  const names = DATA.teams.map((t) => t.name).sort();
  const first = DATA.fixtures[0];
  let home = names.includes(params.get("home")) ? params.get("home") : first?.home || names[0];
  let away = names.includes(params.get("away")) ? params.get("away") : first?.away || names[1];
  if (home === away) away = names.find((n) => n !== home);

  const result = h("div");
  const select = (id, value) => h("select", { class: "select", id }, names.map((n) => {
    const o = h("option", { value: n, text: n });
    if (n === value) o.selected = true;
    return o;
  }));
  const homeSel = select("lab-home", home), awaySel = select("lab-away", away);

  const update = () => {
    home = homeSel.value; away = awaySel.value;
    history.replaceState(null, "", `#match-lab?home=${encodeURIComponent(home)}&away=${encodeURIComponent(away)}`);
    result.replaceChildren(labResult(home, away));
  };
  homeSel.addEventListener("change", update);
  awaySel.addEventListener("change", update);
  const swap = h("button", { class: "swap", type: "button", "aria-label": "Swap home and away" });
  swap.innerHTML = '<svg viewBox="0 0 24 24"><path d="M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/></svg>';
  swap.addEventListener("click", () => { [homeSel.value, awaySel.value] = [awaySel.value, homeSel.value]; update(); });

  result.append(labResult(home, away));
  return [
    pageHead("Match Lab", "Pick any two Premier League teams to see how the model rates the matchup if they played on the next matchday, with today's form and injuries."),
    h("div", { class: "lab-controls" },
      h("div", { class: "field" }, h("label", { for: "lab-home", text: "Home team" }), homeSel),
      swap,
      h("div", { class: "field" }, h("label", { for: "lab-away", text: "Away team" }), awaySel)),
    result,
  ];
}

function labResult(home, away) {
  if (home === away) return h("div", { class: "card lab-result" }, h("p", { class: "muted", text: "Pick two different teams." }));
  const p = DATA.matrix[home][away];
  const H = TEAMS[home], A = TEAMS[away];
  const best = p.indexOf(Math.max(...p));
  const verdict = best === 0 ? `${home} win` : best === 2 ? `${away} win` : "Draw";

  const row = (label, hv, av, better = "high", fmt = (v) => v) => {
    const hb = better === "high" ? hv > av : hv < av, ab = better === "high" ? av > hv : av < hv;
    return h("tr", {},
      h("td", { class: hb ? "edge" : "", text: fmt(hv) }),
      h("td", { text: label }),
      h("td", { class: ab ? "edge" : "", text: fmt(av) }));
  };
  const gd = (t) => t.gf - t.ga;
  const scheduled = DATA.fixtures.find((f) => f.home === home && f.away === away);

  return h("div", { class: "card lab-result" },
    h("div", { class: "lab-teams" },
      h("div", { class: "lab-team" }, badge(home, "lg"), h("div", {}, h("div", { class: "name", text: home }), h("div", { class: "muted", text: `${ordinal(H.position)} · Elo ${Math.round(H.elo)}` }))),
      h("div", { class: "lab-verdict" }, h("div", { class: "eyebrow", text: "Most likely" }), h("div", { class: "big", text: pct(p[best]) }), h("div", { class: "muted", text: verdict })),
      h("div", { class: "lab-team away" }, badge(away, "lg"), h("div", {}, h("div", { class: "name", text: away }), h("div", { class: "muted", text: `${ordinal(A.position)} · Elo ${Math.round(A.elo)}` })))),
    h("div", {}, outcomeBar(p, { home, away, size: "lg" }), h("div", { style: { marginTop: "10px" } }, outcomeLegend(home, away))),
    scheduled ? h("p", { class: "muted", style: { fontSize: "13px" }, text: `This match is scheduled for gameweek ${scheduled.gameweek}. See it on the Predictions page.` }) : null,
    h("table", { class: "tape" }, h("tbody", {},
      row("League position", H.position, A.position, "low", ordinal),
      row("Points", H.points, A.points),
      row("Elo rating", Math.round(H.elo), Math.round(A.elo)),
      row("Goal difference", gd(H), gd(A), "high", (v) => signed(v)),
      row("Goals per game", H.gf / Math.max(H.played, 1), A.gf / Math.max(A.played, 1), "high", (v) => v.toFixed(2)),
      row("Conceded per game", H.ga / Math.max(H.played, 1), A.ga / Math.max(A.played, 1), "low", (v) => v.toFixed(2)),
      row("Output missing (injuries)", H.missing, A.missing, "low", (v) => pct(v)),
      h("tr", {}, h("td", {}, formPills(H.form)), h("td", { text: "Last 5" }), h("td", {}, formPills(A.form))),
    )),
  );
}

// ------------------------------------------------------------------ Power Rankings

function renderRankings() {
  const rows = DATA.teams.map((t) => {
    const hist = t.elo_history.map((e) => e.elo);
    const back = hist[Math.max(0, hist.length - 6)];
    return { ...t, change: t.elo - back, hist };
  });
  let sortKey = "elo", dir = -1;
  const tbody = h("tbody");
  const cols = [
    { key: "elo", label: "Elo", num: true },
    { key: "change", label: "Last 5", num: true },
    { key: "position", label: "Table", num: true },
    { key: "points", label: "Pts", num: true },
    { key: "missing", label: "Injury impact" },
  ];
  const head = h("tr", {},
    h("th", { text: "#" }), h("th", { text: "Team" }),
    h("th", { class: "num", "data-sort": "elo", text: "Elo" }),
    h("th", { class: "hide-sm", text: "Season trend" }),
    h("th", { class: "num", "data-sort": "change", text: "Last 5" }),
    h("th", { class: "num", "data-sort": "position", text: "Table" }),
    h("th", { class: "num hide-sm", text: "W-D-L" }),
    h("th", { class: "num hide-sm", text: "GD" }),
    h("th", { class: "num", "data-sort": "points", text: "Pts" }),
    h("th", { class: "hide-sm", text: "Form" }),
    h("th", { "data-sort": "missing", text: "Injury impact" }),
  );
  const draw = () => {
    rows.sort((a, b) => dir * (a[sortKey] - b[sortKey]) || a.name.localeCompare(b.name));
    head.querySelectorAll("th[data-sort]").forEach((th) => {
      if (th.dataset.sort === sortKey) th.setAttribute("aria-sort", dir < 0 ? "descending" : "ascending");
      else th.removeAttribute("aria-sort");
    });
    tbody.replaceChildren(...rows.map((t, i) => h("tr", {},
      h("td", { class: "rank", text: i + 1 }),
      h("td", {}, h("a", { class: "team-cell", href: `#match-lab?home=${encodeURIComponent(t.name)}`, style: { textDecoration: "none" } }, badge(t.name, "sm"), t.name)),
      h("td", { class: "num", style: { fontWeight: 600 }, text: Math.round(t.elo) }),
      h("td", { class: "hide-sm" }, sparkline(t.hist)),
      h("td", { class: `num ${t.change > 0.5 ? "delta-good" : t.change < -0.5 ? "delta-bad" : "muted"}`, text: signed(t.change) }),
      h("td", { class: "num", text: ordinal(t.position) }),
      h("td", { class: "num hide-sm muted", text: `${t.won}-${t.drawn}-${t.lost}` }),
      h("td", { class: "num hide-sm", text: signed(t.gf - t.ga) }),
      h("td", { class: "num", style: { fontWeight: 600 }, text: t.points }),
      h("td", { class: "hide-sm" }, formPills(t.form)),
      h("td", {}, withTip(h("span", {}, h("span", { class: "meter" }, h("span", { style: { width: `${Math.min(100, t.missing * 250)}%` } })), h("span", { class: "tnum muted", style: { fontSize: "13px" }, text: pct(t.missing) })),
        `${t.name} · unavailable`, t.absences.length ? t.absences.map((a) => ({ label: a.player, value: pct(a.chance) + " fit" })) : [{ label: "No key absences", value: "" }])),
    )));
  };
  head.addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort]");
    if (!th) return;
    const key = th.dataset.sort;
    if (key === sortKey) dir *= -1;
    else { sortKey = key; dir = key === "position" ? 1 : -1; }
    draw();
  });
  draw();
  void cols;
  return [
    pageHead("Power Rankings", "Teams ranked by Elo rating, the model's measure of underlying strength. It updates after every match, weighted by the margin of victory and the opponent's strength. Click a column to sort it."),
    h("div", { class: "card table-wrap" }, h("table", { class: "data" }, h("thead", {}, head), tbody)),
    h("p", { class: "muted", style: { fontSize: "13px", marginTop: "12px" },
      text: `"Last 5" is the Elo change over each team's last five matches. "Injury impact" is the share of the team's season output (FPL points) that is currently unavailable. In predictions it lowers the team's Elo by up to ${DATA.injury_elo_scale} points.` }),
  ];
}

// ------------------------------------------------------------------ Track Record

function renderTrackRecord() {
  const tr = DATA.tracking;
  const perf = DATA.performance;
  const t = tr.totals;
  const acc = t.all.correct / t.all.matches;
  const bookAcc = t.all.book_matches ? t.all.book_correct / t.all.book_matches : null;
  const avgLL = tr.matches.reduce((s, m) => s + m.log_loss, 0) / tr.matches.length;

  // Running accuracy by gameweek.
  let c = 0, n = 0, bc = 0, bn = 0;
  const running = tr.gameweeks.map((g) => {
    c += g.correct; n += g.matches; bc += g.book_correct; bn += g.book_matches;
    return { gw: g.gameweek, model: c / n, book: bn ? bc / bn : null, gwAcc: g.correct / g.matches, matches: g.matches, live: g.live };
  });
  const runChart = h("div", { class: "chart" });
  const series = [{ label: "Model", short: "Model", color: "--s1", values: running.map((r) => ({ x: r.gw, y: r.model })) }];
  const bookVals = running.filter((r) => r.book != null).map((r) => ({ x: r.gw, y: r.book }));
  if (bookVals.length) series.push({ label: "Bookmakers' favourite", short: "Bookmakers", color: "--s2", values: bookVals });

  // Results table with filters.
  const tbody = h("tbody");
  let filter = "all";
  const gwSel = h("select", { class: "select sm", "aria-label": "Gameweek" },
    h("option", { value: "", text: "All gameweeks" }),
    [...tr.gameweeks].reverse().map((g) => h("option", { value: g.gameweek, text: `Gameweek ${g.gameweek}` })));
  const drawRows = () => {
    const gw = gwSel.value ? +gwSel.value : null;
    const ms = tr.matches.filter((m) => (!gw || m.gameweek === gw) && (filter === "all" || (filter === "right") === m.correct)).slice().reverse();
    tbody.replaceChildren(...ms.slice(0, 120).map((m) => {
      const pp = m.p[LABELS.indexOf(m.pick)];
      return h("tr", {},
        h("td", { class: "num muted", text: m.gameweek ?? "" }),
        h("td", {}, h("span", { class: "team-cell", style: { fontWeight: 500 } }, badge(m.home, "sm"), `${m.home} v ${m.away}`, badge(m.away, "sm"))),
        h("td", { class: "num", style: { fontWeight: 600 }, text: m.score }),
        h("td", {}, `${pickName(m)} `, h("span", { class: "muted tnum", text: pct(pp) })),
        h("td", {}, h("span", { class: `result-mark ${m.correct ? "ok" : "no"}`, "aria-label": m.correct ? "Correct" : "Wrong", text: m.correct ? "✓" : "✗" })),
        h("td", { class: "hide-sm" }, m.book_correct == null ? h("span", { class: "muted", text: "–" }) : h("span", { class: `result-mark ${m.book_correct ? "ok" : "no"}`, text: m.book_correct ? "✓" : "✗" })),
        h("td", { class: "hide-sm" }, h("span", { class: `chip ${m.source === "live" ? "accent" : ""}`, text: m.source === "live" ? "Live" : "Replay" })),
      );
    }));
  };
  const seg = h("div", { class: "seg", role: "group", "aria-label": "Filter results" },
    [["all", "All"], ["right", "Correct"], ["wrong", "Wrong"]].map(([k, label]) => {
      const b = h("button", { type: "button", "aria-pressed": String(k === filter), text: label });
      b.addEventListener("click", () => { filter = k; seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b))); drawRows(); });
      return b;
    }));
  gwSel.addEventListener("change", drawRows);
  drawRows();

  const view = [
    pageHead(`Track record ${DATA.season}`, "Every prediction is scored against the real result. Live predictions are logged before kickoff and never changed afterwards. Earlier gameweeks are replayed walk-forward: the model is retrained each week using only matches played before it."),
    h("div", { class: "tiles" },
      h("div", { class: "card tile hero" },
        h("div", { class: "value", text: pct(acc, 1) }),
        h("div", {}, h("div", { class: "label", text: "Season accuracy" }), h("div", { class: "sub", text: `${t.all.correct} of ${t.all.matches} results called correctly` }))),
      h("div", { class: "card tile" },
        h("div", { class: "label", text: "vs bookmakers" }),
        h("div", { class: `value ${bookAcc != null && acc >= bookAcc ? "delta-good" : ""}`, text: bookAcc != null ? `${signed((acc - bookAcc) * 100, 1)} pts` : "–" }),
        h("div", { class: "sub", text: bookAcc != null ? `Bookmakers' favourite won ${pct(bookAcc, 1)}` : "" })),
      h("div", { class: "card tile" },
        h("div", { class: "label", text: "Log loss" }),
        h("div", { class: "value", text: avgLL.toFixed(3) }),
        h("div", { class: "sub", text: "Lower is better · guessing 1.099" }))),
    section("Running accuracy", "Share of correct picks so far, gameweek by gameweek",
      h("div", { class: "card card-pad" }, runChart,
        h("div", { class: "chart-foot" },
          h("div", { class: "legend" },
            h("span", {}, h("i", { class: "line", style: { background: "var(--s1)" } }), "Model"),
            bookVals.length ? h("span", {}, h("i", { class: "line", style: { background: "var(--s2)" } }), "Bookmakers' favourite") : null,
            h("span", {}, h("i", { class: "dash", style: { color: "var(--text-3)" } }), "Random guess")),
          tableView(
            [{ key: "gw", label: "Gameweek", num: true }, { key: "matches", label: "Matches", num: true },
             { key: "gwAcc", label: "Gameweek accuracy", num: true, format: (v) => pct(v) },
             { key: "model", label: "Model (running)", num: true, format: (v) => pct(v, 1) },
             { key: "book", label: "Bookmakers (running)", num: true, format: (v) => pct(v, 1) },
             { key: "live", label: "Live picks", num: true }], running)))),
    section("Every result", null,
      h("div", { class: "filters" }, seg, gwSel),
      h("div", { class: "card table-wrap" }, h("table", { class: "data" },
        h("thead", {}, h("tr", {},
          h("th", { class: "num", text: "GW" }), h("th", { text: "Match" }), h("th", { class: "num", text: "Score" }),
          h("th", { text: "Pick" }), h("th", { text: "Model" }), h("th", { class: "hide-sm", text: "Bookies" }), h("th", { class: "hide-sm", text: "Type" }))),
        tbody))),
  ];

  if (perf.seasons) {
    const seasonsChart = h("div", { class: "chart" }), cumChart = h("div", { class: "chart" });
    const calChart = h("div", { class: "chart" }), impChart = h("div", { class: "chart" });
    const keys = [{ key: "xgboost", label: "XGBoost", color: "--s1" }, { key: "bookmaker", label: "Bookmakers", color: "--s2" }, { key: "logistic", label: "Logistic regression", color: "--s3" }];
    const legend = h("div", { class: "legend" }, keys.map((k) => h("span", {}, h("i", { style: { background: `var(${k.color})` } }), k.label)));
    view.push(
      section("Past seasons", `Walk-forward backtest on ${perf.backtest_matches.toLocaleString()} matches (${perf.backtest_seasons.join(", ")}), retraining before every matchweek`,
        h("div", { class: "grid-2" },
          h("div", { class: "card card-pad" }, h("h3", { text: "Accuracy by season" }), h("div", { style: { height: "12px" } }), seasonsChart,
            h("div", { class: "chart-foot" }, legend,
              tableView([{ key: "season", label: "Season" }, ...keys.map((k) => ({ key: k.key, label: k.label, num: true, format: (v) => pct(v, 1) })), { key: "matches", label: "Matches", num: true }], perf.seasons))),
          h("div", { class: "card card-pad" }, h("h3", { text: "Does it improve as the season goes on?" }), h("div", { style: { height: "12px" } }), cumChart,
            h("div", { class: "chart-foot" }, h("span", { class: "muted", style: { fontSize: "12.5px" }, text: "Cumulative accuracy, all backtested seasons pooled" }),
              tableView([{ key: "matchweeks", label: "Matchweeks" }, ...keys.map((k) => ({ key: k.key, label: k.label, num: true, format: (v) => pct(v, 1) }))], perf.phases, "Show by phase"))))),
      section("Under the hood", null,
        h("div", { class: "grid-2" },
          h("div", { class: "card card-pad" }, h("h3", { text: "Are the probabilities honest?" }),
            h("p", { class: "muted", style: { fontSize: "13px", margin: "4px 0 12px" }, text: "When the model says 40%, does it happen about 40% of the time? Points on the dashed line mean perfectly calibrated probabilities." }),
            calChart,
            tableView([{ key: "predicted", label: "Predicted", num: true, format: (v) => pct(v, 1) }, { key: "actual", label: "Actual", num: true, format: (v) => pct(v, 1) }, { key: "n", label: "Outcomes", num: true }], perf.calibration)),
          h("div", { class: "card card-pad" }, h("h3", { text: "What drives the predictions" }),
            h("p", { class: "muted", style: { fontSize: "13px", margin: "4px 0 12px" }, text: "XGBoost feature importance (share of total gain), top 10" }),
            impChart))),
    );
    requestAnimationFrame(() => {
      groupedColumns(seasonsChart, perf.seasons.map((s) => ({ label: s.season, values: s })), keys, { yMin: 0, yMax: 0.7, ariaLabel: "Accuracy by season" });
      lineChart(cumChart, keys.map((k) => ({ label: k.label, short: k.key === "logistic" ? "Logistic" : k.label, color: k.color, values: perf.cumulative.filter((c) => c.matchweek >= 5).map((c) => ({ x: c.matchweek, y: c[k.key] })) })),
        { xLabel: "Matchweek", tooltipTitle: (x) => `After matchweek ${x}`, height: 260, ariaLabel: "Cumulative accuracy by matchweek" });
      calibrationChart(calChart, perf.calibration);
      horizontalBars(impChart, perf.feature_importance.map((f) => ({ label: f.feature, value: f.importance })), { valueLabel: "Importance", ariaLabel: "Feature importance" });
    });
  }

  requestAnimationFrame(() => lineChart(runChart, series, {
    xLabel: "Gameweek", yMin: 0.2, yMax: 0.8, refs: [{ y: 1 / 3, label: "Guess" }], noEndLabels: false,
    tooltipTitle: (x) => {
      const r = running.find((r) => r.gw === x);
      return `Gameweek ${x} · ${r.matches} matches${r.live ? ` (${r.live} live)` : ""}`;
    },
    ariaLabel: "Running accuracy by gameweek, model versus bookmakers",
  }));
  return view;
}

// ------------------------------------------------------------------ How it works

function renderHow() {
  const perf = DATA.performance;
  const steps = [
    ["Collect", "25 seasons of results, shots and odds from football-data.co.uk, plus live injuries and fixtures from the Fantasy Premier League API."],
    ["Engineer", `${perf.training.features} pre-match features: Elo strength, recent form, season stats, head-to-head and rest. Each is computed only from earlier matches.`],
    ["Train", `XGBoost multi-class model on ${perf.training.matches.toLocaleString()} matches since ${perf.training.first_season}, weighting recent seasons more heavily.`],
    ["Predict", "Home, draw and away probabilities for each fixture, with Elo lowered for injured and suspended players."],
    ["Track", "A daily GitHub Action scores results, logs new predictions before kickoff and redeploys this site."],
  ];
  return [
    pageHead("How it works", "An end-to-end machine-learning pipeline that updates itself every day."),
    h("div", { class: "pipeline" }, steps.map(([t, d]) => h("div", { class: "card step" }, h("h3", { text: t }), h("p", { text: d })))),
    section("The model", null, h("div", { class: "card card-pad prose" },
      h("p", {}, h("strong", { text: "Team strength. " }), "Every team has an Elo rating that rises when it beats stronger teams and by bigger margins. It includes home advantage and drifts back toward average over the summer. Promoted clubs start at the rating of the teams they replaced."),
      h("p", {}, h("strong", { text: "Form and stats. " }), "Points, goals and shots on target over the last 5 and 10 games, home-only and away-only form, season points and goal difference per game (pulled toward the league average early in the season), head-to-head record and days of rest."),
      h("p", {}, h("strong", { text: "Injuries. " }), `There is no free history of injuries, so the model can't learn their effect directly. Instead, each team's missing share of season output (from FPL availability and points) lowers its Elo by up to ${DATA.injury_elo_scale} points before predicting.`),
      h("p", {}, h("strong", { text: "No peeking. " }), "Features are built in one pass through time, so a match only ever sees matches before it, and an automated test checks this. Backtests retrain before every matchweek, and live predictions are locked at kickoff."),
      h("p", {}, h("strong", { text: "Benchmarks. " }), "Bookmakers' closing odds are the toughest baseline: they price in team news and market information. Beating random guessing (33%) is easy. Getting close to the bookmakers is hard."),
    )),
    section("Limitations", null, h("div", { class: "card card-pad prose" }, h("ul", {},
      h("li", { text: "Draws are about a quarter of results but are rarely the single most likely outcome, so they're almost never the pick. Bookmakers have the same problem." }),
      h("li", { text: "Lineups, tactics, motivation and managerial changes aren't modelled." }),
      h("li", { text: "The injury adjustment uses a fixed scale, not one fitted from data." }),
      h("li", { text: "Single-season accuracy is noisy: one season has 380 matches, so ±2.5 points is normal variation." }),
    ))),
    section("Built with", null, h("div", { class: "stack" },
      ["Python", "pandas", "scikit-learn", "XGBoost", "GitHub Actions", "GitHub Pages", "Vanilla JS + SVG"].map((t) => h("span", { class: "chip", text: t })),
      h("a", { class: "chip accent", href: REPO, text: "View source on GitHub →" }))),
  ];
}

// ------------------------------------------------------------------ router

const ROUTES = {
  predictions: renderPredictions,
  "match-lab": renderMatchLab,
  rankings: renderRankings,
  "track-record": renderTrackRecord,
  "how-it-works": renderHow,
};

function route() {
  hideTip();
  const [path, query] = location.hash.replace(/^#/, "").split("?");
  const name = ROUTES[path] ? path : "predictions";
  document.querySelectorAll(".tabs a").forEach((a) => {
    if (a.dataset.route === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  const view = document.getElementById("view");
  view.replaceChildren(...ROUTES[name](new URLSearchParams(query || "")));
  const titles = { predictions: "Predictions", "match-lab": "Match Lab", rankings: "Power Rankings", "track-record": "Track Record", "how-it-works": "How it works" };
  document.title = `${titles[name]} · Premier League Predictor`;
}

function setupTheme() {
  document.getElementById("theme-toggle").addEventListener("click", () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("theme", root.dataset.theme);
    route(); // re-render so charts pick up the new colours
  });
}

async function main() {
  setupTheme();
  try {
    const res = await fetch(`data/site.json?v=${Date.now() / 3.6e6 | 0}`);
    if (!res.ok) throw new Error(res.statusText);
    DATA = await res.json();
  } catch (err) {
    document.getElementById("view").replaceChildren(h("div", { class: "loading", text: `Couldn't load predictions (${err.message}).` }));
    return;
  }
  TEAMS = Object.fromEntries(DATA.teams.map((t) => [t.name, t]));
  document.getElementById("updated").textContent = longFmt.format(new Date(DATA.generated_at));
  addEventListener("hashchange", () => { route(); scrollTo(0, 0); });
  route();
}

main();
