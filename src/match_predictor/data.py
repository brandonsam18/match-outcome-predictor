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


def _get(url: str) -> bytes:
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.content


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
        content = _get(FD_URL.format(code=code))
        if not content.strip():
            raise RuntimeError(f"Empty response for season {code}")
        path.write_bytes(content)
        paths.append(path)
        print(f"  downloaded {path.name} ({len(content) / 1024:.0f} KB)")
    return paths


def download_fpl() -> tuple[Path, Path]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for name, url in (("fpl_bootstrap.json", FPL_BOOTSTRAP_URL), ("fpl_fixtures.json", FPL_FIXTURES_URL)):
        path = RAW_DIR / name
        content = _get(url)
        json.loads(content)  # validate before overwriting the cache
        path.write_bytes(content)
        out.append(path)
        print(f"  downloaded {name} ({len(content) / 1024:.0f} KB)")
    return out[0], out[1]


def download_all() -> None:
    print("Downloading match results (football-data.co.uk)...")
    download_seasons()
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


def load_matches(first: int = FIRST_SEASON, last: int | None = None) -> pd.DataFrame:
    """All played matches, sorted by date."""
    last = last if last is not None else current_season_start()
    frames = []
    for year in range(first, last + 1):
        path = RAW_DIR / f"E0_{season_code(year)}.csv"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing — run `match-predictor download` first")
        frames.append(_read_season(path, year))
    df = pd.concat(frames, ignore_index=True)
    df = df.dropna(subset=["home_goals", "away_goals"])
    df["home_goals"] = df["home_goals"].astype(int)
    df["away_goals"] = df["away_goals"].astype(int)
    df["result"] = np.select(
        [df.home_goals > df.away_goals, df.home_goals == df.away_goals], ["H", "D"], "A"
    )
    return df.sort_values(["date", "home"], kind="stable").reset_index(drop=True)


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
