"""Download and load raw data.

Sources
-------
* football-data.co.uk — one CSV per Premier League season (results, shots,
  corners, cards, bookmaker odds; xG for recent seasons). This is the same data
  the Datahub "english-premier-league" dataset mirrors, but updated weekly.
* Fantasy Premier League API — live player availability (injuries, suspensions)
  and the fixture list with gameweek numbers.
"""

from __future__ import annotations

import csv
import io
import json
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"

FD_URL = "https://www.football-data.co.uk/mmz4281/{code}/E0.csv"
FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_FIXTURES_URL = "https://fantasy.premierleague.com/api/fixtures/"
FD_FIXTURES_URL = "https://www.football-data.co.uk/fixtures.csv"

# football-data.co.uk rejects requests without a browser-like user agent.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; match-outcome-predictor)"}

FIRST_SEASON = 2000

# FPL team names -> football-data.co.uk team names.
FPL_TO_FD = {
    "Man Utd": "Man United",
    "Spurs": "Tottenham",
    "Hull City": "Hull",
    "Coventry City": "Coventry",
    "Ipswich Town": "Ipswich",
    "Sheffield Utd": "Sheffield United",
    "Luton Town": "Luton",
    "Leicester City": "Leicester",
    "Norwich City": "Norwich",
    "Cardiff City": "Cardiff",
    "Swansea City": "Swansea",
    "Stoke City": "Stoke",
    "Huddersfield Town": "Huddersfield",
}


def season_code(start_year: int) -> str:
    """2025 -> '2526'."""
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def current_season_start(today: date | None = None) -> int:
    """Premier League seasons start in August."""
    today = today or date.today()
    return today.year if today.month >= 7 else today.year - 1


def _get(url: str, tries: int = 3) -> bytes:
    for attempt in range(tries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            return resp.content
        except requests.RequestException:
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def _refresh(path: Path, url: str, validate=None) -> bytes | None:
    """Download url to path. If the source is down but a cached copy exists, keep it."""
    try:
        content = _get(url)
        if validate:
            validate(content)
    except (requests.RequestException, ValueError) as exc:
        if path.exists():
            print(f"  warning: couldn't refresh {path.name} ({exc}); using cached copy")
            return None
        raise
    path.write_bytes(content)
    return content


def download_seasons(first: int = FIRST_SEASON, last: int | None = None, refresh_all: bool = False) -> list[Path]:
    """Download season CSVs. Past seasons are cached; the current season is always refreshed."""
    last = last if last is not None else current_season_start()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    for year in range(first, last + 1):
        code = season_code(year)
        path = RAW_DIR / f"E0_{code}.csv"
        if path.exists() and not refresh_all and year != last:
            paths.append(path)
            continue
        def nonempty(content, code=code):
            if not content.strip():
                raise ValueError(f"empty response for season {code}")

        content = _refresh(path, FD_URL.format(code=code), nonempty)
        paths.append(path)
        if content is not None:
            print(f"  downloaded {path.name} ({len(content) / 1024:.0f} KB)")
    return paths


def download_fpl() -> tuple[Path, Path]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for name, url in (("fpl_bootstrap.json", FPL_BOOTSTRAP_URL), ("fpl_fixtures.json", FPL_FIXTURES_URL)):
        path = RAW_DIR / name
        content = _refresh(path, url, json.loads)  # validate before overwriting the cache
        out.append(path)
        if content is not None:
            print(f"  downloaded {name} ({len(content) / 1024:.0f} KB)")
    return out[0], out[1]


def download_fixture_odds() -> Path:
    path = RAW_DIR / "fixtures_odds.csv"
    _refresh(path, FD_FIXTURES_URL)
    return path


def download_all() -> None:
    print("Downloading match results (football-data.co.uk)...")
    download_seasons()
    try:
        download_fixture_odds()
    except requests.RequestException as exc:  # odds are optional
        print(f"  skipped upcoming odds: {exc}")
    print("Downloading injuries and fixtures (Fantasy Premier League)...")
    download_fpl()


# --------------------------------------------------------------------------- loading

_COLUMNS = {
    "HomeTeam": "home",
    "AwayTeam": "away",
    "FTHG": "home_goals",
    "FTAG": "away_goals",
    "FTR": "result",
    "HS": "home_shots",
    "AS": "away_shots",
    "HST": "home_sot",
    "AST": "away_sot",
    "HC": "home_corners",
    "AC": "away_corners",
    "HR": "home_reds",
    "AR": "away_reds",
}

# Bookmaker odds columns, best first. Used only as a benchmark, never as a feature.
_ODDS = [("AvgH", "AvgD", "AvgA"), ("BbAvH", "BbAvD", "BbAvA"), ("B365H", "B365D", "B365A")]


def _read_season(path: Path, start_year: int) -> pd.DataFrame:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    # Some old seasons have rows with extra trailing odds fields not in the header;
    # trim them rather than dropping the match.
    header, *rows = list(csv.reader(io.StringIO(text)))
    rows = [r[: len(header)] + [""] * (len(header) - len(r)) for r in rows if any(r)]
    df = pd.DataFrame(rows, columns=header).replace("", np.nan)
    df = df.loc[:, [c for c in df.columns if c]]
    numeric = [c for c in df.columns if c not in ("Div", "Date", "Time", "HomeTeam", "AwayTeam", "FTR", "HTR", "Referee")]
    df[numeric] = df[numeric].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["HomeTeam", "AwayTeam", "Date"])

    out = pd.DataFrame({new: df[old] if old in df else np.nan for old, new in _COLUMNS.items()})
    out["date"] = pd.to_datetime(df["Date"], dayfirst=True, format="mixed")
    out["season"] = start_year
    for h, d, a in _ODDS:
        if h in df and df[h].notna().mean() > 0.9:
            out["odds_h"], out["odds_d"], out["odds_a"] = df[h], df[d], df[a]
            break
    else:
        out["odds_h"] = out["odds_d"] = out["odds_a"] = np.nan
    return out


