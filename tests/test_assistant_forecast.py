# Unit test forecast ForecastingAssistant

import contextlib
import re
import warnings

import numpy as np
import pandas as pd
import pytest

from skforecast.exceptions import MissingValuesWarning

from skforecast_ai import ForecastingAssistant, ForecastResult
from skforecast_ai.exceptions import (
    DataContentError,
    DataNotFoundError,
    ForecastExecutionError,
    InvalidInputError,
    InvalidInputTypeError,
)
from skforecast_ai import _validation as validation_module
from skforecast_ai._constants import ALLOWED_METRICS

from tests.fixtures_csv_dialect import (
    df_dialect,
    df_dialect_monthly,
    df_dialect_monthly_exog,
    df_dialect_monthly_exog_future,
    write_dialect,
)
from tests.fixtures_future_exog import data_long, exog_long
from tests.fixtures_datasets import (
    df_h2o,
    df_h2o_changed_value,
    df_h2o_daily,
    df_h2o_text,
    df_h2o_with_exog,
    df_h2o_with_nan,
    df_hourly_madrid_spring,
    df_items_sales_long,
    df_items_sales_wide,
)
from tests.fixtures_assistant import (
    df_calendar_named_exog,
    df_categorical_exog,
    df_day_first,
    df_day_first_exog,
    df_multi_wide,
    df_range_index,
    df_single,
    df_no_exog,
    df_short,
    df_multi_long,
    df_multi_long_one_series,
    df_multi_long_staggered,
    df_multi_long_three_series,
    series_single,
    series_unnamed,
)


# =============================================================================
# Tests: basic output
# =============================================================================
def test_forecast_output_when_single_series():
    """
    Test that forecast() returns a ForecastResult with all fields
    populated for a single-series dataset.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=10,
        test_size=10,
    )

    assert isinstance(result, ForecastResult)
    assert result.profile is not None
    assert result.plan is not None
    assert result.code is not None
    assert isinstance(result.metrics, pd.DataFrame)
    assert list(result.metrics.columns) == [
        "mean_absolute_error", "root_mean_squared_error", "mean_absolute_scaled_error"
    ]
    assert len(result.metrics) == 1
    assert result.metrics["mean_absolute_error"].iloc[0] > 0
    assert result.predictions is not None


def test_forecast_predictions_length_matches_steps():
    """
    Test that the number of prediction rows matches the requested steps.
    """
    steps = 7
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=steps,
        test_size=steps,
    )

    assert len(result.predictions) == steps


def test_forecast_code_contains_skforecast_imports():
    """
    Test that the generated code field is a non-empty string containing
    skforecast imports.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        test_size=5,
    )

    assert isinstance(result.code, str)
    assert len(result.code) > 0
    assert "skforecast" in result.code


# =============================================================================
# Tests: pandas Series input
# =============================================================================
def test_forecast_output_when_named_series():
    """
    Test that forecast() accepts a named pandas Series and derives the
    target from the Series name.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(data=series_single, steps=10)

    assert isinstance(result, ForecastResult)
    assert result.plan.task_type == "single_series"
    assert len(result.predictions) == 10


def test_forecast_warns_and_uses_y_when_unnamed_series():
    """
    Test that forecast() warns and uses 'y' as the target when the input
    Series has no name.
    """
    assistant = ForecastingAssistant()
    with pytest.warns(UserWarning, match="using 'y'"):
        result = assistant.forecast(data=series_unnamed, steps=5)

    assert result.profile.data_profile.target == "y"
    assert len(result.predictions) == 5


# =============================================================================
# Tests: feature-rich (intervals, exog, multi-series)
# =============================================================================
def test_forecast_output_when_interval_requested():
    """
    Test that forecast() includes prediction interval columns in
    predictions when interval is specified.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        interval=[0.1, 0.9],
        test_size=5,
    )

    assert isinstance(result.predictions, pd.DataFrame)
    assert len(result.predictions) == 5
    assert "lower_bound" in result.predictions.columns
    assert "upper_bound" in result.predictions.columns


def test_forecast_output_when_no_exog():
    """
    Test that forecast() works correctly for data without exogenous
    variables.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_no_exog,
        target="sales",
        date_column="date",
        steps=5,
    )

    assert isinstance(result, ForecastResult)
    assert result.plan.use_exog is False
    assert len(result.predictions) == 5


def test_forecast_output_when_exog_columns_named_like_calendar_features():
    """
    Test that forecast() runs when exogenous columns are named like the raw
    calendar features of a tree-based plan ('month', 'weekend'), which made
    skforecast fail with duplicated feature names before those calendar
    features were skipped.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data        = df_calendar_named_exog,
        target      = "sales",
        date_column = "date",
        steps       = 5,
        test_size   = 5,
        estimator   = "LGBMRegressor",
    )

    assert isinstance(result, ForecastResult)
    assert result.plan.forecaster_kwargs["calendar_features"] == {
        "features": ["day_of_week"], "encoding": None
    }
    assert len(result.predictions) == 5
    assert len(result.metrics) == 1


@pytest.mark.slow
def test_forecast_output_when_multi_series_long_format():
    """
    Test that forecast() handles long-format multi-series data and
    returns predictions for all series.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_multi_long,
        target="value",
        date_column="date",
        series_id_column="series_id",
        steps=5,
    )

    assert isinstance(result, ForecastResult)
    assert result.plan.task_type == "multi_series"
    assert result.predictions is not None
    assert len(result.predictions) > 0


@pytest.mark.parametrize(
    "ids",
    [None, {"item_1": 1, "item_2": 2, "item_3": 10}],
    ids=["text_ids", "integer_ids"],
)
@pytest.mark.parametrize("with_profile", [True, False], ids=["profile", "no_profile"])
def test_forecast_output_when_long_format_multiindex(with_profile, ids):
    """
    Test that long-format data indexed by a (series, date) MultiIndex, with
    its future exogenous variables indexed the same way, is forecast as the
    same data with the levels as columns, which is how the script reads the
    frame saved with `to_csv()`: same script, same predictions, also with
    integer ids, which become text in the level as in a column (otherwise
    `exog` named none of the series of the data). Before, the profile read
    the levels as columns but the executed script did not find them
    (KeyError: 'date').
    """
    data_flat, exog_flat = data_long, exog_long
    if ids is not None:
        data_flat = data_flat.assign(series=data_flat["series"].map(ids))
        exog_flat = exog_flat.assign(series=exog_flat["series"].map(ids))
    assistant = ForecastingAssistant()
    expected = assistant.forecast(
        data             = data_flat,
        target           = "value",
        date_column      = "date",
        series_id_column = "series",
        steps            = 7,
        estimator        = "Ridge",
        exog             = exog_flat,
    )
    data = data_flat.set_index(["series", "date"])
    if with_profile:
        profile = assistant.profile(data=data, target="value")
        plan = assistant.plan(profile, steps=7, estimator="Ridge")
        kwargs = {"profile": profile, "plan": plan}
    else:
        kwargs = {"target": "value", "steps": 7, "estimator": "Ridge"}

    result = assistant.forecast(
        data=data, exog=exog_flat.set_index(["series", "date"]), **kwargs
    )

    assert result.plan.use_exog is True
    assert result.code == expected.code
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)


@pytest.mark.parametrize("with_profile", [True, False], ids=["profile", "no_profile"])
def test_forecast_InvalidInputError_when_multiindex_level_unnamed(with_profile):
    """
    Test that forecast() rejects long-format data indexed by a MultiIndex with
    a level without a name, also with a profile of the same data with named
    levels: the script reads the levels by name from the frame saved with
    `to_csv()`, which writes an empty header for them. Before, it ran on
    columns 'series_id' and 'datetime' that the script did not have.
    """
    assistant = ForecastingAssistant()
    data = data_long.set_index(["series", "date"])
    kwargs = {"target": "value", "steps": 7, "estimator": "Ridge"}
    if with_profile:
        kwargs = {"profile": assistant.profile(data=data, target="value"), "steps": 7}
    err_msg = re.escape(
        "`data` is indexed by a MultiIndex with levels without a name "
        "(names [None, None])."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(
            data = data.rename_axis([None, None]),
            exog = exog_long,
            **kwargs,
        )

    assert exc_info.value.field == "data"


def test_forecast_InvalidInputError_when_exog_multiindex_level_unnamed():
    """
    Test that forecast() rejects future exogenous variables indexed by a
    MultiIndex with a level without a name, with a hint to name the levels
    as the series id and date columns of the data. Before, it failed with a
    DataContentError saying that `exog` had no column 'series', 'date'.
    """
    exog = exog_long.set_index(["series", "date"]).rename_axis(["series", None])
    err_msg = re.escape(
        "`exog` is indexed by a MultiIndex with levels without a name "
        "(names ['series', None])."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data      = data_long.set_index(["series", "date"]),
            target    = "value",
            steps     = 7,
            estimator = "Ridge",
            exog      = exog,
        )

    assert exc_info.value.field == "exog"
    assert exc_info.value.hint == (
        "Name the levels as the series id and date columns of the data, as in "
        "`exog.rename_axis(['series_id', 'date'])`, and pass it as it is or "
        "with `reset_index()`."
    )


# =============================================================================
# Tests: edge cases
# =============================================================================
def test_forecast_output_when_short_series():
    """
    Test that forecast() handles a short time series (25 observations)
    without errors.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_short,
        target="sales",
        date_column="date",
        steps=3,
    )

    assert isinstance(result, ForecastResult)
    assert len(result.predictions) == 3


def test_forecast_metrics_are_finite():
    """
    Test that forecast metrics are finite positive numbers.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        test_size=5,
    )

    assert np.isfinite(result.metrics["mean_absolute_error"].iloc[0])
    assert np.isfinite(result.metrics["root_mean_squared_error"].iloc[0])
    assert result.metrics["mean_absolute_error"].iloc[0] > 0
    assert result.metrics["root_mean_squared_error"].iloc[0] > 0


# =============================================================================
# Tests: plan overrides
# =============================================================================
def test_forecast_output_when_interval_passed_with_plan_without_intervals():
    """
    Test that an `interval` passed alongside a pre-built plan that has no
    intervals is applied: the interval is a prediction-time option, so the
    executed plan carries it and the predictions include the bounds.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    assert plan.interval is None

    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        interval=[0.1, 0.9],
        test_size=5,
        profile=profile,
        plan=plan,
    )

    assert result.plan.interval == [0.1, 0.9]
    assert result.plan.interval_method == "bootstrapping"
    assert result.plan.explanation.endswith("Prediction intervals via bootstrapping.")
    assert {"lower_bound", "upper_bound"} <= set(result.predictions.columns)
    assert plan.interval is None


def test_forecast_no_warning_when_interval_matches_plan():
    """
    Test that an `interval` equal to the one the pre-built plan already
    holds is accepted silently and the plan is used unchanged.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, interval=[0.1, 0.9])

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            interval=[0.1, 0.9],
            test_size=5,
            profile=profile,
            plan=plan,
        )

    assert result.plan.interval == [0.1, 0.9]
    assert result.plan.explanation == plan.explanation


def test_forecast_ValueError_when_lags_differ_from_plan():
    """
    Test that forecast() rejects a `lags` override that differs from the
    lags of the pre-built plan, since the planning stage that would apply
    it is skipped and the value would otherwise be dropped silently.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    with pytest.raises(ValueError, match=re.escape("['lags']")):
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            lags=[1, 2],
            test_size=5,
            profile=profile,
            plan=plan,
        )


def test_forecast_output_when_lags_match_plan():
    """
    Test that a `lags` override equal to the lags of the pre-built plan is
    accepted, also when given as the integer form of the same lag list.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, lags=3)

    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        lags=[1, 2, 3],
        test_size=5,
        profile=profile,
        plan=plan,
    )

    assert result.plan.forecaster_kwargs["lags"] == 3


def test_forecast_no_override_warning_when_plan_without_overrides():
    """
    Test that forecast() does not emit the plan-override warning when a
    pre-built plan is passed without any plan-shaping override arguments.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            test_size=5,
            profile=profile,
            plan=plan,
        )

    assert not any("pre-built `plan`" in str(w.message) for w in records)


# =============================================================================
# Tests: evaluation vs prediction mode
# =============================================================================
def test_forecast_evaluation_mode_returns_metrics():
    """
    Test that forecast() in evaluation mode (test_size set) returns a
    metrics DataFrame computed against the held-out test set.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        test_size=5,
    )

    assert isinstance(result.metrics, pd.DataFrame)
    assert list(result.metrics.columns) == [
        "mean_absolute_error", "root_mean_squared_error", "mean_absolute_scaled_error"
    ]
    assert result.plan.end_train is not None


def test_forecast_prediction_mode_returns_no_metrics():
    """
    Test that forecast() in prediction mode (test_size None) trains on all
    data, forecasts the future, and returns no metrics.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_no_exog,
        target="sales",
        date_column="date",
        steps=5,
    )

    assert result.metrics is None
    assert result.plan.end_train is None
    assert len(result.predictions) == 5


def test_forecast_prediction_mode_with_exog_returns_no_metrics():
    """
    Test that forecast() in prediction mode with exogenous data forecasts
    the future using the supplied future `exog` and returns no metrics.
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame({"promo": np.tile([0.0, 1.0], 3)[:5]}, index=future_dates)

    assistant = ForecastingAssistant()
    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        exog=exog,
    )

    assert result.metrics is None
    assert result.plan.end_train is None
    assert len(result.predictions) == 5


def test_forecast_output_when_dates_are_whole_numbers_in_memory():
    """
    Test that data and future exogenous variables passed in memory with
    their dates as whole numbers such as 20230101 give the predictions of
    the same data with dates, without the warning of pandas 3.1 about
    reading numbers as dates with a format (warnings are errors in the
    suite).
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame(
        {"date": future_dates, "promo": np.tile([0.0, 1.0], 3)[:5]}
    )
    assistant = ForecastingAssistant()

    result = assistant.forecast(
        data        = df_single.assign(
            date=df_single["date"].dt.strftime("%Y%m%d").astype(int)
        ),
        target      = "sales",
        date_column = "date",
        steps       = 5,
        exog        = exog.assign(
            date=exog["date"].dt.strftime("%Y%m%d").astype(int)
        ),
    )
    expected = assistant.forecast(
        data        = df_single,
        target      = "sales",
        date_column = "date",
        steps       = 5,
        exog        = exog,
    )

    assert result.profile.data_profile.date_format == "%Y%m%d"
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)


def test_forecast_InvalidInputError_when_future_exog_has_gap():
    """
    Test that forecast() with future `exog` missing a date to forecast
    raises before running, naming the date, instead of forecasting with a
    missing value without an error.
    """
    future_dates = pd.date_range("2023-04-11", periods=6, freq="D").delete(2)
    exog = pd.DataFrame({"promo": [0.0, 1.0, 0.0, 1.0, 0.0]}, index=future_dates)

    err_msg = re.escape(
        "`exog` has no row for 1 of the 5 dates to forecast, such as 2023-04-13. "
        "It must hold the dates from 2023-04-11 to 2023-04-15 at frequency 'D'."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=df_single, target="sales", date_column="date", steps=5, exog=exog
        )

    assert exc_info.value.field == "exog"


