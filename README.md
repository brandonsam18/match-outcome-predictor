# Fulltime: Premier League Match Outcome Predictor

**Live site: https://brandonsam18.github.io/match-outcome-predictor/**

Predicts Premier League results (home win, draw or away win) with a probability for each, using XGBoost and a logistic-regression baseline. It's trained on every Premier League match since 2000-01. Each day it scores finished games, predicts upcoming fixtures and republishes the website automatically, so the public track record builds up over the season.

![Fulltime predictions page](docs/screenshot.jpg)

## The website

- **Predictions:** win/draw/loss probabilities for the next two gameweeks. Each card includes form, Elo ratings, injured players and the bookmakers' view.
- **Match Lab:** pick any two teams for a head-to-head prediction and a side-by-side comparison of their stats.
- **Power Rankings:** teams ranked by Elo, with season trend, recent change, league position, form and injury impact. Every column is sortable.
- **Track Record:** season accuracy against the bookmakers, running accuracy by gameweek, and every result. Also a backtest of past seasons, a calibration chart ("when it says 40%, does it happen 40% of the time?") and feature importance.
- **How it works:** the pipeline, features, limitations and tech stack.

It's a static site: plain HTML, CSS and JavaScript, with hand-built SVG charts, light and dark themes, and layouts that work on phones. Python does all the computation, and the browser only renders `site/data/site.json`.

## How it updates itself

A GitHub Action ([`.github/workflows/update.yml`](.github/workflows/update.yml)) runs every day at 07:00 UTC. It also runs on every push that changes the code or site. Each run:

