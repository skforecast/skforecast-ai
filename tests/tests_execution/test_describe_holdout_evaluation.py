# Unit test describe_holdout_evaluation

import numpy as np
import pandas as pd
import pytest

from skforecast_ai.execution.forecast_runner import describe_holdout_evaluation


def _metrics(counts, levels=None):
    """Hold-out metrics with an MAE column and the given `n_evaluated`."""
    metrics = pd.DataFrame({
        "mean_absolute_error": [np.nan if count == 0 else 1.0 for count in counts],
        "n_evaluated": counts,
    })
    if levels is not None:
        metrics.insert(0, "levels", levels)
    return metrics


@pytest.mark.parametrize(
    "metrics",
    [None, pd.DataFrame({"mean_absolute_error": [1.0]})],
    ids=["no_metrics", "no_n_evaluated"],
)
def test_describe_holdout_evaluation_output_when_no_n_evaluated(metrics):
    """
    Test that describe_holdout_evaluation returns None when the metrics do
    not count the dates evaluated: the script scores every test date.
    """
    assert describe_holdout_evaluation(metrics, steps=7) is None


def test_describe_holdout_evaluation_output_when_single_series_leaves_dates_out():
    """
    Test that describe_holdout_evaluation says how many test dates the
    metrics of one series leave out and how many they measure.
    """
    text = describe_holdout_evaluation(_metrics([5]), steps=7)

    assert text == (
        "The metrics leave out 2 of the 7 test dates, without an observed "
        "value of the target, and are measured on the other 5 (n_evaluated)."
    )


def test_describe_holdout_evaluation_output_when_single_series_complete():
    """
    Test that describe_holdout_evaluation says that no test date is left
    out when the target has a value on every one of them.
    """
    text = describe_holdout_evaluation(_metrics([7], levels=["y"]), steps=7)

    assert text == (
        "Every test date has an observed value of the target: the metrics "
        "leave none out."
    )


def test_describe_holdout_evaluation_output_when_every_series_complete():
    """
    Test that describe_holdout_evaluation says that no test date is left
    out when every series has a value on every one of them.
    """
    text = describe_holdout_evaluation(
        _metrics([7, 7], levels=["a", "b"]), steps=7
    )

    assert text == (
        "Every test date has an observed value in every series: the metrics "
        "leave none out."
    )


def test_describe_holdout_evaluation_output_when_series_partial_and_without_values():
    """
    Test that describe_holdout_evaluation names the series whose metrics
    leave dates out and, apart, the series without any test value.
    """
    text = describe_holdout_evaluation(
        _metrics([7, 5, 0], levels=["a", "b", "c"]), steps=7
    )

    assert text == (
        "The metrics leave out the test dates without an observed value of "
        "the target, and n_evaluated counts the dates measured. Test dates "
        "left out: 'b' (2 of 7). Series without an observed value on any "
        "test date, so without metrics (n_evaluated 0): 'c'."
    )


def test_describe_holdout_evaluation_output_lists_five_series_at_most():
    """
    Test that describe_holdout_evaluation names five series at most in each
    sentence and counts the rest.
    """
    levels = [f"s{i}" for i in range(14)]
    counts = [6] * 7 + [0] * 7

    text = describe_holdout_evaluation(_metrics(counts, levels=levels), steps=7)

    assert text == (
        "The metrics leave out the test dates without an observed value of "
        "the target, and n_evaluated counts the dates measured. Test dates "
        "left out: 's0' (1 of 7), 's1' (1 of 7), 's2' (1 of 7), 's3' (1 of 7), "
        "'s4' (1 of 7) and 2 more series. Series without an observed value on "
        "any test date, so without metrics (n_evaluated 0): 's7', 's8', 's9', "
        "'s10', 's11' and 2 more."
    )