def test_forecast_InvalidInputTypeError_when_exog_is_not_a_frame_nor_a_path():
    """
    Test that forecast() with `exog` given as another type than a frame, a
    Series or a path raises a type error that says what it expects.
    """
    err_msg = re.escape(
        "`exog` must be a pandas DataFrame with the future values of the "
        "exogenous variables, or the path of a CSV file with them, not dict."
    )
    with pytest.raises(InvalidInputTypeError, match=err_msg):
        ForecastingAssistant().forecast(
            data=df_single, target="sales", date_column="date", steps=5,
            exog={"promo": [0.0] * 5},
        )


def test_forecast_DataNotFoundError_when_exog_path_not_found(tmp_path):
    """
    Test that forecast() with `exog` given as the path of a file that does
    not exist raises `DataNotFoundError` on `exog`.
    """
    path = tmp_path / "future_exog.csv"

    err_msg = re.escape(f"Exog CSV not found: '{path}'.")
    with pytest.raises(DataNotFoundError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=df_single, target="sales", date_column="date", steps=5,
            exog=path,
        )
    assert exc_info.value.field == "exog"


@pytest.mark.parametrize("as_str", [False, True], ids=["Path", "str"])
def test_forecast_output_when_exog_is_path(tmp_path, as_str):
    """
    Test that forecast() with `exog` given as the path of a CSV file, a str
    or a Path, reads it with the profile of the data (its date column, the
    order of its dates) and gives the predictions of the same values read
    by hand and passed as a frame, while the script reads that file by its
    path instead of `exog_future.csv`.
    """
    future = pd.DataFrame(
        {
            "date": pd.date_range("2023-04-11", periods=5, freq="D").strftime(
                "%d/%m/%Y"
            ),
            "promo": [0.0, 1.0, 0.0, 1.0, 0.0],
        }
    )
    path = tmp_path / "futuro.csv"
    future.to_csv(path, sep=";", index=False)
    by_hand = future.assign(
        date=pd.to_datetime(future["date"], format="%d/%m/%Y")
    ).set_index("date")
    assistant = ForecastingAssistant()
    inputs = {"data": df_single, "target": "sales", "date_column": "date", "steps": 5}

    result = assistant.forecast(**inputs, exog=str(path) if as_str else path)
    expected = assistant.forecast(**inputs, exog=by_hand)

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert f"exog_future = pd.read_csv({str(path)!r}, sep=';', decimal='.')\n" in (
        result.code
    )
    assert "exog_future.csv" not in result.code


def test_forecast_output_when_data_without_dates_and_exog_path(tmp_path):
    """
    Test that data without dates (a RangeIndex) forecast the future with
    the path of a file of future values without a column of positions: its
    rows are the steps of the horizon in order, numbered from the position
    after the last row of the data, as the script numbers them. Before,
    `load_exog` took the first column as the index.
    """
    data = df_single[["sales", "promo"]].reset_index(drop=True)
    path = tmp_path / "futuro.csv"
    pd.DataFrame({"promo": [0.0, 1.0, 0.0, 1.0, 0.0]}).to_csv(path, index=False)
    assistant = ForecastingAssistant()

    result = assistant.forecast(data=data, target="sales", steps=5, exog=path)
    expected = assistant.forecast(
        data   = data,
        target = "sales",
        steps  = 5,
        exog   = pd.DataFrame(
                     {"promo": [0.0, 1.0, 0.0, 1.0, 0.0]},
                     index=pd.RangeIndex(len(data), len(data) + 5),
                 ),
    )

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert list(result.predictions.index) == list(range(len(data), len(data) + 5))
    assert (
        f"exog_future = pd.read_csv({str(path)!r})\n"
        f"exog_future.index = pd.RangeIndex(data.index[-1] + 1, "
        f"data.index[-1] + 1 + len(exog_future))\n" in result.code
    )


@pytest.mark.parametrize(
    "text, error, err_msg",
    [
        (
            "promo\n0.0\n1.0\n",
            InvalidInputError,
            "`exog` must cover the forecast horizon: 5 rows are required but "
            "only 2 were provided.",
        ),
        (
            ",promo\n0,0.0\n1,1.0\n2,0.0\n3,1.0\n4,0.0\n",
            DataContentError,
            "`exog` must be indexed by the positions that follow the last row "
            "of the data (a RangeIndex), 100 to 104 for the 5 steps of the "
            "horizon; its first rows are at 0, 1, 2, 3, 4. The data have no "
            "dates: the future values are one row per step of the horizon, in "
            "order.",
        ),
    ],
    ids=["rows missing", "positions not after the data"],
)
def test_forecast_error_when_data_without_dates_and_exog_path_does_not_fit(
    tmp_path, text, error, err_msg
):
    """
    Test that a file of future values of data without dates that does not
    fit the horizon raises a clear error on `exog` before running, instead
    of failing inside skforecast: fewer rows than steps, or a column of
    positions (the index that `to_csv()` writes) that does not follow the
    last row of the data.
    """
    data = df_single[["sales", "promo"]].reset_index(drop=True)
    path = tmp_path / "futuro.csv"
    path.write_text(text)

    with pytest.raises(error, match=re.escape(err_msg)) as exc_info:
        ForecastingAssistant().forecast(data=data, target="sales", steps=5, exog=path)
    assert exc_info.value.field == "exog"


def test_forecast_output_when_exog_is_named_series():
    """
    Test that forecast() with future `exog` given as a named pandas Series
    forecasts with that variable (it failed inside the script before).
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    promo = pd.Series([0.0, 1.0, 0.0, 1.0, 0.0], index=future_dates, name="promo")

    result = ForecastingAssistant().forecast(
        data=df_single, target="sales", date_column="date", steps=5, exog=promo
    )

    expected = pd.DataFrame(
        {
            "pred": [
                99.92181716998854, 100.88007278086671, 101.84884665578019,
                102.81652287031471, 103.77227256755344,
            ]
        },
        index=future_dates,
    )
    pd.testing.assert_frame_equal(result.predictions, expected)


def test_forecast_UserWarning_when_future_exog_missing_value_and_lightgbm():
    """
    Test that forecast() with a missing value in the future `exog` and
    LightGBM, which tolerates it, warns and forecasts as before.
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame({"promo": [0.0, np.nan, 0.0, 1.0, 0.0]}, index=future_dates)

    warn_msg = re.escape(
        "`exog` has missing values in the rows to forecast ('promo': 1 value(s), "
        "such as '2023-04-12')."
    )
    # skforecast warns too, from the executed script.
    with pytest.warns(
        MissingValuesWarning, match=re.escape("`exog` has missing values.")
    ):
        with pytest.warns(UserWarning, match=warn_msg) as record:
            result = ForecastingAssistant().forecast(
                data=df_single, target="sales", date_column="date", steps=5,
                exog=exog, estimator="LGBMRegressor",
            )

    assert result.predictions["pred"].notna().all()
    # The warning points at the call of the user.
    filenames = [
        warning.filename for warning in record
        if "rows to forecast" in str(warning.message)
    ]
    assert filenames == [__file__]


# =============================================================================
# Tests: forecast-mode validation guards
# =============================================================================
def test_forecast_ValueError_when_test_size_and_exog_combined():
    """
    Test that forecast() raises ValueError when both test_size (evaluation
    mode) and exog (prediction mode) are supplied.
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame({"promo": np.tile([0.0, 1.0], 3)[:5]}, index=future_dates)

    assistant = ForecastingAssistant()
    with pytest.raises(ValueError, match="only used for future prediction"):
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            test_size=5,
            exog=exog,
        )


def test_forecast_ValueError_when_prediction_mode_missing_exog():
    """
    Test that forecast() raises ValueError in prediction mode when the data
    contains exogenous variables but no future `exog` is provided.
    """
    assistant = ForecastingAssistant()
    with pytest.raises(ValueError, match="exog. is required for future prediction"):
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
        )


def test_forecast_ValueError_when_exog_provided_without_exog_data():
    """
    Test that forecast() raises ValueError in prediction mode when future
    `exog` is provided but the data contains no exogenous variables.
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame({"promo": np.tile([0.0, 1.0], 3)[:5]}, index=future_dates)

    assistant = ForecastingAssistant()
    with pytest.raises(ValueError, match="data contains no exogenous"):
        assistant.forecast(
            data=df_no_exog,
            target="sales",
            date_column="date",
            steps=5,
            exog=exog,
        )


def test_forecast_InvalidInputError_when_prebuilt_evaluation_plan_without_test_size():
    """
    Test that a pre-built evaluation-mode plan (its `end_train` already set)
    passed without `test_size` raises instead of evaluating the old split
    again when the future was asked for (section 10.4 of the MCP
    preparation: `end_train` was hidden state).
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    split_date = str(df_single["date"].iloc[-6].date())
    plan = plan.model_copy(update={"end_train": split_date})

    err_msg = re.escape(
        f"The plan carries the split of an evaluation (`end_train='{split_date}'`) "
        f"and `test_size` was not passed. Pass `test_size` to evaluate again, "
        f"or a plan without it, `plan.model_copy(update={{'end_train': None}})`, "
        f"to forecast the future."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            profile=profile,
            plan=plan,
        )
    assert exc_info.value.field == "plan"


def test_forecast_output_when_prebuilt_evaluation_plan_with_test_size():
    """
    Test that a pre-built evaluation-mode plan passed with `test_size` runs
    in evaluation mode, with the split of `test_size`.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5).model_copy(
        update={"end_train": str(df_single["date"].iloc[-21].date())}
    )

    result = assistant.forecast(
        data=df_single, profile=profile, plan=plan, test_size=5
    )

    assert result.metrics is not None
    assert result.plan.end_train == str(df_single["date"].iloc[-6].date())


def test_forecast_ValueError_when_exog_with_prebuilt_evaluation_plan():
    """
    Test that supplying `exog` alongside a pre-built evaluation-mode plan
    (no `test_size`) raises, because evaluation mode takes its test-set
    exogenous values from the split.
    """
    future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
    exog = pd.DataFrame({"promo": np.tile([0.0, 1.0], 3)[:5]}, index=future_dates)

    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    split_date = str(df_single["date"].iloc[int(len(df_single) * 0.8)].date())
    plan = plan.model_copy(update={"end_train": split_date})

    with pytest.raises(ValueError, match="only used for future prediction"):
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            exog=exog,
            profile=profile,
            plan=plan,
            test_size=5,
        )


def test_forecast_output_when_profile_given_without_target():
    """
    Test that a supplied profile makes `target` and `date_column`
    optional: they are taken from the profile, which is what the executed
    script is rendered from anyway.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    result = assistant.forecast(
        data=df_single, steps=5, test_size=5, profile=profile, plan=plan
    )

    assert result.profile is profile
    assert len(result.predictions) == 5


def test_forecast_ValueError_when_target_conflicts_with_profile():
    """
    Test that a target different from the one recorded in the supplied
    profile raises ValueError. Previously it was ignored and the script
    used the profile's target regardless.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")

    with pytest.raises(ValueError, match="does not match the target recorded"):
        assistant.forecast(
            data=df_single, target="temperature", steps=5, test_size=5,
            profile=profile,
        )


def test_forecast_output_when_plan_given_without_steps():
    """
    Test that a supplied plan makes `steps` optional: the horizon is
    taken from the plan, which is what the executed script uses anyway.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=7)

    result = assistant.forecast(
        data=df_single, test_size=7, profile=profile, plan=plan
    )

    assert len(result.predictions) == 7


def test_forecast_ValueError_when_steps_conflicts_with_plan():
    """
    Test that a `steps` different from `plan.steps` raises ValueError,
    mirroring the `cv.steps` check of backtest(). Previously the argument
    was ignored and the script predicted `plan.steps` regardless.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=7)

    with pytest.raises(ValueError, match=re.escape("`steps` (3) does not match `plan.steps` (7)")):
        assistant.forecast(
            data=df_single, steps=3, test_size=7, profile=profile, plan=plan
        )


def test_forecast_ValueError_when_neither_steps_nor_plan():
    """
    Test that omitting `steps` without a plan raises a clear ValueError
    instead of failing inside plan validation.
    """
    assistant = ForecastingAssistant()

    with pytest.raises(ValueError, match="`steps` is required when `plan` is not provided"):
        assistant.forecast(data=df_single, target="sales", date_column="date")


def test_forecast_output_when_baseline_plan():
    """
    Test that forecast() runs a ForecasterEquivalentDate plan: on a linear
    series, the seasonal naive baseline (offset 7) repeats the value seven
    days earlier, so every prediction is off by exactly 7.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterEquivalentDate")

    result = assistant.forecast(
        data=df_single, profile=profile, plan=plan, test_size=5
    )

    expected_predictions = pd.DataFrame(
        {"pred": [88.0, 89.0, 90.0, 91.0, 92.0]},
        index=pd.date_range("2023-04-06", periods=5, freq="D"),
    )
    expected_metrics = pd.DataFrame({
        "mean_absolute_error":        [7.0],
        "root_mean_squared_error":    [7.0],
        "mean_absolute_scaled_error": [7.0],
    })
    pd.testing.assert_frame_equal(
        result.predictions, expected_predictions, check_names=False, check_freq=False
    )
    pd.testing.assert_frame_equal(result.metrics, expected_metrics)
    assert "ForecasterEquivalentDate(" in result.code
    assert "promo" not in result.code


def test_forecast_and_backtest_output_when_baseline_plan_and_metric_is_rmse():
    """
    Test that `root_mean_squared_error` is computed in the units of the
    target by forecast() and by backtest(), whose script passes it to
    skforecast by name: every prediction of the seasonal naive baseline on a
    linear series is off by exactly 7, so the RMSE is 7 and the MSE 49, in
    columns named as the metrics.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(
        profile,
        steps      = 5,
        forecaster = "ForecasterEquivalentDate",
        metric     = ["root_mean_squared_error", "mean_squared_error"],
    )
    cv = assistant.create_cv(profile, plan, initial_train_size=60)

    forecast = assistant.forecast(
        data=df_single, profile=profile, plan=plan, test_size=5
    )
    backtest = assistant.backtest(
        data=df_single, profile=profile, plan=plan, cv=cv, show_progress=False
    )

    expected_metrics = pd.DataFrame(
        {"root_mean_squared_error": [7.0], "mean_squared_error": [49.0]}
    )
    pd.testing.assert_frame_equal(forecast.metrics, expected_metrics)
    pd.testing.assert_frame_equal(
        backtest.metrics, expected_metrics.assign(n_evaluated=[40])
    )
    assert (
        "metric            = ['root_mean_squared_error', 'mean_squared_error'],"
        in backtest.code
    )


def test_forecast_output_when_baseline_prediction_mode_with_exog_in_data():
    """
    Test that forecast() in prediction mode needs no future `exog` for the
    baseline, even when the data has exogenous columns, because the
    baseline only repeats past target values.
    """
    assistant = ForecastingAssistant()

    result = assistant.forecast(
        data=df_single,
        target="sales",
        date_column="date",
        steps=5,
        forecaster="ForecasterEquivalentDate",
    )

    expected_predictions = pd.DataFrame(
        {"pred": [93.0, 94.0, 95.0, 96.0, 97.0]},
        index=pd.date_range("2023-04-11", periods=5, freq="D"),
    )
    pd.testing.assert_frame_equal(
        result.predictions, expected_predictions, check_names=False, check_freq=False
    )
    assert result.metrics is None
    assert "exog" not in result.code


