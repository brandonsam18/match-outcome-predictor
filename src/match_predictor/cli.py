"""Command-line interface: ``match-predictor <command>`` (or ``python -m match_predictor``)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _ensure_openmp() -> None:
    """On macOS without Homebrew's libomp, let XGBoost use scikit-learn's bundled copy.

    The dynamic loader reads DYLD_FALLBACK_LIBRARY_PATH only at process start, so
    re-launch once with it set if XGBoost fails to load.
    """
    if sys.platform != "darwin" or os.environ.get("MATCH_PREDICTOR_OMP_REEXEC"):
        return
    try:
        import xgboost  # noqa: F401
        return
    except Exception:
        pass
    try:
        import sklearn
    except ImportError:
        return
    dylibs = Path(sklearn.__file__).parent / ".dylibs"
    if not (dylibs / "libomp.dylib").exists():
        return
    env = dict(os.environ, MATCH_PREDICTOR_OMP_REEXEC="1")
    env["DYLD_FALLBACK_LIBRARY_PATH"] = os.pathsep.join(
        p for p in (str(dylibs), env.get("DYLD_FALLBACK_LIBRARY_PATH")) if p
    )
    os.execve(sys.executable, [sys.executable, "-m", "match_predictor", *sys.argv[1:]], env)


def _season_label(s: int) -> str:
    return f"{s}-{(s + 1) % 100:02d}"


def cmd_download(args) -> None:
    from . import data

    data.download_all()


def _features(include_fpl: bool = False):
    from . import data, features

    df, fb = features.build_features(data.load_matches(include_fpl=include_fpl))
    return df, fb


def cmd_train(args) -> None:
    from . import model

    df, _ = _features()
    for kind in args.models:
        path = model.save(model.fit(df, kind), kind)
        print(f"Trained {kind} on {len(model.training_rows(df))} matches -> {path.relative_to(model.PROJECT_ROOT)}")


def cmd_backtest(args) -> None:
    from . import backtest, data

    df, _ = _features()
    seasons = args.seasons or list(range(data.current_season_start() - 3, data.current_season_start() + 1))
    print(f"Walk-forward backtest over {', '.join(map(_season_label, seasons))} (retraining every matchweek)")
    res = backtest.run(df, seasons, args.models)
    pd = __import__("pandas")
    with pd.option_context("display.float_format", "{:.3f}".format, "display.width", 120):
        print("\nBy season:")
        print(res["summary"].pivot(index="season", columns="source", values="accuracy").rename(index=_season_label))
        print("\nBy part of season (all seasons pooled):")
        print(res["phases"].pivot(index="matchweeks", columns="source", values="accuracy"))
        print("\nLog loss (lower is better):")
        print(res["phases"].pivot(index="matchweeks", columns="source", values="log_loss"))
    print(f"\nSaved reports to {backtest.REPORTS_DIR.relative_to(data.PROJECT_ROOT)}/ (backtest_accuracy.png, CSVs)")


def cmd_predict(args) -> None:
    from . import data, injuries, model, tracker

    if not args.offline:
        data.download_all()
    df, fb = _features(include_fpl=True)
    bootstrap, fixtures = data.load_fpl()
    upcoming = data.upcoming_fixtures(bootstrap, fixtures)
    if upcoming.empty:
        print("No upcoming fixtures.")
        return
    if not args.all:
        gw = args.gameweek or upcoming["gameweek"].min()
        upcoming = upcoming[upcoming["gameweek"] == gw]

    m = model.fit(df, args.model)
    preds = tracker.predict(m, fb, upcoming, None if args.no_injuries else bootstrap, args.model)

    for gw, g in preds.groupby("gameweek"):
        print(f"\nGameweek {gw}" + ("" if args.no_injuries else "  (Elo adjusted for injuries)"))
        print(f"  {'Home':<16}{'Away':<16}{'Home':>7}{'Draw':>7}{'Away':>7}   Pick")
        for r in g.itertuples():
            pick = {"H": r.home, "D": "Draw", "A": r.away}[r.pick]
            print(f"  {r.home:<16}{r.away:<16}{r.p_home:>7.0%}{r.p_draw:>7.0%}{r.p_away:>7.0%}   {pick}")
            if args.verbose and not args.no_injuries:
                for team in (r.home, r.away):
                    out = injuries.key_absences(bootstrap, team)
                    if out:
                        print(f"      {team} missing: {', '.join(out)}")

    if not args.dry_run:
        n = tracker.append_to_log(preds, data.current_season_start(), replace_pending=args.replace)
        print(f"\nLogged {n} new prediction(s) to {tracker.LOG_PATH.relative_to(data.PROJECT_ROOT)}")


def cmd_track(args) -> None:
    from . import data, tracker

    if not args.offline:
        data.download_all()
    matches = data.load_matches(include_fpl=True)
    bootstrap, fixtures = data.load_fpl()
    log = tracker.update_results(matches, fixtures, bootstrap)
    season = args.season or data.current_season_start()
    rep = tracker.report(log, season)
    if rep.empty:
        print("No scored predictions yet. Run `match-predictor predict` before a gameweek, then `track` after it.")
        return
    print(f"Live predictions {_season_label(season)}")
    print(f"  {'GW':>3}{'Games':>7}{'Correct':>9}{'Acc':>7}{'Running':>9}{'LogLoss':>9}")
    for gw, r in rep.iterrows():
        print(f"  {gw:>3}{r.matches:>7.0f}{r.correct:>9.0f}{r.accuracy:>7.0%}{r.running_accuracy:>9.1%}{r.log_loss:>9.3f}")
    total = rep["matches"].sum()
    print(f"\n  Season: {rep['correct'].sum():.0f}/{total:.0f} correct ({rep['correct'].sum() / total:.1%})")
    path = tracker.REPORTS_DIR / f"live_{season}.png"
    tracker.plot(rep, season, path)
    print(f"  Chart: {path.relative_to(data.PROJECT_ROOT)}")


def cmd_export(args) -> None:
    from . import data, export

    if not args.offline:
        data.download_all()
    print("Exporting site data...")
    export.export()


def cmd_update(args) -> None:
    """The daily job: refresh data, score finished games, predict the next two
    gameweeks (refreshing predictions until kickoff), and export the site."""
    from . import data, export, model, tracker

    data.download_all()
    matches = data.load_matches(include_fpl=True)
    bootstrap, fixtures = data.load_fpl()
    log = tracker.update_results(matches, fixtures, bootstrap)
    print(f"Scored predictions: {int(log['result'].notna().sum()) if not log.empty else 0}")

    df, fb = _features(include_fpl=True)
    m = model.fit(df, "xgboost")
    upcoming = data.upcoming_fixtures(bootstrap, fixtures)
    gws = sorted(upcoming["gameweek"].unique())[:2]
    upcoming = upcoming[upcoming["gameweek"].isin(gws)]
    preds = tracker.predict(m, fb, upcoming, bootstrap, "xgboost") if not upcoming.empty else None
    if preds is not None:
        n = tracker.append_to_log(preds, data.current_season_start(), replace_pending=True)
        print(f"Logged/refreshed predictions for gameweek(s) {', '.join(map(str, gws))} ({n} rows)")
    print("Exporting site data...")
    export.export(m, preds)


def cmd_serve(args) -> None:
    import functools
    import http.server

    from . import export

    if not export.OUT_PATH.exists():
        sys.exit("site/data/site.json missing — run `match-predictor export` first")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(export.SITE_DIR))
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as httpd:
        print(f"Serving the site at http://localhost:{args.port}  (Ctrl+C to stop)")
        httpd.serve_forever()


def main(argv=None) -> None:
    if argv is None:
        _ensure_openmp()
    p = argparse.ArgumentParser(prog="match-predictor", description="Premier League match outcome predictor")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("download", help="download results, injuries and fixtures").set_defaults(func=cmd_download)

    s = sub.add_parser("train", help="train and save models on all played matches")
    s.add_argument("--models", nargs="+", default=["xgboost", "logistic"], choices=["xgboost", "logistic"])
    s.set_defaults(func=cmd_train)

    s = sub.add_parser("backtest", help="walk-forward backtest, retraining every matchweek")
    s.add_argument("--seasons", nargs="+", type=int, help="season start years, e.g. 2024 2025 (default: last 3 + current)")
    s.add_argument("--models", nargs="+", default=["xgboost", "logistic"], choices=["xgboost", "logistic"])
    s.set_defaults(func=cmd_backtest)

    s = sub.add_parser("predict", help="predict upcoming fixtures and log them")
    s.add_argument("--model", default="xgboost", choices=["xgboost", "logistic"])
    s.add_argument("--gameweek", type=int, help="gameweek to predict (default: next)")
    s.add_argument("--all", action="store_true", help="predict every remaining fixture")
    s.add_argument("--no-injuries", action="store_true", help="skip the injury adjustment")
    s.add_argument("--dry-run", action="store_true", help="print only; don't write to the log")
    s.add_argument("--replace", action="store_true", help="overwrite logged predictions not yet played")
    s.add_argument("--offline", action="store_true", help="use cached data; don't download")
    s.add_argument("-v", "--verbose", action="store_true", help="list key absences")
    s.set_defaults(func=cmd_predict)

    s = sub.add_parser("track", help="score logged predictions against results")
    s.add_argument("--season", type=int)
    s.add_argument("--offline", action="store_true", help="use cached data; don't download")
    s.set_defaults(func=cmd_track)

    s = sub.add_parser("export", help="write site/data/site.json for the website")
    s.add_argument("--offline", action="store_true", help="use cached data; don't download")
    s.set_defaults(func=cmd_export)

    sub.add_parser("update", help="daily job: download, score, predict, export").set_defaults(func=cmd_update)

    s = sub.add_parser("serve", help="preview the website locally")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
