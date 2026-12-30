# Unit test search_baseline execution/baseline_search

import numpy as np
import pandas as pd
import pytest

import skforecast_ai.execution.baseline_search as baseline_search
from skforecast_ai.execution.baseline_search import search_baseline
from skforecast_ai.recommendation import BaselineOption

from .fixtures_execution import cv_single, df_single, plan_baseline, profile_single

_OPTIONS = [
    BaselineOption("Baseline (last value)", 1, 1),
    BaselineOption("Baseline (last week)", 7, 1),
    BaselineOption("Baseline (mean of last 4 weeks)", 7, 4),
]


def _search_with_errors(monkeypatch, errors: list[float | None]) -> tuple:
    """
    Run `search_baseline` on a results table with these errors, in the order
    of `_OPTIONS`; None for a configuration that skforecast skipped.
    """
    rows = [
        (option.name, error)
        for option, error in zip(_OPTIONS, errors)
        if error is not None
    ]
    # skforecast sorts the table by the error; the order must not matter.
    results = pd.DataFrame(rows[::-1], columns=["alias", "mean_absolute_error"])
    monkeypatch.setattr(
        baseline_search, "exec_rendered", lambda *args: {"results": results}
    )
    return search_baseline(
        data    = df_single,
        profile = profile_single,
        plan    = plan_baseline,
        cv      = cv_single,
        options = _OPTIONS,
        metric  = "mean_absolute_error",
    )


@pytest.mark.parametrize(
    "errors, expected",
    [
        ([3.0, 2.0, 1.0], 2),
        ([3.0, 1.0, 2.0], 1),
        ([1.0, 1.0, 1.0], 0),
        ([3.0, 1.0, 1.0], 1),
        ([0.3, 0.1 + 0.2 - 0.2, 0.1], 1),
        ([0.0, 0.0, 0.0], 0),
        ([np.nan, 2.0, np.inf], 1),
    ],
    ids=[
        "mean", "week", "all tied", "two tied", "tied but for the last digit",
        "all zero", "only one is finite",
    ],
)
def test_search_baseline_chooses_lowest_error_and_simplest_on_tie(
    monkeypatch, errors, expected
):
    """
    Test that the baseline with the lowest error is chosen, and the first
    one, the simplest, when errors are equal (also when averaging equal
    values changed the last digit); errors that are not finite do not count.
    """
    best, measured = _search_with_errors(monkeypatch, errors)

    assert best == _OPTIONS[expected]
    assert measured == [
        option for option, error in zip(_OPTIONS, errors) if np.isfinite(error)
    ]


def test_search_baseline_leaves_out_configurations_that_were_skipped(monkeypatch):
    """
    Test that a configuration missing from the table of skforecast, which
    skips those that fail, is not among the measured ones.
    """
    best, measured = _search_with_errors(monkeypatch, [3.0, None, 4.0])

    assert best == _OPTIONS[0]
    assert measured == [_OPTIONS[0], _OPTIONS[2]]


@pytest.mark.parametrize(
    "errors",
    [[np.nan, np.nan, np.nan], [None, None, None]],
    ids=["all nan", "all skipped"],
)
def test_search_baseline_returns_None_when_no_error_is_finite(monkeypatch, errors):
    """
    Test that no baseline is chosen when none could be measured.
    """
    assert _search_with_errors(monkeypatch, errors) == (None, [])


def test_search_baseline_does_not_modify_the_data():
    """
    Test that the search runs on a copy of the data.
    """
    data = df_single.copy()

    best, measured = search_baseline(
        data    = data,
        profile = profile_single,
        plan    = plan_baseline,
        cv      = cv_single,
        options = _OPTIONS,
        metric  = "mean_absolute_error",
    )

    assert best in _OPTIONS
    assert measured == _OPTIONS
    pd.testing.assert_frame_equal(data, df_single)
