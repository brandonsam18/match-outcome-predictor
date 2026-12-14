import numpy as np
import pandas as pd
import pytest

from match_predictor import data, features, model, tracker


def make_matches(n_seasons=3, seed=0):
    """Synthetic double round-robin seasons for 6 teams, with one team swapped each season."""
    rng = np.random.default_rng(seed)
    rows = []
    pool = ["A", "B", "C", "D", "E", "F", "G"]
    for s in range(n_seasons):
        teams = [t for i, t in enumerate(pool) if i != (6 - s) % 7][:6]
        day = pd.Timestamp(f"{2000 + s}-08-15")
        for rnd in range(2):
            for h in teams:
                for a in teams:
                    if h == a:
                        continue
                    hg, ag = rng.poisson(1.5), rng.poisson(1.1)
                    rows.append(dict(season=2000 + s, date=day, home=h, away=a, home_goals=hg, away_goals=ag,
                                     home_sot=rng.integers(1, 9), away_sot=rng.integers(1, 9),
                                     odds_h=2.0, odds_d=3.4, odds_a=3.8))
                    day += pd.Timedelta(days=1)
    df = pd.DataFrame(rows)
    df["result"] = np.select([df.home_goals > df.away_goals, df.home_goals == df.away_goals], ["H", "D"], "A")
    return df


def test_season_code():
    assert data.season_code(2025) == "2526"
    assert data.season_code(1999) == "9900"


def test_read_season_tolerates_extra_fields(tmp_path):
    csv = (
        "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HS,AS,HST,AST\n"
        "E0,16/08/03,Arsenal,Everton,2,1,H,10,5,6,2\n"
        "E0,17/08/03,Leeds,Chelsea,0,0,D,8,9,3,4,1.5,3.2,extra\n"
    )
    path = tmp_path / "E0_0304.csv"
    path.write_text(csv)
    df = data._read_season(path, 2003)
    assert len(df) == 2
    assert df["home_sot"].tolist() == [6, 3]
    assert df["date"].iloc[0] == pd.Timestamp("2003-08-16")


def test_features_do_not_see_own_result():
    df = make_matches()
    base, _ = features.build_features(df)
    i = 40
    changed = df.copy()
    changed.loc[i, ["home_goals", "away_goals"]] = [9, 0]
    after, _ = features.build_features(changed)
    cols = features.feature_columns(base)
    pd.testing.assert_series_equal(base.loc[i, cols], after.loc[i, cols])
    assert not base.loc[i + 1:, cols].equals(after.loc[i + 1:, cols])


def test_elo_is_zero_sum_within_a_season():
    df = make_matches(n_seasons=1)
    _, fb = features.build_features(df)
    assert sum(fb.elo.values()) == pytest.approx(features.ELO_START * 6)


def test_promoted_team_takes_relegated_rating():
    df = make_matches(n_seasons=2)
    fb = features.FeatureBuilder()
    s0 = df[df.season == 2000]
    fb.start_season(2000, set(s0.home))
    for m in s0.itertuples():
        fb.update(m)
    old, new = set(s0.home), set(df[df.season == 2001].home)
    (relegated,), (promoted,) = old - new, new - old
    carried = features.ELO_START + features.ELO_SEASON_CARRY * (fb.elo[relegated] - features.ELO_START)
    fb.start_season(2001, new)
    assert fb.elo[promoted] == pytest.approx(carried)


@pytest.mark.parametrize("kind", ["logistic", "xgboost"])
def test_model_outputs_probabilities(kind):
    df, _ = features.build_features(make_matches())
    m = model.fit(df, kind)
    p = model.predict_proba(m, df.tail(10))
    assert p.shape == (10, 3)
    np.testing.assert_allclose(p.sum(1), 1, atol=1e-6)


def test_tracker_logs_once_and_scores(tmp_path, monkeypatch):
    monkeypatch.setattr(tracker, "LOG_PATH", tmp_path / "log.csv")
    preds = pd.DataFrame({
        "gameweek": [1, 1], "kickoff": ["2026-08-15", "2026-08-15"], "home": ["A", "C"], "away": ["B", "D"],
        "p_home": [0.6, 0.2], "p_draw": [0.25, 0.3], "p_away": [0.15, 0.5], "pick": ["H", "A"],
        "home_missing": [0, 0], "away_missing": [0, 0], "model": ["xgboost"] * 2,
    })
    assert tracker.append_to_log(preds, 2026) == 2
    assert tracker.append_to_log(preds, 2026) == 0  # never logged twice

    matches = pd.DataFrame({"season": [2026, 2026], "home": ["A", "C"], "away": ["B", "D"],
                            "home_goals": [2, 1], "away_goals": [0, 1]})
    log = tracker.update_results(matches)
    assert log["result"].tolist() == ["H", "D"]
    assert log["correct"].tolist() == [1, 0]
    rep = tracker.report(log, 2026)
    assert rep.loc[1, "accuracy"] == 0.5
    assert rep.loc[1, "log_loss"] == pytest.approx((-np.log(0.6) - np.log(0.3)) / 2)


def test_bookmaker_proba_removes_margin():
    df = pd.DataFrame({"odds_h": [2.0], "odds_d": [3.4], "odds_a": [3.8]})
    p = model.bookmaker_proba(df)
    assert p.sum() == pytest.approx(1)
    assert p[0, 0] > p[0, 2]