def load_matches(first: int = FIRST_SEASON, last: int | None = None, include_fpl: bool = False) -> pd.DataFrame:
    """All played matches, sorted by date.

    With ``include_fpl``, current-season results that FPL already has but
    football-data.co.uk hasn't posted yet are added (without shots or odds), so
    features are up to date within hours of the final whistle.
    """
    last = last if last is not None else current_season_start()
    frames = []
    for year in range(first, last + 1):
        path = RAW_DIR / f"E0_{season_code(year)}.csv"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing — run `match-predictor download` first")
        frames.append(_read_season(path, year))
    if include_fpl and (RAW_DIR / "fpl_fixtures.json").exists():
        frames.append(_fpl_results_missing_from(frames[-1], last))
    df = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    df = df.dropna(subset=["home_goals", "away_goals"])
    df["home_goals"] = df["home_goals"].astype(int)
    df["away_goals"] = df["away_goals"].astype(int)
    df["result"] = np.select(
        [df.home_goals > df.away_goals, df.home_goals == df.away_goals], ["H", "D"], "A"
    )
    return df.sort_values(["date", "home"], kind="stable").reset_index(drop=True)


def fpl_results(bootstrap: dict, fixtures: list) -> pd.DataFrame:
    """Current-season results from FPL, counted from the final whistle."""
    names = fpl_team_names(bootstrap)
    rows = [
        {
            "gameweek": f["event"],
            "date": pd.Timestamp(f["kickoff_time"]).tz_convert(None).normalize(),
            "home": names[f["team_h"]],
            "away": names[f["team_a"]],
            "home_goals": f["team_h_score"],
            "away_goals": f["team_a_score"],
        }
        for f in fixtures
        if (f["finished"] or f.get("finished_provisional")) and f["team_h_score"] is not None
    ]
    return pd.DataFrame(rows, columns=["gameweek", "date", "home", "away", "home_goals", "away_goals"])


def _fpl_results_missing_from(season_df: pd.DataFrame, season: int) -> pd.DataFrame:
    res = fpl_results(*load_fpl())
    have = set(zip(season_df["home"], season_df["away"]))
    res = res[[(h, a) not in have for h, a in zip(res["home"], res["away"])]]
    if res.empty:
        return pd.DataFrame()
    out = res.drop(columns="gameweek").reindex(columns=season_df.columns)
    out["season"] = season
    return out


def load_fixture_odds() -> dict[tuple, tuple]:
    """(home, away) -> bookmaker implied (pH, pD, pA) for upcoming PL fixtures."""
    path = RAW_DIR / "fixtures_odds.csv"
    if not path.exists():
        return {}
    df = pd.read_csv(path, encoding="utf-8-sig", on_bad_lines="skip")
    df = df[(df["Div"] == "E0") & df[["AvgH", "AvgD", "AvgA"]].notna().all(axis=1)]
    out = {}
    for r in df.itertuples():
        inv = np.array([1 / r.AvgH, 1 / r.AvgD, 1 / r.AvgA])
        out[(r.HomeTeam, r.AwayTeam)] = tuple(inv / inv.sum())
    return out


def load_fpl() -> tuple[dict, list]:
    bootstrap = json.loads((RAW_DIR / "fpl_bootstrap.json").read_text())
    fixtures = json.loads((RAW_DIR / "fpl_fixtures.json").read_text())
    return bootstrap, fixtures


def fpl_team_names(bootstrap: dict) -> dict[int, str]:
    """FPL team id -> football-data.co.uk name."""
    return {t["id"]: FPL_TO_FD.get(t["name"], t["name"]) for t in bootstrap["teams"]}


def upcoming_fixtures(bootstrap: dict, fixtures: list) -> pd.DataFrame:
    """Fixtures not yet kicked off, with FPL gameweek."""
    names = fpl_team_names(bootstrap)
    rows = [
        {
            "gameweek": f["event"],
            "kickoff": pd.Timestamp(f["kickoff_time"]),
            "home": names[f["team_h"]],
            "away": names[f["team_a"]],
        }
        for f in fixtures
        if not f["started"] and f["kickoff_time"] and f["event"]
    ]
    df = pd.DataFrame(rows, columns=["gameweek", "kickoff", "home", "away"])
    if not df.empty:
        df["date"] = df["kickoff"].dt.tz_convert(None).dt.normalize()
    return df.sort_values("kickoff").reset_index(drop=True)


def fpl_gameweek_lookup(bootstrap: dict, fixtures: list) -> dict[tuple, int]:
    """(home, away) -> gameweek for the current season."""
    names = fpl_team_names(bootstrap)
    return {(names[f["team_h"]], names[f["team_a"]]): f["event"] for f in fixtures if f["event"]}
