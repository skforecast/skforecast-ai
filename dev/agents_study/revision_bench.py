"""
Small experiments of `dev/agents_study/REVISION.md`, the review of
`PLAN.md` and `bench.py`. It runs on the code of this checkout.

    python dev/agents_study/revision_bench.py exog      # optimism of observed exog
    python dev/agents_study/revision_bench.py windows   # 24 folds against 26 folds
    python dev/agents_study/revision_bench.py month     # month, on and off
    python dev/agents_study/revision_bench.py weekly    # weekly lags, more series
    python dev/agents_study/revision_bench.py select    # what `compare` would choose
    python dev/agents_study/revision_bench.py added     # the 371 of the plan
    python dev/agents_study/revision_bench.py naive     # day or week, by horizon
    python dev/agents_study/revision_bench.py mcp       # what the server says today
    python dev/agents_study/revision_bench.py chronos   # needs chronos-forecasting

`month`, `weekly` and `select` take names of cases after the mode, to run
only those. The error of each fold goes to `revision_results/<mode>.csv`
(one row per fold, or per horizon in `naive`), so the medians and the intervals can be repeated
without running the models again.
"""

from __future__ import annotations

import os

# skforecast sets the threads of LightGBM from the cores joblib counts and
# ignores `OMP_NUM_THREADS`: without this, the processes fight for the cores.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("LOKY_MAX_CPU_COUNT", "1")

import sys
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bench import CALENDAR, victoria, weekly  # noqa: E402
from skforecast.datasets import fetch_dataset  # noqa: E402

from skforecast_ai import ForecastingAssistant  # noqa: E402

warnings.filterwarnings("ignore")

RESULTS = Path(__file__).resolve().parent / "revision_results"
WORKERS = 4

# Dataset, column, frequency, days of the horizon. The first block are the
# cases of `bench.py` and the row of Spain, which it does not have; the
# second block are series the plan did not use.
CASES = {
    "vic_30min_14d": ("vic_electricity", "demand", "30min", 14),
    "vic_h_14d": ("vic_electricity", "demand", "h", 14),
    "vic_h_1d": ("vic_electricity", "demand", "h", 1),
    "bike_h_14d": ("bike_sharing", "users", "h", 14),
    "bike_h_7d": ("bike_sharing", "users", "h", 7),
    "bike_h_1d": ("bike_sharing", "users", "h", 1),
    "ettm1_ot_7d": ("ett_m1", "OT", "15min", 7),
    "ettm1_hufl_7d": ("ett_m1", "HUFL", "15min", 7),
    "spain_h_14d": ("europe_electricity_load", "spain", "h", 14),
    "portugal_h_14d": ("europe_electricity_load", "portugal", "h", 14),
    "france_h_14d": ("europe_electricity_load", "france", "h", 14),
    "italy_h_14d": ("europe_electricity_load", "italy", "h", 14),
    "germany_h_14d": ("europe_electricity_load", "germany", "h", 14),
    "spain_h_7d": ("europe_electricity_load", "spain", "h", 7),
    "france_h_7d": ("europe_electricity_load", "france", "h", 7),
    "germany_h_7d": ("europe_electricity_load", "germany", "h", 7),
    "ettm2_ot_7d": ("ett_m2_extended", "OT", "15min", 7),
    "ettm2_hufl_7d": ("ett_m2_extended", "HUFL", "15min", 7),
    "valencia_no2_7d": ("air_quality_valencia_no_missing", "no2", "h", 7),
    "valencia_o3_7d": ("air_quality_valencia_no_missing", "o3", "h", 7),
}
WEEK_OR_MORE = [name for name, case in CASES.items() if case[3] >= 7]

# Series with two years or more at a frequency below the day. With `h` the
# plan gets `month` today; with `30min` and `2h` it would after the fix.
MONTH_CASES = {
    "vic_30min_14d": ("vic_electricity", "demand", "30min", 14),
    "vic_h_14d": ("vic_electricity", "demand", "h", 14),
    "vic_2h_14d": ("vic_electricity", "demand", "2h", 14),
    "bike_h_14d": ("bike_sharing", "users", "h", 14),
    "spain_h_14d": ("europe_electricity_load", "spain", "h", 14),
    "spain_2h_14d": ("europe_electricity_load", "spain", "2h", 14),
    "france_h_14d": ("europe_electricity_load", "france", "h", 14),
    "france_2h_14d": ("europe_electricity_load", "france", "2h", 14),
    "germany_h_14d": ("europe_electricity_load", "germany", "h", 14),
    "italy_h_14d": ("europe_electricity_load", "italy", "h", 14),
    "valencia_no2_14d": ("air_quality_valencia_no_missing", "no2", "h", 14),
    "valencia_o3_14d": ("air_quality_valencia_no_missing", "o3", "h", 14),
}