def test_forecast_ValueError_when_baseline_given_future_exog():
    """
    Test that forecast() rejects a future `exog` for the baseline instead of
    silently ignoring it.
    """
    assistant = ForecastingAssistant()
    future_exog = pd.DataFrame(
        {"promo": [0.0, 1.0, 0.0, 1.0, 0.0]},
        index=pd.date_range("2023-04-11", periods=5, freq="D"),
    )

    err_msg = re.escape(
        "`exog` was provided but the plan does not use exogenous variables "
        "(`plan.use_exog` is False). Remove `exog`."
    )
    with pytest.raises(ValueError, match=err_msg):
        assistant.forecast(
            data=df_single,
            target="sales",
            date_column="date",
            steps=5,
            forecaster="ForecasterEquivalentDate",
            exog=future_exog,
        )



def test_forecast_output_when_data_has_missing_timestamps():
    """
    Test that forecast() works on a series with missing timestamps: the
    frequency is inferred despite the gaps, the script restores them with
    `asfreq()`, and a Ridge plan drops the resulting NaN rows instead of
    failing on them.
    """
    assistant = ForecastingAssistant()
    dates = pd.date_range("2023-01-01", periods=100, freq="D")
    data = pd.DataFrame(
        {"date": dates, "sales": np.arange(100, dtype=float)}
    ).drop(index=[40, 41, 70]).reset_index(drop=True)

    # skforecast reports the rows it drops because of the restored gaps.
    warn_msg = re.escape(
        "Some rows of the training matrix have missing values. 45 of 79 rows "
        "are dropped: 3 with a NaN target and 42 with NaN predictors"
    )
    with pytest.warns(MissingValuesWarning, match=warn_msg):
        result = assistant.forecast(
            data        = data,
            target      = "sales",
            date_column = "date",
            steps       = 5,
            estimator   = "Ridge",
        )

    assert result.profile.data_profile.frequency == "D"
    assert result.profile.data_profile.has_gaps is True
    assert result.plan.forecaster_kwargs["dropna_from_series"] is True
    assert "data = data.asfreq('D')" in result.code
    pd.testing.assert_index_equal(
        result.predictions.index,
        pd.date_range("2023-04-11", periods=5, freq="D"),
        check_names=False,
    )
    assert not result.predictions["pred"].isna().any()


@pytest.mark.parametrize(
    "test_size, n_test",
    [(10, 10), (3, 3)],
    ids=["test set longer than steps", "test set shorter than steps"],
)
def test_forecast_ValueError_when_test_size_differs_from_steps(test_size, n_test):
    """
    Test that forecast() in evaluation mode raises when the test set does
    not hold exactly `steps` observations: a longer one would be scored on
    its first `steps` rows only, and a shorter one cannot hold the forecast.
    """
    assistant = ForecastingAssistant()

    err_msg = re.escape(
        f"The test set has {n_test} observations but `steps` is 5. forecast() "
        f"evaluates one forecast of `steps` observations, so the test set "
        f"must have the same length: pass test_size=5. To evaluate over a "
        f"longer period, use backtest() (create_cv() builds the folds)."
    )
    with pytest.raises(ValueError, match=err_msg):
        assistant.forecast(
            data        = df_single,
            target      = "sales",
            date_column = "date",
            steps       = 5,
            test_size   = test_size,
        )


def test_forecast_ValueError_when_plan_end_train_leaves_other_test_length():
    """
    Test that a pre-built plan carrying `end_train` (evaluation mode
    without `test_size`, which `forecast_code()` still renders) is checked
    the same way against `steps`.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5).model_copy(
        update={"end_train": str(df_single["date"].iloc[-21].date())}
    )

    err_msg = re.escape("The test set has 20 observations but `steps` is 5.")
    with pytest.raises(ValueError, match=err_msg):
        assistant.forecast_code(data=df_single, profile=profile, plan=plan)


def test_forecast_output_when_every_supported_metric_requested():
    """
    Test that forecast() computes every supported regression metric in
    evaluation mode, the same set backtesting accepts, instead of leaving
    out the ones it did not know, in columns named as the metrics, and that
    `root_mean_squared_error` is the square root of `mean_squared_error`
    (in the units of the target).
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5).model_copy(
        update={"metrics_to_compute": list(ALLOWED_METRICS)}
    )

    result = assistant.forecast(
        data=df_single, profile=profile, plan=plan, test_size=5
    )

    assert list(result.metrics.columns) == [
        "mean_squared_error",
        "root_mean_squared_error",
        "mean_absolute_error",
        "mean_absolute_percentage_error",
        "mean_squared_log_error",
        "mean_absolute_scaled_error",
        "root_mean_squared_scaled_error",
        "median_absolute_error",
        "symmetric_mean_absolute_percentage_error",
    ]
    assert np.isfinite(result.metrics.to_numpy()).all()
    np.testing.assert_almost_equal(
        result.metrics["root_mean_squared_error"].iloc[0],
        np.sqrt(result.metrics["mean_squared_error"].iloc[0]),
    )


def test_forecast_ValueError_when_estimator_package_not_installed(monkeypatch):
    """
    Test that forecast() raises with the install command, before running
    the script, when the package of the estimator is not installed.
    """
    monkeypatch.setattr(
        validation_module.importlib.util, "find_spec", lambda name: None
    )
    assistant = ForecastingAssistant()

    err_msg = re.escape(
        "LGBMRegressor needs the 'lightgbm' package, which is not installed "
        "(pip install lightgbm)."
    )
    with pytest.raises(ValueError, match=err_msg):
        assistant.forecast(
            data        = df_no_exog,
            target      = "sales",
            date_column = "date",
            steps       = 5,
            estimator   = "LGBMRegressor",
        )


