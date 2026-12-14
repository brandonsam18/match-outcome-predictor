"""Pre-match features, built in one chronological pass so no match sees its own result.

Feature groups (each for home and away team, plus home-minus-away differences):

* Team strength  — Elo rating with home advantage, margin-of-victory scaling and
  regression to the mean between seasons.
* Recent form    — points, goals and shots on target over the last 5 and 10 games,
  and home-only / away-only form over the last 5 venue games.
* Season to date — points per game and goal difference per game (shrunk toward the
  league average early in the season so week-1 numbers aren't noise).
* Past outcomes  — head-to-head points from the last 6 meetings.
* Schedule       — days of rest since the previous match.

Injuries are applied at prediction time as an Elo adjustment (see injuries.py),
because free historical injury data doesn't exist to train on.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ELO_START = 1500.0
ELO_K = 20.0
ELO_HOME_ADV = 60.0
ELO_SEASON_CARRY = 0.8  # fraction of distance from 1500 kept over the summer
NEW_TEAM_GAP_DAYS = 200  # longer than a summer break => team was outside the PL

PRIOR_PPG = 1.37  # league-average points per game
PRIOR_GAMES = 3.0  # strength of the shrinkage toward league average
WINDOWS = (5, 10)
H2H_GAMES = 6
LABELS = ["H", "D", "A"]  # class order used everywhere: home win, draw, away win


def elo_expected(diff: float) -> float:
    return 1.0 / (1.0 + 10 ** (-diff / 400.0))


def _mov_multiplier(goal_diff: int) -> float:
    gd = abs(goal_diff)
    if gd <= 1:
        return 1.0
    if gd == 2:
        return 1.5
    return (11.0 + gd) / 8.0


@dataclass
class _Game:
    points: int
    gf: int
    ga: int
    sot_f: float
    sot_a: float
    home: bool


@dataclass
class FeatureBuilder:
    """Holds per-team state; call ``features`` before ``update`` for each match."""

    elo: dict = field(default_factory=lambda: defaultdict(lambda: ELO_START))
    history: dict = field(default_factory=lambda: defaultdict(lambda: deque(maxlen=40)))
    last_date: dict = field(default_factory=dict)
    season_stats: dict = field(default_factory=dict)  # team -> [games, points, gd]
    h2h: dict = field(default_factory=lambda: defaultdict(lambda: deque(maxlen=H2H_GAMES)))
    season: int | None = None
    season_teams: dict = field(default_factory=dict)  # season -> set of teams

    # ------------------------------------------------------------------ season handling
    def start_season(self, season: int, teams: set[str]) -> None:
        prev_teams = self.season_teams.get(self.season, set())
        relegated = prev_teams - teams
        promoted = teams - prev_teams if prev_teams else set()
        for team in list(self.elo):
            self.elo[team] = ELO_START + ELO_SEASON_CARRY * (self.elo[team] - ELO_START)
        promoted_elo = np.mean([self.elo[t] for t in relegated]) if relegated else ELO_START - 80
        for team in promoted:
            self.elo[team] = promoted_elo
        self.season = season
        self.season_teams[season] = set(teams)
        self.season_stats = {t: [0, 0, 0] for t in teams}

    # ------------------------------------------------------------------ features
    def _team_features(self, team: str, date: pd.Timestamp, venue_home: bool) -> dict:
        hist = self.history[team]
        last = self.last_date.get(team)
        if last is not None and (date - last).days > NEW_TEAM_GAP_DAYS:
            hist.clear()  # coming back up from the Championship: old form is stale
        games = list(hist)

        f = {"elo": self.elo[team]}
        for w in WINDOWS:
            g = games[-w:]
            n = len(g)
            f[f"ppg_{w}"] = (sum(x.points for x in g) + PRIOR_PPG * PRIOR_GAMES) / (n + PRIOR_GAMES)
            f[f"gf_{w}"] = np.mean([x.gf for x in g]) if n else 1.35
            f[f"ga_{w}"] = np.mean([x.ga for x in g]) if n else 1.35
            f[f"sotf_{w}"] = np.mean([x.sot_f for x in g]) if n else 4.5
            f[f"sota_{w}"] = np.mean([x.sot_a for x in g]) if n else 4.5

        venue = [x for x in games if x.home == venue_home][-5:]
        f["venue_ppg_5"] = (sum(x.points for x in venue) + PRIOR_PPG * PRIOR_GAMES) / (len(venue) + PRIOR_GAMES)

        played, points, gd = self.season_stats.get(team, [0, 0, 0])
        f["season_ppg"] = (points + PRIOR_PPG * PRIOR_GAMES) / (played + PRIOR_GAMES)
        f["season_gdpg"] = gd / (played + PRIOR_GAMES)
        f["season_games"] = played
        f["rest_days"] = min((date - last).days, 14) if last is not None else 14
        return f

    def features(self, home: str, away: str, date: pd.Timestamp) -> dict:
        date = pd.Timestamp(date)
        h = self._team_features(home, date, True)
        a = self._team_features(away, date, False)
        row = {f"home_{k}": v for k, v in h.items()} | {f"away_{k}": v for k, v in a.items()}

        row["elo_diff"] = h["elo"] + ELO_HOME_ADV - a["elo"]
        row["elo_exp_home"] = elo_expected(row["elo_diff"])
        for k in ("ppg_5", "ppg_10", "season_ppg", "season_gdpg", "sotf_10"):
            row[f"diff_{k}"] = h[k] - a[k]
        row["diff_venue_ppg_5"] = h["venue_ppg_5"] - a["venue_ppg_5"]

        meetings = self.h2h[frozenset((home, away))]
        if meetings:
            pts = [(3 if w == home else 1 if w is None else 0) for w in meetings]
            row["h2h_home_ppg"] = (sum(pts) + PRIOR_PPG * 2) / (len(pts) + 2)
        else:
            row["h2h_home_ppg"] = PRIOR_PPG
        row["h2h_games"] = len(meetings)
        return row

    # ------------------------------------------------------------------ update
    def update(self, m) -> None:
        home, away, hg, ag = m.home, m.away, int(m.home_goals), int(m.away_goals)
        exp = elo_expected(self.elo[home] + ELO_HOME_ADV - self.elo[away])
        actual = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
        delta = ELO_K * _mov_multiplier(hg - ag) * (actual - exp)
        self.elo[home] += delta
        self.elo[away] -= delta

        hp, ap = (3, 0) if hg > ag else (1, 1) if hg == ag else (0, 3)
        hs = m.home_sot if pd.notna(m.home_sot) else 4.5
        as_ = m.away_sot if pd.notna(m.away_sot) else 4.5
        self.history[home].append(_Game(hp, hg, ag, hs, as_, True))
        self.history[away].append(_Game(ap, ag, hg, as_, hs, False))
        for team, pts, gd in ((home, hp, hg - ag), (away, ap, ag - hg)):
            s = self.season_stats.setdefault(team, [0, 0, 0])
            s[0] += 1
            s[1] += pts
            s[2] += gd
            self.last_date[team] = pd.Timestamp(m.date)
        self.h2h[frozenset((home, away))].append(home if hg > ag else away if ag > hg else None)


def build_features(matches: pd.DataFrame) -> tuple[pd.DataFrame, FeatureBuilder]:
    """Features for every played match, plus the builder's state after the last one."""
    fb = FeatureBuilder()
    teams_by_season = matches.groupby("season")["home"].agg(set).to_dict()
    rows = []
    for m in matches.itertuples(index=False):
        if m.season != fb.season:
            fb.start_season(m.season, teams_by_season[m.season])
        rows.append(fb.features(m.home, m.away, m.date))
        fb.update(m)
    feats = pd.DataFrame(rows, index=matches.index)
    out = pd.concat([matches, feats], axis=1)
    out["matchweek"] = out[["home_season_games", "away_season_games"]].max(axis=1) + 1
    return out, fb


def feature_columns(df: pd.DataFrame) -> list[str]:
    skip = {"home_season_games", "away_season_games"}
    return [
        c
        for c in df.columns
        if (c.startswith(("home_", "away_", "diff_", "h2h_")) or c in ("elo_diff", "elo_exp_home"))
        and c not in skip
        and c not in {"home_goals", "away_goals", "home_shots", "away_shots", "home_sot", "away_sot",
                      "home_corners", "away_corners", "home_reds", "away_reds"}
    ]