def load(case: tuple) -> tuple[pd.DataFrame, int, int]:
    """Series in a column `y`, steps of a day and steps of the horizon."""
    dataset, column, freq, days = case
    if dataset == "vic_electricity":
        data = victoria()[[column]]
    else:
        data = fetch_dataset(dataset, verbose=False)[[column]].astype(float)
    # As `bench.py`: a mean when the frequency is coarser, no gaps.
    data = data.resample(freq).mean().interpolate()
    data.columns = ["y"]
    day = int(pd.Timedelta("1D") / pd.Timedelta(data.index.freq))

    return data, day, days * day


def fold_mae(
    data: pd.DataFrame,
    steps: int,
    n_folds: int,
    overrides: dict,
    clean_profile: bool = False,
) -> pd.Series:
    """
    MAE of each fold, as `fold_errors` of `bench.py`. With `clean_profile`
    the lags and windows come from a profile of the data before the first
    fold: `bench.py` profiles the whole series, test folds included.
    """
    assistant = ForecastingAssistant()
    first = len(data) - n_folds * steps
    if clean_profile and "lags" not in overrides:
        early = assistant.plan(
            assistant.profile(data.iloc[:first], target="y"), steps=steps
        )
        overrides = {
            **overrides,
            "lags": early.forecaster_kwargs["lags"],
            "window_features": [
                dict(window) for window in early.forecaster_kwargs["window_features"]
            ],
        }
    profile = assistant.profile(data, target="y")
    plan = assistant.plan(profile, steps=steps, **overrides)
    cv = assistant.create_cv(profile, plan, initial_train_size=first, refit=True)
    predictions = assistant.backtest(
        data, cv, profile=profile, plan=plan, show_progress=False, confirm_cost=True
    ).predictions
    errors = (predictions["y_true"] - predictions["pred"]).abs()

    return errors.groupby(predictions["fold"].to_numpy()).mean()


def naive_folds(y: np.ndarray, period: int, steps: int, n_folds: int) -> np.ndarray:
    """MAE of each fold when the last `period` values are repeated."""
    return np.array([
        np.abs(np.resize(y[o - period:o], steps) - y[o:o + steps]).mean()
        for o in range(len(y) - n_folds * steps, len(y), steps)
    ])


