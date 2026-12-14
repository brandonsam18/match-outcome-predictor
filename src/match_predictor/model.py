"""Models: XGBoost (main) and multinomial logistic regression (linear baseline).

Both output P(home win), P(draw), P(away win) in that order (features.LABELS).
"""

from __future__ import annotations

import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data import PROJECT_ROOT
from .features import LABELS, feature_columns

MODELS_DIR = PROJECT_ROOT / "models"
BURN_IN_SEASONS = 1  # first season(s) only warm up Elo/form; not used for training
RECENCY_DECAY = 0.92  # sample weight multiplier per season of age

try:
    import xgboost as xgb
except Exception:  # missing OpenMP runtime on macOS, or not installed
    xgb = None


def xgboost_available() -> bool:
    return xgb is not None


def make_model(kind: str = "xgboost"):
    if kind == "logistic":
        # scikit-learn >= 1.10 renamed the inverse regularisation C to alpha = 1 / C.
        params = LogisticRegression().get_params()
        reg = {"alpha": 20.0} if "alpha" in params else {"C": 0.05}
        return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, **reg))
    if kind != "xgboost":
        raise ValueError(f"unknown model kind {kind!r}")
    if xgb is not None:
        return xgb.XGBClassifier(
            objective="multi:softprob",
            n_estimators=400,
            learning_rate=0.02,
            max_depth=3,
            min_child_weight=20,
            subsample=0.8,
            colsample_bytree=0.7,
            reg_lambda=5.0,
            eval_metric="mlogloss",
            n_jobs=4,
        )
    from sklearn.ensemble import HistGradientBoostingClassifier

    warnings.warn(
        "XGBoost could not be loaded (on macOS it needs `brew install libomp`); "
        "using scikit-learn's HistGradientBoostingClassifier instead.",
        stacklevel=2,
    )
    return HistGradientBoostingClassifier(
        learning_rate=0.03, max_iter=300, max_depth=3, min_samples_leaf=40, l2_regularization=5.0
    )


def training_rows(df: pd.DataFrame) -> pd.DataFrame:
    first = df["season"].min() + BURN_IN_SEASONS
    return df[df["season"] >= first]


def encode(y: pd.Series) -> np.ndarray:
    return y.map({label: i for i, label in enumerate(LABELS)}).to_numpy()


def fit(df: pd.DataFrame, kind: str = "xgboost"):
    train = training_rows(df)
    cols = feature_columns(train)
    weights = RECENCY_DECAY ** (train["season"].max() - train["season"]).to_numpy()
    model = make_model(kind)
    step = model.steps[-1][0] + "__sample_weight" if hasattr(model, "steps") else "sample_weight"
    model.fit(train[cols], encode(train["result"]), **{step: weights})
    model.feature_names_ = cols
    return model


def predict_proba(model, df: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(df[model.feature_names_])


def save(model, kind: str) -> Path:
    MODELS_DIR.mkdir(exist_ok=True)
    path = MODELS_DIR / f"{kind}.joblib"
    joblib.dump(model, path)
    return path


def load(kind: str):
    path = MODELS_DIR / f"{kind}.joblib"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing — run `match-predictor train` first")
    return joblib.load(path)


def score(y_true: pd.Series, proba: np.ndarray) -> dict:
    y = encode(y_true)
    proba = np.asarray(proba, dtype=float)
    proba = proba / proba.sum(1, keepdims=True)  # float32 outputs can sum to 0.9999999
    onehot = np.eye(3)[y]
    return {
        "matches": len(y),
        "accuracy": accuracy_score(y, proba.argmax(1)),
        "log_loss": log_loss(y, proba, labels=[0, 1, 2]),
        "brier": float(((proba - onehot) ** 2).sum(1).mean()),
    }


def bookmaker_proba(df: pd.DataFrame) -> np.ndarray:
    """Implied probabilities from average closing odds, with the margin removed."""
    inv = 1.0 / df[["odds_h", "odds_d", "odds_a"]].to_numpy(dtype=float)
    return inv / inv.sum(1, keepdims=True)