def test_forecast_output_when_received_plan_holds_values_validation_converts():
    """
    Test that a received plan holding values the validators convert (an
    interval given as strings, set with `model_copy`) runs with the
    validated values, not the original ones.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_no_exog, target="sales", date_column="date")
    plan = assistant.plan(
        profile=profile, steps=5, estimator="Ridge", interval=[0.1, 0.9]
    ).model_copy(update={"interval": ["0.1", "0.9"]})

    result = assistant.forecast(data=df_no_exog, profile=profile, plan=plan, test_size=5)

    assert result.plan.interval == [0.1, 0.9]
    assert "    interval = [0.1, 0.9]," in result.code.splitlines()
    assert list(result.predictions.columns) == ["pred", "lower_bound", "upper_bound"]


# =============================================================================
# Tests: error code and field
# =============================================================================
@pytest.mark.parametrize(
    "test_size, error_class, err_msg",
    [
        (
            True, InvalidInputTypeError,
            "`test_size` must be an int, float, str or Timestamp, not bool.",
        ),
        (
            1.5, InvalidInputError,
            "Float `test_size` must be in the open interval (0, 1), got 1.5.",
        ),
        (
            3, InvalidInputError,
            "The test set has 3 observations but `steps` is 7. forecast() "
            "evaluates one forecast of `steps` observations, so the test set "
            "must have the same length: pass test_size=7. To evaluate over a "
            "longer period, use backtest() (create_cv() builds the folds).",
        ),
    ],
    ids=["bool", "float_out_of_range", "length_differs_from_steps"],
)
def test_forecast_error_code_and_field_when_test_size_invalid(
    test_size, error_class, err_msg
):
    """
    Test that an invalid `test_size` raises an error with the code
    'invalid_argument' and `test_size` as field; a bool keeps raising a
    TypeError, now also an InvalidInputError.
    """
    with pytest.raises(error_class, match=re.escape(err_msg)) as exc_info:
        ForecastingAssistant().forecast(
            data        = df_no_exog,
            target      = "sales",
            date_column = "date",
            steps       = 7,
            test_size   = test_size,
        )

    assert isinstance(exc_info.value, InvalidInputError)
    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "test_size"


@pytest.mark.parametrize(
    "test_size",
    ["2023-03-27T22:00:00Z", "2023-03-28T00:00:00+02:00", "2023-03-28 00:00:00", 19],
    ids=["Z", "offset", "without_zone", "count"],
)
def test_forecast_output_when_test_size_is_a_date_with_time_zone(test_size):
    """
    Test that a `test_size` date with a time zone, on data in a time zone,
    is placed on the dates in their zone (G04: it raised TypeError): the
    same instant written in UTC, with the offset of the data or as a local
    time without zone, and the count of its observations, give the same
    hold-out, with the 19 observations from 2023-03-28 00:00 in Madrid as
    test set. After the spring change, a count or a date without zone was
    placed an hour early (the test set was 20 or 18 observations).
    """
    result = ForecastingAssistant().forecast(
        data      = df_hourly_madrid_spring,
        target    = "y",
        steps     = 19,
        test_size = test_size,
    )

    assert result.plan.end_train == "2023-03-27 23:00:00"
    assert result.predictions.index[0] == pd.Timestamp(
        "2023-03-28 00:00:00", tz="Europe/Madrid"
    )
    assert len(result.predictions) == 19


def test_forecast_InvalidInputError_when_test_size_has_time_zone_and_data_has_none():
    """
    Test that a `test_size` date with a time zone on data without one is
    `InvalidInputError` on `test_size` saying to drop the zone (G04).
    """
    err_msg = re.escape(
        "`test_size` ('2005-01-01T00:00:00Z') has a time zone, and the dates "
        "of the data have none. Pass the first date of the test set without "
        "the time zone, such as '2005-01-01'."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data      = df_h2o,
            target    = "x",
            steps     = 12,
            test_size = "2005-01-01T00:00:00Z",
        )

    assert exc_info.value.field == "test_size"


def test_forecast_ValueError_when_csv_date_column_has_an_empty_cell(tmp_path):
    """
    Test that forecast() on a CSV whose date column has one empty cell raises
    the error of profile() before anything runs. Before, it asked for future
    exogenous values, as the date had become an exogenous variable.
    """
    data = df_h2o_text.copy()
    data.loc[100, "date"] = None
    csv_path = tmp_path / "h2o.csv"
    data.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' have 1 empty cell(s), at row position(s) "
        "100"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        ForecastingAssistant().forecast(data=csv_path, target="x", steps=12)


def test_forecast_ValueError_when_profile_given_and_csv_date_has_an_empty_cell(
    tmp_path
):
    """
    Test that forecast() with a profile, on a CSV whose date column (the one
    of the profile) has one empty cell, raises before running the script,
    even when a later column holds complete dates. The dates used to stay
    as text and the script failed ('Input X contains NaN').
    """
    data = df_h2o_text.copy()
    data["period_end"] = (
        pd.to_datetime(data["date"]) + pd.offsets.MonthEnd(0)
    ).dt.strftime("%Y-%m-%d")
    clean_path = tmp_path / "clean.csv"
    data.to_csv(clean_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=clean_path, target="x")
    data.loc[100, "date"] = None
    csv_path = tmp_path / "h2o.csv"
    data.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' have 1 empty cell(s), at row position(s) "
        "100 (counting from 0, header excluded): every row needs a date. Fill "
        "in or drop those rows."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$"):
        assistant.forecast(data=csv_path, profile=profile, steps=12)

    assert profile.data_profile.date_column == "date"


def test_forecast_note_when_long_series_ends_early():
    """
    Test that forecasting long-format data where a series (item_3) ends 30
    days before the others says so in the profile: the forecast covers only
    the series that reach the last date, which happened without any warning.
    """
    data = df_items_sales_long.drop(index=range(330, 360))

    result = ForecastingAssistant().forecast(
        data             = data,
        target           = "value",
        date_column      = "date",
        series_id_column = "series",
        steps            = 7,
    )

    assert result.profile.data_profile.warnings == [
        "Series ending early: 1 series ends before the last date with a value "
        "(2012-04-29): 'item_3' (2012-03-30). ForecasterRecursiveMultiSeries does "
        "not predict them, and ForecasterFoundation predicts each one after its "
        "own last row, rows without a value included."
    ]
    assert sorted(result.predictions["level"].unique()) == ["item_1", "item_2"]


def test_forecast_note_when_wide_series_ends_early():
    """
    Test that forecasting wide data where a series (item_3) has no value on
    the last 2 dates says so in the profile: the forecast covers only the
    series that reach the last date, which happened without any warning.
    """
    data = df_items_sales_wide.copy()
    data.iloc[-2:, 2] = np.nan

    result = ForecastingAssistant().forecast(
        data   = data,
        target = ["item_1", "item_2", "item_3"],
        steps  = 7,
    )

    assert result.profile.data_profile.warnings == [
        "Series ending early: 1 series ends before the last date with a value "
        "(2012-04-29): 'item_3' (2012-04-27). ForecasterRecursiveMultiSeries does "
        "not predict them, and the other forecasters read their last values as "
        "missing values, which not every estimator or foundation model can use."
    ]
    assert sorted(result.predictions["level"].unique()) == ["item_1", "item_2"]


# =============================================================================
# Tests: last window of the target
# =============================================================================
@pytest.mark.parametrize("with_exog", [True, False], ids=["exog", "no_exog"])
@pytest.mark.parametrize("estimator", ["Ridge", "LGBMRegressor"])
def test_forecast_InvalidInputError_when_final_rows_without_target(
    estimator, with_exog
):
    """
    Test that forecast() of data with future rows appended to carry the
    exogenous variables (no target value) raises, whatever the estimator,
    before the future `exog` is checked: it raised that `exog` started before
    the first date to forecast (the day after the appended rows) or, without
    `exog`, that `exog` was required.
    """
    future = pd.DataFrame({
        "date": pd.date_range("2023-04-11", periods=5, freq="D"),
        "sales": np.nan,
        "promo": [0.0, 1.0, 0.0, 1.0, 0.0],
    })
    data = pd.concat([df_single, future], ignore_index=True)
    exog = future[["date", "promo"]].set_index("date")

    err_msg = re.escape(
        "The data has no target value after 2023-04-10: drop its last 5 row(s) "
        "(2023-04-11 to 2023-04-15), so that it ends with the last value of the "
        "target; to forecast their dates, pass their exogenous variables in "
        "`exog`."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=data, target="sales", date_column="date", steps=5,
            exog=exog if with_exog else None, estimator=estimator,
        )

    assert exc_info.value.field == "data"


@pytest.mark.parametrize("estimator", ["Ridge", "LGBMRegressor"])
def test_forecast_UserWarning_when_multiseries_final_rows_without_target(estimator):
    """
    Test that forecast() of wide data with future rows appended to every
    series (no target value) warns with ForecasterRecursiveMultiSeries, which
    drops them, and gives the predictions of the data without them.
    """
    future = pd.DataFrame(
        np.nan,
        index   = pd.date_range("2012-04-30", periods=3, freq="D"),
        columns = df_items_sales_wide.columns,
    )
    data = pd.concat([df_items_sales_wide, future])
    target = list(df_items_sales_wide.columns)
    assistant = ForecastingAssistant()

    warn_msg = re.escape(
        "The data has no target value after 2012-04-29: "
        "ForecasterRecursiveMultiSeries ignores its last 3 row(s) (2012-04-30 to "
        "2012-05-02) and forecasts the dates after 2012-04-29. Drop those rows to "
        "avoid this warning."
    )
    with pytest.warns(UserWarning, match=warn_msg):
        result = assistant.forecast(
            data=data, target=target, steps=7, estimator=estimator
        )
    expected = assistant.forecast(
        data=df_items_sales_wide, target=target, steps=7, estimator=estimator
    )

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)


def test_forecast_InvalidInputError_when_last_window_missing_value_and_ridge():
    """
    Test that forecast() with Ridge and a missing value of h2o that lag 13
    reads (2007-06-01) raises before running: the three predictions were
    missing without an error.
    """
    data = df_h2o.copy()
    data.iloc[-13, 0] = np.nan

    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('x': 1 "
        "value(s), such as '2007-06-01'). ForecasterRecursive with Ridge cannot "
        "use them, so the forecast cannot run: "
        "its predictions would be missing. "
        "Either they are filled in, or the plan uses an estimator that "
        "accepts missing values (such as 'RandomForestRegressor')."
    )
    with pytest.warns(MissingValuesWarning):
        with pytest.raises(InvalidInputError, match=err_msg):
            ForecastingAssistant().forecast(
                data=data, target="x", steps=3, estimator="Ridge"
            )


def test_forecast_UserWarning_when_last_window_missing_value_and_lightgbm():
    """
    Test that forecast() with LightGBM, which tolerates missing values, and a
    missing value of h2o that lag 13 reads warns, naming it, and forecasts as
    before.
    """
    data = df_h2o.copy()
    data.iloc[-13, 0] = np.nan

    warn_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('x': 1 "
        "value(s), such as '2007-06-01'). LGBMRegressor treats them as missing "
        "values; check that they are meant to be missing."
    )
    # skforecast warns too, when profiling and from the executed script.
    with pytest.warns(MissingValuesWarning):
        with pytest.warns(UserWarning, match=warn_msg) as record:
            result = ForecastingAssistant().forecast(
                data=data, target="x", steps=3, estimator="LGBMRegressor"
            )

    expected = pd.DataFrame(
        {"pred": [0.970301079342671, 0.9582311356017825, 1.0445571101106315]},
        index=pd.date_range("2008-07-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    # The warning points at the call of the user.
    filenames = [
        warning.filename for warning in record
        if "The last window of the target" in str(warning.message)
    ]
    assert filenames == [__file__]


def test_forecast_output_when_evaluation_mode_and_last_window_missing_value():
    """
    Test that in evaluation mode the last window of the training split is
    checked as in prediction mode: a missing value that a lag reads gives
    LightGBM predictions with the warning of the estimators that tolerate
    missing values.
    """
    data = df_h2o.copy()
    data.iloc[-16, 0] = np.nan

    # skforecast warns about the missing value, when profiling and fitting.
    with (
        pytest.warns(UserWarning, match="The last window of the target") as record,
        pytest.warns(MissingValuesWarning),
    ):
        result = ForecastingAssistant().forecast(
            data=data, target="x", steps=3, test_size=3, estimator="LGBMRegressor"
        )

    messages = [
        str(warning.message) for warning in record
        if "The last window of the target" in str(warning.message)
    ]
    assert messages == [
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('x': 1 "
        "value(s), such as '2007-03-01'). LGBMRegressor treats them as missing "
        "values; check that they are meant to be missing."
    ]
    assert result.predictions["pred"].notna().all()


_H2O_LAST_TRAINING_READ = (
    "The last window of the target, the values the forecast starts from (the "
    "last ones before the dates it predicts), has missing values ('x': 1 "
    "value(s), such as '2007-06-01'). "
)
_H2O_LGBM_PREDICTIONS = [
    0.8301888743085077, 1.0074835170893532, 0.9891164067506102,
    1.1292489309328961, 1.1469420412678157, 1.1882938162405317,
    1.1882914300848961, 0.6434898423793654, 0.7244634972184788,
    0.5727210438282766, 0.7706835850122806, 0.6046692509554576,
]
_H2O_RIDGE_FAR_PREDICTIONS = [
    0.8534647254998372, 1.0398181189808167, 0.9950319798149528,
    1.1574937300661214, 1.0989659857436058, 1.1119627488718848,
    1.2174396057575765, 0.6618623928201385, 0.7154090481239287,
    0.5980612123094187, 0.7576559720893079, 0.8548216981799353,
]


def test_forecast_InvalidInputError_when_evaluation_training_ends_with_missing_and_ridge():
    """
    Test that forecast() in evaluation mode with Ridge raises before running
    when the last training date of h2o (position -13 for `test_size` 12) or a
    date that a lag reads (-14) has no value: the predictions would be
    missing.
    """
    for position, date in [(-13, "2007-06-01"), (-14, "2007-05-01")]:
        data = df_h2o.copy()
        data.iloc[position, 0] = np.nan

        err_msg = re.escape(
            "The last window of the target, the values the forecast starts from (the "
            "last ones before the dates it predicts), has missing values ('x': "
            f"1 value(s), such as '{date}'). ForecasterRecursive with Ridge "
            "cannot use them, so the forecast cannot run: "
            "its predictions would be missing. "
            "Either they are filled in, or the plan uses an estimator that "
            "accepts missing values (such as 'RandomForestRegressor')."
        )
        with pytest.warns(MissingValuesWarning):
            with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
                ForecastingAssistant().forecast(
                    data=data, target="x", steps=12, test_size=12, estimator="Ridge"
                )

        assert exc_info.value.field == "data"
        assert exc_info.value.code == "invalid_argument"


def test_forecast_UserWarning_when_evaluation_training_ends_with_missing_and_lightgbm():
    """
    Test that forecast() in evaluation mode with LightGBM warns, naming the
    missing value of the last training date, and gives the predictions of the
    run without the check.
    """
    data = df_h2o.copy()
    data.iloc[-13, 0] = np.nan

    warn_msg = re.escape(
        _H2O_LAST_TRAINING_READ
        + "LGBMRegressor treats them as missing values; check that they are "
        "meant to be missing."
    )
    # skforecast warns too, when profiling and from the executed script.
    with pytest.warns(MissingValuesWarning):
        with pytest.warns(UserWarning, match=warn_msg):
            result = ForecastingAssistant().forecast(
                data=data, target="x", steps=12, test_size=12,
                estimator="LGBMRegressor",
            )

    expected = pd.DataFrame(
        {"pred": _H2O_LGBM_PREDICTIONS},
        index=pd.date_range("2007-07-01", periods=12, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)


def test_forecast_output_when_evaluation_missing_value_not_read_by_lags():
    """
    Test that a missing value far in the past (position -100 of h2o, that no
    lag reads) gives no "reads missing values" error or warning in evaluation
    mode, and the predictions of the run without the check.
    """
    data = df_h2o.copy()
    data.iloc[-100, 0] = np.nan

    # Only skforecast warns, when profiling and training.
    with pytest.warns(MissingValuesWarning) as record:
        result = ForecastingAssistant().forecast(
            data=data, target="x", steps=12, test_size=12, estimator="Ridge"
        )

    assert not [
        warning for warning in record
        if "The last window of the target" in str(warning.message)
    ]
    expected = pd.DataFrame(
        {"pred": _H2O_RIDGE_FAR_PREDICTIONS},
        index=pd.date_range("2007-07-01", periods=12, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)


def _items_frame(data_format: str, series: str, date: str) -> pd.DataFrame:
    """Return the items_sales data with the target of `series` missing on `date`."""
    if data_format == "wide":
        data = df_items_sales_wide.copy()
        data.loc[date, series] = np.nan
    else:
        data = df_items_sales_long.copy()
        data.loc[
            (data["series"] == series) & (data["date"] == date), "value"
        ] = np.nan

    return data


def _items_kwargs(data_format: str) -> dict:
    """Return the arguments of forecast() for the items_sales data."""
    if data_format == "wide":
        return {"target": list(df_items_sales_wide.columns)}

    return {
        "target": "value", "date_column": "date", "series_id_column": "series"
    }


@pytest.mark.parametrize("data_format", ["wide", "long"])
def test_forecast_InvalidInputError_when_evaluation_series_has_no_last_training_value(
    data_format
):
    """
    Test that forecast() in evaluation mode with ForecasterRecursiveMultiSeries
    raises, with the field `test_size`, when a series has no value on the last
    training date (2012-04-22), and names every series when none has one.
    """
    kwargs = _items_kwargs(data_format)
    end_message = (
        "ForecasterRecursiveMultiSeries does not predict a series that ends "
        "before the others, and when no series has a value there it starts the "
        "forecast earlier, so the metrics would compare other dates. Choose "
        "another `test_size`, or fill in those values."
    )

    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1'. {end_message}"
    )
    with pytest.warns(MissingValuesWarning):
        with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
            ForecastingAssistant().forecast(
                data=_items_frame(data_format, "item_1", "2012-04-22"),
                steps=7, test_size=7, **kwargs,
            )
    assert exc_info.value.field == "test_size"

    data = df_items_sales_wide.copy()
    data.loc["2012-04-22"] = np.nan
    if data_format == "long":
        data = df_items_sales_long[df_items_sales_long["date"] != "2012-04-22"]
    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1', 'item_2', 'item_3'. {end_message}"
    )
    # skforecast warns about the missing values of the wide data only: the
    # long data has absent rows.
    expected_warning = (
        pytest.warns(MissingValuesWarning)
        if data_format == "wide" else contextlib.nullcontext()
    )
    with expected_warning:
        with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
            ForecastingAssistant().forecast(
                data=data, steps=7, test_size=7, **kwargs
            )
    assert exc_info.value.field == "test_size"


@pytest.mark.parametrize("data_format", ["wide", "long"])
def test_forecast_evaluation_mode_leaves_out_missing_test_value_of_a_series(
    data_format
):
    """
    Test that forecast() in evaluation mode with ForecasterRecursiveMultiSeries
    measures each series on its test dates with a value, in wide and long
    format: 'item_2' has no value on 2012-04-25, its metrics are those of
    the other 6 dates (computed here by hand from its predictions and the
    data) and its `n_evaluated` is 6, the other series keep their 7 dates.
    """
    data = _items_frame(data_format, "item_2", "2012-04-25")
    with pytest.warns(MissingValuesWarning):
        result = ForecastingAssistant().forecast(
            data=data, steps=7, test_size=7, **_items_kwargs(data_format)
        )

    pred = result.predictions.loc[result.predictions["level"] == "item_2", "pred"]
    observed = df_items_sales_wide.loc["2012-04-23":, "item_2"].drop(
        index=pd.Timestamp("2012-04-25")
    )
    errors = observed.to_numpy() - pred.drop(index=pd.Timestamp("2012-04-25")).to_numpy()
    expected = pd.DataFrame({
        "levels": ["item_1", "item_2", "item_3"],
        "mean_absolute_error": [
            1.4158075339150547, 4.055047921748286, 5.321819353170501
        ],
        "root_mean_squared_error": [
            1.6332848021368602, 4.396315191136253, 6.436567123621715
        ],
        "mean_absolute_scaled_error": [
            0.8643606643905767, 1.5434065865504882, 1.3871048957891001
        ],
        "mean_absolute_percentage_error": [
            0.06466072077489547, 0.2870361331563541, 0.573184647138984
        ],
        "n_evaluated": [7, 6, 7],
    })

    pd.testing.assert_frame_equal(result.metrics, expected)
    np.testing.assert_allclose(
        [np.mean(np.abs(errors)), np.sqrt(np.mean(errors**2))],
        expected.loc[1, ["mean_absolute_error", "root_mean_squared_error"]]
        .to_numpy(dtype=float),
    )


def test_forecast_InvalidInputError_when_evaluation_series_without_values_up_to_end_train():
    """
    Test that a series without any value up to the end of training keeps the
    message of `validate_series_lengths`, not the one of the last training
    date.
    """
    data = df_items_sales_wide.copy()
    data.loc[:"2012-04-22", "item_3"] = np.nan

    err_msg = re.escape(
        "Some series have no values up to the end of training (2012-04-22) "
        "('item_3'), so ForecasterRecursiveMultiSeries cannot be trained on "
        "them. Remove them from the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=data, target=list(data.columns), steps=7, test_size=7
        )

    assert exc_info.value.code == "insufficient_data"


def _not_called(*args, **kwargs):
    raise AssertionError("run_forecast must not be called")


@pytest.mark.parametrize("data_format", ["wide", "long"])
def test_forecast_foundation_evaluation_runs_when_series_ends_early(
    monkeypatch, data_format
):
    """
    Test that forecast() in evaluation mode with a ForecasterFoundation plan
    runs its script, whose metrics leave out the test dates without a value,
    when one series ends before the test split (item_2 has no value after
    2012-04-19): the script measures it on no test date, as the backtesting
    of skforecast does, and it is not rejected. The long data, without the
    rows, failed inside the script ("inconsistent numbers of samples:
    [0, 7]"), and the wide data, with missing values, on "Input contains
    NaN", until they were rejected before running.
    """

    class _Reached(Exception):
        pass

    def _run_forecast(*args, **kwargs):
        raise _Reached

    monkeypatch.setattr("skforecast_ai.assistant.run_forecast", _run_forecast)
    monkeypatch.setattr(
        "skforecast_ai._foundation.foundation_backend_installed", lambda info: True
    )
    kwargs = _items_kwargs(data_format)
    if data_format == "wide":
        data = df_items_sales_wide.copy()
        data.loc["2012-04-20":, "item_2"] = np.nan
    else:
        data = df_items_sales_long.loc[
            (df_items_sales_long["series"] != "item_2")
            | (df_items_sales_long["date"] <= "2012-04-19")
        ]
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=data, **kwargs)
    plan = assistant.plan(profile, steps=7, forecaster="ForecasterFoundation")

    with pytest.raises(_Reached):
        assistant.forecast(data=data, profile=profile, plan=plan, test_size=7)


def test_forecast_InvalidInputError_when_foundation_evaluation_series_starts_in_test(
    monkeypatch
):
    """
    Test that forecast() in evaluation mode with a ForecasterFoundation plan
    raises 'insufficient_data' before running any script when one series has
    no value up to the end of training (2012-04-22), where the script failed
    with "All values of series 'item_3' are NaN".
    """
    monkeypatch.setattr("skforecast_ai.assistant.run_forecast", _not_called)
    data = df_items_sales_wide.copy()
    data.loc[:"2012-04-22", "item_3"] = np.nan
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=data, target=list(data.columns))
    plan = assistant.plan(profile, steps=7, forecaster="ForecasterFoundation")

    err_msg = re.escape(
        "Some series have no values up to the end of training (2012-04-22) "
        "('item_3'), so ForecasterFoundation has no values to predict them "
        "from. Remove them from the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(data=data, profile=profile, plan=plan, test_size=7)

    assert exc_info.value.code == "insufficient_data"
    assert exc_info.value.field == "data"


@pytest.mark.parametrize("data_format", ["wide", "long"])
def test_forecast_foundation_evaluation_runs_when_last_training_value_is_missing(
    monkeypatch, data_format
):
    """
    Test that forecast() in evaluation mode with a ForecasterFoundation plan
    still runs the script when a series has no value on the last training
    date (2012-04-22), which ForecasterRecursiveMultiSeries rejects: the
    model takes the missing values of its context as they are.
    """
    class _Reached(Exception):
        pass

    def _run_forecast(*args, **kwargs):
        raise _Reached

    monkeypatch.setattr(
        "skforecast_ai._foundation.foundation_backend_installed", lambda info: True
    )
    monkeypatch.setattr("skforecast_ai.assistant.run_forecast", _run_forecast)
    data = _items_frame(data_format, "item_1", "2012-04-22")
    assistant = ForecastingAssistant()
    # skforecast warns about the missing value when the data are profiled.
    with pytest.warns(MissingValuesWarning):
        profile = assistant.profile(data=data, **_items_kwargs(data_format))
        plan = assistant.plan(profile, steps=7, forecaster="ForecasterFoundation")

        with pytest.raises(_Reached):
            assistant.forecast(data=data, profile=profile, plan=plan, test_size=7)


@pytest.mark.parametrize("tz", ["UTC", "Europe/Madrid"])
def test_forecast_evaluation_mode_with_time_zone(tz):
    """
    Test that forecast() in evaluation mode runs on a tz-aware index, also
    with a missing value in the test split of a single series, which the
    metrics leave out (its check raised `TypeError: Invalid comparison`).
    """
    data = df_h2o.copy()
    data.index = data.index.tz_localize(tz)

    result = ForecastingAssistant().forecast(
        data=data, target="x", steps=12, test_size=12, estimator="Ridge"
    )
    assert result.predictions.index[0] == pd.Timestamp("2007-07-01", tz=tz)
    assert result.predictions.index.tz is not None
    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy()[:3],
        np.array([0.8514855921715546, 1.048000010028995, 0.9981468545403993]),
    )

    data.iloc[-5, 0] = np.nan
    with pytest.warns(MissingValuesWarning):
        result = ForecastingAssistant().forecast(
            data=data, target="x", steps=12, test_size=12, estimator="Ridge"
        )
    assert result.metrics["n_evaluated"].tolist() == [11]


def test_forecast_evaluation_mode_leaves_out_test_dates_without_value():
    """
    Test that forecast() in evaluation mode of a single series measures the
    test dates with a value and leaves out the 2 without one: its metrics
    are those computed here by hand from the predictions and the observed
    values (the MASE scaled by the one-step naive error of the training
    split, the differences across its missing values left out), its
    `n_evaluated` is 10, and its description says how many were left out.
    """
    data = df_h2o.copy()
    data.iloc[[-9, -5], 0] = np.nan

    with pytest.warns(MissingValuesWarning):
        result = ForecastingAssistant().forecast(
            data=data, target="x", steps=12, test_size=12, estimator="Ridge"
        )

    observed = data["x"].iloc[-12:].to_numpy()
    evaluated = ~np.isnan(observed)
    errors = observed[evaluated] - result.predictions["pred"].to_numpy()[evaluated]
    naive_error = np.nanmean(np.abs(np.diff(data["x"].iloc[:-12].to_numpy())))
    expected = pd.DataFrame({
        "mean_absolute_error": [0.07978846092084255],
        "root_mean_squared_error": [0.09765599650589148],
        "mean_absolute_scaled_error": [0.8166046640219008],
        "mean_absolute_percentage_error": [0.08892818530993615],
        "n_evaluated": [10],
    })

    pd.testing.assert_frame_equal(result.metrics, expected)
    np.testing.assert_allclose(
        [
            np.mean(np.abs(errors)),
            np.sqrt(np.mean(errors**2)),
            np.mean(np.abs(errors)) / naive_error,
            np.mean(np.abs(errors) / np.abs(observed[evaluated])),
        ],
        expected.iloc[0, :4].to_numpy(dtype=float),
        rtol=1e-12,
    )
    assert (
        "The metrics leave out 2 of the 12 test dates, without an observed "
        "value of the target, and are measured on the other 10 (n_evaluated)."
    ) in result.describe()


def test_forecast_InvalidInputError_when_evaluation_time_zone_and_last_training_missing():
    """
    Test that the training partition of a tz-aware index is checked too: the
    missing value of the last training date is reported with Ridge.
    """
    data = df_h2o.copy()
    data.index = data.index.tz_localize("Europe/Madrid")
    data.iloc[-13, 0] = np.nan

    err_msg = re.escape(_H2O_LAST_TRAINING_READ + "ForecasterRecursive with Ridge")
    with pytest.warns(MissingValuesWarning):
        with pytest.raises(InvalidInputError, match=err_msg):
            ForecastingAssistant().forecast(
                data=data, target="x", steps=12, test_size=12, estimator="Ridge"
            )


def test_forecast_evaluation_mode_when_last_training_date_absent():
    """
    Test that forecast() in evaluation mode treats a last training date
    missing from the data (h2o without 2007-06-01, a gap and not a NaN) as a
    missing value read by the lags: Ridge raises before running and
    LGBMRegressor warns and forecasts.
    """
    data = df_h2o.drop(index=pd.Timestamp("2007-06-01"))

    err_msg = re.escape(
        _H2O_LAST_TRAINING_READ + "ForecasterRecursive with Ridge cannot use "
        "them, so the forecast cannot run: "
        "its predictions would be missing. "
        "Either they are filled in, or the plan uses an estimator that "
        "accepts missing values (such as 'RandomForestRegressor')."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=data, target="x", steps=12, test_size=12, estimator="Ridge",
            lags=3,
        )
    assert exc_info.value.field == "data"

    warn_msg = re.escape(
        _H2O_LAST_TRAINING_READ
        + "LGBMRegressor treats them as missing values; check that they are "
        "meant to be missing."
    )
    with pytest.warns(MissingValuesWarning):
        with pytest.warns(UserWarning, match=warn_msg):
            result = ForecastingAssistant().forecast(
                data=data, target="x", steps=12, test_size=12,
                estimator="LGBMRegressor", lags=3,
            )

    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy()[:3],
        np.array([0.7442731932499239, 0.8548371869682814, 0.9667814209167767]),
    )


def test_forecast_evaluation_mode_with_direct_multivariate_checks_the_level():
    """
    Test that forecast() in evaluation mode with ForecasterDirectMultiVariate
    measures its level (the first target column, 'item_1') on the test
    dates with a value: a missing value there is left out of the metrics
    (`n_evaluated` 6), and one of another series, a predictor, does not
    count (no `n_evaluated`, the script scores every test date).
    """
    target = list(df_items_sales_wide.columns)

    data = df_items_sales_wide.copy()
    data.loc["2012-04-25", "item_1"] = np.nan
    with pytest.warns(MissingValuesWarning):
        result = ForecastingAssistant().forecast(
            data=data, target=target, steps=7, test_size=7,
            forecaster="ForecasterDirectMultiVariate",
        )
    expected = pd.DataFrame({
        "levels": ["item_1"],
        "mean_absolute_error": [1.1129633273038178],
        "root_mean_squared_error": [1.3333638217078603],
        "mean_absolute_scaled_error": [0.6794721019533667],
        "mean_absolute_percentage_error": [0.05103026731863539],
        "n_evaluated": [6],
    })
    pd.testing.assert_frame_equal(result.metrics, expected)

    data = df_items_sales_wide.copy()
    data.loc["2012-04-25", "item_2"] = np.nan
    with pytest.warns(MissingValuesWarning):
        result = ForecastingAssistant().forecast(
            data=data, target=target, steps=7, test_size=7,
            forecaster="ForecasterDirectMultiVariate",
        )
    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy()[:3],
        np.array([18.47304654365721, 20.96043690461582, 23.442394072172423]),
    )
    assert "n_evaluated" not in result.metrics.columns


@pytest.mark.parametrize(
    "forecaster, levels",
    [
        ("ForecasterRecursive", None),
        ("ForecasterRecursiveMultiSeries", ["series_a", "series_b"]),
        ("ForecasterDirectMultiVariate", ["series_a"]),
    ],
    ids=lambda dt: f"{dt}",
)
def test_forecast_metrics_have_the_columns_of_the_backtest(forecaster, levels):
    """
    Test that the metrics of forecast() in evaluation mode have the columns
    of those of backtest() of the same plan: one per metric, named as the
    metric, and `levels` when skforecast gives it, which is with several
    series and with ForecasterDirectMultiVariate (its one level, the first
    target column), not with a single series. The backtest ends with
    `n_evaluated` (skforecast 0.27), a count of points that the hold-out
    metrics of forecast() do not have.
    """
    assistant = ForecastingAssistant()
    if levels is None:
        data, target = df_single, "sales"
    else:
        data, target = df_multi_wide, ["series_a", "series_b"]
    profile = assistant.profile(data=data, target=target, date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster=forecaster)
    cv = assistant.create_cv(profile, plan, initial_train_size=60)

    forecast = assistant.forecast(data=data, profile=profile, plan=plan, test_size=5)
    backtest = assistant.backtest(
        data=data, profile=profile, plan=plan, cv=cv, show_progress=False
    )

    metric_columns = [
        "mean_absolute_error", "root_mean_squared_error", "mean_absolute_scaled_error"
    ]
    columns = metric_columns if levels is None else ["levels", *metric_columns]
    assert list(forecast.metrics.columns) == columns
    assert list(backtest.metrics.columns) == [*columns, "n_evaluated"]
    if levels is not None:
        assert list(forecast.metrics["levels"]) == levels


@pytest.mark.parametrize("tz", [None, "Europe/Madrid"])
def test_forecast_evaluation_mode_when_hourly_data_and_test_size_int(tz):
    """
    Test that forecast() in evaluation mode on hourly data (naive and tz-aware)
    ends the training at the midnight written with its time, so the three test
    predictions are at 01:00, 02:00 and 03:00 (a date-only `end_train` trained
    on the whole day), and that the tz-aware data does not raise TypeError:
    its `end_train` is the local time, without the UTC offset.
    """
    index = pd.date_range("2023-06-01 03:00", periods=25, freq="h", tz=tz)
    data = pd.DataFrame(
        {"y": np.arange(25, dtype=float) + np.sin(np.arange(25))}, index=index
    )

    result = ForecastingAssistant().forecast(
        data=data, target="y", steps=3, test_size=3, estimator="Ridge"
    )

    assert result.plan.end_train == "2023-06-02 00:00:00"
    expected_index = pd.date_range("2023-06-02 01:00", periods=3, freq="h", tz=tz)
    pd.testing.assert_index_equal(
        result.predictions.index, expected_index, check_names=False
    )


def test_forecast_evaluation_mode_when_monthly_data_keeps_end_train_date_only():
    """
    Test that monthly data keeps a date-only `end_train` ('2007-06-01' for h2o
    with `test_size` 12).
    """
    result = ForecastingAssistant().forecast(
        data=df_h2o, target="x", steps=12, test_size=12, estimator="Ridge"
    )

    assert result.plan.end_train == "2007-06-01"


def test_forecast_InvalidInputError_when_prediction_mode_final_row_without_target():
    """
    Test that prediction mode is unchanged: a final row without target still
    raises the error that asks to drop final rows, not the one of the
    values read.
    """
    data = df_h2o.copy()
    data.iloc[-1, 0] = np.nan

    err_msg = re.escape(
        "The data has no target value after 2008-05-01: drop its last 1 row(s) "
        "(2008-06-01), so that it ends with the last value of the target."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        ForecastingAssistant().forecast(
            data=data, target="x", steps=3, estimator="Ridge"
        )


# =============================================================================
# Tests: early input checks
# =============================================================================
@pytest.mark.parametrize(
    "data, type_name", [([1.0, 2.0, 3.0], "list"), (5, "int")], ids=["list", "int"]
)
def test_forecast_InvalidInputTypeError_when_data_wrong_type(data, type_name):
    """
    Test that forecast() raises InvalidInputTypeError (a TypeError) with the
    field 'data' when it is not a DataFrame, a Series or a path.
    """
    err_msg = re.escape(
        f"`data` must be a pandas DataFrame, a pandas Series, or the path or "
        f"URL of a CSV file, got {type_name}."
    )
    with pytest.raises(InvalidInputTypeError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(data=data, target="sales", steps=5)

    assert isinstance(exc_info.value, TypeError)
    assert exc_info.value.field == "data"


@pytest.mark.parametrize("test_size", [None, 5], ids=["prediction", "evaluation"])
def test_forecast_InvalidInputError_when_foundation_backend_not_installed(
    monkeypatch, test_size
):
    """
    Test that forecast() with a ForecasterFoundation plan raises the error
    'missing_dependency' for the field 'estimator', with the install command,
    before running any script, in prediction and in evaluation mode.
    """
    monkeypatch.setattr(
        "skforecast_ai._foundation.foundation_backend_installed", lambda info: False
    )

    def _not_called(*args, **kwargs):
        raise AssertionError("run_forecast must not be called")

    monkeypatch.setattr("skforecast_ai.assistant.run_forecast", _not_called)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_no_exog, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterFoundation")

    err_msg = re.escape(
        "'amazon/chronos-3-small' needs the 'chronos-forecasting>=3.0' package, "
        "which is not installed (pip install \"chronos-forecasting>=3.0\")."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(
            data      = df_no_exog,
            profile   = profile,
            plan      = plan,
            test_size = test_size,
        )

    assert exc_info.value.code == "missing_dependency"
    assert exc_info.value.field == "estimator"
    assert exc_info.value.hint == (
        'Install it where skforecast-ai runs: pip install "chronos-forecasting>=3.0".'
    )


_H2O_WITH_INFINITE = df_h2o.copy()
_H2O_WITH_INFINITE.iloc[50, 0] = np.inf
_INFINITE_TARGET_HINT = (
    "Replace the infinite values of the target, for example with NaN."
)


@pytest.mark.parametrize("test_size", [None, 3], ids=["prediction", "evaluation"])
@pytest.mark.parametrize(
    "forecaster, estimator",
    [("ForecasterRecursive", "Ridge"), ("ForecasterStats", None)],
    ids=["ridge", "stats"],
)
def test_forecast_InvalidInputError_when_target_has_infinite_value(
    forecaster, estimator, test_size
):
    """
    Test that forecast() raises, before running the script, when the target
    has an infinite value and the forecaster is trained on it (h2o, position
    50, 1995-09-01), in prediction and in evaluation mode. The plan is built
    from the data without it; the data are profiled again, which warns about
    the infinite value.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(
        profile, steps=3, forecaster=forecaster, estimator=estimator
    )
    err_msg = re.escape(
        f"The target has infinite values (1 value(s), such as '1995-09-01'). "
        f"{forecaster} cannot be trained on them: replace them."
    )
    # The data are profiled again: they differ from the profile, and
    # profiling them warns about the infinite value.
    with (
        pytest.raises(InvalidInputError, match=err_msg) as exc_info,
        pytest.warns(RuntimeWarning, match="invalid value encountered in subtract"),
        pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"),
    ):
        assistant.forecast(
            data=_H2O_WITH_INFINITE, profile=profile, plan=plan, test_size=test_size
        )

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "data"
    assert exc_info.value.hint == _INFINITE_TARGET_HINT


def test_forecast_output_when_baseline_does_not_read_infinite_value():
    """
    Test that forecast() with ForecasterEquivalentDate still forecasts when
    the infinite value (position 50) is not one that its predictions read:
    they are those of the data without it. The data are profiled again,
    which warns about the infinite value.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(profile, steps=3, forecaster="ForecasterEquivalentDate")

    # Profiling the data and skforecast, inside the script when it fits on
    # the infinite value, warn about it.
    with (
        pytest.warns(RuntimeWarning, match="invalid value encountered in subtract"),
        pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"),
    ):
        result = assistant.forecast(
            data=_H2O_WITH_INFINITE, profile=profile, plan=plan
        )

    expected = pd.DataFrame(
        {"pred": [0.954144, 1.07821949, 1.11098161]},
        index=pd.date_range("2008-07-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected, check_freq=False)


def test_forecast_InvalidInputError_when_baseline_reads_infinite_value():
    """
    Test that forecast() in prediction mode with ForecasterEquivalentDate
    raises when its predictions read the infinite values of the last 12
    observations of h2o (3 steps of a yearly offset read positions 12, 11
    and 10 from the end). The data are profiled again, which warns about the
    infinite value.
    """
    data = df_h2o.copy()
    data.iloc[-12, 0] = np.inf
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(profile, steps=3, forecaster="ForecasterEquivalentDate")

    err_msg = re.escape(
        "The forecaster reads infinite values of the target to predict (1 "
        "value(s), such as '2007-07-01'). ForecasterEquivalentDate repeats "
        "them as infinite predictions: replace them."
    )
    with (
        pytest.raises(InvalidInputError, match=err_msg) as exc_info,
        pytest.warns(RuntimeWarning, match="invalid value encountered in subtract"),
        pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"),
    ):
        assistant.forecast(data=data, profile=profile, plan=plan)

    assert exc_info.value.field == "data"
    assert exc_info.value.hint == _INFINITE_TARGET_HINT


# =============================================================================
# Tests: the script loads the file that ran
# =============================================================================
def test_forecast_output_script_loads_csv_path_that_ran(tmp_path):
    """
    Test that forecast() with a CSV path returns a script that loads that
    path, and records it in `result.profile`, although it profiles the
    DataFrame read from it.
    """
    csv_path = tmp_path / "sales.csv"
    df_single.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()

    result = assistant.forecast(
        data=csv_path, target="sales", date_column="date", steps=5, test_size=5
    )

    assert f"data = pd.read_csv({str(csv_path)!r})" in result.code
    assert "'data.csv'" not in result.code
    assert result.profile.data_profile.data_path == str(csv_path)


def test_forecast_output_script_loads_csv_path_that_ran_when_saved_profile(tmp_path):
    """
    Test that forecast() with a saved profile built from one CSV and data
    read from another path returns a script that loads the path that ran,
    without changing the profile passed.
    """
    old_path = tmp_path / "old.csv"
    new_path = tmp_path / "new.csv"
    df_single.to_csv(old_path, index=False)
    df_single.to_csv(new_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=old_path, target="sales", date_column="date")

    result = assistant.forecast(data=new_path, steps=5, test_size=5, profile=profile)

    assert f"data = pd.read_csv({str(new_path)!r})" in result.code
    assert result.profile.data_profile.data_path == str(new_path)
    assert profile.data_profile.data_path == str(old_path)


def test_forecast_output_script_loads_placeholder_when_data_is_dataframe(tmp_path):
    """
    Test that forecast() with a profile saved from a file and a DataFrame
    writes the placeholder of data passed in memory: the script loaded the
    file of the profile, which may hold other data, and gave other
    predictions without an error. The profile passed is not changed.
    """
    csv_path = tmp_path / "sales.csv"
    df_single.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="sales", date_column="date")

    result = assistant.forecast(data=df_single, steps=5, test_size=5, profile=profile)

    assert result.profile.data_profile.data_path == "data.csv"
    assert profile.data_profile.data_path == str(csv_path)
    assert "data = pd.read_csv('data.csv')" in result.code
    assert str(csv_path) not in result.code


# =============================================================================
# Tests: series that ForecasterRecursiveMultiSeries cannot be trained on
# =============================================================================
_ITEMS = ["item_1", "item_2", "item_3"]
_SERIES_WINDOW = (
    "no more values than the 21 that ForecasterRecursiveMultiSeries reads to "
    "build its predictors"
)


def _wide_starting_late(n_values, column="item_2"):
    """
    Return the items_sales wide data (120 days, ending 2012-04-29) where
    `column` only has its last `n_values` values.
    """
    data = df_items_sales_wide.copy()
    data.iloc[: len(data) - n_values, data.columns.get_loc(column)] = np.nan
    return data


def test_forecast_InvalidInputError_when_series_has_window_values_or_fewer():
    """
    Test that forecast() in prediction mode rejects, before running, a series
    whose values from its first one are no more than the window the default
    plan reads (21 for daily data), with `data` as field. skforecast fails
    on it inside the script.
    """
    err_msg = re.escape(
        f"Some series have, from their first to their last value, {_SERIES_WINDOW} "
        f"('item_2': 21), so it cannot be trained on them. Use shorter lags "
        f"and window features, or remove those series."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=_wide_starting_late(21), target=_ITEMS, steps=5
        )

    assert exc_info.value.code == "insufficient_data"
    assert exc_info.value.field == "data"
    assert exc_info.value.hint == (
        "Use lags and window features of at most 20 observations, or remove "
        "the short series."
    )


def test_forecast_runs_when_series_has_one_more_value_than_window():
    """
    Test that forecast() in prediction mode runs when the shortest series
    has one more value than the window (22 against 21), the boundary of
    skforecast's `len(y) <= window_size` failure.
    """
    result = ForecastingAssistant().forecast(
        data=_wide_starting_late(22), target=_ITEMS, steps=5
    )

    assert list(result.predictions.columns) == ["level", "pred"]
    assert result.predictions.shape == (15, 2)
    assert list(result.predictions["level"].unique()) == _ITEMS


def test_forecast_InvalidInputError_when_series_short_up_to_end_of_training():
    """
    Test that forecast() in evaluation mode checks the training partition
    (up to the end of training, 2012-04-24): item_2 has 15 values there,
    less than the window of 21, though 20 in the whole data.
    """
    err_msg = re.escape(
        f"Some series have, from their first to their last value up to the end of training "
        f"(2012-04-24), {_SERIES_WINDOW} ('item_2': 15), so it cannot be "
        f"trained on them. Use shorter lags and window features, or remove "
        f"those series."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=_wide_starting_late(20), target=_ITEMS, steps=5, test_size=5
        )

    assert exc_info.value.field == "data"


def test_forecast_InvalidInputError_when_series_has_no_values_up_to_end_of_training():
    """
    Test that forecast() in evaluation mode rejects a series whose only
    values are in the test partition (the last 5 days).
    """
    err_msg = re.escape(
        "Some series have no values up to the end of training (2012-04-24) "
        "('item_2'), so ForecasterRecursiveMultiSeries cannot be trained on "
        "them. Remove them from the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=_wide_starting_late(5), target=_ITEMS, steps=5, test_size=5
        )

    assert exc_info.value.code == "insufficient_data"
    assert exc_info.value.field == "data"
    assert exc_info.value.hint == "Remove the series without values from the data."


def test_forecast_InvalidInputError_when_long_series_has_no_values():
    """
    Test that forecast() rejects long-format data where a series has every
    value missing.
    """
    data = df_items_sales_long.copy()
    data.loc[data["series"] == "item_2", "value"] = np.nan

    err_msg = re.escape(
        "Some series have no values ('item_2'), so "
        "ForecasterRecursiveMultiSeries cannot be trained on them. Remove "
        "them from the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=data, target="value", date_column="date",
            series_id_column="series", steps=5,
        )

    assert exc_info.value.field == "data"


def test_forecast_InvalidInputError_when_long_series_shorter_than_window():
    """
    Test that forecast() in prediction mode rejects a long-format series
    with 21 values (from 2012-04-09 to the end), the window of the plan.
    """
    data = df_items_sales_long[
        ~(
            (df_items_sales_long["series"] == "item_2")
            & (df_items_sales_long["date"] < "2012-04-09")
        )
    ]

    err_msg = re.escape(
        f"Some series have, from their first to their last value, {_SERIES_WINDOW} "
        f"('item_2': 21), so it cannot be trained on them. Use shorter lags "
        f"and window features, or remove those series."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(
            data=data, target="value", date_column="date",
            series_id_column="series", steps=5,
        )

    assert exc_info.value.field == "data"


def test_forecast_does_not_check_series_lengths_when_forecaster_is_not_multiseries():
    """
    Test that the series lengths are checked for ForecasterRecursiveMultiSeries
    only: ForecasterDirectMultiVariate with a series of 21 values gets past
    the check and fails in the script with the skforecast warning about the
    missing values it trains on.
    """
    err_msg = re.escape(
        "MissingValuesWarning: Some rows of the training matrix have missing "
        "values. 95 of 95 rows are dropped per step, with NaN predictors"
    )
    with pytest.raises(ForecastExecutionError, match=err_msg):
        ForecastingAssistant().forecast(
            data=_wide_starting_late(21), target=_ITEMS, steps=5,
            forecaster="ForecasterDirectMultiVariate",
        )


# =============================================================================
# Tests: received plan checked against the exogenous columns
# =============================================================================
@pytest.mark.parametrize("method", ["forecast", "forecast_code"])
def test_forecast_InvalidInputError_when_received_plan_clashes_with_exog_names(
    method,
):
    """
    Test that forecast() and forecast_code() check a plan built on clean data
    against the exogenous columns of the profile they receive: a column named
    'lag_1' clashes with the lags of the plan, as plan() would have found.
    """
    assistant = ForecastingAssistant()
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5, lags=[1, 2],
    )
    data = df_single.rename(columns={"promo": "lag_1"})
    profile = assistant.profile(data=data, target="sales", date_column="date")

    err_msg = re.escape(
        "Exogenous column(s) 'lag_1' have the name of a predictor that "
        "ForecasterRecursive creates (a lag or a window feature), so the "
        "script would fail with duplicated feature names. Rename them in the "
        "data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        getattr(assistant, method)(
            data=data, steps=5, test_size=5, profile=profile, plan=plan
        )

    assert exc_info.value.field == "data"


# =============================================================================
# Tests: plan received for data of another structure
# =============================================================================
_PLAN_OF_ANOTHER_STRUCTURE = [
    (
        {"data": df_single, "target": "sales", "date_column": "date"},
        "monthly",
        "The plan was built for data of frequency 'MS', and the data has "
        "frequency 'D'. Build the plan from the profile of these data with "
        "`plan()`.",
        "plan",
    ),
    (
        {
            "data": df_multi_wide,
            "target": ["series_a", "series_b"],
            "date_column": "date",
        },
        "daily",
        "Task type 'single_series' supports a single series only, but the "
        "input contains 2 series (['series_a', 'series_b']). Use a "
        "multi-series forecaster (e.g. 'ForecasterRecursiveMultiSeries') or "
        "provide a single series.",
        "forecaster",
    ),
    (
        {"data": df_no_exog, "target": "sales", "date_column": "date"},
        "daily",
        "The plan uses exogenous variables and the data has none. Build the "
        "plan from the profile of these data with `plan()`.",
        "plan",
    ),
    (
        {"data": df_range_index, "target": "sales"},
        "no_frequency",
        "The plan has calendar features, which need dates, and the data has "
        "no datetime index. Build the plan from the profile of these data "
        "with `plan()`.",
        "plan",
    ),
]


def _plan_for(kind):
    """
    Return the plan of the case: one built for monthly data (h2o), or a
    daily one of df_single (edited to frequency None and without exog for
    the case of data without frequency).
    """
    assistant = ForecastingAssistant()
    if kind == "monthly":
        return assistant.plan(assistant.profile(data=df_h2o, target="x"), steps=5)
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5,
    )
    if kind == "no_frequency":
        plan = plan.model_copy(update={"frequency": None, "use_exog": False})
    return plan


@pytest.mark.parametrize(
    "data_kwargs, plan_kind, message, field",
    _PLAN_OF_ANOTHER_STRUCTURE,
    ids=["frequency", "task_type", "exog", "calendar_features"],
)
def test_forecast_InvalidInputError_when_plan_built_for_other_data(
    data_kwargs, plan_kind, message, field
):
    """
    Test that forecast() raises InvalidInputError when the plan was built for
    data of another frequency, shape, exogenous variables or index type
    than the data received.
    """
    assistant = ForecastingAssistant()

    with pytest.raises(InvalidInputError, match=re.escape(message)) as exc_info:
        assistant.forecast(steps=5, plan=_plan_for(plan_kind), **data_kwargs)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == field


# =============================================================================
# Tests: data against a saved profile
# =============================================================================
_NOTE_192_204 = (
    "The data differ in their values from the profile passed (changed: "
    "series_lengths, span_index_length, n_total_observations, target_stats): "
    "the profile was computed again from these data."
)
_NOTE_204_204 = (
    "The data differ in their values from the profile passed (changed: "
    "target_stats): the profile was computed again from these data."
)


def test_forecast_output_when_data_equal_to_profile():
    """
    Test that forecast() with data equal to the saved profile keeps the
    profile unchanged: no note is added and its warnings are the saved ones.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")

    result = assistant.forecast(data=df_h2o, profile=profile, steps=3)

    assert result.profile.data_profile == profile.data_profile
    assert result.profile.data_profile.warnings == []
    assert result.profile.data_profile.n_total_observations == 204
    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy(),
        np.array([0.97755777, 1.07009966, 1.0921686]),
    )


