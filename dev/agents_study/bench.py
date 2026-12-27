"""
Error of the plans of the engine with long horizons, for
`dev/agents_study/PLAN.md`. It runs on the code of this checkout.

    python dev/agents_study/bench.py checks    # month, seasonal cycles, notice (1 min)
    python dev/agents_study/bench.py victoria  # plans, 26 folds of 14 days
    python dev/agents_study/bench.py others    # weekly lags in other series

The data come from `fetch_dataset`, so it needs network access.
"""

from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "2")

import sys
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from skforecast.datasets import fetch_dataset

from skforecast_ai import ForecastingAssistant
from skforecast_ai.recommendation.autoregressive import estimate_seasonality
from skforecast_ai.recommendation.calendar import select_calendar_features

warnings.filterwarnings("ignore")

CALENDAR = ["hour", "minute", "day_of_week", "weekend"]
# The 14 days that follow, with Christmas, stay out of every measure.
VICTORIA_END = pd.Timestamp("2014-12-16 13:00", tz="UTC")


def weekly(week: int) -> dict:
    """Overrides of `plan` with weekly lags only."""
    return {
        "lags": [week, 2 * week],
        "window_features": [{"stats": ["mean"], "window_size": week}],
    }


VICTORIA_PLANS = {
    "observed exog (temperature, holiday)": {},
    "default, no exog": {"use_exog": False},
    "weekly lags": {"use_exog": False, **weekly(336)},
    "month only": {"use_exog": False, "calendar_features": [*CALENDAR, "month"]},
    "weekly lags and month": {
        "use_exog": False,
        "calendar_features": [*CALENDAR, "month"],
        **weekly(336),
    },
}

# Dataset, column, frequency and days of the horizon
OTHERS = {
    "Victoria, 1 h, 14 days": ("vic_electricity", "Demand", "h", 14),
    "Victoria, 1 h, 1 day": ("vic_electricity", "Demand", "h", 1),
    "Bikes, 1 h, 14 days": ("bike_sharing", "users", "h", 14),
    "Bikes, 1 h, 7 days": ("bike_sharing", "users", "h", 7),
    "Bikes, 1 h, 1 day": ("bike_sharing", "users", "h", 1),
    "ETTm1 OT, 15 min, 7 days": ("ett_m1", "OT", "15min", 7),
    "ETTm1 HUFL, 15 min, 7 days": ("ett_m1", "HUFL", "15min", 7),
}


def victoria() -> pd.DataFrame:
    data = fetch_dataset("vic_electricity", raw=True, verbose=False)
    data = data.rename(columns=str.lower)
    data["time"] = pd.to_datetime(data["time"], utc=True)
    data = data.set_index("time")[["demand", "temperature", "holiday"]]

    return data.loc[data.index < VICTORIA_END].asfreq("30min")


def fold_errors(
    data: pd.DataFrame, target: str, steps: int, n_folds: int, overrides: dict
) -> pd.Series:
    """MAE of each fold, training again in each one with all the data before it."""
    assistant = ForecastingAssistant()
    profile = assistant.profile(data, target=target)
    plan = assistant.plan(profile, steps=steps, **overrides)
    cv = assistant.create_cv(
        profile, plan, initial_train_size=len(data) - n_folds * steps, refit=True
    )
    result = assistant.backtest(
        data, cv, profile=profile, plan=plan, show_progress=False, confirm_cost=True
    )
    predictions = result.predictions
    errors = (predictions["y_true"] - predictions["pred"]).abs()

    return errors.groupby(predictions["fold"]).mean()


def naive_error(y: np.ndarray, period: int, steps: int, n_folds: int) -> float:
    """MAE of repeating the last `period` values, on the same folds."""
    origins = range(len(y) - n_folds * steps, len(y), steps)

    return float(np.mean([
        np.abs(np.resize(y[o - period:o], steps) - y[o:o + steps]).mean()
        for o in origins
    ]))


def victoria_plan(name: str) -> str:
    errors = fold_errors(victoria(), "demand", 672, 26, VICTORIA_PLANS[name])

    return f"{name:38s} mean {errors.mean():.0f}  median {errors.median():.0f}"


def other_series(name: str) -> str:
    dataset, column, freq, days = OTHERS[name]
    if dataset == "vic_electricity":
        data = victoria()[["demand"]].resample("h").mean()
        data.columns = ["y"]
    else:
        data = fetch_dataset(dataset, verbose=False)[[column]].astype(float)
        data = data.asfreq(freq).interpolate()
        data.columns = ["y"]
    day = pd.Timedelta("1D") // pd.Timedelta(data.index.freq)
    steps, n_folds = days * day, 12
    y = data["y"].to_numpy()
    values = {
        "day": naive_error(y, day, steps, n_folds),
        "week": naive_error(y, 7 * day, steps, n_folds),
        "default": fold_errors(data, "y", steps, n_folds, {}).mean(),
        "weekly lags": fold_errors(data, "y", steps, n_folds, weekly(7 * day)).mean(),
    }

    return f"{name:28s} " + "  ".join(f"{k} {v:.4g}" for k, v in values.items())


def checks() -> None:
    for freq, per_day in {"h": 24, "2h": 12, "30min": 48, "15min": 96, "min": 1440}.items():
        features = select_calendar_features("regression", freq, 3 * 365 * per_day)
        print(f"{freq:6s} 3 years  month: {'month' in features!s:6s}"
              f"seasonal periods: {estimate_seasonality(freq)}")

    data = victoria()
    assistant = ForecastingAssistant()
    for name, overrides in {"with exog": {}, "without": {"use_exog": False}}.items():
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            profile = assistant.profile(data, target="demand")
            plan = assistant.plan(profile, steps=672, **overrides)
            result = assistant.backtest(
                data, assistant.create_cv(profile, plan), profile=profile, plan=plan,
                show_progress=False,
            )
        texts = [str(w.message) for w in caught]
        print(f"default backtest {name}: MAE "
              f"{float(result.metrics['mean_absolute_error'].iloc[0]):.0f}, warnings "
              f"about the exog: {sum('exog' in text.lower() for text in texts)}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "checks"
    if mode == "checks":
        checks()
    else:
        if mode == "victoria":
            y = victoria()["demand"].to_numpy()
            for name, period in {"repeat the day": 48, "repeat the week": 336}.items():
                print(f"{name:38s} mean {naive_error(y, period, 672, 26):.0f}")
        job, names = {
            "victoria": (victoria_plan, VICTORIA_PLANS), "others": (other_series, OTHERS)
        }[mode]
        with ProcessPoolExecutor(3) as pool:
            for line in pool.map(job, names):
                print(line, flush=True)
