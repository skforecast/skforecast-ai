# Fixtures for the checks of the last window of the target

import warnings

import numpy as np
import pandas as pd
from skforecast.exceptions import MissingValuesWarning

from skforecast.model_selection import TimeSeriesFold

from skforecast_ai import ForecastingAssistant

from tests.fixtures_datasets import df_h2o, df_items_sales_long

_assistant = ForecastingAssistant()

# --- Daily single series with a date column, 60 dates ---
# Last date 2023-03-01. Position 1 is the last value, position 5 the value
# of 2023-02-25.
_dates = pd.date_range("2023-01-01", periods=60, freq="D")
data_single = pd.DataFrame({
    "date": _dates,
    "y": 10.0 + np.sin(np.arange(60)) + np.arange(60) * 0.1,
})
profile_single = _assistant.profile(
    data_single, target="y", date_column="date"
).data_profile

# Lags 1 and 5 and a rolling mean of 3, 3 steps: a recursive forecaster reads
# positions 1 (lag 1) and 3, 4 and 5 (lag 5 at steps 3, 2 and 1); the
# rolling mean skips missing values.
_single_kwargs = {
    "steps": 3,
    "lags": [1, 5],
    "window_features": [{"stats": ["mean"], "window_size": 3}],
}
plan_single_ridge = _assistant.plan(
    _assistant.profile(data_single, target="y", date_column="date"),
    estimator="Ridge", **_single_kwargs,
)
plan_single_lgbm = _assistant.plan(
    _assistant.profile(data_single, target="y", date_column="date"),
    estimator="LGBMRegressor", **_single_kwargs,
)
plan_single_direct = _assistant.plan(
    _assistant.profile(data_single, target="y", date_column="date"),
    estimator="Ridge", forecaster="ForecasterDirect", **_single_kwargs,
)
plans_single_without_lags = {
    "stats": _assistant.plan(
        _assistant.profile(data_single, target="y", date_column="date"),
        steps=3, forecaster="ForecasterStats",
    ),
    "foundation": _assistant.plan(
        _assistant.profile(data_single, target="y", date_column="date"),
        steps=3, forecaster="ForecasterFoundation",
    ),
}
# ForecasterEquivalentDate with an offset of 7: the 3 steps read positions
# 7, 6 and 5.
plan_single_baseline = _assistant.plan(
    _assistant.profile(data_single, target="y", date_column="date"),
    steps=3, forecaster="ForecasterEquivalentDate",
).model_copy(update={"forecaster_kwargs": {"offset": 7, "n_offsets": 1}})


def with_missing(data: pd.DataFrame, positions: list[int], column: str = "y"):
    """
    Return a copy of `data` with the target missing at `positions` (1 is the
    last row).
    """
    data = data.copy()
    for position in positions:
        data.loc[data.index[-position], column] = np.nan
    return data


# --- Wide data with three series (items_sales, last date 2012-04-29) ---
data_wide = df_items_sales_long.pivot(
    index="date", columns="series", values="value"
)
data_wide.columns.name = None
_profile_wide = _assistant.profile(data_wide, target=list(data_wide.columns))
profile_wide = _profile_wide.data_profile
plan_wide_ridge = _assistant.plan(
    _profile_wide, estimator="Ridge", **_single_kwargs
)
plan_wide_lgbm = _assistant.plan(
    _profile_wide, estimator="LGBMRegressor", **_single_kwargs
)
plan_wide_multivariate = _assistant.plan(
    _profile_wide, estimator="Ridge", forecaster="ForecasterDirectMultiVariate",
    **_single_kwargs,
)

# --- Long data with three series (items_sales, last date 2012-04-29) ---
data_long = df_items_sales_long
_profile_long = _assistant.profile(
    data_long, target="value", date_column="date", series_id_column="series"
)
profile_long = _profile_long.data_profile
plan_long_ridge = _assistant.plan(
    _profile_long, estimator="Ridge", **_single_kwargs
)
plan_long_lgbm = _assistant.plan(
    _profile_long, estimator="LGBMRegressor", **_single_kwargs
)
plan_long_foundation = _assistant.plan(
    _profile_long, steps=3, forecaster="ForecasterFoundation"
)
# ForecasterDirectMultiVariate fails on long-format data with several series,
# so plan() rejects it there; a plan built for the wide data still reaches
# the check with the long profile (a plan passed with other data).
plan_long_multivariate = plan_wide_multivariate