def test_forecast_does_not_warn_again_when_data_equal_to_profile():
    """
    Test that forecast() does not show again the warnings of profiling data
    equal to the saved profile (a missing value inside the series): only the
    warnings of the script that fits the forecaster are shown.
    """
    assistant = ForecastingAssistant()
    with pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"):
        profile = assistant.profile(data=df_h2o_with_nan, target="x")

    # The forecaster itself warns about the missing value it drops.
    with pytest.warns(MissingValuesWarning) as record:
        result = assistant.forecast(data=df_h2o_with_nan, profile=profile, steps=3)

    messages = [str(warning.message) for warning in record]
    assert any(
        message.startswith(
            "Some rows of the training matrix have missing values. 37 of 168 "
            "rows are dropped: 1 with a NaN target and 36 with NaN predictors"
        )
        for message in messages
    )
    assert not any("Interleaved NaN/inf detected" in message for message in messages)
    assert result.profile.data_profile.warnings == profile.data_profile.warnings
    assert result.profile.data_profile.n_total_observations == 204


def test_forecast_output_when_data_have_more_rows_than_profile():
    """
    Test that forecast() with data that extend the saved profile (192 rows
    in the profile, 204 in the data) uses the new profile: the note is its
    last warning, `n_total_observations` is 204 and the predictions start
    after the last date of the data.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o.iloc[:192], target="x")

    result = assistant.forecast(data=df_h2o, profile=profile, steps=3)

    assert result.profile.data_profile.warnings == [_NOTE_192_204]
    assert result.profile.data_profile.n_total_observations == 204
    assert profile.data_profile.n_total_observations == 192
    assert profile.data_profile.warnings == []
    expected = pd.DataFrame(
        {"pred": [0.97755777, 1.07009966, 1.0921686]},
        index=pd.DatetimeIndex(
            ["2008-07-01", "2008-08-01", "2008-09-01"], freq="MS"
        ),
    )
    pd.testing.assert_frame_equal(
        result.predictions, expected, check_freq=False
    )


def test_forecast_output_when_data_equal_to_profile_with_columns_reordered():
    """
    Test that forecast() keeps the saved profile when the data only have
    their exogenous columns in another order: the order is neither a
    difference of structure nor of values.
    """
    data = df_h2o.assign(a=np.arange(len(df_h2o), dtype=float), b=1.0)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=data[["x", "a", "b"]], target="x")

    result = assistant.forecast(
        data=data[["x", "b", "a"]], profile=profile, steps=3, test_size=3
    )

    assert result.profile.data_profile == profile.data_profile


def test_forecast_output_when_data_equal_to_profile_with_nan_statistics():
    """
    Test that forecast() keeps the saved profile of data whose statistics
    are NaN (the standard deviation of a target with an infinite value):
    the profile is not built again, so profiling does not warn a second
    time, and only the script warns.
    """
    assistant = ForecastingAssistant()
    with (
        pytest.warns(RuntimeWarning, match="invalid value encountered in subtract"),
        pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"),
    ):
        profile = assistant.profile(data=_H2O_WITH_INFINITE, target="x")
    plan = assistant.plan(profile, steps=3, forecaster="ForecasterEquivalentDate")

    with pytest.warns(RuntimeWarning, match="invalid value encountered in subtract"):
        result = assistant.forecast(
            data=_H2O_WITH_INFINITE, profile=profile, plan=plan
        )

    assert result.profile.data_profile == profile.data_profile


def test_forecast_output_when_refreshed_profile_meets_same_data_again():
    """
    Test that forecast() given the profile it refreshed and the same data
    keeps that profile: the note of the first refresh is not taken for a
    difference, so it is not added a second time.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o.iloc[:192], target="x")
    first = assistant.forecast(data=df_h2o, profile=profile, steps=3)

    result = assistant.forecast(data=df_h2o, profile=first.profile, steps=3)

    assert result.profile.data_profile.warnings == [_NOTE_192_204]
    assert result.profile == first.profile
    pd.testing.assert_frame_equal(result.predictions, first.predictions)


