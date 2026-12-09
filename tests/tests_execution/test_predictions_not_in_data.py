# Unit test predictions_not_in_data execution/prediction_dates

import pandas as pd
import pytest

from skforecast_ai.execution.prediction_dates import predictions_not_in_data

# Fixtures
from .fixtures_prediction_dates import (
    predictions_in_data,
    predictions_shifted,
    predictions_shifted_multi,
    predictions_without_step,
    predictions_without_value,
)


def test_predictions_not_in_data_marks_predictions_without_step():
    """
    Test that the predictions dated at times that are not in the data, whose
    `step` skforecast leaves missing, are marked, with one series and with
    several.
    """
    result = predictions_not_in_data(predictions_shifted)
    result_multi = predictions_not_in_data(predictions_shifted_multi)

    expected = pd.Series(
        [False, False, False, True, True, True],
        index=predictions_shifted.index,
        name="step",
    )
    pd.testing.assert_series_equal(result, expected)
    pd.testing.assert_series_equal(
        result_multi,
        pd.concat([expected, expected]),
    )


@pytest.mark.parametrize(
    "predictions",
    [predictions_in_data, predictions_without_value],
    ids=["every date in the data", "a date without a value of the target"],
)
def test_predictions_not_in_data_marks_none_when_every_date_is_in_the_data(
    predictions,
):
    """
    Test that no prediction is marked when every date is in the data, also
    when the target has no value at one of them: `y_true` is missing there,
    not `step`.
    """
    result = predictions_not_in_data(predictions)

    expected = pd.Series(
        [False] * 6, index=predictions.index, name="step"
    )
    pd.testing.assert_series_equal(result, expected)


@pytest.mark.parametrize(
    "predictions",
    [None, predictions_without_step],
    ids=["no predictions", "no step column"],
)
def test_predictions_not_in_data_none_when_it_cannot_be_told(predictions):
    """
    Test that the result is None without predictions or without a `step`
    column, which skforecast adds since 0.27.
    """
    assert predictions_not_in_data(predictions) is None