def cv_items_sales(
    initial_train_size: int = 84,
    refit: bool | int = False,
    **kwargs,
) -> TimeSeriesFold:
    """
    Return a strategy of 3 steps for the 120 days of the items_sales data
    (wide and long): 12 test folds that start at the positions 84, 87, ...,
    117 (counting from 0). Without refit, the forecaster is trained once, on
    the first `initial_train_size` days.
    """
    return TimeSeriesFold(
        steps              = 3,
        initial_train_size = initial_train_size,
        refit              = refit,
        verbose            = False,
        **kwargs,
    )


def with_missing_long(data: pd.DataFrame, series: str, positions: list[int]):
    """
    Return a copy of long-format `data` with the target of `series` missing at
    `positions` (1 is its last row).
    """
    data = data.copy()
    rows = data.index[data["series"] == series]
    for position in positions:
        data.loc[rows[-position], "value"] = np.nan
    return data


def with_infinite(data: pd.DataFrame, positions: list[int], column: str = "y"):
    """
    Return a copy of `data` with the target infinite at `positions` (1 is the
    last row).
    """
    data = data.copy()
    for position in positions:
        data.loc[data.index[-position], column] = np.inf
    return data


def with_leading_missing(data: pd.DataFrame, column: str, n_values: int):
    """
    Return a copy of wide `data` where `column` only has its last `n_values`
    values (the rest, at the start, is missing).
    """
    data = data.copy()
    data.iloc[: len(data) - n_values, data.columns.get_loc(column)] = np.nan
    return data


def long_starting_late(data: pd.DataFrame, series: str, n_values: int):
    """
    Return a copy of long-format `data` where `series` only has its last
    `n_values` rows (the earlier ones are dropped).
    """
    drop = data.index[data["series"] == series][:-n_values]
    return data.drop(index=drop)


# --- Wide data with seven series, each one with only its last 3 values ---
# More series than a message lists (5), for the "and N more" suffix.
data_wide_many = pd.DataFrame(
    {f"s{number}": np.arange(60, dtype=float) for number in range(1, 8)},
    index=_dates,
)
for _column in data_wide_many.columns:
    data_wide_many = with_leading_missing(data_wide_many, _column, 3)
_profile_wide_many = _assistant.profile(
    data_wide_many, target=list(data_wide_many.columns)
)
profile_wide_many = _profile_wide_many.data_profile


# --- Plans in evaluation mode (`end_train` set) ---
# data_single ends on 2023-03-01: with 3 test dates the training partition
# ends on 2023-02-26, so the last training row is position 4 of the data.
# The wide and long items_sales data end on 2012-04-29: 7 test dates end the
# training partition on 2012-04-22.
def in_evaluation(plan, end_train: str):
    """Return a copy of `plan` in evaluation mode, with `end_train` set."""
    return plan.model_copy(update={"end_train": end_train}, deep=True)


plan_single_ridge_eval = in_evaluation(plan_single_ridge, "2023-02-26")
plan_single_lgbm_eval = in_evaluation(plan_single_lgbm, "2023-02-26")

_multiseries_kwargs = {
    "steps": 7,
    "forecaster": "ForecasterRecursiveMultiSeries",
    "lags": [1, 5],
}
plan_wide_multiseries_eval = in_evaluation(
    _assistant.plan(_profile_wide, estimator="Ridge", **_multiseries_kwargs),
    "2012-04-22",
)
plan_long_multiseries_eval = in_evaluation(
    _assistant.plan(_profile_long, estimator="Ridge", **_multiseries_kwargs),
    "2012-04-22",
)

# Seven complete daily series (60 dates, last date 2023-03-01), more than a
# message lists (5), for the "and N more" suffix; 7 test dates end the
# training partition on 2023-02-22.
data_wide_seven = pd.DataFrame(
    {f"s{number}": np.arange(60, dtype=float) for number in range(1, 8)},
    index=_dates,
)
_profile_wide_seven = _assistant.profile(
    data_wide_seven, target=list(data_wide_seven.columns)
)
profile_wide_seven = _profile_wide_seven.data_profile
plan_wide_seven_eval = in_evaluation(
    _assistant.plan(_profile_wide_seven, estimator="Ridge", **_multiseries_kwargs),
    "2023-02-22",
)

# ForecasterFoundation on the three items_sales series, 7 test dates.
plan_wide_foundation_eval = in_evaluation(
    _assistant.plan(_profile_wide, steps=7, forecaster="ForecasterFoundation"),
    "2012-04-22",
)
plan_long_foundation_eval = in_evaluation(
    _assistant.plan(_profile_long, steps=7, forecaster="ForecasterFoundation"),
    "2012-04-22",
)


