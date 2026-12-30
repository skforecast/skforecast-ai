################################################################################
#                       Recommendations: baseline                              #
#                                                                              #
# Deterministic configuration of the ForecasterEquivalentDate baseline         #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import re
from typing import NamedTuple
import pandas as pd
from .._constants import MAX_FEATURE_FRACTION
from .._dates import fixed_step_nanos
from ..schemas import DataProfile, ForecastPlan
from .autoregressive import (
    _current_alias,
    estimate_seasonality,
    tabulated_seasonal_period,
)


# Cycles averaged by the baseline that repeats a mean, when they fit in the
# first training window (fewer, and at least two, when they do not).
MAX_BASELINE_CYCLES = 4

# Start of the name of every baseline `compare()` adds, reserved for them:
# which one it is depends on the data, so none of them can be taken.
BASELINE_NAME_PREFIX = "Baseline ("

# Lengths in nanoseconds of the cycles of data with a fixed step.
_HOUR, _DAY, _WEEK = (
    seconds * 1_000_000_000 for seconds in (3_600, 86_400, 604_800)
)

# Steps of each cycle for the frequencies whose step has no fixed length.
_CALENDAR_CYCLES: dict[str, list[tuple[str, int]]] = {
    "B": [("week", 5), ("year", 260)],
    "W": [("year", 52)],
    "MS": [("year", 12)],
    "ME": [("year", 12)],
    "QS": [("year", 4)],
    "QE": [("year", 4)],
}


class BaselineOption(NamedTuple):
    """
    One baseline that `compare()` tries, a `ForecasterEquivalentDate`.

    Attributes
    ----------
    name : str
        Name of its row in the comparison, which says what it repeats.
    offset : int
        Steps of the cycle it repeats.
    n_offsets : int
        Number of cycles it averages.
    """

    name: str
    offset: int
    n_offsets: int

    @property
    def forecaster_kwargs(self) -> dict[str, int]:
        """Arguments of the `ForecasterEquivalentDate` constructor."""
        return {"offset": self.offset, "n_offsets": self.n_offsets}


def select_baseline_seasonal_period(frequency: str | None) -> int:
    """
    Select the seasonal period the baseline repeats.

    The period is read from `FREQUENCY_TO_SEASONAL_PERIOD`, the table the
    statistical forecaster also uses (`tabulated_seasonal_period`, which
    reads an anchored frequency such as `'QS-OCT'` as its base alias), so
    the baseline repeats the same cycle (the day for sub-daily data, the
    week for daily data). Frequencies missing from the table (multiplied
    variants such as `'2W'`) fall back to the primary period of
    `estimate_seasonality()`.

    Parameters
    ----------
    frequency : str, None
        Pandas frequency string of the series.

    Returns
    -------
    period : int
        Seasonal period in steps, 1 when no seasonal period is known.
    """

    if frequency is None:
        return 1
    period = tabulated_seasonal_period(frequency)
    if period is None:
        seasonalities = estimate_seasonality(frequency)
        period = seasonalities[0] if seasonalities else 1
    return period