def test_forecast_output_when_data_have_more_rows_than_profile_in_evaluation_mode():
    """
    Test that forecast() with `test_size` and data that extend the saved
    profile evaluates on the last rows of the new data (April to June 2008),
    not on those of the profile (2007).
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o.iloc[:192], target="x")

    result = assistant.forecast(
        data=df_h2o, profile=profile, steps=3, test_size=3
    )

    assert result.profile.data_profile.warnings == [_NOTE_192_204]
    assert result.profile.data_profile.n_total_observations == 204
    assert list(result.predictions.index.strftime("%Y-%m-%d")) == [
        "2008-04-01",
        "2008-05-01",
        "2008-06-01",
    ]
    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy(),
        np.array([0.6252326, 0.75429064, 0.85657171]),
    )
    np.testing.assert_almost_equal(
        result.metrics["mean_absolute_error"].iloc[0], 0.11968448815913664
    )


def test_forecast_output_when_data_have_a_changed_value():
    """
    Test that forecast() with data of the same length as the saved profile
    but with one value changed uses the new profile and adds the note.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")

    result = assistant.forecast(
        data=df_h2o_changed_value, profile=profile, steps=3
    )

    assert result.profile.data_profile.warnings == [_NOTE_204_204]
    assert result.profile.data_profile.n_total_observations == 204
    assert (
        result.profile.data_profile.target_stats
        != profile.data_profile.target_stats
    )
    np.testing.assert_array_almost_equal(
        result.predictions["pred"].to_numpy(),
        np.array([0.89718816, 0.99928717, 1.11112147]),
    )