def long_ending_early(data: pd.DataFrame, series: str, n_rows: int):
    """
    Return a copy of long-format `data` without the last `n_rows` rows of
    `series`, which ends before the others.
    """
    drop = data.index[data["series"] == series][-n_rows:]
    return data.drop(index=drop)


def profile_quietly(data: pd.DataFrame):
    """
    Return the data profile of wide data (every column a series, dates in
    the index) or of long data with the columns `date`, `series` and `value`
    (items_sales), without the warnings of profiling missing values, as
    `forecast()` profiles the data it runs on: the checks read from the
    profile whether its script leaves out the test dates without a value.
    """
    with warnings.catch_warnings():
        # The notes of data with missing values are not what is tested.
        warnings.simplefilter("ignore")
        if "series" in data.columns:
            profile = _assistant.profile(
                data, target="value", date_column="date", series_id_column="series"
            )
        else:
            profile = _assistant.profile(data, target=list(data.columns))

    return profile.data_profile


# --- Last 120 months of h2o (monthly), for the backtest of a single series ---
# The plan (12 steps) reads the lags 1, 11, 12 and 13, and a strategy with an
# initial training window of 84 observations and no refit has 3 test folds,
# that start at the positions 84, 96 and 108 (counting from 0).
data_h2o = df_h2o.iloc[-120:]
_profile_h2o = _assistant.profile(data_h2o, target="x")
profile_h2o = _profile_h2o.data_profile
plan_h2o_ridge = _assistant.plan(_profile_h2o, steps=12)
plan_h2o_lgbm = _assistant.plan(
    _profile_h2o, steps=12, estimator="LGBMRegressor"
)
plan_h2o_forest = _assistant.plan(
    _profile_h2o, steps=12, estimator="RandomForestRegressor"
)
# The plan of the winner of a `compare()` without `candidates` does not record
# the estimator as a decision of the user.
plan_h2o_lgbm_not_recorded = plan_h2o_lgbm.model_copy(
    update={"overridden_fields": []}
)
plan_h2o_direct = _assistant.plan(
    _profile_h2o, steps=12, forecaster="ForecasterDirect"
)
plan_h2o_baseline = _assistant.plan(
    _profile_h2o, steps=12, forecaster="ForecasterEquivalentDate"
)
plans_h2o_without_lags = {
    "stats": _assistant.plan(_profile_h2o, steps=12, forecaster="ForecasterStats"),
    "foundation": _assistant.plan(
        _profile_h2o, steps=12, forecaster="ForecasterFoundation"
    ),
}


def cv_h2o(initial_train_size: int = 84, **kwargs) -> TimeSeriesFold:
    """
    Return a strategy of 12 steps without refit, for `data_h2o`.
    """
    return TimeSeriesFold(
        steps              = 12,
        initial_train_size = initial_train_size,
        refit              = False,
        verbose            = False,
        **kwargs,
    )


def without_months(data: pd.DataFrame, positions: list[int]) -> pd.DataFrame:
    """
    Return a copy of `data` without the rows at `positions` (counting from 0),
    which are missing timestamps that `asfreq()` restores as missing values.
    """
    return data.drop(index=data.index[positions])


def profile_of(data: pd.DataFrame):
    """
    Return the `DataProfile` of `data` (target 'x', dates in the index).
    """
    return _assistant.profile(data, target="x").data_profile


def profile_of_wide(data: pd.DataFrame):
    """
    Return the `DataProfile` of wide-format `data` (every column a series,
    dates in the index).
    """
    return _assistant.profile(data, target=list(data.columns)).data_profile


# Months 30, 31 and 75 removed: the first two are read by no fold; the third
# (2004-10-01) is read by the fold that starts at position 84.
data_h2o_gaps = without_months(data_h2o, [30, 31, 75])
profile_h2o_gaps = profile_of(data_h2o_gaps)

# One value of the target is missing (not only a timestamp); profiling it
# warns, which the fixture silences because only the profile is needed.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=MissingValuesWarning)
    profile_h2o_missing_target = profile_of(
        with_missing(data_h2o, [30], column="x")
    )


