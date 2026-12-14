"""Export everything the website shows to site/data/site.json.

The site is static: this module does all the computation (training, predicting,
scoring) and the browser only renders the JSON.
"""

from __future__ import annotations

import json
import math
import warnings
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import backtest, data, injuries, tracker
from . import model as mdl
from .features import LABELS, build_features

SITE_DIR = data.PROJECT_ROOT / "site"
OUT_PATH = SITE_DIR / "data" / "site.json"

TEAM_INFO = {  # short code, primary colour (badges only)
    "Arsenal": ("ARS", "#DB0007"), "Aston Villa": ("AVL", "#670E36"), "Bournemouth": ("BOU", "#B50E12"),
    "Brentford": ("BRE", "#E30613"), "Brighton": ("BHA", "#0057B8"), "Burnley": ("BUR", "#6C1D45"),
    "Chelsea": ("CHE", "#034694"), "Coventry": ("COV", "#3FA9D8"), "Crystal Palace": ("CRY", "#1B458F"),
    "Everton": ("EVE", "#003399"), "Fulham": ("FUL", "#1A1A1A"), "Hull": ("HUL", "#F18A01"),
    "Ipswich": ("IPS", "#3A64A3"), "Leeds": ("LEE", "#1D428A"), "Leicester": ("LEI", "#003090"),
    "Liverpool": ("LIV", "#C8102E"), "Luton": ("LUT", "#F78F1E"), "Man City": ("MCI", "#5DA9DD"),
    "Man United": ("MUN", "#DA291C"), "Newcastle": ("NEW", "#241F20"), "Nott'm Forest": ("NFO", "#DD0000"),
    "Sheffield United": ("SHU", "#EE2737"), "Southampton": ("SOU", "#D71920"), "Sunderland": ("SUN", "#EB172B"),
    "Tottenham": ("TOT", "#132257"), "West Ham": ("WHU", "#7A263A"), "Wolves": ("WOL", "#FDB913"),
}

FEATURE_NAMES = {
    "elo_exp_home": "Elo win expectancy", "elo_diff": "Elo difference", "home_elo": "Home Elo",
    "away_elo": "Away Elo", "diff_sotf_10": "Shots on target edge (10 games)",
    "diff_season_ppg": "Season points-per-game edge", "diff_season_gdpg": "Season goal-difference edge",
    "diff_ppg_5": "Form edge (5 games)", "diff_ppg_10": "Form edge (10 games)",
    "diff_venue_ppg_5": "Home/away form edge", "h2h_home_ppg": "Head-to-head record",
}


def _feature_label(col: str) -> str:
    if col in FEATURE_NAMES:
        return FEATURE_NAMES[col]
    side, _, rest = col.partition("_")
    window = ""
    for w in ("_5", "_10"):
        if rest.endswith(w):
            rest, window = rest[: -len(w)], f" ({w[1:]} games)"
    nice = {
        "ppg": "points per game", "gf": "goals scored", "ga": "goals conceded", "sotf": "shots on target",
        "sota": "shots on target conceded", "season_ppg": "season points per game",
        "season_gdpg": "season goal difference", "venue_ppg": "venue form", "rest_days": "rest days",
    }
    return f"{side.title()} {nice.get(rest, rest.replace('_', ' '))}{window}"


