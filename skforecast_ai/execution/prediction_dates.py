################################################################################
#                           Prediction dates                                   #
#                                                                              #
# Predictions of a backtest that skforecast dated at times that are not in    #
# the data, which have no observed value and are left out of the metrics.      #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
from typing import Any
import pandas as pd

# Column of the step of the horizon in the backtesting predictions of
# skforecast (0.27 or later). skforecast (0.28 or later) leaves it missing,
# with the observed value, when the date of a prediction is not in the index
# of the series.
STEP_COLUMN = "step"

# Candidates named one by one in the warning of a comparison; the rest are
# counted.
MAX_WARNING_CANDIDATES = 5


def predictions_not_in_data(predictions: pd.DataFrame | None) -> pd.Series | None:
    """
    Mark the predictions of a backtest dated at times that are not in the
    data.

    skforecast generates the dates of the predictions from the index of the
    series. With dates in a time zone, those after a daylight saving time
    change can fall one hour away from the dates of the data: skforecast
    (0.28 or later) then leaves the `step` and the `y_true` of the
    prediction missing and warns, which the scripts silence
    (`suppress_warnings=True`). A prediction whose date is in the data
    always has a `step`, also when the target has no value there.

    Parameters
    ----------
    predictions : pandas DataFrame, None
        Backtesting predictions.

    Returns
    -------
    not_in_data : pandas Series, None
        Boolean mask of the predictions, or None when they cannot be told
        (no predictions, or without a `step` column).
    """
    if predictions is None or STEP_COLUMN not in predictions.columns:
        return None

    return predictions[STEP_COLUMN].isna()


def _first_date_not_in_data(predictions: pd.DataFrame) -> pd.Timestamp:
    """
    First of the dates of the predictions that are not in the data. The
    caller checks that there is one.
    """
    not_in_data = predictions_not_in_data(predictions)

    return predictions.index[not_in_data.to_numpy()].min()


def _cause_and_remedy(predictions: pd.DataFrame) -> str:
    """
    Why the dates of some predictions are not in the data and what to do,
    from the time zone of the dates.
    """
    time_zone = getattr(predictions.index, "tz", None)
    if time_zone is None or str(time_zone) == "UTC":
        return (
            "skforecast generates the dates of the predictions from the "
            "frequency of the data, which does not give those dates."
        )

    return (
        f"With dates in a time zone ({time_zone}), this usually happens when "
        f"a test fold crosses a daylight saving time change. If the dates "
        f"follow the local calendar (the same local time at every date), pass "
        f"them without the time zone (`.dt.tz_localize(None)` in pandas) to "
        f"evaluate those predictions."
    )


def describe_predictions_not_in_data(predictions: pd.DataFrame | None) -> str | None:
    """
    Describe the predictions of a backtest dated at times that are not in
    the data (see `predictions_not_in_data`): how many, the first of those
    dates, that the metrics leave them out, and why it happens and what to
    do. None when there is none.

    Parameters
    ----------
    predictions : pandas DataFrame, None
        Backtesting predictions.

    Returns
    -------
    text : str, None
        Sentences of the explanation and of the warning, or None.
    """
    not_in_data = predictions_not_in_data(predictions)
    if not_in_data is None or not not_in_data.any():
        return None
    count = int(not_in_data.sum())
    several_series = "level" in predictions.columns
    subject = (
        "1 prediction is" if count == 1 else f"{count} predictions are"
    )
    across = " (all series together)" if several_series else ""
    them = "it" if count == 1 else "them"
    has = "it has" if count == 1 else "they have"

    return (
        f"{subject} dated at a time that is not in the data{across}, the "
        f"first at {_first_date_not_in_data(predictions)}: {has} no observed "
        f"value, so the metrics leave {them} out. "
        f"{_cause_and_remedy(predictions)}"
    )


def describe_candidates_not_in_data(candidates: dict[str, Any]) -> str | None:
    """
    Describe, for `compare()`, the candidates whose backtest has predictions
    dated at times that are not in the data (see
    `predictions_not_in_data`), once for the comparison: up to
    `MAX_WARNING_CANDIDATES` candidates with their number of predictions.
    None when no candidate has any.

    Parameters
    ----------
    candidates : dict
        Mapping of candidate name to its `BacktestResult`, in the order of
        the table.

    Returns
    -------
    text : str, None
        Sentences of the explanation and of the warning, or None.
    """
    counts = {}
    for name, result in candidates.items():
        not_in_data = predictions_not_in_data(result.predictions)
        if not_in_data is not None and not_in_data.any():
            counts[name] = int(not_in_data.sum())
    if not counts:
        return None

    named = [f"'{name}' ({count})" for name, count in counts.items()]
    shown = ", ".join(named[:MAX_WARNING_CANDIDATES])
    if len(named) > MAX_WARNING_CANDIDATES:
        shown += f" and {len(named) - MAX_WARNING_CANDIDATES} more"
    affected = [candidates[name].predictions for name in counts]
    first = min(_first_date_not_in_data(predictions) for predictions in affected)
    others = (
        " The other candidates have none, so the metrics of the candidates "
        "do not cover the same points."
        if len(counts) < len(candidates)
        else ""
    )

    return (
        f"The backtests of these candidates have predictions dated at a time "
        f"that is not in the data (number of predictions in brackets): "
        f"{shown}. The first is at {first}. They have no observed value, so "
        f"the metrics leave them out.{others} {_cause_and_remedy(affected[0])}"
    )
