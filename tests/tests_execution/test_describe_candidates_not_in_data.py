# Unit test describe_candidates_not_in_data execution/prediction_dates

from types import SimpleNamespace

from skforecast_ai.execution.prediction_dates import (
    describe_candidates_not_in_data,
)

# Fixtures
from .fixtures_prediction_dates import (
    predictions_in_data,
    predictions_shifted,
    predictions_shifted_one,
    predictions_without_step,
)

TIME_ZONE_REMEDY = (
    "With dates in a time zone (Europe/Madrid), this usually happens when a "
    "test fold crosses a daylight saving time change. If the dates follow "
    "the local calendar (the same local time at every date), pass them "
    "without the time zone (`.dt.tz_localize(None)` in pandas) to evaluate "
    "those predictions."
)


def _candidate(predictions):
    """Backtest result with the attribute the function reads."""
    return SimpleNamespace(predictions=predictions)


def test_describe_candidates_not_in_data_names_the_candidates_with_their_count():
    """
    Test that the candidates whose backtest has predictions dated at times
    that are not in the data are named with their number of predictions, in
    the order of the table, with the earliest of those dates, and that the
    text says that the other candidates are measured on other points.
    """
    candidates = {
        "one": _candidate(predictions_shifted_one),
        "complete": _candidate(predictions_in_data),
        "three": _candidate(predictions_shifted),
    }

    result = describe_candidates_not_in_data(candidates)

    assert result == (
        "The backtests of these candidates have predictions dated at a time "
        "that is not in the data (number of predictions in brackets): 'one' "
        "(1), 'three' (3). The first is at 2025-03-31 02:00:00+02:00. They "
        "have no observed value, so the metrics leave them out. The other "
        "candidates have none, so the metrics of the candidates do not cover "
        f"the same points. {TIME_ZONE_REMEDY}"
    )


def test_describe_candidates_not_in_data_every_candidate():
    """
    Test that when every candidate has such predictions the text does not
    speak of other candidates.
    """
    candidates = {
        "three": _candidate(predictions_shifted),
        "one": _candidate(predictions_shifted_one),
    }

    result = describe_candidates_not_in_data(candidates)

    assert result == (
        "The backtests of these candidates have predictions dated at a time "
        "that is not in the data (number of predictions in brackets): "
        "'three' (3), 'one' (1). The first is at 2025-03-31 02:00:00+02:00. "
        "They have no observed value, so the metrics leave them out. "
        f"{TIME_ZONE_REMEDY}"
    )


def test_describe_candidates_not_in_data_counts_the_candidates_after_the_fifth():
    """
    Test that only the first 5 candidates are named and the rest counted.
    """
    candidates = {
        f"candidate_{i}": _candidate(predictions_shifted) for i in range(7)
    }

    result = describe_candidates_not_in_data(candidates)

    assert (
        "'candidate_0' (3), 'candidate_1' (3), 'candidate_2' (3), "
        "'candidate_3' (3), 'candidate_4' (3) and 2 more. The first is at"
    ) in result


def test_describe_candidates_not_in_data_none_when_no_candidate_has_any():
    """
    Test that the result is None when no candidate has predictions dated at
    times that are not in the data, also for predictions without `step`.
    """
    candidates = {
        "complete": _candidate(predictions_in_data),
        "old": _candidate(predictions_without_step),
    }

    assert describe_candidates_not_in_data(candidates) is None