def _clean(obj):
    """Make numpy / NaN values JSON-safe and round floats."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return None if math.isnan(obj) else round(float(obj), 4)
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    return obj


def _season_label(s: int) -> str:
    return f"{s}-{(s + 1) % 100:02d}"


# --------------------------------------------------------------------------- teams


def _teams(df, fb, season, bootstrap, fpl_res, missing) -> list[dict]:
    teams = sorted(fb.season_teams[season])
    cur = df[df.season == season]

    table = {t: dict(played=0, won=0, drawn=0, lost=0, gf=0, ga=0, points=0, form=[]) for t in teams}
    for r in fpl_res.sort_values("date").itertuples():
        for team, opp, gf, ga, venue in ((r.home, r.away, r.home_goals, r.away_goals, "H"),
                                         (r.away, r.home, r.away_goals, r.home_goals, "A")):
            if team not in table:
                continue
            t = table[team]
            res = "W" if gf > ga else "D" if gf == ga else "L"
            t["played"] += 1
            t["gf"] += gf
            t["ga"] += ga
            t["points"] += {"W": 3, "D": 1, "L": 0}[res]
            t["won" if res == "W" else "drawn" if res == "D" else "lost"] += 1
            t["form"].append({"result": res, "opponent": opp, "venue": venue, "score": f"{gf}-{ga}",
                              "gameweek": int(r.gameweek)})

    ranked = sorted(teams, key=lambda t: (-table[t]["points"], -(table[t]["gf"] - table[t]["ga"]), -table[t]["gf"], t))
    elo_rank = {t: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -fb.elo[t]))}

    out = []
    for team in teams:
        hist = []
        for r in cur.itertuples():
            if team in (r.home, r.away):
                hist.append({"date": r.date.strftime("%Y-%m-%d"),
                             "elo": r.home_elo if r.home == team else r.away_elo})
        hist.append({"date": "now", "elo": fb.elo[team]})
        short, color = TEAM_INFO.get(team, (team[:3].upper(), "#555555"))
        t = table[team]
        out.append({
            "name": team, "short": short, "color": color,
            "elo": fb.elo[team], "elo_rank": elo_rank[team], "elo_history": hist,
            "position": ranked.index(team) + 1,
            **{k: t[k] for k in ("played", "won", "drawn", "lost", "gf", "ga", "points")},
            "form": t["form"][-5:],
            "missing": missing.get(team, 0.0),
            "absences": [
                {"player": a.player, "chance": a.chance, "news": a.news}
                for a in injuries.player_availability(bootstrap)
                .query("team == @team and chance < 0.75 and points > 0")
                .nlargest(5, "points").itertuples()
            ],
        })
    return out


# --------------------------------------------------------------------------- predictions


def _fixture_rows(preds: pd.DataFrame, odds: dict) -> list[dict]:
    rows = []
    for r in preds.itertuples():
        book = odds.get((r.home, r.away))
        rows.append({
            "gameweek": int(r.gameweek), "kickoff": pd.Timestamp(r.kickoff).isoformat(),
            "home": r.home, "away": r.away, "p": [r.p_home, r.p_draw, r.p_away], "pick": r.pick,
            "home_missing": r.home_missing, "away_missing": r.away_missing,
            "market": list(book) if book else None,
        })
    return rows


def _matrix(m, fb, teams, bootstrap, date) -> dict:
    pairs = pd.DataFrame([(h, a) for h in teams for a in teams if h != a], columns=["home", "away"])
    pairs["date"] = pd.Timestamp(date).normalize()
    pairs["gameweek"] = 0
    pairs["kickoff"] = pairs["date"]
    preds = tracker.predict(m, fb, pairs, bootstrap, "xgboost")
    out: dict = {}
    for r in preds.itertuples():
        out.setdefault(r.home, {})[r.away] = [r.p_home, r.p_draw, r.p_away]
    return out


# --------------------------------------------------------------------------- tracking


def _tracking(df, season, log, gw_lookup) -> dict:
    """Live (logged before kickoff) predictions plus a walk-forward replay of the
    rest of the season, so the season chart starts at gameweek 1."""
    live = log[(log.season == season) & log.result.notna()].copy()
    live_keys = set(zip(live.home, live.away))

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        replay = backtest.walk_forward(df, season, kinds=("xgboost",), verbose=False)
    replay = replay[[(h, a) not in live_keys for h, a in zip(replay.home, replay.away)]]

    odds = df[df.season == season].set_index(["home", "away"])[["odds_h", "odds_d", "odds_a"]]
    scores = df[df.season == season].set_index(["home", "away"])[["home_goals", "away_goals"]]

    matches = []

    def book_pick(h, a):
        if (h, a) not in odds.index:
            return None
        o = odds.loc[(h, a)].to_numpy(dtype=float)
        return None if np.isnan(o).any() else LABELS[int(np.argmin(o))]

    for r in replay.itertuples():
        p = [r.xgboost_pH, r.xgboost_pD, r.xgboost_pA]
        hg, ag = scores.loc[(r.home, r.away)]
        matches.append({"gameweek": gw_lookup.get((r.home, r.away)), "date": r.date.strftime("%Y-%m-%d"),
                        "home": r.home, "away": r.away, "score": f"{hg}-{ag}", "p": p,
                        "pick": LABELS[int(np.argmax(p))], "result": r.result, "source": "replay",
                        "book_pick": book_pick(r.home, r.away)})
    for r in live.itertuples():
        matches.append({"gameweek": int(r.gameweek), "date": str(r.kickoff)[:10], "home": r.home, "away": r.away,
                        "score": f"{int(r.home_goals)}-{int(r.away_goals)}", "p": [r.p_home, r.p_draw, r.p_away],
                        "pick": r.pick, "result": r.result, "source": "live",
                        "book_pick": book_pick(r.home, r.away)})
    for m in matches:
        m["correct"] = m["pick"] == m["result"]
        m["book_correct"] = None if m["book_pick"] is None else m["book_pick"] == m["result"]
        y = LABELS.index(m["result"])
        m["log_loss"] = -math.log(max(m["p"][y], 1e-12))
    matches.sort(key=lambda m: (m["gameweek"] or 99, m["date"], m["home"]))

    gws = []
    for gw in sorted({m["gameweek"] for m in matches if m["gameweek"]}):
        ms = [m for m in matches if m["gameweek"] == gw]
        booked = [m for m in ms if m["book_correct"] is not None]
        gws.append({
            "gameweek": gw, "matches": len(ms), "correct": sum(m["correct"] for m in ms),
            "live": sum(m["source"] == "live" for m in ms),
            "book_matches": len(booked), "book_correct": sum(m["book_correct"] for m in booked),
            "log_loss": float(np.mean([m["log_loss"] for m in ms])),
        })

    def tot(ms):
        booked = [m for m in ms if m["book_correct"] is not None]
        return {"matches": len(ms), "correct": sum(m["correct"] for m in ms),
                "book_matches": len(booked), "book_correct": sum(m["book_correct"] for m in booked)}

    return {"matches": matches, "gameweeks": gws, "totals": {
        "all": tot(matches), "live": tot([m for m in matches if m["source"] == "live"]),
        "replay": tot([m for m in matches if m["source"] == "replay"])}}


# --------------------------------------------------------------------------- backtest


def _performance(m, n_train, first_season) -> dict:
    path = backtest.REPORTS_DIR / "backtest_predictions.csv"
    out: dict = {"training": {"matches": n_train, "first_season": _season_label(first_season),
                              "features": len(m.feature_names_)}}
    if hasattr(m, "feature_importances_"):
        imp = pd.Series(m.feature_importances_, m.feature_names_).sort_values(ascending=False).head(10)
        out["feature_importance"] = [{"feature": _feature_label(k), "importance": float(v)} for k, v in imp.items()]
    if not path.exists():
        return out
    preds = pd.read_csv(path)
    summary = backtest.summarize(preds)
    out["seasons"] = [
        {"season": _season_label(s), **{r.source: r.accuracy for r in g.itertuples()},
         **{f"{r.source}_log_loss": r.log_loss for r in g.itertuples()}, "matches": int(g.matches.iloc[0])}
        for s, g in summary.groupby("season")
    ]
    phases = backtest.by_phase(preds)
    out["phases"] = [{"matchweeks": k, **{r.source: r.accuracy for r in g.itertuples()}}
                     for k, g in phases.groupby("matchweeks", sort=False)]

    weekly = backtest.by_matchweek(preds).groupby("matchweek").sum(numeric_only=True)
    n = weekly["matches"].cumsum()
    out["cumulative"] = [
        {"matchweek": int(mw), **{s: float(weekly.loc[:mw, f"{s}_correct"].sum() / n.loc[mw])
                                  for s in backtest.sources(preds)}}
        for mw in weekly.index
    ]

    proba = backtest.proba_of(preds, "xgboost")
    y = np.eye(3)[mdl.encode(preds["result"])]
    p, o = proba.ravel(), y.ravel()
    bins = np.clip((p * 10).astype(int), 0, 9)
    out["calibration"] = [
        {"predicted": float(p[bins == b].mean()), "actual": float(o[bins == b].mean()), "n": int((bins == b).sum())}
        for b in range(10) if (bins == b).sum() >= 30
    ]
    out["backtest_matches"] = int(len(preds))
    out["backtest_seasons"] = [_season_label(s) for s in sorted(preds.season.unique())]
    return out


# --------------------------------------------------------------------------- main


def export(m=None, preds: pd.DataFrame | None = None, verbose: bool = True) -> dict:
    season = data.current_season_start()
    matches = data.load_matches(include_fpl=True)
    df, fb = build_features(matches)
    bootstrap, fixtures = data.load_fpl()
    if m is None:
        m = mdl.fit(df, "xgboost")

    upcoming = data.upcoming_fixtures(bootstrap, fixtures)
    gws = sorted(upcoming["gameweek"].unique())[:2]
    upcoming = upcoming[upcoming["gameweek"].isin(gws)]
    if preds is None:
        preds = tracker.predict(m, fb, upcoming, bootstrap, "xgboost") if not upcoming.empty else pd.DataFrame()

    missing = injuries.missing_share(bootstrap)
    fpl_res = data.fpl_results(bootstrap, fixtures)
    teams = _teams(df, fb, season, bootstrap, fpl_res, missing)
    next_date = upcoming["date"].min() if not upcoming.empty else pd.Timestamp.now()

    if verbose:
        print("  replaying this season week by week...")
    site = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "season": _season_label(season),
        "last_result_date": matches[matches.season == season]["date"].max().strftime("%Y-%m-%d"),
        "fixtures": _fixture_rows(preds, data.load_fixture_odds()) if not preds.empty else [],
        "teams": teams,
        "matrix": _matrix(m, fb, [t["name"] for t in teams], bootstrap, next_date),
        "tracking": _tracking(df, season, tracker.load_log(), data.fpl_gameweek_lookup(bootstrap, fixtures)),
        "performance": _performance(m, len(mdl.training_rows(df)), int(mdl.training_rows(df).season.min())),
        "injury_elo_scale": injuries.ELO_PER_FULL_SQUAD,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(_clean(site), separators=(",", ":")))
    if verbose:
        print(f"  wrote {OUT_PATH.relative_to(data.PROJECT_ROOT)} ({OUT_PATH.stat().st_size / 1024:.0f} KB)")
    return site
