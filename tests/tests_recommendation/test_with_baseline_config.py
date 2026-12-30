# Unit test with_baseline_config
"""Tests for the with_baseline_config recommendation function."""

import pytest

from skforecast_ai.recommendation import with_baseline_config
from skforecast_ai.schemas import ForecastPlan

plan_baseline = ForecastPlan(
    task_type         = "baseline",
    forecaster        = "ForecasterEquivalentDate",
    forecaster_kwargs = {"offset": 1, "n_offsets": 1},
    steps             = 12,
    frequency         = "MS",
    explanation       = (
        "Plan: ForecasterEquivalentDate. Baseline: naive, each step repeats "
        "the last observed value (the seasonal period (12) spans more than "
        "33% of the observations). Exogenous variables are not used."
    ),
)


@pytest.mark.parametrize(
    "offset, n_offsets, sentence",
    [
        (1, 3, "Baseline: it averages the last 3 observed values."),
        (
            12,
            1,
            "Baseline: it repeats, at each step, the last value observed at "
            "the same point of a period of 12 steps.",
        ),
        (
            12,
            4,
            "Baseline: it averages, at each step, the values observed at the "
            "same point of the last 4 periods of 12 steps.",
        ),
    ],
    ids=lambda value: f"value: {value}",
)
def test_with_baseline_config_output(offset, n_offsets, sentence):
    """
    Test that the copy has the new configuration and that only the sentence
    of the baseline changes in its explanation, without touching the plan
    received.
    """
    result = with_baseline_config(plan_baseline, offset=offset, n_offsets=n_offsets)

    assert result.forecaster_kwargs == {"offset": offset, "n_offsets": n_offsets}
    assert result.explanation == (
        f"Plan: ForecasterEquivalentDate. {sentence} Exogenous variables are "
        f"not used."
    )
    assert plan_baseline.forecaster_kwargs == {"offset": 1, "n_offsets": 1}


def test_with_baseline_config_returns_same_plan_when_nothing_changes():
    """
    Test that a plan that already has the configuration is returned as it is.
    """
    assert with_baseline_config(plan_baseline, offset=1, n_offsets=1) is plan_baseline
