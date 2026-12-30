"""
Measure the baseline that `compare()` chooses on its folds against the fixed
one `plan()` gives to `ForecasterEquivalentDate`: the error of both, how
often the conclusion of `compare()` changes, and what the search costs.

Every series runs one `compare()` of two candidates (`ForecasterRecursive`
with the default estimator and with `Ridge`) and one backtest of the fixed
baseline on the same folds. The conclusion is the set of candidates that beat
the baseline. The folds cover the last 40 % of the series, at most 60 folds and
8000 predictions.

Usage (from the repository root, downloads the datasets once)::

    python tools/perf/baseline_choice.py result.csv
"""

from __future__ import annotations

import argparse
import sys
import time
import warnings
from pathlib import Path

import pandas as pd

MAX_FOLDS = 60
MAX_PREDICTIONS = 8_000


def load_series(name: str) -> tuple[pd.Series, list[int]]:
    """Series and horizons of a case of `CASES`."""
    from skforecast.datasets import fetch_dataset

    dataset, column, frequency, _, horizons = CASES[name]
    data = fetch_dataset(dataset, verbose=False)
    if dataset == "store_sales":
        data = data[(data["store"] == 1) & (data["item"] == 1)]
    elif dataset == "australia_tourism":
        data = data[[column]].groupby(level=0).sum()
    series = data[column].astype(float).asfreq(data.index.freq or frequency)
    series = series.interpolate()
    if series.index.freqstr != frequency:
        # The first and the last period can be incomplete.
        series = series.resample(frequency).mean().iloc[1:-1]

    return series.rename("y"), horizons


# Name: dataset, column, frequency, whether the week matters, horizons.
CASES = {
    "Victoria demand": ("vic_electricity", "Demand", "30min", "yes", [48, 336]),
    "Transformer oil temp.": ("ett_m1", "OT", "15min", "no", [96, 672]),
    "Bike sharing": ("bike_sharing", "users", "h", "yes", [24, 168]),
    "Spain load": ("europe_electricity_load", "spain", "h", "yes", [24, 168]),
    "Valencia NO2": (
        "air_quality_valencia_no_missing", "no2", "h", "weak", [24, 168]
    ),
    "Valencia O3": (
        "air_quality_valencia_no_missing", "o3", "h", "no", [24, 168]
    ),
    "Website visits": ("website_visits", "users", "D", "yes", [7, 28]),
    "UK flights": ("uk_daily_flights", "Number of flights", "D", "yes", [7, 28]),
    "BiciMAD": ("bicimad", "users", "D", "yes", [7, 28]),
    "Madrid metro": ("public_transport_madrid", "metro", "D", "yes", [7, 28]),
    "Store sales": ("store_sales", "sales", "D", "yes", [7, 28]),
    "Valencia NO2, daily": (
        "air_quality_valencia_no_missing", "no2", "D", "weak", [7, 28]
    ),
    "Spain load, weekly": (
        "europe_electricity_load", "spain", "W-SUN", "no", [4, 13]
    ),
    "h2o": ("h2o", "x", "MS", "no", [6, 12]),
    "Fuel, gasoline": ("fuel_consumption", "Gasolinas", "MS", "no", [6, 12]),
    "Australia spending": ("expenditures_australia", "turnover", "MS", "no", [6, 12]),
    "Australia tourism": ("australia_tourism", "Trips", "QS-OCT", "no", [4]),
}


def measure(case: tuple[str, int]) -> dict:
    """Compare the two baselines on one series and horizon."""
    from skforecast.model_selection import TimeSeriesFold

    import skforecast_ai.assistant as module
    from skforecast_ai import ForecastingAssistant

    name, steps = case
    series, _ = load_series(name)
    # A year of the finest data is enough, and keeps the run short.
    series = series.iloc[-20_000:]
    n_test = min(int(len(series) * 0.4), MAX_FOLDS * steps, MAX_PREDICTIONS)
    n_test = n_test // steps * steps
    cv = TimeSeriesFold(
        steps              = steps,
        initial_train_size = len(series) - n_test,
        refit              = False,
    )
    assistant = ForecastingAssistant()
    search, spent = module.search_baseline, []

    def timed_search(**kwargs):
        start = time.perf_counter()
        try:
            return search(**kwargs)
        finally:
            spent.append(time.perf_counter() - start)

    module.search_baseline = timed_search
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        profile = assistant.profile(series)
        start = time.perf_counter()
        result = assistant.compare(
            data          = series,
            cv            = cv,
            profile       = profile,
            candidates    = [
                                ("default", {"forecaster": "ForecasterRecursive"}),
                                (
                                    "ridge",
                                    {
                                        "forecaster": "ForecasterRecursive",
                                        "estimator": "Ridge",
                                    },
                                ),
                            ],
            show_progress = False,
        )
        total = time.perf_counter() - start
        fixed_plan = assistant.plan(
            profile, steps=steps, forecaster="ForecasterEquivalentDate"
        )
        fixed = assistant.backtest(
            data=series, cv=cv, profile=profile, plan=fixed_plan, show_progress=False
        )
    module.search_baseline = search

    metric = result.ranking_metric
    before = fixed.metrics[metric].iloc[0]
    errors = result.results.set_index("name")[metric]
    after = errors.pop(result.baseline_name)

    return {
        "series": name,
        "frequency": profile.data_profile.frequency,
        "weekly pattern": CASES[name][3],
        "steps": steps,
        "folds": result.cv_config["n_folds"],
        "offset before": fixed_plan.forecaster_kwargs["offset"],
        "error before": before,
        "baseline now": result.baseline_name,
        "error now": after,
        "change %": 100 * (after - before) / before,
        "best candidate": errors.min(),
        "beat it before": int((errors < before).sum()),
        "beat it now": int((errors < after).sum()),
        "search s": spent[0] if spent else 0.0,
        "compare s": total,
    }


def main() -> int:
    """Measure every case and write the table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="CSV file of the results")
    args = parser.parse_args()

    cases = [(name, steps) for name in CASES for steps in CASES[name][4]]
    # One after another: the times would not be comparable otherwise.
    rows = []
    for case in cases:
        rows.append(measure(case))
        print(*case, f"{rows[-1]['compare s']:.1f} s", file=sys.stderr, flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(args.output, index=False, float_format="%.4g")
    print(table.to_string(index=False))
    changed = table["beat it before"] != table["beat it now"]
    print(
        f"{len(table)} cases of {table['series'].nunique()} series. Lower error in "
        f"{int((table['change %'] < -1e-9).sum())}, higher in "
        f"{int((table['change %'] > 1e-9).sum())}. The conclusion changes in "
        f"{int(changed.sum())}."
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