def change(base: np.ndarray, new: np.ndarray, block: int = 3) -> str:
    """Change of the mean error in %, with its 90 % interval by blocks of folds."""
    base, new = np.asarray(base), np.asarray(new)
    rng = np.random.default_rng(0)
    n = len(base)
    starts = rng.integers(0, n, size=(5000, -(-n // block)))
    index = ((starts[..., None] + np.arange(block)) % n).reshape(5000, -1)[:, :n]
    ratios = 100 * (new[index].mean(axis=1) / base[index].mean(axis=1) - 1)
    low, high = np.percentile(ratios, [5, 95])

    return (
        f"{100 * (new.mean() / base.mean() - 1):+6.1f} % [{low:+.1f}, {high:+.1f}] "
        f"wins {int((new < base).sum())}/{n}"
    )


def save(mode: str, frame: pd.DataFrame) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{mode}.csv"
    if path.exists():
        # A run of some cases replaces only their rows.
        old = pd.read_csv(path)
        old = old[~old["case"].isin(frame["case"].unique())]
        frame = pd.concat([old, frame], ignore_index=True)
    frame.round(4).to_csv(path, index=False)


def run_jobs(job, jobs: list, workers: int = WORKERS) -> list:
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(job, *zip(*jobs)))


# ------------------------------------------------------------- exog, windows


def usual_temperature(temperature: pd.Series) -> pd.Series:
    """
    Temperature usual on each date: mean, at the same time of the day, of the
    15 days centered on the same date of the previous year. It is known two
    weeks (and 50 more) before the date.
    """
    day = 48
    shifted = [temperature.shift(d * day) for d in range(357, 372)]

    return pd.concat(shifted, axis=1).mean(axis=1)


def exog_job(name: str, columns: list, future: str) -> tuple[str, pd.Series]:
    """Default strategy of `create_cv`: the 226 and the 313 of the plan."""
    data = victoria()
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data[["demand", *columns]], target="demand", exog_columns=columns
    )
    plan = assistant.plan(profile, steps=672)
    cv = assistant.create_cv(profile, plan)
    # The strategy names the last date of the first training set.
    last_train = pd.Timestamp(cv.cv.initial_train_size, tz="UTC")
    if future == "usual":
        # Trained once (`refit=False`) with the observed values; the ones
        # the test folds read are replaced by the usual ones.
        usual = usual_temperature(data["temperature"])
        data["temperature"] = data["temperature"].where(
            data.index <= last_train, usual
        )
    predictions = assistant.backtest(
        data[["demand", *columns]], cv, profile=profile, plan=plan,
        show_progress=False,
    ).predictions
    errors = (predictions["y_true"] - predictions["pred"]).abs()
    print(f"{name:44s} pooled MAE {errors.mean():6.1f}", flush=True)

    return name, errors.groupby(predictions["fold"].to_numpy()).mean()


def exog() -> None:
    jobs = [
        ("no exog", [], "none"),
        ("holiday only", ["holiday"], "observed"),
        ("temperature observed, holiday", ["temperature", "holiday"], "observed"),
        ("temperature usual in the test, holiday", ["temperature", "holiday"], "usual"),
    ]
    results = dict(run_jobs(exog_job, jobs))
    save("exog", pd.concat([
        pd.DataFrame({"case": name, "fold": errors.index, "mae": errors.to_numpy()})
        for name, errors in results.items()
    ]))
    base = results["no exog"].to_numpy()
    for name, errors in results.items():
        print(f"{name:44s} against no exog: {change(base, errors.to_numpy())}")


def window_job(name: str, exog_columns: list, refit: bool, future: str) -> tuple:
    """The 26 folds of the plan, by hand, to change the future temperature."""
    data = victoria()[["demand", *exog_columns]]
    assistant = ForecastingAssistant()
    profile = assistant.profile(data, target="demand", exog_columns=exog_columns)
    plan = assistant.plan(profile, steps=672)
    first = len(data) - 26 * 672
    forecaster = None
    if exog_columns and future == "usual":
        usual = usual_temperature(data["temperature"])
    errors = []
    for origin in range(first, len(data), 672):
        train, test = data.iloc[:origin], data.iloc[origin:origin + 672]
        if forecaster is None or refit:
            forecaster = build_forecaster(plan)
            forecaster.fit(
                y=train["demand"], exog=train[exog_columns] if exog_columns else None
            )
        known = test[exog_columns].copy() if exog_columns else None
        if future == "usual":
            known["temperature"] = usual.iloc[origin:origin + 672]
        predictions = forecaster.predict(
            672, last_window=train["demand"].iloc[-forecaster.window_size:], exog=known
        )
        errors.append((test["demand"] - predictions).abs().mean())
    starts = data.index[range(first, len(data), 672)]

    return name, pd.Series(errors, index=starts)


def build_forecaster(plan):
    """Forecaster of a plan of Victoria, written as its script does."""
    from lightgbm import LGBMRegressor
    from skforecast.preprocessing import CalendarFeatures, RollingFeatures
    from skforecast.recursive import ForecasterRecursive

    kwargs = plan.forecaster_kwargs
    stats = [
        (stat, window["window_size"])
        for window in kwargs["window_features"] for stat in window["stats"]
    ]

    return ForecasterRecursive(
        estimator            = LGBMRegressor(random_state=123, verbose=-1),
        lags                 = kwargs["lags"],
        window_features      = RollingFeatures(
                                   stats        = [stat for stat, _ in stats],
                                   window_sizes = [size for _, size in stats],
                               ),
        calendar_features    = CalendarFeatures(**kwargs["calendar_features"]),
        categorical_features = "auto",
        dropna_from_series   = False,
    )


def windows() -> None:
    both = ["temperature", "holiday"]
    jobs = [
        ("no exog, trained in each fold", [], True, "none"),
        ("no exog, trained once", [], False, "none"),
        ("observed, trained in each fold", both, True, "observed"),
        ("observed, trained once", both, False, "observed"),
        ("usual, trained in each fold", both, True, "usual"),
        ("usual, trained once", both, False, "usual"),
    ]
    results = dict(run_jobs(window_job, jobs))
    save("windows", pd.concat([
        pd.DataFrame({"case": name, "start": errors.index, "mae": errors.to_numpy()})
        for name, errors in results.items()
    ]))
    late = pd.Timestamp("2014-01-26", tz="UTC")
    for name, errors in results.items():
        print(
            f"{name:34s} 26 folds: mean {errors.mean():5.0f} median "
            f"{errors.median():5.0f}   from 2014-01-26 ({(errors.index > late).sum()}"
            f" folds): mean {errors[errors.index > late].mean():5.0f}"
        )


# --------------------------------------------------------------------- month


def month_job(name: str, lags: str, with_month: bool) -> tuple:
    case = MONTH_CASES[name]
    data, day, steps = load(case)
    n_folds = 26 if case[0] == "vic_electricity" else 24
    base = [f for f in CALENDAR if f != "minute" or case[2].endswith("min")]
    overrides = {"calendar_features": [*base, "month"] if with_month else base}
    if lags == "weekly":
        overrides |= weekly(7 * day)
    errors = fold_mae(data, steps, n_folds, overrides)

    return name, lags, with_month, errors


def month(names: list) -> None:
    jobs = [
        (name, lags, with_month)
        for name in names or MONTH_CASES
        for lags in ("default", "weekly")
        for with_month in (False, True)
    ]
    found = {job[:3]: job[3] for job in run_jobs(month_job, jobs)}
    save("month", pd.concat([
        pd.DataFrame({
            "case": name, "lags": lags, "month": with_month,
            "fold": errors.index, "mae": errors.to_numpy(),
        })
        for (name, lags, with_month), errors in found.items()
    ]))
    for name in names or MONTH_CASES:
        for lags in ("default", "weekly"):
            off, on = (found[name, lags, m].to_numpy() for m in (False, True))
            print(
                f"{name:18s} {lags:8s} mean {off.mean():7.4g} -> {on.mean():7.4g}  "
                f"median {np.median(off):7.4g} -> {np.median(on):7.4g}  "
                f"{change(off, on)}"
            )


# -------------------------------------------------------------------- weekly


def weekly_job(name: str, plan: str) -> tuple:
    data, day, steps = load(CASES[name])
    n_folds = 12
    if plan in ("day", "week"):
        period = day if plan == "day" else 7 * day
        errors = naive_folds(data["y"].to_numpy(), period, steps, n_folds)
        return name, plan, pd.Series(errors)
    overrides = weekly(7 * day) if plan == "weekly" else {}
    clean = plan == "default, clean profile"

    return name, plan, fold_mae(data, steps, n_folds, overrides, clean)


def weekly_lags(names: list) -> None:
    plans = ["day", "week", "default", "default, clean profile", "weekly"]
    jobs = [(name, plan) for name in names or CASES for plan in plans]
    found = {job[:2]: job[2] for job in run_jobs(weekly_job, jobs)}
    save("weekly", pd.concat([
        pd.DataFrame({
            "case": name, "plan": plan, "fold": errors.index, "mae": errors.to_numpy(),
        })
        for (name, plan), errors in found.items()
    ]))
    for name in names or CASES:
        errors = {plan: found[name, plan].to_numpy() for plan in plans}
        print(
            f"{name:16s} " + "  ".join(f"{p} {e.mean():.4g}" for p, e in errors.items())
            + f"  | weekly against default {change(errors['default'], errors['weekly'])}"
        )


# -------------------------------------------------------------------- select


def select_job(name: str, block: int) -> tuple:
    """
    What `compare` ranks first with the data before a cutoff, and the error
    of both plans in the 4 folds that follow it. Three cutoffs per case.
    """
    data, day, steps = load(CASES[name])
    end = len(data) - (2 - block) * 4 * steps
    cutoff = end - 4 * steps
    history = data.iloc[:cutoff]
    assistant = ForecastingAssistant()
    profile = assistant.profile(history, target="y")
    plan = assistant.plan(profile, steps=steps)
    ranking = assistant.compare(
        history, assistant.create_cv(profile, plan), profile=profile,
        candidates=[("default", {}), ("weekly", weekly(7 * day))],
        metric="mean_absolute_error", show_progress=False,
    ).results.set_index("name")["mean_absolute_error"]
    after = {
        "default": fold_mae(data.iloc[:end], steps, 4, {}).mean(),
        "weekly": fold_mae(data.iloc[:end], steps, 4, weekly(7 * day)).mean(),
    }

    return {
        "case": name, "cutoff": str(data.index[cutoff]),
        "compare_default": ranking["default"], "compare_weekly": ranking["weekly"],
        "baseline": ranking.drop(["default", "weekly"]).min(),
        "after_default": after["default"], "after_weekly": after["weekly"],
    }


def select(names: list) -> None:
    jobs = [(name, block) for name in names or CASES for block in range(3)]
    frame = pd.DataFrame(run_jobs(select_job, jobs))
    frame["chosen"] = np.where(
        frame["compare_weekly"] < frame["compare_default"], "weekly", "default"
    )
    frame["best"] = np.where(
        frame["after_weekly"] < frame["after_default"], "weekly", "default"
    )
    save("select", frame)
    print(frame.round(3).to_string(index=False))


# ------------------------------------------------------ added, mcp, chronos


def added() -> None:
    """Weekly lags added to the default ones, not in their place (371)."""
    data = victoria()[["demand"]].rename(columns={"demand": "y"})
    assistant = ForecastingAssistant()
    plan = assistant.plan(assistant.profile(data, target="y"), steps=672)
    lags = [*plan.forecaster_kwargs["lags"], 336, 672]
    errors = fold_mae(data, 672, 26, {"lags": lags})
    print(f"default lags, 336 and 672: mean {errors.mean():.0f} median "
          f"{errors.median():.0f}")


def mcp() -> None:
    """Notices and sentences of the server for the problem of the study."""
    import json

    import anyio
    from mcp import Client

    from skforecast_ai.mcp import create_server

    async def talk(directory: str) -> None:
        server = create_server(allow_dir=directory)
        async with Client(server) as client:
            async def call(name: str, **arguments) -> dict:
                result = await client.call_tool(name, arguments)
                texts = [c.text for c in result.content]
                content = result.structured_content or json.loads(texts[0])
                print(f"\n== {name}")
                for notice in content.get("notices", []):
                    print(f"   [{notice['category']}] {notice['message']}")
                return content

            profile = await call(
                "profile", data_path=f"{directory}/demand.csv", target="demand"
            )
            for use_exog in (True, False):
                plan = await call(
                    "plan", profile_id=profile["id"], steps=672, use_exog=use_exog
                )
                cv = await call("create_cv", plan_id=plan["id"])
                result = await call("backtest", cv_id=cv["id"])
                print("   ...", result["summary"][-900:].replace("\n", " "))
            result = await call("compare", cv_id=cv["id"])
            print("   ...", result["summary"][:1500])

    with tempfile.TemporaryDirectory() as directory:
        directory = str(Path(directory).resolve())
        victoria().reset_index().to_csv(f"{directory}/demand.csv", index=False)
        anyio.run(talk, directory)


def chronos() -> None:
    """Chronos-3 small, without exog: default strategy and 26 folds."""
    data = victoria()[["demand"]]
    assistant = ForecastingAssistant()
    profile = assistant.profile(data, target="demand")
    plan = assistant.plan(profile, steps=672, forecaster="ForecasterFoundation")
    frames = []
    for name, cv in {
        "default strategy": assistant.create_cv(profile, plan),
        "26 folds": assistant.create_cv(
            profile, plan, initial_train_size=len(data) - 26 * 672
        ),
    }.items():
        predictions = assistant.backtest(
            data, cv, profile=profile, plan=plan, show_progress=False
        ).predictions
        errors = (predictions["y_true"] - predictions["pred"]).abs()
        folds = errors.groupby(predictions["fold"].to_numpy()).mean()
        print(
            f"{name}: pooled MAE {errors.mean():.1f}, median of the "
            f"{len(folds)} folds {folds.median():.1f}", flush=True,
        )
        frames.append(
            pd.DataFrame({"case": name, "fold": folds.index, "mae": folds.to_numpy()})
        )
    save("chronos", pd.concat(frames))


def naive() -> None:
    """Repeat the day or the week, by horizon, in the last year (no model)."""
    series = {case[:3]: case for case in CASES.values()}
    horizons = (1, 1.5, 2, 3, 7, 14)
    rows = []
    for (dataset, column, freq), case in series.items():
        frame, day, _ = load(case)
        y = frame["y"].to_numpy()
        span = min(365 * day, len(y) - 8 * day)
        name = f"{dataset} {column} {freq}"
        for days in horizons:
            steps = int(days * day)
            by_day, by_week = (
                naive_folds(y, period * day, steps, span // steps).mean()
                for period in (1, 7)
            )
            rows.append({
                "case": name, "days": days, "folds": span // steps,
                "day": by_day, "week": by_week,
                "week against day": 100 * (by_week / by_day - 1),
            })
    table = pd.DataFrame(rows)
    save("naive", table)
    print(table.pivot(
        index="case", columns="days", values="week against day"
    ).round(1).to_string())


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    simple = {
        "exog": exog, "windows": windows, "added": added, "mcp": mcp,
        "chronos": chronos, "naive": naive,
    }
    by_case = {"month": month, "weekly": weekly_lags, "select": select}
    if mode in simple:
        simple[mode]()
    elif mode in by_case:
        by_case[mode](sys.argv[2:])
    else:
        sys.exit(__doc__)