# --- Missing values of the exogenous variables (h2o, 120 months) ---
# Column 'promo' with 2 missing values, at the positions 10 and 100 (counting
# from 0); the target is complete. The plan with Ridge drops the training
# rows that have one (`dropna_from_series=True`) and cannot predict from
# them.
data_h2o_exog = data_h2o.assign(promo=np.arange(120.0))
data_h2o_exog.iloc[[10, 100], 1] = np.nan
_profile_h2o_exog = _assistant.profile(
    data_h2o_exog, target="x", exog_columns=["promo"]
)
profile_h2o_exog = _profile_h2o_exog.data_profile
plan_h2o_exog_ridge = _assistant.plan(_profile_h2o_exog, steps=12)
plan_h2o_exog_lgbm = _assistant.plan(
    _profile_h2o_exog, steps=12, estimator="LGBMRegressor"
)

# The same data with one missing value of the target as well (position 30,
# counting from 0).
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=MissingValuesWarning)
    profile_h2o_exog_missing_target = _assistant.profile(
        with_missing(data_h2o_exog, [90], column="x"),
        target       = "x",
        exog_columns = ["promo"],
    ).data_profile

# --- Daily single series without Sundays (a shop closed on Sundays) ---
# data_single without its 8 Sundays: frequency 'D' with 8 missing timestamps,
# all of them on Sundays, the closed days of D9.
data_single_closed_sundays = (
    data_single.loc[data_single["date"].dt.day_of_week != 6].reset_index(drop=True)
)
_profile_single_closed = _assistant.profile(
    data_single_closed_sundays, target="y", date_column="date"
)
profile_single_closed = _profile_single_closed.data_profile
plan_single_closed_ridge = _assistant.plan(
    _profile_single_closed, estimator="Ridge", **_single_kwargs
)

# --- Daily single series with missing timestamps on several days ---
# data_single without 2023-01-10 (a Tuesday) and 2023-02-02 (a Thursday):
# frequency 'D' with 2 missing timestamps on days of the week that have
# dates, so they are not the closed days of D9.
data_single_random_gaps = data_single.loc[
    ~data_single["date"].isin(pd.to_datetime(["2023-01-10", "2023-02-02"]))
].reset_index(drop=True)
_profile_single_random_gaps = _assistant.profile(
    data_single_random_gaps, target="y", date_column="date"
)
profile_single_random_gaps = _profile_single_random_gaps.data_profile
plan_single_random_gaps_ridge = _assistant.plan(
    _profile_single_random_gaps, estimator="Ridge", **_single_kwargs
)

# --- No training row left (h2o, 120 months) ---
# The target missing at the positions 13 and 50 (counting from 0). The plan
# with Ridge reads a rolling mean of 36, whose statistic needs every value of
# its window when training, and drops the rows that read a missing value
# (`dropna_from_series=True`): every row of the first 84 months (the rows
# of targets 36 to 83) reads one, as in c_06 of the audit.
data_h2o_no_training_row = with_missing(data_h2o, [120 - 13, 120 - 50], column="x")
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=MissingValuesWarning)
    _profile_h2o_no_training_row = _assistant.profile(
        data_h2o_no_training_row, target="x"
    )
profile_h2o_no_training_row = _profile_h2o_no_training_row.data_profile
plan_h2o_no_training_row_ridge = _assistant.plan(
    _profile_h2o_no_training_row, steps=12
)
plan_h2o_no_training_row_lgbm = _assistant.plan(
    _profile_h2o_no_training_row, steps=12, estimator="LGBMRegressor"
)

# --- No training row left in a forecast (h2o, 120 months) ---
# The target missing at the positions 13, 48, 83 and 93 (counting from 0):
# with the rolling mean of 36 of the plan, every training row of the whole
# data reads one, and so does every row up to 2007-06-01, the end of the
# training partition of `test_size=12`. The last window of the plan (the 13
# values the lags read before a forecast of 12 steps) reads none of them.
data_h2o_no_forecast_row = with_missing(
    data_h2o, [120 - position for position in (13, 48, 83, 93)], column="x"
)
with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=MissingValuesWarning)
    _profile_h2o_no_forecast_row = _assistant.profile(
        data_h2o_no_forecast_row, target="x"
    )
profile_h2o_no_forecast_row = _profile_h2o_no_forecast_row.data_profile
plan_h2o_no_forecast_row_ridge = _assistant.plan(
    _profile_h2o_no_forecast_row, steps=12
)
plan_h2o_no_forecast_row_lgbm = _assistant.plan(
    _profile_h2o_no_forecast_row, steps=12, estimator="LGBMRegressor"
)