def test_forecast_warns_again_when_data_differ_from_profile():
    """
    Test that forecast() shows the warnings of profiling data that differ
    from the saved profile (a missing value inside the series), once the new
    profile is used, and keeps the note as the last warning of the profile.
    """
    assistant = ForecastingAssistant()
    with pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf detected"):
        profile = assistant.profile(data=df_h2o_with_nan, target="x")
    data = df_h2o_with_nan.copy()
    data.iloc[100, 0] = 5.0

    with pytest.warns(MissingValuesWarning) as record:
        result = assistant.forecast(data=data, profile=profile, steps=3)

    messages = [str(warning.message) for warning in record]
    assert (
        sum("Interleaved NaN/inf detected" in message for message in messages) == 1
    )
    assert result.profile.data_profile.warnings[-1] == _NOTE_204_204


_PROFILE_OF_ANOTHER_STRUCTURE = [
    (
        df_h2o_daily,
        "(frequency: 'MS' != 'D')",
    ),
]


@pytest.mark.parametrize(
    "data, differences",
    _PROFILE_OF_ANOTHER_STRUCTURE,
    ids=["frequency"],
)
def test_forecast_InvalidInputError_when_data_have_other_structure_than_profile(
    data, differences
):
    """
    Test that forecast() raises InvalidInputError with the field 'profile'
    when the data have another frequency than the saved
    profile (monthly h2o without exog).
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")

    err_msg = re.escape(
        f"The data do not have the structure of the profile passed {differences}: "
        f"profile these data and build the plan from that profile."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(data=data, profile=profile, steps=3)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "profile"


def test_forecast_InvalidInputError_when_data_lack_exog_column_of_profile():
    """
    Test that forecast() raises InvalidInputError with the field 'profile'
    when the data lack an exogenous column of the saved profile.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o_with_exog, target="x")

    err_msg = re.escape(
        "The data do not have the structure of the profile passed "
        "(exog_columns: ['z'] != []): profile these data and build the plan "
        "from that profile."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast(data=df_h2o, profile=profile, steps=3)

    assert exc_info.value.field == "profile"


_NOTE_UNUSED = (
    "Columns of the data that the profile passed does not name are not used: "
    "{columns}. Profile the data again to use them."
)


def test_forecast_output_when_data_have_column_the_profile_does_not_name():
    """
    Test that forecast() ignores a column of the data that the saved profile
    does not name: same predictions as without it, the profile keeps its
    exogenous columns and a note names the column, once, also when the
    profile of the result is passed again.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    expected = assistant.forecast(data=df_h2o, profile=profile, steps=3)

    result = assistant.forecast(data=df_h2o_with_exog, profile=profile, steps=3)
    again = assistant.forecast(
        data=df_h2o_with_exog, profile=result.profile, steps=3
    )

    note = _NOTE_UNUSED.format(columns="['z']")
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.code == expected.code
    assert result.profile.data_profile.exog_columns == []
    assert result.profile.data_profile.warnings == [note]
    assert again.profile.data_profile.warnings == [note]


def test_forecast_output_when_wide_data_have_new_column_than_profile():
    """
    Test that forecast() of wide multi-series data with a column the saved
    profile does not name predicts the series of the profile and notes the
    column.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data        = df_multi_wide,
        target      = ["series_a", "series_b"],
        date_column = "date",
    )

    result = assistant.forecast(
        data    = df_multi_wide.assign(series_c=1.0),
        profile = profile,
        steps   = 3,
    )

    assert sorted(set(result.predictions["level"])) == ["series_a", "series_b"]
    assert result.profile.data_profile.warnings == [
        _NOTE_UNUSED.format(columns="['series_c']")
    ]


def test_forecast_output_when_wide_data_have_new_column_than_multivariate_profile():
    """
    Test that forecast() of ForecasterDirectMultiVariate with a saved
    profile and data with a column the profile does not name gives the
    predictions of the data without it: the script fits the series of the
    profile only, not the new column as one more series.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data        = df_multi_wide,
        target      = ["series_a", "series_b"],
        date_column = "date",
    )
    plan = assistant.plan(
        profile    = profile,
        steps      = 3,
        forecaster = "ForecasterDirectMultiVariate",
    )
    expected = assistant.forecast(data=df_multi_wide, profile=profile, plan=plan)

    result = assistant.forecast(
        data    = df_multi_wide.assign(series_c=np.arange(len(df_multi_wide)) % 5),
        profile = profile,
        plan    = plan,
    )

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.profile.data_profile.unused_columns == ["series_c"]
    assert "forecaster.fit(series=data[series_cols])" in result.code


_NOTE_LEFT_OUT = (
    "Columns of the data that the profile leaves out are not used: ['weekday']."
)


def test_forecast_output_when_profile_built_with_exog_columns():
    """
    Test that forecast() with a profile built with `exog_columns` and the
    data it was built from gives the predictions of the data without the
    column left out, with the note of the profile only once.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data         = df_categorical_exog,
        target       = "sales",
        date_column  = "date",
        exog_columns = ["promo"],
    )
    expected = assistant.forecast(
        data        = df_single,
        target      = "sales",
        date_column = "date",
        steps       = 3,
        test_size   = 3,
    )

    result = assistant.forecast(
        data      = df_categorical_exog,
        profile   = profile,
        steps     = 3,
        test_size = 3,
    )

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.profile.data_profile.exog_columns == ["promo"]
    assert result.profile.data_profile.unused_columns == ["weekday"]
    assert result.profile.data_profile.warnings == [_NOTE_LEFT_OUT]


def test_forecast_output_when_plan_of_exog_columns_given_without_its_profile():
    """
    Test that a plan built from a profile with `exog_columns` records them,
    and that forecast() given the plan without its profile profiles the data
    with those columns: same script and predictions as with the profile,
    instead of using the column left out.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data         = df_categorical_exog,
        target       = "sales",
        date_column  = "date",
        exog_columns = ["promo"],
    )
    plan = assistant.plan(profile, steps=3)
    default_plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=3,
    )
    expected = assistant.forecast(
        data=df_categorical_exog, profile=profile, plan=plan, test_size=3
    )

    result = assistant.forecast(
        data        = df_categorical_exog,
        target      = "sales",
        date_column = "date",
        plan        = plan,
        test_size   = 3,
    )

    assert plan.exog_columns == ["promo"]
    assert default_plan.exog_columns is None
    assert type(plan).model_validate_json(plan.model_dump_json()) == plan
    assert result.code == expected.code
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.profile.data_profile.exog_columns == ["promo"]
    assert result.profile.data_profile.unused_columns == ["weekday"]


def test_forecast_output_when_profile_built_with_exog_columns_and_values_differ():
    """
    Test that forecast() with a profile built with `exog_columns` and data
    whose values differ profiles the data again without the column left
    out, and keeps the note that names it.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data         = df_categorical_exog,
        target       = "sales",
        date_column  = "date",
        exog_columns = ["promo"],
    )
    changed = df_categorical_exog.copy()
    changed.loc[0, "sales"] = 50.0

    result = assistant.forecast(
        data      = changed,
        profile   = profile,
        steps     = 3,
        test_size = 3,
    )

    assert result.profile.data_profile.exog_columns == ["promo"]
    assert result.profile.data_profile.unused_columns == ["weekday"]
    assert result.profile.data_profile.warnings == [
        _NOTE_LEFT_OUT,
        "The data differ in their values from the profile passed (changed: "
        "target_stats): the profile was computed again from these data.",
    ]


def test_forecast_output_when_data_lack_column_the_profile_left_out():
    """
    Test that forecast() with a profile built with `exog_columns` and data
    without the column it left out runs, with no column left out and no
    note naming that column.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data         = df_categorical_exog,
        target       = "sales",
        date_column  = "date",
        exog_columns = ["promo"],
    )

    result = assistant.forecast(
        data      = df_single,
        profile   = profile,
        steps     = 3,
        test_size = 3,
    )

    assert result.profile.data_profile.exog_columns == ["promo"]
    assert result.profile.data_profile.unused_columns == []
    assert result.profile.data_profile.warnings == []


@pytest.mark.parametrize(
    "data, series, forecaster",
    [
        (df_multi_long_one_series, ["store_a"], "ForecasterRecursive"),
        (
            df_multi_long_three_series,
            ["store_a", "store_b", "store_c"],
            "ForecasterRecursiveMultiSeries",
        ),
    ],
    ids=["series_removed", "series_added"],
)
def test_forecast_output_when_series_differ_from_profile(data, series, forecaster):
    """
    Test that forecast() of long format data with fewer or more series than
    the saved profile (a product that disappears or appears) profiles the
    data again, with a note, and forecasts the series of the data.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data             = df_multi_long,
        target           = "value",
        date_column      = "date",
        series_id_column = "series_id",
    )

    result = assistant.forecast(data=data, profile=profile, steps=3)

    data_profile = result.profile.data_profile
    assert list(data_profile.series_lengths) == series
    assert result.plan.forecaster == forecaster
    assert data_profile.warnings[-1] == (
        "The data differ in their values from the profile passed (changed: "
        "n_series, series_lengths, n_total_observations, target_stats): the "
        "profile was computed again from these data."
    )


def test_forecast_output_no_note_when_index_lost_its_freq_attribute():
    """
    Test that forecast() of the profiled data with an index that lost its
    `freq` attribute (after a filter, for example) adds no note to the
    profile, and
    predicts the same.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    expected = assistant.forecast(data=df_h2o, profile=profile, steps=3)
    data = df_h2o.copy()
    data.index = pd.DatetimeIndex(data.index.to_numpy(), name="fecha")

    result = assistant.forecast(data=data, profile=profile, steps=3)

    assert data.index.freq is None
    assert result.profile.data_profile.warnings == []
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)


def test_forecast_output_when_data_have_another_stamp_of_the_same_period():
    """
    Test that forecast() runs a profile and a plan of monthly data stamped
    on the first day of the month ('MS') on the same data stamped on the
    last ('ME'): same predicted values, and the profile is computed again
    with a note.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(profile, steps=3)
    expected = assistant.forecast(data=df_h2o, profile=profile, plan=plan)
    month_end = df_h2o.copy()
    month_end.index = (month_end.index + pd.offsets.MonthEnd(0)).rename("fecha")

    result = assistant.forecast(data=month_end, profile=profile, plan=plan)

    np.testing.assert_array_equal(
        result.predictions.to_numpy(), expected.predictions.to_numpy()
    )
    assert result.profile.data_profile.frequency == "ME"
    assert result.profile.data_profile.warnings[-1] == (
        "The data differ in their values from the profile passed (changed: "
        "series_lengths, frequency, start_date): the profile was computed "
        "again from these data."
    )


def test_forecast_output_when_metric_given_in_evaluation_mode():
    """
    Test that forecast() builds its plan with `metric` and evaluates only
    the metrics chosen, and rejects a `metric` that differs from a given
    plan.
    """
    assistant = ForecastingAssistant()
    inputs = {"data": df_no_exog, "target": "sales", "date_column": "date"}

    result = assistant.forecast(
        **inputs, steps=5, test_size=5, metric=["median_absolute_error"]
    )

    assert result.plan.metric == "median_absolute_error"
    assert result.plan.overridden_fields == ["metric"]
    assert list(result.metrics.columns) == ["median_absolute_error"]
    with pytest.raises(InvalidInputError, match=re.escape("['metric']")):
        assistant.forecast(
            **inputs, test_size=5, plan=result.plan.model_copy(
                update={"end_train": None}
            ),
            metric="mean_absolute_error",
        )