1. runs the tests
2. downloads the latest results, injuries, fixtures and odds
3. scores logged predictions for games that have finished
4. retrains the model and predicts the next two gameweeks, refreshing predictions until kickoff (after kickoff they're locked)
5. commits `predictions/log.csv` and redeploys the site to GitHub Pages

You can also trigger it from the repo's **Actions** tab → *Update predictions and deploy site* → **Run workflow**.

Because the Action commits the prediction log, run `git pull` before pushing your own changes.

## Quick start

Requires Python 3.10+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

match-predictor download     # all seasons since 2000-01, plus live injuries and fixtures
match-predictor predict -v   # predict the next gameweek and log it
match-predictor track        # after the gameweek: score logged predictions
match-predictor backtest     # replay recent seasons week by week

match-predictor update       # the daily job: download, score, predict, export site data
match-predictor serve        # preview the website at http://localhost:8000
```

Example `predict` output:

```
Gameweek 15  (Elo adjusted for injuries)
  Home            Away               Home   Draw   Away   Pick
  Arsenal         Bournemouth         59%    21%    20%   Arsenal
      Arsenal missing: Saka (0%)
  Coventry        Aston Villa         27%    27%    46%   Aston Villa
```

### Running it by hand

The daily Action does all of this for you. To do it manually:

1. Before a gameweek: `match-predictor predict` adds predictions to `predictions/log.csv`. A fixture can be re-predicted with `--replace` until kickoff, and is locked after that.
2. After it: `match-predictor track` fills in the results and prints accuracy for each gameweek and for the season so far.
3. Commit `predictions/log.csv` to keep the track record.

## Data

| Source | What it provides |
|---|---|
| [football-data.co.uk](https://www.football-data.co.uk/englandm.php) | Every PL match since 2000-01: score, shots, shots on target, corners, cards, bookmaker odds. Updated twice a week. (The Datahub EPL dataset is a mirror of this.) |
| [Fantasy Premier League API](https://fantasy.premierleague.com/api/bootstrap-static/) | Live injury/suspension status and chance of playing for every player; fixture list with gameweeks; results that are hours old. |

Raw files go in `data/raw/` and are not committed.

The Kaggle datasets aren't used because they need a Kaggle API token. They also add little here: the match data duplicates football-data.co.uk, and player stats for a single season can't be used to train on past seasons.

## Features

Every feature is computed from matches played **before** kickoff, in one chronological pass. A test checks that changing a match's score doesn't change that match's features.

- **Team strength:** Elo rating, with home advantage, scaling by margin of victory, and regression toward the average between seasons. Promoted teams start at the rating of the teams they replaced.
- **Recent performance:** points, goals for and against, and shots on target for and against over the last 5 and 10 games. Also home-only form for the home team and away-only form for the away team.
- **Season so far:** points and goal difference per game, pulled toward the league average early in the season.
- **Past outcomes:** points from the last 6 head-to-head meetings.
- **Schedule:** days of rest.
- **Injuries:** see below.

### How injuries are handled

There is no free historical injury data, so the model can't *learn* what absences cost. Instead, `predict` uses live FPL data to estimate the share of each team's season output that's unavailable. Each player's output is weighted by FPL points and by chance of playing. The team's Elo rating is lowered by `300 × share`, so a star who provides ~10% of the team's points costs about 30 Elo. The 300 is a judgement call set in `injuries.py`. Turn the adjustment off with `--no-injuries`.

## Results

Walk-forward backtest: the model is retrained before every matchweek on all earlier matches, then predicts that matchweek. Covers 2023-24 to 2026-27 (the current season up to gameweek 14).

| Season | XGBoost | Logistic | Bookmakers |
|---|---|---|---|
| 2023-24 | 58.9% | 58.2% | 58.9% |
| 2024-25 | 51.8% | 52.4% | 54.2% |
| 2025-26 | 46.1% | 46.1% | 49.5% |
| 2026-27 (GW1-14) | 45.7% | 42.1% | 46.4% |

Accuracy at different stages of the season, pooled across those seasons:

| Matchweeks | XGBoost | Logistic | Bookmakers |
|---|---|---|---|
| 1-10 | 51.7% | 52.0% | 53.0% |
| 11-20 | 50.4% | 48.7% | 51.3% |
| 21-30 | 50.3% | 51.3% | 53.4% |
| 31-38 | 54.3% | 52.7% | 56.7% |

Takeaways:
- The model is a step behind the bookmakers, who also know team news, lineups and market information. Always picking the most common historical outcome (a home win) scores about 43%, and picking at random about 33%.
- Accuracy is best in matchweeks 31-38, once season-to-date stats are reliable. It doesn't rise steadily, though. How predictable a season is matters more: 2023-24 was much easier to call than 2025-26.
- XGBoost and logistic regression perform about the same. Most of the signal comes from Elo, which is close to linear.
- Draws are about 25% of results but almost never the single most likely outcome, so neither model nor the bookmakers pick them. The draw probability still matters for log loss.

![Backtest accuracy](reports/backtest_accuracy.png)

Full numbers are in `reports/backtest_summary.csv` and `reports/backtest_by_phase.csv`. Every backtest prediction is in `reports/backtest_predictions.csv`.

## Project structure

```
src/match_predictor/
  data.py       download + load football-data.co.uk and FPL data
  features.py   Elo, form, season, head-to-head, rest features
  injuries.py   FPL availability -> Elo adjustment
  model.py      XGBoost and logistic regression; scoring; bookmaker benchmark
  backtest.py   walk-forward backtest and charts
  tracker.py    live prediction log and season tracking
  export.py     builds site/data/site.json for the website
  cli.py        `match-predictor` command
site/                 the website (index.html, styles.css, app.js, charts.js)
.github/workflows/    daily update + deploy
predictions/log.csv   live predictions (committed by the Action)
reports/              backtest outputs (used by the site's Track Record page)
tests/
```

## Notes

- **XGBoost on macOS** needs the OpenMP runtime (`brew install libomp`). Without Homebrew, the CLI uses the copy that ships inside scikit-learn by relaunching itself with `DYLD_FALLBACK_LIBRARY_PATH` set. If XGBoost still can't load, it falls back to scikit-learn's `HistGradientBoostingClassifier` and prints a warning. To run tests with real XGBoost, use:
  `DYLD_FALLBACK_LIBRARY_PATH=$(python -c "import sklearn,os;print(os.path.dirname(sklearn.__file__)+'/.dylibs')") pytest`
- football-data.co.uk usually posts results within a few days of a game. `track` uses FPL results for matches it doesn't have yet, so predictions get scored promptly. Features only update once football-data.co.uk has the match, because FPL doesn't give shots.

## Running tests

```bash
pytest
```