# --- Missing exogenous values in the test folds of a backtest ---
# `data_h2o_exog` has 'promo' missing at 1999-05-01 (training rows) and
# 2006-11-01 (position 100, in the second of the 3 test folds of `cv_h2o()`).
plan_h2o_exog_direct = _assistant.plan(
    _profile_h2o_exog, steps=12, forecaster="ForecasterDirect"
)
plan_h2o_exog_stats = _assistant.plan(
    _profile_h2o_exog, steps=12, forecaster="ForecasterStats"
)
plan_h2o_exog_foundation = _assistant.plan(
    _profile_h2o_exog, steps=12, forecaster="ForecasterFoundation"
)
plan_h2o_exog_baseline = _assistant.plan(
    _profile_h2o_exog, steps=12, forecaster="ForecasterEquivalentDate"
)


def with_missing_exog(data: pd.DataFrame, positions: list[int], column: str = "promo"):
    """
    Return a copy of `data` with a complete exogenous column `column` (when
    it has none) missing at `positions` (counting from 0).
    """
    data = data.copy()
    if column not in data.columns:
        data[column] = np.arange(len(data), dtype=float)
    data.iloc[positions, data.columns.get_loc(column)] = np.nan
    return data


def plan_exog_of(data: pd.DataFrame, **kwargs):
    """
    Return the profile of `data` (target 'x', dates in the index, the
    exogenous column 'promo') and a plan of 12 steps built from it with
    `kwargs`.
    """
    # Profiling a target with missing values warns; only the profile is
    # needed.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=MissingValuesWarning)
        profile = _assistant.profile(data, target="x", exog_columns=["promo"])
    return profile.data_profile, _assistant.plan(profile, steps=12, **kwargs)


# The items_sales data (wide and long) with an exogenous column 'promo' and
# a plan of 3 steps with Ridge and the lags 1 to 5; `cv_items_sales()` has
# 12 test folds that start at the positions 84, 87, ..., 117.
data_wide_exog = data_wide.assign(promo=np.arange(120.0))
data_long_exog = data_long.assign(
    promo=np.arange(len(data_long), dtype=float)
)
_multiseries_exog_kwargs = {
    "steps": 3,
    "estimator": "Ridge",
    "lags": 5,
    "window_features": [],
}


def multiseries_exog_of(data: pd.DataFrame, **kwargs):
    """
    Return the profile of items_sales data with the exogenous column 'promo'
    (wide or long format) and a plan of ForecasterRecursiveMultiSeries with
    `_multiseries_exog_kwargs` and `kwargs`.
    """
    # Profiling a target with missing values warns; only the profile is
    # needed.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=MissingValuesWarning)
        if "series" in data.columns:
            profile = _assistant.profile(
                data,
                target           = "value",
                date_column      = "date",
                series_id_column = "series",
                exog_columns     = ["promo"],
            )
        else:
            profile = _assistant.profile(
                data,
                target       = ["item_1", "item_2", "item_3"],
                exog_columns = ["promo"],
            )
    plan = _assistant.plan(
        profile,
        **{
            "forecaster": "ForecasterRecursiveMultiSeries",
            **_multiseries_exog_kwargs,
            **kwargs,
        },
    )
    return profile.data_profile, plan


# --- ForecasterDirectMultiVariate on the items_sales series (wide) ---
# The plan of ForecasterDirectMultiVariate on the three items_sales series
# (level 'item_1') reads the lags 1 and 5 of every series; the 12 test
# folds of `cv_items_sales()` start at the positions 84, 87, ..., 117, so a
# value at the position 97 (2012-04-07) is lag 5 of the fold that starts at
# 102, and the one at 98 (2012-04-08) is the last value before the fold
# that starts at 99.
plan_wide_multivariate_lgbm = plan_wide_multivariate.model_copy(
    update={"estimator": "LGBMRegressor"}, deep=True
)
plan_wide_multivariate_lgbm_differenced = plan_wide_multivariate_lgbm.model_copy(
    update={
        "forecaster_kwargs": {
            **plan_wide_multivariate_lgbm.forecaster_kwargs, "differentiation": 1
        }
    },
    deep=True,
)


def wide_missing(column: str, position: int):
    """
    Return items_sales in wide format with `column` missing at `position`
    (counting from 0), and its profile.
    """
    data = data_wide.copy()
    data.iloc[position, data.columns.get_loc(column)] = np.nan
    # Profiling a target with missing values warns; only the profile is
    # needed.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=MissingValuesWarning)
        profile = profile_of_wide(data)
    return data, profile
