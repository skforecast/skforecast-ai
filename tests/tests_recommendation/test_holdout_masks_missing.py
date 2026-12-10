# Unit test holdout_masks_missing

import pytest

from skforecast_ai.recommendation.missing_values import holdout_masks_missing
from skforecast_ai.schemas import SeriesLengthInfo

from ..tests_rendering.fixtures_rendering import (
    plan_multi_series,
    plan_multivariate,
    plan_single_no_end_train,
    plan_single_recursive_no_exog,
    profile_multi_long,
    profile_multi_long_uneven,
    profile_multi_wide,
    profile_multi_wide_missing,
    profile_single_no_exog,
    profile_single_no_exog_missing,
)


def _with_spans(profile, spans):
    """Copy of `profile` whose series cover the given (start, end) dates."""
    return profile.model_copy(
        update={
            "series_lengths": {
                name: SeriesLengthInfo(start=start, end=end, length=10)
                for name, (start, end) in spans.items()
            }
        }
    )


@pytest.mark.parametrize(
    "profile, plan, expected",
    [
        (profile_single_no_exog, plan_single_recursive_no_exog, False),
        (profile_single_no_exog_missing, plan_single_recursive_no_exog, True),
        (
            profile_single_no_exog.model_copy(update={"has_gaps": True}),
            plan_single_recursive_no_exog,
            True,
        ),
        (profile_multi_long, plan_multi_series, False),
        (profile_multi_long_uneven, plan_multi_series, True),
        (profile_multi_wide, plan_multi_series, False),
        (profile_multi_wide_missing, plan_multi_series, True),
    ],
    ids=[
        "single_complete",
        "single_missing",
        "single_gaps",
        "long_same_dates",
        "long_different_dates",
        "wide_complete",
        "wide_missing",
    ],
)
def test_holdout_masks_missing_output(profile, plan, expected):
    """
    Test that holdout_masks_missing is True when a test date of the series
    the metrics read can lack an observed value: a missing value, a missing
    timestamp, or several series that do not cover the same dates.
    """
    assert holdout_masks_missing(profile, plan) is expected


def test_holdout_masks_missing_output_when_not_in_evaluation_mode():
    """
    Test that holdout_masks_missing is False without `end_train`, even with
    missing values: there are no metrics.
    """
    assert holdout_masks_missing(
        profile_single_no_exog_missing, plan_single_no_end_train
    ) is False


@pytest.mark.parametrize(
    "missing_target, expected",
    [({"series_a": 4}, True), ({"series_b": 4}, False)],
    ids=["level", "predictor"],
)
def test_holdout_masks_missing_output_when_direct_multivariate_missing_values(
    missing_target, expected
):
    """
    Test that holdout_masks_missing reads only the level (the first target)
    of ForecasterDirectMultiVariate: the other series are predictors, not
    scored.
    """
    profile = profile_multi_wide.model_copy(
        update={"missing_target": missing_target}
    )

    assert holdout_masks_missing(profile, plan_multivariate) is expected


@pytest.mark.parametrize(
    "spans, expected",
    [
        (
            {
                "series_a": ("2023-01-01", "2023-04-10"),
                "series_b": ("2023-01-01", "2023-04-05"),
            },
            False,
        ),
        (
            {
                "series_a": ("2023-01-01", "2023-04-05"),
                "series_b": ("2023-01-01", "2023-04-10"),
            },
            True,
        ),
        (
            {
                "series_a": ("2023-01-05", "2023-04-10"),
                "series_b": ("2023-01-01", "2023-04-10"),
            },
            True,
        ),
    ],
    ids=["predictor_ends_early", "level_ends_early", "level_starts_late"],
)
def test_holdout_masks_missing_output_when_direct_multivariate_series_dates(
    spans, expected
):
    """
    Test that holdout_masks_missing is True for ForecasterDirectMultiVariate
    only when its level does not cover the dates of the other series.
    """
    profile = _with_spans(profile_multi_wide, spans)

    assert holdout_masks_missing(profile, plan_multivariate) is expected


def test_holdout_masks_missing_output_when_a_single_span_is_known():
    """
    Test that holdout_masks_missing is False when fewer than two series have
    known dates: there is nothing to compare.
    """
    profile = _with_spans(
        profile_multi_long, {"store_a": ("2023-01-01", "2023-04-10")}
    )

    assert holdout_masks_missing(profile, plan_multi_series) is False
