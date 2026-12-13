# Match Outcome Predictor

A Python project for predicting Premier League match outcomes — home win, draw, or away win — from historical match data.

## Project structure

```
├── data/
│   ├── raw/          # Original downloaded datasets (not committed)
│   └── processed/    # Cleaned / feature-engineered data (not committed)
├── models/           # Trained model files (not committed)
├── notebooks/        # Exploration and analysis notebooks
├── src/match_predictor/  # Package source code
└── tests/            # Tests
```

## Setup

Requires Python 3.10+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Running tests

```bash
pytest
```

## Roadmap

- [ ] Collect historical Premier League results
- [ ] Clean data and engineer features (form, goal difference, home advantage, etc.)
- [ ] Train a baseline model
- [ ] Evaluate and iterate