def test_forecast_output_when_use_exog_false():
    """
    Test that forecast() with `use_exog=False` forecasts data with
    exogenous columns without `exog`, and rejects it against a plan that
    uses them.
    """
    assistant = ForecastingAssistant()
    inputs = {"data": df_single, "target": "sales", "date_column": "date"}

    result = assistant.forecast(**inputs, steps=5, use_exog=False)

    assert result.plan.use_exog is False
    assert len(result.predictions) == 5
    with pytest.raises(InvalidInputError, match=re.escape("['use_exog']")):
        assistant.forecast(
            **inputs, plan=assistant.plan(result.profile, steps=5), use_exog=False
        )


@pytest.mark.parametrize("test_size", [5, 0.05, "2023-04-06"], ids=lambda x: f"{x!r}")
def test_forecast_output_when_long_series_start_on_different_dates(test_size):
    """
    Test that forecast() of long data whose series start on different dates
    (store_b 60 days later) counts the test set back from the last date:
    `end_train` is 2023-04-05, inside the data, where it was counted from
    the latest first date and fell after the data.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data             = df_multi_long_staggered,
        target           = "value",
        date_column      = "date",
        series_id_column = "series_id",
    )

    result = assistant.forecast(
        data      = df_multi_long_staggered,
        profile   = profile,
        steps     = 5,
        test_size = test_size,
    )

    assert result.plan.end_train == "2023-04-05"
    assert result.predictions.index.min() == pd.Timestamp("2023-04-06")


def test_forecast_output_when_csv_has_semicolon_and_decimal_comma(tmp_path):
    """
    Test that forecast() on a CSV with ';' and a decimal comma predicts the
    same values as on the same data written with commas, and returns a
    script that reads the file with `sep=';', decimal=','`.
    """
    path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
    comma_path = tmp_path / "us.csv"
    df_dialect.to_csv(comma_path, index=False)
    assistant = ForecastingAssistant()

    result = assistant.forecast(
        data=path, target="y", steps=3, estimator="Ridge", test_size=3
    )
    expected = assistant.forecast(
        data=comma_path, target="y", steps=3, estimator="Ridge", test_size=3
    )

    assert f"data = pd.read_csv({path!r}, sep=';', decimal=',')\n" in result.code
    assert f"data = pd.read_csv({str(comma_path)!r})\n" in expected.code
    assert result.profile.data_profile.csv_sep == ";"
    assert result.profile.data_profile.csv_decimal == ","
    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.predictions.index.min() == pd.Timestamp("2023-02-27")


# =============================================================================
# Tests: dates written day first
# =============================================================================
def test_forecast_output_when_profile_built_with_dayfirst_on_ambiguous_monthly_csv(
    tmp_path,
):
    """
    Test that forecast() with a profile built with `dayfirst=True` on a CSV
    whose dates all read in both orders (the first of every month) predicts
    the months after the last one (January to March 2022, not days of
    January), and returns a script that reads the dates with
    `format='%d/%m/%Y'`.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="y", dayfirst=True)

    result = assistant.forecast(data=csv_path, profile=profile, steps=3)

    expected = pd.DataFrame(
        {"pred": [2.266952923672391, 2.117850996070447, 2.8283510902589377]},
        index=pd.date_range("2022-01-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    assert profile.data_profile.date_format == "%d/%m/%Y"
    assert result.profile.data_profile.date_format == "%d/%m/%Y"
    assert result.profile.data_profile.data_path == str(csv_path)
    assert f"data = pd.read_csv({str(csv_path)!r})\n" in result.code
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        in result.code
    )


@pytest.mark.parametrize(
    "rows", [48, 47], ids=["same data", "one row less (profiled again)"]
)
def test_forecast_output_when_dataframe_of_ambiguous_text_dates_and_saved_profile(
    tmp_path, rows
):
    """
    Test that a DataFrame read with `pd.read_csv` from such a file, with its
    dates still text, is read in the order of the profile built with
    `dayfirst=True` from the whole file, also when its values differ and it
    is profiled again: the predictions are those of the file of the same
    rows, and the script reads the frame with the format of the profile.
    """
    saved_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(saved_path, index=False)
    path = tmp_path / f"monthly_{rows}.csv"
    df_dialect_monthly.iloc[:rows].to_csv(path, index=False)
    assistant = ForecastingAssistant()
    saved = assistant.profile(data=saved_path, target="y", dayfirst=True)
    own = assistant.profile(data=path, target="y", dayfirst=True)

    result = assistant.forecast(data=pd.read_csv(path), profile=saved, steps=3)
    expected = assistant.forecast(data=path, profile=own, steps=3)

    pd.testing.assert_frame_equal(result.predictions, expected.predictions)
    assert result.profile.data_profile.date_format == "%d/%m/%Y"
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        in result.code
    )


def test_forecast_output_when_ambiguous_monthly_csv_without_dayfirst(tmp_path):
    """
    Test that forecast() on a CSV whose dates all read in both orders (the
    first of every month, written day first) and that has no profile reads
    them in the only order in which they are regular, day first: it
    predicts the same months as with a profile built with `dayfirst=True`,
    the script reads them with `format='%d/%m/%Y'`, and the profile it
    returns carries the note that says the order was told from the
    regularity.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)

    result = ForecastingAssistant().forecast(data=csv_path, target="y", steps=3)

    expected = pd.DataFrame(
        {"pred": [2.266952923672391, 2.117850996070447, 2.8283510902589377]},
        index=pd.date_range("2022-01-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    dp = result.profile.data_profile
    assert dp.date_format == "%d/%m/%Y"
    assert dp.warnings[0].startswith(
        "The dates of column 'date' read both day first and month first (no "
        "day is after the 12th): they were read day first, the only order in "
        "which they have a regular frequency ('MS')"
    )
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        in result.code
    )


def test_forecast_InvalidInputError_when_ambiguous_csv_regular_in_both_orders(
    tmp_path,
):
    """
    Test that forecast() on a CSV whose dates all read in both orders and are
    regular in both (three months: monthly day first, daily month first)
    raises, with the code 'data_unreadable' and the field 'data', instead of
    guessing the order: it needs a profile built with `dayfirst`.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.head(3).to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' read both day first and month first: no "
        "day is after the 12th, so '01/02/2018' may be '2018-02-01' or "
        "'2018-01-02', and both readings have a regular frequency ('MS' day "
        "first and 'D' month first), so the order is not guessed."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(data=csv_path, target="y", steps=3)

    assert exc_info.value.code == "data_unreadable"
    assert exc_info.value.field == "data"


@pytest.mark.parametrize(
    "exog_source", ["datetime index", "iso csv"], ids=lambda dt: dt
)
def test_forecast_output_when_exog_dates_in_iso_and_data_day_first(
    tmp_path, exog_source
):
    """
    Test that the future values of data written day first can have their
    dates in ISO 8601, as `to_csv()` of a frame indexed by its dates writes
    them: given as that frame, or as the path of that file, they predict the
    same months as the same values written day first, and the script reads
    the future values without a format, the one of the data being only
    theirs.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly_exog.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="y", dayfirst=True)
    exog = df_dialect_monthly_exog_future.assign(
        date=pd.to_datetime(df_dialect_monthly_exog_future["date"], dayfirst=True)
    ).set_index("date")
    if exog_source == "iso csv":
        exog.to_csv(tmp_path / "exog_future.csv")
        exog = tmp_path / "exog_future.csv"

    result = assistant.forecast(
        data    = csv_path,
        profile = profile,
        steps   = 3,
        exog    = exog,
    )

    expected = pd.DataFrame(
        {"pred": [2.266116491307465, 2.1181644732103, 2.8276735764988548]},
        index=pd.date_range("2022-01-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        in result.code
    )
    assert "exog_future['date'] = pd.to_datetime(exog_future['date'])\n" in (
        result.code
    )


def test_forecast_output_when_wide_exog_has_text_dates_day_first_and_profile_dayfirst(
    tmp_path,
):
    """
    Test that forecast() of wide-format data with a profile built with
    `dayfirst=True` reads a DataFrame `exog` whose date column is text
    written day first ('01/01/2022', '01/02/2022', '01/03/2022', which pandas
    reads month first as three days of January) with the format of the
    data: it predicts the three months after the last one, and the script
    reads the dates of the data and of the future values with the format.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly_exog.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="y", dayfirst=True)

    result = assistant.forecast(
        data    = csv_path,
        profile = profile,
        steps   = 3,
        exog    = df_dialect_monthly_exog_future,
    )

    expected = pd.DataFrame(
        {"pred": [2.266116491307465, 2.1181644732103, 2.8276735764988548]},
        index=pd.date_range("2022-01-01", periods=3, freq="MS"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    assert result.metrics is None
    assert result.code.count("format='%d/%m/%Y'") == 2
    assert (
        "exog_future['date'] = pd.to_datetime(exog_future['date'], "
        "format='%d/%m/%Y')\n"
    ) in result.code


@pytest.mark.parametrize(
    "exog",
    [df_day_first_exog, df_day_first_exog.set_index("date")],
    ids=["dates in a column", "dates in the index"],
)
def test_forecast_output_when_data_and_exog_are_text_dates_day_first(exog):
    """
    Test that forecast() of a DataFrame with text dates written day first
    and a short horizon that reads both ways ('01/02/2021' to '07/02/2021'),
    in a column of `exog` or in its index, predicts the seven days after the
    last date (2021-01-31), the dates of the data and of `exog` both read
    day first in the returned script.
    """
    result = ForecastingAssistant().forecast(
        data        = df_day_first,
        target      = "y",
        date_column = "date",
        steps       = 7,
        exog        = exog,
    )

    expected = pd.DataFrame(
        {
            "pred": [
                17.757746408435324, 17.997458443344815, 18.007362026504243,
                17.80723891613638, 17.430903079968857, 16.9653885887927,
                16.427784848251246,
            ]
        },
        index=pd.date_range("2021-02-01", periods=7, freq="D"),
    )
    pd.testing.assert_frame_equal(result.predictions, expected)
    assert result.profile.data_profile.date_format == "%d/%m/%Y"
    assert result.profile.data_profile.data_path == "data.csv"
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        in result.code
    )
    assert (
        "exog_future['date'] = pd.to_datetime(exog_future['date'], "
        "format='%d/%m/%Y')\n"
    ) in result.code


def test_forecast_InvalidInputError_when_target_list_and_multiindex():
    """
    Test that forecast() without a profile, of data indexed by a
    `(series_id, date)` MultiIndex with a list of targets, raises with the
    field 'target' before the first level fills `series_id_column`.
    """
    data = df_items_sales_long.set_index(["series", "date"])
    err_msg = re.escape(
        "`target` is a list of columns (['value']), but `data` is indexed by "
        "a MultiIndex (levels ['series', 'date']), which is long format: the "
        "series are stacked in rows, told apart by the first level. Pass "
        "`target` as the name of the column of values, not as a list."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast(data=data, target=["value"], steps=3)

    assert exc_info.value.field == "target"


def test_forecast_output_when_stats_interval_80_is_narrower_than_95():
    """
    Test that the interval [0.1, 0.9] of ForecasterStats is the 80 % one,
    narrower than the 95 % one. Before skforecast 0.27, `predict_interval`
    ignored `interval` and always returned the 95 % interval (skforecast
    #1416), so both had the same width. The intervals of the ARIMA model are
    Gaussian: each 80 % width is the 95 % width times z(0.9) / z(0.975).
    """
    assistant = ForecastingAssistant()
    widths = {}
    for interval in ([0.1, 0.9], [0.025, 0.975]):
        result = assistant.forecast(
            data       = df_h2o,
            target     = "x",
            steps      = 12,
            forecaster = "ForecasterStats",
            interval   = interval,
        )
        predictions = result.predictions
        widths[interval[0]] = (
            predictions["upper_bound"] - predictions["lower_bound"]
        ).to_numpy()

    assert np.all(widths[0.1] < widths[0.025])
    np.testing.assert_allclose(
        widths[0.1], widths[0.025] * 1.2815516 / 1.9599640, rtol=1e-4
    )


def test_forecast_output_when_arima_order_given():
    """
    Test that forecast() with only `order` fits the model asked for: the
    predictions are those of `Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0))`
    fitted by hand on the same training data (values taken from
    skforecast), not those of the automatic selection, which skforecast
    0.28 used to run in its place; and that the script it ran writes it.
    """
    assistant = ForecastingAssistant()

    given = assistant.forecast(
        data=df_h2o, target="x", steps=6, test_size=6,
        forecaster="ForecasterStats", estimator_kwargs={"order": [1, 0, 0]},
    )
    auto = assistant.forecast(
        data=df_h2o, target="x", steps=6, test_size=6,
        forecaster="ForecasterStats",
    )

    assert given.plan.estimator_kwargs == {"order": [1, 0, 0]}
    assert (
        "    estimator = Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0), m=12),\n"
        in given.code
    )
    np.testing.assert_allclose(
        given.predictions["pred"].to_numpy(),
        np.array([1.083051, 1.010886, 0.95521, 0.912255, 0.879115, 0.853547]),
        rtol=1e-5,
    )
    # The automatic selection comes from an ARIMA fit that differs between
    # platforms.
    np.testing.assert_allclose(
        auto.predictions["pred"].to_numpy(),
        np.array([1.205713, 0.644377, 0.718869, 0.638704, 0.776749, 0.853093]),
        rtol=5e-4,
    )


def test_forecast_output_when_arima_order_and_seasonal_order_given():
    """
    Test that forecast() fits the seasonal model given, `order` (2, 1, 1)
    and `seasonal_order` (1, 0, 0) with `m=12`, as skforecast does when it
    is built by hand on the same training data.
    """
    assistant = ForecastingAssistant()

    result = assistant.forecast(
        data=df_h2o, target="x", steps=6, test_size=6,
        forecaster="ForecasterStats",
        estimator_kwargs={"order": [2, 1, 1], "seasonal_order": [1, 0, 0]},
    )

    np.testing.assert_allclose(
        result.predictions["pred"].to_numpy(),
        np.array([1.251684, 0.657947, 0.749615, 0.611616, 0.780517, 0.865596]),
        rtol=1e-5,
    )


def test_forecast_InvalidInputError_when_arima_non_seasonal_order_with_period_in_plan():
    """
    Test that forecast() rejects, before running the script, a plan edited
    by hand to `seasonal_order=(0, 0, 0)` without `order` on monthly data
    (which the plan model cannot tell without the frequency), with the
    error that says what to pass and not a `ForecastExecutionError` with
    the one of skforecast.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(profile, steps=6, forecaster="ForecasterStats")
    plan = plan.model_copy(update={"estimator_kwargs": {"seasonal_order": [0, 0, 0]}})
    err_msg = re.escape(
        "`estimator_kwargs` gives `seasonal_order`=(0, 0, 0) without `order`, "
        "which asks for an automatic non-seasonal model, but the seasonal "
        "period is m=12. Add `m=1` to select a non-seasonal model "
        "automatically, or leave out `seasonal_order` to select the seasonal "
        "one."
    )

    with pytest.raises(InvalidInputError, match=err_msg):
        assistant.forecast(data=df_h2o, target="x", profile=profile, plan=plan)
