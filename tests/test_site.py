import math

import numpy as np
import pandas as pd
import pytest
import requests

from match_predictor import data, export


def fpl_fixture(h, a, hs, as_, finished=False, provisional=False, started=True, event=1):
    return {"team_h": h, "team_a": a, "team_h_score": hs, "team_a_score": as_, "finished": finished,
            "finished_provisional": provisional, "started": started, "event": event,
            "kickoff_time": "2026-08-15T14:00:00Z"}


BOOTSTRAP = {"teams": [{"id": 1, "name": "Man Utd"}, {"id": 2, "name": "Spurs"}, {"id": 3, "name": "Arsenal"}]}


def test_fpl_results_count_games_at_the_final_whistle():
    fixtures = [
        fpl_fixture(1, 2, 2, 1, provisional=True),            # full time, gameweek not yet confirmed
        fpl_fixture(3, 1, 0, 0, finished=True, provisional=True),
        fpl_fixture(2, 3, None, None, started=False),           # not played
    ]
    res = data.fpl_results(BOOTSTRAP, fixtures)
    assert list(zip(res.home, res.away)) == [("Man United", "Tottenham"), ("Arsenal", "Man United")]


def test_refresh_keeps_cached_copy_when_source_is_down(tmp_path, monkeypatch):
    path = tmp_path / "x.csv"
    path.write_text("cached")

    def down(url, tries=3):
        raise requests.ConnectionError("down")

    monkeypatch.setattr(data, "_get", down)
    assert data._refresh(path, "http://example.invalid") is None
    assert path.read_text() == "cached"

    with pytest.raises(requests.ConnectionError):
        data._refresh(tmp_path / "missing.csv", "http://example.invalid")


@pytest.mark.parametrize("col,label", [
    ("elo_diff", "Elo difference"),
    ("away_sota_5", "Away shots on target conceded (5 games)"),
    ("home_season_ppg", "Home season points per game"),
])
def test_feature_labels_are_readable(col, label):
    assert export._feature_label(col) == label


def test_clean_makes_json_safe():
    out = export._clean({"a": np.float32(0.123456), "b": float("nan"), "c": [np.int64(3)], "d": pd.Timestamp("2026-01-01")})
    assert out == {"a": 0.1235, "b": None, "c": [3], "d": "2026-01-01T00:00:00"}
    assert not any(isinstance(v, float) and math.isnan(v) for v in out.values())
