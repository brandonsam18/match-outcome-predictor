"""Predict upcoming fixtures, log the predictions, and score them as results come in.

The log (predictions/log.csv) is committed to git so the season's track record is
kept: each fixture is logged once, before kickoff, and never overwritten after
its result is known.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import data, injuries  # noqa: E402
from . import model as mdl  # noqa: E402
from .backtest import REPORTS_DIR  # noqa: E402
from .features import ELO_HOME_ADV, LABELS, elo_expected  # noqa: E402

LOG_PATH = data.PROJECT_ROOT / "predictions" / "log.csv"
LOG_COLUMNS = [
    "predicted_at", "season", "gameweek", "kickoff", "home", "away",
    "p_home", "p_draw", "p_away", "pick", "home_missing", "away_missing", "model",
    "home_goals", "away_goals", "result", "correct",
]


def fixture_features(fb, fixtures: pd.DataFrame, bootstrap: dict | None) -> pd.DataFrame:
    """Features for upcoming fixtures, with injury-adjusted Elo when FPL data is given."""
    missing = injuries.missing_share(bootstrap) if bootstrap is not None else {}
    rows = []
    for f in fixtures.itertuples(index=False):
        row = fb.features(f.home, f.away, f.date)
        hm, am = missing.get(f.home, 0.0), missing.get(f.away, 0.0)
        row["home_elo"] -= injuries.elo_penalty(hm)
        row["away_elo"] -= injuries.elo_penalty(am)
        row["elo_diff"] = row["home_elo"] + ELO_HOME_ADV - row["away_elo"]
        row["elo_exp_home"] = elo_expected(row["elo_diff"])
        row["home_missing"], row["away_missing"] = hm, am
        rows.append(row)
    return pd.concat([fixtures.reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def predict(model, fb, fixtures: pd.DataFrame, bootstrap: dict | None, kind: str) -> pd.DataFrame:
    feats = fixture_features(fb, fixtures, bootstrap)
    proba = mdl.predict_proba(model, feats)
    out = feats[["gameweek", "kickoff", "home", "away", "home_missing", "away_missing"]].copy()
    out["p_home"], out["p_draw"], out["p_away"] = proba[:, 0], proba[:, 1], proba[:, 2]
    out["pick"] = [LABELS[i] for i in proba.argmax(1)]
    out["model"] = kind
    return out


def load_log() -> pd.DataFrame:
    if not LOG_PATH.exists():
        return pd.DataFrame(columns=LOG_COLUMNS)
    # Unscored rows leave these columns empty, which pandas would read as float.
    log = pd.read_csv(LOG_PATH, dtype={"result": "object", "pick": "object"})
    for col in ("home_goals", "away_goals", "correct"):
        log[col] = log[col].astype("float64")
    return log


def _write_log(log: pd.DataFrame) -> None:
    out = log.copy()
    for col in ("home_goals", "away_goals", "correct"):
        out[col] = pd.to_numeric(out[col]).astype("Int64")  # whole numbers, blank if unplayed
    out.to_csv(LOG_PATH, index=False, float_format="%.4f")


def append_to_log(preds: pd.DataFrame, season: int, replace_pending: bool = False) -> int:
    """Add predictions for fixtures not already logged. Returns how many were added."""
    log = load_log()
    key = lambda d: d["season"].astype(str) + "|" + d["home"] + "|" + d["away"]  # noqa: E731
    new = preds.copy()
    new["season"] = season
    new["predicted_at"] = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M")
    if replace_pending and not log.empty:
        pending = log["result"].isna() & key(log).isin(key(new))
        log = log[~pending]
    new = new[~key(new).isin(key(log))] if not log.empty else new
    if new.empty:
        return 0
    LOG_PATH.parent.mkdir(exist_ok=True)
    combined = pd.concat([log, new.reindex(columns=LOG_COLUMNS)], ignore_index=True)
    _write_log(combined)
    return len(new)


def _results(season: int, matches: pd.DataFrame, fpl_fixtures: list | None, bootstrap: dict | None) -> dict:
    """(home, away) -> (home_goals, away_goals) from football-data, topped up with FPL."""
    res = {}
    if fpl_fixtures is not None and bootstrap is not None:
        names = data.fpl_team_names(bootstrap)
        for f in fpl_fixtures:
            # FPL sets "finished" only once the whole gameweek is confirmed (often a
            # day later); "finished_provisional" means the final whistle has gone.
            done = f["finished"] or f.get("finished_provisional")
            if done and f["team_h_score"] is not None:
                res[(names[f["team_h"]], names[f["team_a"]])] = (f["team_h_score"], f["team_a_score"])
    for m in matches[matches.season == season].itertuples():
        res[(m.home, m.away)] = (m.home_goals, m.away_goals)
    return res


def update_results(matches: pd.DataFrame, fpl_fixtures=None, bootstrap=None) -> pd.DataFrame:
    log = load_log()
    if log.empty:
        return log
    for season in log["season"].unique():
        res = _results(int(season), matches, fpl_fixtures, bootstrap)
        for i in log.index[(log.season == season) & log.result.isna()]:
            score = res.get((log.at[i, "home"], log.at[i, "away"]))
            if score is None:
                continue
            hg, ag = score
            log.at[i, "home_goals"], log.at[i, "away_goals"] = hg, ag
            log.at[i, "result"] = "H" if hg > ag else "D" if hg == ag else "A"
            log.at[i, "correct"] = int(log.at[i, "pick"] == log.at[i, "result"])
    _write_log(log)
    return log


def report(log: pd.DataFrame, season: int) -> pd.DataFrame:
    """Per-gameweek and running accuracy / log loss for scored predictions."""
    done = log[(log.season == season) & log.result.notna()].copy()
    if done.empty:
        return pd.DataFrame()
    proba = done[["p_home", "p_draw", "p_away"]].to_numpy(dtype=float)
    y = mdl.encode(done["result"])
    done["log_loss"] = -np.log(np.clip(proba[np.arange(len(y)), y], 1e-12, 1))
    g = done.groupby("gameweek").agg(matches=("correct", "size"), correct=("correct", "sum"), log_loss=("log_loss", "mean"))
    g["accuracy"] = g["correct"] / g["matches"]
    g["running_accuracy"] = g["correct"].cumsum() / g["matches"].cumsum()
    return g


def plot(rep: pd.DataFrame, season: int, path) -> None:
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.bar(rep.index, rep["accuracy"], color="#93c5fd", label="Gameweek accuracy")
    ax.plot(rep.index, rep["running_accuracy"], "-o", color="#1d4ed8", lw=2, label="Running accuracy")
    ax.axhline(1 / 3, color="#9ca3af", ls=":", label="Random guess")
    ax.set(xlabel="Gameweek", ylabel="Accuracy", ylim=(0, 1),
           title=f"Live predictions {season}-{(season + 1) % 100:02d}")
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.grid(alpha=0.3, axis="y")
    ax.legend()
    fig.tight_layout()
    REPORTS_DIR.mkdir(exist_ok=True)
    fig.savefig(path, dpi=120)
    plt.close(fig)
