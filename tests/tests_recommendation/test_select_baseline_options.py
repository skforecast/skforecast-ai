# Unit test select_baseline_options
"""Tests for the select_baseline_options recommendation function."""

import pytest

from skforecast_ai.recommendation import BaselineOption, select_baseline_options

_LAST_VALUE = ("Baseline (last value)", 1, 1)


@pytest.mark.parametrize(
    "frequency, expected",
    [
        (
            "min",
            [
                ("Baseline (last hour)", 60, 1),
                ("Baseline (last day)", 1440, 1),
                ("Baseline (mean of last 4 days)", 1440, 4),
            ],
        ),
        (
            "15min",
            [
                ("Baseline (last day)", 96, 1),
                ("Baseline (last week)", 672, 1),
                ("Baseline (mean of last 4 weeks)", 672, 4),
            ],
        ),
        (
            "h",
            [
                ("Baseline (last day)", 24, 1),
                ("Baseline (last week)", 168, 1),
                ("Baseline (mean of last 4 weeks)", 168, 4),
            ],
        ),
        (
            "D",
            [
                ("Baseline (last week)", 7, 1),
                ("Baseline (last year)", 364, 1),
                ("Baseline (mean of last 4 weeks)", 7, 4),
            ],
        ),
        (
            "B",
            [
                ("Baseline (last week)", 5, 1),
                ("Baseline (last year)", 260, 1),
                ("Baseline (mean of last 4 weeks)", 5, 4),
            ],
        ),
        (
            "W-WED",
            [
                ("Baseline (last year)", 52, 1),
                ("Baseline (mean of last 4 years)", 52, 4),
            ],
        ),
        (
            "MS",
            [
                ("Baseline (last year)", 12, 1),
                ("Baseline (mean of last 4 years)", 12, 4),
            ],
        ),
        (
            "QS-OCT",
            [
                ("Baseline (last year)", 4, 1),
                ("Baseline (mean of last 4 years)", 4, 4),
            ],
        ),
        (
            "2MS",
            [
                ("Baseline (last year)", 6, 1),
                ("Baseline (mean of last 4 years)", 6, 4),
            ],
        ),
    ],
    ids=lambda value: f"frequency: {value}" if isinstance(value, str) else "",
)
def test_select_baseline_options_output_by_frequency(frequency, expected):
    """
    Test the baselines of each frequency, from the simplest: the last value,
    the short cycle, the long one and the mean of four cycles, the longest
    ones up to a week or the year when there is none.
    """
    result = select_baseline_options(frequency)

    assert result == [BaselineOption(*option) for option in [_LAST_VALUE, *expected]]


@pytest.mark.parametrize(
    "frequency",
    [None, "YS", "YE-DEC", "5h", "3D", "3W", "5MS", "BMS", "not a frequency"],
    ids=lambda frequency: f"frequency: {frequency}",
)
def test_select_baseline_options_only_last_value_when_no_whole_cycle(frequency):
    """
    Test that only the last value is tried when no cycle is known for the
    frequency or none is a whole number of steps (a week is 33.6 steps of
    five hours, and a year 17.3 of three weeks).
    """
    assert select_baseline_options(frequency) == [BaselineOption(*_LAST_VALUE)]


def test_select_baseline_options_names_steps_when_cycle_has_no_name():
    """
    Test that the tabulated period of data every two days, 7 steps that are
    two weeks, is named by its number of steps.
    """
    result = select_baseline_options("2D")

    assert result == [
        BaselineOption("Baseline (last value)", 1, 1),
        BaselineOption("Baseline (last 7 steps)", 7, 1),
        BaselineOption("Baseline (last year)", 182, 1),
        BaselineOption("Baseline (mean of last 4 cycles of 7 steps)", 7, 4),
    ]


@pytest.mark.parametrize(
    "n_train, expected",
    [
        (24, ["last value"]),
        (25, ["last value", "last day"]),
        (49, ["last value", "last day", "mean of last 2 days"]),
        (168, ["last value", "last day", "mean of last 4 days"]),
        (169, ["last value", "last day", "last week", "mean of last 4 days"]),
        (337, ["last value", "last day", "last week", "mean of last 2 weeks"]),
        (672, ["last value", "last day", "last week", "mean of last 3 weeks"]),
        (673, ["last value", "last day", "last week", "mean of last 4 weeks"]),
    ],
    ids=lambda value: f"n_train: {value}" if isinstance(value, int) else "",
)
def test_select_baseline_options_leaves_out_what_does_not_fit(n_train, expected):
    """
    Test that the baselines whose window (`offset * n_offsets`) is not
    shorter than the first training window are left out, and that the mean
    takes fewer cycles, or a shorter cycle, before it is left out.
    """
    result = select_baseline_options("h", n_train=n_train)

    assert [option.name for option in result] == [
        f"Baseline ({label})" for label in expected
    ]
    assert all(option.offset * option.n_offsets < n_train for option in result)
