# Unit test describe_predictions_not_in_data execution/prediction_dates

import pytest

from skforecast_ai.execution.prediction_dates import (
    describe_predictions_not_in_data,
)

# Fixtures
from .fixtures_prediction_dates import (
    predictions_in_data,
    predictions_shifted,
    predictions_shifted_multi,
    predictions_shifted_naive,
    predictions_shifted_one,
    predictions_shifted_utc,
    predictions_without_step,
    predictions_without_value,
)

TIME_ZONE_REMEDY = (
    "With dates in a time zone (Europe/Madrid), this usually happens when a "
    "test fold crosses a daylight saving time change. If the dates follow "
    "the local calendar (the same local time at every date), pass them "
    "without the time zone (`.dt.tz_localize(None)` in pandas) to evaluate "
    "those predictions."
)


def test_describe_predictions_not_in_data_counts_them_with_the_remedy():
    """
    Test that the predictions dated at times that are not in the data are
    counted, with the first of their dates, that the metrics leave them
    out, and the cause and the remedy for dates in a time zone.
    """
    result = describe_predictions_not_in_data(predictions_shifted)

    assert result == (
        "3 predictions are dated at a time that is not in the data, the "
        "first at 2025-03-31 02:00:00+02:00: they have no observed value, so "
        f"the metrics leave them out. {TIME_ZONE_REMEDY}"
    )


def test_describe_predictions_not_in_data_singular_with_one_prediction():
    """
    Test that a single prediction is described in the singular.
    """
    result = describe_predictions_not_in_data(predictions_shifted_one)

    assert result == (
        "1 prediction is dated at a time that is not in the data, the first "
        "at 2025-04-02 02:00:00+02:00: it has no observed value, so the "
        f"metrics leave it out. {TIME_ZONE_REMEDY}"
    )


def test_describe_predictions_not_in_data_counts_all_series_together():
    """
    Test that with several series (a `level` column) the count is that of
    all the series, and the text says so.
    """
    result = describe_predictions_not_in_data(predictions_shifted_multi)

    assert result == (
        "6 predictions are dated at a time that is not in the data (all "
        "series together), the first at 2025-03-31 02:00:00+02:00: they have "
        f"no observed value, so the metrics leave them out. {TIME_ZONE_REMEDY}"
    )


@pytest.mark.parametrize(
    "predictions, first",
    [
        (predictions_shifted_naive, "2025-03-31 02:00:00"),
        (predictions_shifted_utc, "2025-03-31 00:00:00+00:00"),
    ],
    ids=["no time zone", "UTC"],
)
def test_describe_predictions_not_in_data_frequency_without_local_time_zone(
    predictions, first
):
    """
    Test that without a time zone, or in UTC, where there is no daylight
    saving time change, the text names the frequency of the data instead of
    the remedy of the time zone.
    """
    result = describe_predictions_not_in_data(predictions)

    assert result == (
        "3 predictions are dated at a time that is not in the data, the "
        f"first at {first}: they have no observed value, so the metrics "
        "leave them out. skforecast generates the dates of the predictions "
        "from the frequency of the data, which does not give those dates."
    )


@pytest.mark.parametrize(
    "predictions",
    [None, predictions_without_step, predictions_in_data, predictions_without_value],
    ids=[
        "no predictions",
        "no step column",
        "every date in the data",
        "a date without a value of the target",
    ],
)
def test_describe_predictions_not_in_data_none_when_there_is_none(predictions):
    """
    Test that the result is None when no prediction is dated at a time that
    is not in the data, also when the target has no value at a date of the
    data.
    """
    assert describe_predictions_not_in_data(predictions) is None
