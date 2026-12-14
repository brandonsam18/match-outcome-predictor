"""Injury / suspension adjustment from live Fantasy Premier League data.

Free historical injury records don't exist, so the model can't learn the effect of
absences from past matches. Instead, before predicting an upcoming fixture we
estimate how much of each team's output is unavailable and lower that team's Elo
rating accordingly. Every other feature is unchanged.

A player's "output" is his FPL points this season, which rewards both playing time
and contribution. A team's missing share is::

    sum(points * (1 - chance_of_playing)) / sum(points)

over players still at the club. Missing 100% of output would cost
``ELO_PER_FULL_SQUAD`` Elo points; a typical star absence (~10% of output) costs
about 30. This scale is a judgement call, not a fitted value; tune it in the
backtest once enough tracked predictions exist.
"""

from __future__ import annotations

import pandas as pd

from .data import fpl_team_names

ELO_PER_FULL_SQUAD = 300.0

# FPL status codes: a=available, d=doubtful, i=injured, s=suspended, n=not available
# (on loan, ineligible), u=unavailable (usually left the club).
_UNAVAILABLE = {"i", "s", "n"}


def player_availability(bootstrap: dict) -> pd.DataFrame:
    names = fpl_team_names(bootstrap)
    rows = []
    for p in bootstrap["elements"]:
        if p["status"] == "u":
            continue
        chance = p.get("chance_of_playing_next_round")
        if chance is None:
            chance = 0 if p["status"] in _UNAVAILABLE else 100
        rows.append(
            {
                "team": names[p["team"]],
                "player": p["web_name"],
                "status": p["status"],
                "chance": chance / 100.0,
                "points": max(p["total_points"], 0),
                "news": p.get("news", ""),
            }
        )
    return pd.DataFrame(rows)


def missing_share(bootstrap: dict) -> dict[str, float]:
    """Team -> fraction of its season output currently unavailable (0-1)."""
    players = player_availability(bootstrap)
    players["missing"] = players["points"] * (1 - players["chance"])
    grouped = players.groupby("team")[["missing", "points"]].sum()
    return (grouped["missing"] / grouped["points"].clip(lower=1)).to_dict()


def elo_penalty(share: float) -> float:
    return ELO_PER_FULL_SQUAD * share


def key_absences(bootstrap: dict, team: str, top: int = 3) -> list[str]:
    players = player_availability(bootstrap)
    out = players[(players.team == team) & (players.chance < 0.75)].nlargest(top, "points")
    return [f"{r.player} ({int(r.chance * 100)}%)" for r in out.itertuples()]