def _baseline_cycles(frequency: str | None) -> list[tuple[str | None, int]]:
    """
    Cycles a baseline can repeat, as `(name, steps)`, the shortest first and
    at most two.

    The day and the week for data of less than a day (the hour and the day
    below five minutes, as `FREQUENCY_TO_SEASONAL_PERIOD`), the week and the
    year for daily data, and the year for longer steps. A cycle that is not
    a whole number of steps is left out: repeating it would drift away from
    the calendar. The year is 52 weeks in data of days, business days and
    weeks, so it repeats the same day of the week; 365 days would not. A
    tabulated period that is none of those cycles (`'2D'`: 7 steps, two
    weeks) has no name.
    """

    if frequency is None:
        return []
    alias = _current_alias(frequency.strip())
    match = re.fullmatch(r"(\d*)([A-Za-z]+)(-.*)?", alias)
    if match is None:
        return []
    multiplier = int(match.group(1) or 1)
    if match.group(2) in _CALENDAR_CYCLES:
        cycles = [
            (name, steps // multiplier)
            for name, steps in _CALENDAR_CYCLES[match.group(2)]
            if multiplier and steps % multiplier == 0
        ]
        return [(name, steps) for name, steps in cycles if steps > 1]

    try:
        nanos = fixed_step_nanos(pd.tseries.frequencies.to_offset(alias))
    except (ValueError, TypeError):
        return []
    if not nanos or nanos < 0:
        return []
    if nanos < _HOUR // 12:
        lengths = [("hour", _HOUR), ("day", _DAY)]
    elif nanos < _DAY:
        lengths = [("day", _DAY), ("week", _WEEK)]
    else:
        lengths = [("week", _WEEK), ("year", 52 * _WEEK)]
    named = [
        (name, length // nanos)
        for name, length in lengths
        if length % nanos == 0 and length // nanos > 1
    ]
    cycles: list[tuple[str | None, int]] = list(named)
    period = tabulated_seasonal_period(frequency)
    if period is not None and period not in [steps for _, steps in named]:
        cycles.append((None, period))

    return sorted(cycles, key=lambda cycle: cycle[1])[:2]


def select_baseline_options(
    frequency: str | None,
    n_train: int | None = None,
) -> list[BaselineOption]:
    """
    Select the baselines that `compare()` tries on the folds, to keep the
    one with the lowest error.

    Up to four `ForecasterEquivalentDate`: the last value, the last short
    cycle, the last long cycle and the mean of the last cycles (see
    `_baseline_cycles()`). The mean takes the longest cycle up to a week, or
    the year when there is none, that fits at least twice, and
    `MAX_BASELINE_CYCLES` of them at most.

    Parameters
    ----------
    frequency : str, None
        Pandas frequency string of the series.
    n_train : int, default None
        Observations of the first training window of the strategy. The
        baselines that need more are left out (skforecast needs more
        observations than `offset * n_offsets`). None leaves none out.

    Returns
    -------
    options : list of BaselineOption
        Baselines from the simplest to the least simple, which is how a tie
        is resolved. Never empty: the last value is always the first one.
    """

    def fits(window: int) -> bool:
        return n_train is None or window < n_train

    cycles = _baseline_cycles(frequency)
    options = [BaselineOption(f"{BASELINE_NAME_PREFIX}last value)", 1, 1)]
    for name, steps in cycles:
        if fits(steps):
            label = f"last {name}" if name else f"last {steps} steps"
            options.append(
                BaselineOption(f"{BASELINE_NAME_PREFIX}{label})", steps, 1)
            )

    short = [cycle for cycle in cycles if cycle[0] != "year"] or cycles
    for name, steps in reversed(short):
        n_cycles = next(
            (n for n in range(MAX_BASELINE_CYCLES, 1, -1) if fits(n * steps)), None
        )
        if n_cycles is not None:
            unit = f"{name}s" if name else f"cycles of {steps} steps"
            label = f"mean of last {n_cycles} {unit}"
            options.append(
                BaselineOption(f"{BASELINE_NAME_PREFIX}{label})", steps, n_cycles)
            )
            break

    return options


def baseline_rule(offset: int, n_offsets: int) -> str:
    """
    Say what a `ForecasterEquivalentDate` predicts, as the predicate of a
    sentence.

    Parameters
    ----------
    offset : int
        Steps of the cycle it repeats.
    n_offsets : int
        Number of cycles it averages.

    Returns
    -------
    rule : str
        For example, `'repeats the last observed value'`.
    """

    # skforecast repeats the last `offset` observed values in order, so a
    # step past the first period takes the value of the same point of the
    # last period, not the one `offset` steps before it.
    if offset == 1:
        return (
            "repeats the last observed value" if n_offsets == 1
            else f"averages the last {n_offsets} observed values"
        )
    if n_offsets == 1:
        return (
            f"repeats, at each step, the last value observed at the same "
            f"point of a period of {offset} steps"
        )
    return (
        f"averages, at each step, the values observed at the same point "
        f"of the last {n_offsets} periods of {offset} steps"
    )


def with_baseline_config(
    plan: ForecastPlan,
    offset: int,
    n_offsets: int,
) -> ForecastPlan:
    """
    Return a baseline plan with another `offset` and `n_offsets`.

    `plan()` gives a `ForecasterEquivalentDate` the configuration of
    `select_baseline_config()`. The baseline that `compare()` chose on the
    folds, and a plan refined from it, hold another one.

    Parameters
    ----------
    plan : ForecastPlan
        Plan with task type `'baseline'`, as `plan()` builds it.
    offset : int
        Steps of the cycle it repeats.
    n_offsets : int
        Number of cycles it averages.

    Returns
    -------
    plan : ForecastPlan
        The same plan when it already has that configuration; otherwise a
        copy with it, and with the sentence of the explanation that
        describes the baseline written for it.
    """

    kwargs = {"offset": offset, "n_offsets": n_offsets}
    if {key: plan.forecaster_kwargs.get(key) for key in kwargs} == kwargs:
        return plan
    # `select_baseline_config()` writes one sentence, without a full stop
    # inside it.
    explanation = re.sub(
        r"Baseline: [^.]*\.",
        f"Baseline: it {baseline_rule(offset, n_offsets)}.",
        plan.explanation,
        count = 1,
    )

    return plan.model_copy(
        update={
            "forecaster_kwargs": {**plan.forecaster_kwargs, **kwargs},
            "explanation": explanation,
        }
    )


def baseline_missing_values_note(data_profile: DataProfile) -> str | None:
    """
    Explain why missing target values break the baseline.

    `ForecasterEquivalentDate` has no `dropna_from_series` option and
    learns nothing it could impute with: a missing value at an equivalent
    date becomes a missing prediction, which the backtesting of skforecast
    rejects on a date with an observed value (only the dates without one
    are left out of the metrics).

    Parameters
    ----------
    data_profile : DataProfile
        Universal data profile from Stage 1.

    Returns
    -------
    note : str, None
        Sentence describing the problem, or None when the target has
        neither missing values nor missing timestamps.
    """

    if not data_profile.missing_target and not data_profile.has_gaps:
        return None
    return (
        "the target has missing values or missing timestamps, and "
        "ForecasterEquivalentDate repeats a missing value as a missing "
        "prediction"
    )


def select_baseline_config(
    data_profile: DataProfile,
) -> tuple[dict[str, int], str]:
    """
    Select the `ForecasterEquivalentDate` configuration used as baseline.

    The baseline is a seasonal naive forecast: each step repeats the last
    value observed at the same point of the seasonal period. The offset is
    the seasonal period implied by the frequency (see
    `select_baseline_seasonal_period()`). It falls back to a naive
    forecast (`offset=1`, repeat the last value) when the frequency is
    unknown, has no sub-period cycle, or when one seasonal period spans
    more than `MAX_FEATURE_FRACTION` of the observations (the same budget
    that bounds the lags).

    Parameters
    ----------
    data_profile : DataProfile
        Universal data profile from Stage 1.

    Returns
    -------
    forecaster_kwargs : dict
        Keyword arguments for the `ForecasterEquivalentDate` constructor,
        `{'offset': int, 'n_offsets': 1}`.
    explanation : str
        One sentence describing the chosen baseline.

    Notes
    -----
    Source: `skforecast_ai/skills/baseline-forecasting/SKILL.md`.

    An integer offset is used instead of a pandas `DateOffset`: it works
    with any index, and a `DateOffset` makes the window size unknown until
    the forecaster is fitted, so the cross-validation cannot be checked
    against it beforehand. The configuration is fixed: a plan is built
    before any fold exists. `compare()`, which has them, tries several on
    them and keeps the best one (see `select_baseline_options()`).
    """

    period = select_baseline_seasonal_period(data_profile.frequency)
    budget = MAX_FEATURE_FRACTION * data_profile.span_index_length

    if period > 1 and period <= budget:
        offset = period
        explanation = (
            f"Baseline: seasonal naive, each step repeats the last value "
            f"observed at the same point of the seasonal period ({offset} "
            f"steps)."
        )
    else:
        offset = 1
        if period > 1:
            reason = (
                f"the seasonal period ({period}) spans more than "
                f"{MAX_FEATURE_FRACTION:.0%} of the observations"
            )
        else:
            reason = "no seasonal period is known for this frequency"
        explanation = (
            f"Baseline: naive, each step repeats the last observed value "
            f"({reason})."
        )

    return {"offset": offset, "n_offsets": 1}, explanation
