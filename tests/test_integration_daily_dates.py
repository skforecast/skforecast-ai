# Integration test dates of daily data written without time

import re

import numpy as np
import pandas as pd
import pytest

from skforecast_ai import ForecastingAssistant
from skforecast_ai._future_exog import validate_future_exog
from skforecast_ai._last_window import validate_infinite_target
from skforecast_ai.exceptions import InvalidInputError
from skforecast_ai.schemas import SeriesLengthInfo

from tests.fixtures_assistant import df_categorical_exog
from tests.fixtures_llm import df_multi_long_exog

# Data finer than a day write their dates with the time also at midnight
# (`DataProfile.dates_have_time`); these tests pin that the dates of daily
# data, also in a time zone and across a daylight saving time change, are
# still written as the date alone, in every value and message.


@pytest.mark.parametrize(
    "time_zone", [None, "Europe/Madrid"], ids=["naive", "time_zone"]
)
def test_integration_daily_dates_values_without_time(time_zone):
    """
    Test that the values that hold dates of daily data, with or without a
    time zone, are the date alone: `start_date`, the first and last dates
    of the series, the start of the span, and the default
    `initial_train_size` in `cv_config`, the explanation and the script.
    """
    data = df_categorical_exog.assign(
        date=df_categorical_exog["date"].dt.tz_localize(time_zone)
    )
    assistant = ForecastingAssistant()
    profile = assistant.profile(data, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=7, estimator="Ridge")
    cv = assistant.create_cv(profile, plan)
    data_profile = profile.data_profile

    assert data_profile.time_zone == time_zone
    assert data_profile.dates_have_time is False
    assert data_profile.start_date == "2023-01-01"
    assert data_profile.span_start_date == "2023-01-01"
    assert data_profile.series_lengths == {
        "sales": SeriesLengthInfo(start="2023-01-01", end="2023-04-10", length=100)
    }
    assert cv.cv_config["initial_train_size"] == "2023-03-11"
    assert cv.explanation.startswith(
        "Initial training up to 2023-03-11, trained once (no refit), 7-step "
        "horizon, 5 folds (the last one has only 2 steps)."
    )
    assert "    initial_train_size = '2023-03-11'," in cv.code


def test_integration_daily_dates_messages_without_time():
    """
    Test that the messages that name dates of daily data write the date
    alone: the note of a series ending early, the infinite values of the
    target and the dates missing from the future exogenous variables.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(df_categorical_exog, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=7, estimator="Ridge")
    long_profile = assistant.profile(
        df_multi_long_exog,
        target           = "sales",
        date_column      = "date",
        series_id_column = "store",
    )
    data = df_categorical_exog.copy()
    data.loc[[0, 30], "sales"] = np.inf
    future_dates = pd.date_range("2023-04-12", periods=6, freq="D")
    exog = pd.DataFrame(
        {"promo": 0.0, "weekday": future_dates.day_name()}, index=future_dates
    )

    assert long_profile.data_profile.warnings == [
        "Series ending early: 1 series ends before the last date with a value "
        "(2023-03-31): 'store_c' (2023-03-25). ForecasterRecursiveMultiSeries "
        "does not predict them, and ForecasterFoundation predicts each one "
        "after its own last row, rows without a value included."
    ]
    err_msg = re.escape(
        "The target has infinite values (2 value(s), such as '2023-01-01', "
        "'2023-01-31'). ForecasterRecursive cannot be trained on them: replace "
        "them."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_infinite_target(data, profile.data_profile, plan, True)
    err_msg = re.escape(
        "`exog` has no row for 1 of the 7 dates to forecast, such as "
        "2023-04-11. It must hold the dates from 2023-04-11 to 2023-04-17 at "
        "frequency 'D'."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_future_exog(exog, df_categorical_exog, profile.data_profile, plan)
