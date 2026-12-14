"""Walk-forward backtest: replay a season matchweek by matchweek.

Before each matchweek the model is retrained on every match played before it, then
predicts that matchweek's games — exactly what it could have done live. This shows
whether accuracy improves as the season goes on and in-season features fill in.
"""

from __future__ import annotations

import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import model as mdl  # noqa: E402
from .data import PROJECT_ROOT  # noqa: E402
from .features import LABELS  # noqa: E402

REPORTS_DIR = PROJECT_ROOT / "reports"
PHASES = [(1, 10), (11, 20), (21, 30), (31, 38)]


def walk_forward(df: pd.DataFrame, season: int, kinds=("xgboost", "logistic"), verbose: bool = True) -> pd.DataFrame:
    season_df = df[df["season"] == season]
    out = []
    for mw, games in season_df.groupby("matchweek"):
        cutoff = games["date"].min()
        train = df[df["date"] < cutoff]
        row = games[["season", "matchweek", "date", "home", "away", "result"]].copy()
        for kind in kinds:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", FutureWarning)
                proba = mdl.predict_proba(mdl.fit(train, kind), games)
            for i, label in enumerate(LABELS):
                row[f"{kind}_p{label}"] = proba[:, i]
        book = mdl.bookmaker_proba(games)
        for i, label in enumerate(LABELS):
            row[f"bookmaker_p{label}"] = book[:, i]
        out.append(row)
        if verbose:
            print(f"  {season}-{(season + 1) % 100:02d} matchweek {int(mw):2d}: {len(games)} games", end="\r")
    if verbose:
        print()
    return pd.concat(out, ignore_index=True)


def sources(preds: pd.DataFrame) -> list[str]:
    return [c[:-3] for c in preds.columns if c.endswith("_pH")]


def proba_of(preds: pd.DataFrame, src: str) -> np.ndarray:
    return preds[[f"{src}_p{label}" for label in LABELS]].to_numpy()


def summarize(preds: pd.DataFrame) -> pd.DataFrame:
    """Overall accuracy / log loss per season and source (model or bookmaker)."""
    rows = []
    for season, g in preds.groupby("season"):
        for src in sources(g):
            ok = ~np.isnan(proba_of(g, src)).any(1)
            rows.append({"season": season, "source": src, **mdl.score(g.loc[ok, "result"], proba_of(g[ok], src))})
    return pd.DataFrame(rows)


def by_phase(preds: pd.DataFrame) -> pd.DataFrame:
    """Accuracy in each part of the season, pooled over all backtested seasons."""
    rows = []
    for lo, hi in PHASES:
        g = preds[(preds.matchweek >= lo) & (preds.matchweek <= hi)]
        if g.empty:
            continue
        for src in sources(g):
            ok = ~np.isnan(proba_of(g, src)).any(1)
            s = mdl.score(g.loc[ok, "result"], proba_of(g[ok], src))
            rows.append({"matchweeks": f"{lo}-{hi}", "source": src, **s})
    return pd.DataFrame(rows)


def by_matchweek(preds: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (season, mw), g in preds.groupby(["season", "matchweek"]):
        r = {"season": season, "matchweek": mw, "matches": len(g)}
        for src in sources(g):
            r[f"{src}_correct"] = int((proba_of(g, src).argmax(1) == mdl.encode(g["result"])).sum())
        rows.append(r)
    return pd.DataFrame(rows)


def plot(preds: pd.DataFrame, path) -> None:
    """Cumulative accuracy through each season, pooled across backtested seasons."""
    weekly = by_matchweek(preds)
    pooled = weekly.groupby("matchweek").sum(numeric_only=True)
    cum_n = pooled["matches"].cumsum()
    fig, ax = plt.subplots(figsize=(9, 5))
    styles = {"xgboost": ("#2563eb", "-"), "logistic": ("#16a34a", "-"), "bookmaker": ("#6b7280", "--")}
    for src in sources(preds):
        color, ls = styles.get(src, (None, "-"))
        ax.plot(pooled.index, pooled[f"{src}_correct"].cumsum() / cum_n, ls, color=color, label=src, lw=2)
    seasons = ", ".join(f"{s}-{(s + 1) % 100:02d}" for s in sorted(preds.season.unique()))
    ax.set(xlabel="Matchweek", ylabel="Cumulative accuracy", title=f"Accuracy as the season progresses ({seasons})")
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def run(df: pd.DataFrame, seasons: list[int], kinds=("xgboost", "logistic")) -> dict:
    REPORTS_DIR.mkdir(exist_ok=True)
    preds = pd.concat([walk_forward(df, s, kinds) for s in seasons], ignore_index=True)
    preds.to_csv(REPORTS_DIR / "backtest_predictions.csv", index=False)
    summary, phases = summarize(preds), by_phase(preds)
    summary.to_csv(REPORTS_DIR / "backtest_summary.csv", index=False)
    phases.to_csv(REPORTS_DIR / "backtest_by_phase.csv", index=False)
    plot(preds, REPORTS_DIR / "backtest_accuracy.png")
    return {"predictions": preds, "summary": summary, "phases": phases}
