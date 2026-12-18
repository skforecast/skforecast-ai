################################################################################
#                      Recommendations: missing values                         #
#                                                                              #
# Who cannot use a missing value, what avoids the error, and the text of it   #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
from typing import NamedTuple
import pandas as pd
from .._constants import AUTOREG_FORECASTERS, NAN_TOLERANT_ESTIMATORS
from ..profiling.data_profile import weekday_names
from ..schemas import DataProfile, ForecastPlan
from .forecaster_selection import (
    estimator_n_observations,
    select_estimator_and_candidates,
)

# What an estimator that accepts missing values changes in a backtest of a
# single series. The warning of `create_cv()`, the notice and the hint of
# the MCP server say it with these words: the advice of 0.4 promised that
# it let every fold run, and with the differentiation a missing value
# before a fold fails with any estimator (the warning says so apart). A
# missing value inside a test fold fails with none: skforecast (0.27.0 or
# later) leaves it out of the metrics.
TOLERANT_ESTIMATOR_SCOPE = (
    "avoids the error of a fold predicted from a missing value"
)

# Columns an exogenous advice names before "(first 5 of N)".
_SHOWN_COLUMNS = 5


def select_nan_tolerant_estimator(
    task_type: str,
    n_observations: int,
) -> str | None:
    """
    Select the estimator to recommend when the missing values of the data
    make the estimator of a plan fail: the first candidate of the rules
    that accepts missing values.

    Parameters
    ----------
    task_type : str
        Forecasting task category.
    n_observations : int
        Number of observations that sizes the estimator, see
        `estimator_n_observations`.

    Returns
    -------
    estimator : str, None
        Name of the estimator class, the first of
        `select_estimator_and_candidates` in `NAN_TOLERANT_ESTIMATORS`.
        None when no candidate of the task accepts missing values (the
        statistical, foundation and baseline tasks).

    Notes
    -----
    The candidates are ranked for the size of the data, so the estimator
    changes with it: `'RandomForestRegressor'` below 250 observations,
    where the rules prefer it to `'LGBMRegressor'`, and `'LGBMRegressor'`
    from 250 on.
    """

    _, candidates = select_estimator_and_candidates(task_type, n_observations)

    return next(
        (name for name in candidates if name in NAN_TOLERANT_ESTIMATORS), None
    )


def nan_tolerant_estimator(
    plan: ForecastPlan,
    profile: DataProfile,
) -> str | None:
    """
    Return the estimator that avoids the error of a plan whose estimator
    cannot use a missing value (see `select_nan_tolerant_estimator`).

    Parameters
    ----------
    plan : ForecastPlan
        Plan whose estimator cannot use the missing values.
    profile : DataProfile
        Profile of the data.

    Returns
    -------
    estimator : str, None
        Name of the estimator class. None when the forecaster has no
        estimator to replace (it reads no lags) or its estimator already
        accepts missing values.
    """

    if (
        plan.forecaster not in AUTOREG_FORECASTERS
        or plan.estimator in NAN_TOLERANT_ESTIMATORS
    ):
        return None

    return select_nan_tolerant_estimator(
        task_type      = plan.task_type,
        n_observations = estimator_n_observations(plan.task_type, profile),
    )


def tolerant_estimator_phrase(estimator: str | None) -> str:
    """
    Name an estimator that accepts missing values, the one of the rules when
    there is one.

    Parameters
    ----------
    estimator : str, None
        Estimator of the rules (see `nan_tolerant_estimator`), or None.

    Returns
    -------
    phrase : str
        `"an estimator that accepts missing values (such as
        'LGBMRegressor')"`, without the parenthesis when `estimator` is
        None.
    """
    such_as = f" (such as {estimator!r})" if estimator is not None else ""

    return f"an estimator that accepts missing values{such_as}"


def _capitalized(text: str) -> str:
    """Return `text` with its first letter in upper case, the rest as it is."""
    return text[:1].upper() + text[1:]


def closed_days_remedy(days: str) -> str:
    """
    Return the advice for missing values that all fall on days of the week
    without any value (a shop closed on them), which nothing fills in
    without the user (D9 of the roadmap of 0.5.0).

    Parameters
    ----------
    days : str
        The days, as the message names them (`'Sundays'`, see
        `weekday_names`).

    Returns
    -------
    remedy : str
        `"If the business is closed on Sundays, fill them with 0 in the
        data, after asking the user"`, without a final stop so that the
        message can go on.
    """

    return (
        f"If the business is closed on {days}, fill them with 0 in the data, "
        f"after asking the user"
    )


def target_missing_phrase(values: bool, gaps: bool) -> str:
    """
    Name what is missing in the target.

    Parameters
    ----------
    values : bool
        Whether the target has missing values.
    gaps : bool
        Whether the index has missing timestamps.

    Returns
    -------
    phrase : str
        `"missing values"`, `"missing timestamps (asfreq() restores them as
        missing values)"`, or both.
    """

    if not gaps:
        return "missing values"
    restored = "(asfreq() restores them as missing values)"
    if not values:
        return f"missing timestamps {restored}"

    return f"missing values and missing timestamps {restored}"


def _exog_columns_phrase(columns: list[str]) -> str:
    """
    Name exogenous columns: `"column 'x'"`, `"columns 'x', 'z'"`, up to 5
    and then `"(first 5 of N)"`.
    """
    shown = ", ".join(repr(column) for column in columns[:_SHOWN_COLUMNS])
    if len(columns) > _SHOWN_COLUMNS:
        shown += f" (first {_SHOWN_COLUMNS} of {len(columns)})"
    noun = "column" if len(columns) == 1 else "columns"

    return f"{noun} {shown}"


class BacktestMissingValues(NamedTuple):
    """
    What can make the backtest of a single series fail on missing values,
    as known from the profile alone (see `backtest_missing_values`).

    Attributes
    ----------
    values : bool
        Whether the target has missing values that can make the backtest
        fail (see `backtest_missing_values`).
    gaps : bool
        Whether the target has missing timestamps, which `asfreq()`
        restores as missing values, that can make the backtest fail.
    closed_days : list of int
        Days of the week (0 for Monday) that every missing timestamp falls
        on when the target never has a date on them, the days a business
        closed on them would fill with 0 (`DataProfile.closed_weekdays`).
        Empty otherwise.
    cannot_predict : str, None
        Why the forecaster cannot predict from a missing value of the
        target (`"ForecasterRecursive with Ridge cannot predict from a
        missing value"`), or None when its estimator accepts them.
    order : int
        Order of the differentiation, 0 without it.
    exog : list of str
        Exogenous columns of the plan with missing values that its estimator
        cannot predict from.
    estimator : str, None
        Estimator of the rules that accepts missing values, when the one of
        the plan does not (see `nan_tolerant_estimator`).
    """

    values: bool
    gaps: bool
    closed_days: list[int]
    cannot_predict: str | None
    order: int
    exog: list[str]
    estimator: str | None

    @property
    def target(self) -> bool:
        """Whether the target has missing values or missing timestamps."""
        return self.values or self.gaps


def _drops_training_rows(plan: ForecastPlan) -> bool:
    """
    Whether the plan drops the training rows that read a missing value
    (`dropna_from_series=True`), which the training windows of a backtest
    are checked for (only ForecasterRecursive and ForecasterDirect).
    """
    return (
        plan.forecaster in {"ForecasterRecursive", "ForecasterDirect"}
        and plan.forecaster_kwargs.get("dropna_from_series") is True
    )


def holdout_masks_missing(profile: DataProfile, plan: ForecastPlan) -> bool:
    """
    Whether the hold-out evaluation of a plan (`forecast()` with
    `test_size`) can meet a test date without an observed value, so its
    script leaves the test dates without one out of the metrics and counts
    the dates it measures (`n_evaluated`), as the backtesting of skforecast
    does.

    The script compares the series that the metrics read (every series,
    or the level of ForecasterDirectMultiVariate) on the regular grid of
    the data, where a missing value or a missing timestamp, which
    `asfreq()` restores as a missing value, is a missing observed value.
    With several series a series whose dates do not cover those of the
    others has none on the dates it does not reach: in long format the
    profile counts neither missing values nor missing timestamps for a
    series whose rows end before the test split or start after it. Only
    the scripts of these data carry the mask: the script of complete data
    is the one of the earlier versions.

    The rendering of the script and the checks of `forecast()` both use
    this function, and the checks, which read the data, raise when a test
    date has no value and the script has no mask.

    Parameters
    ----------
    profile : DataProfile
        Profile of the data evaluated.
    plan : ForecastPlan
        Plan evaluated.

    Returns
    -------
    masks : bool
        True when the plan is in evaluation mode (`end_train` is set) and
        the series its metrics read have a missing value, a missing
        timestamp or, with several series, dates that do not cover those
        of the others.
    """

    if plan.end_train is None:
        return False
    if profile.has_gaps:
        return True
    level = None
    if (
        plan.forecaster == "ForecasterDirectMultiVariate"
        and isinstance(profile.target, list)
    ):
        level = profile.target[0]
    if level is None and profile.missing_target:
        return True
    if level is not None and profile.missing_target.get(level):
        return True

    spans = {
        name: (info.start, info.end)
        for name, info in profile.series_lengths.items()
        if info.start is not None and info.end is not None
    }
    if len(spans) < 2:
        return False
    if level is None or level not in spans:
        return len(set(spans.values())) > 1
    # The other series of ForecasterDirectMultiVariate are predictors: only
    # the level is scored, on the dates of every series.
    starts = [pd.Timestamp(start) for start, _ in spans.values()]
    ends = [pd.Timestamp(end) for _, end in spans.values()]
    start, end = spans[level]
    return pd.Timestamp(start) > min(starts) or pd.Timestamp(end) < max(ends)


def backtest_missing_values(
    plan: ForecastPlan,
    profile: DataProfile,
) -> BacktestMissingValues | None:
    """
    Find what can make the backtest of a single series fail on its missing
    values, before the strategy is run and without the data: the profile
    holds how many values are missing, not where.

    - A missing value of the target inside a test fold does not fail:
      skforecast (0.27.0 or later) leaves it out of the metrics, and the
      explanation of the backtest counts the dates left out. Alone, it is
      not reported here.
    - A test fold predicted from a missing value fails when the estimator
      does not accept missing values, and with ForecasterEquivalentDate,
      which repeats it. So does a training window whose rows all read one
      when the plan drops them (`dropna_from_series`), also with an
      estimator that accepts missing values.
    - With the differentiation, a missing value among the last `order`
      values before a test fold fails whatever the estimator: the inverse of
      the differentiation starts from them.
    - A missing value of an exogenous column in a row that a test fold
      predicts fails when the estimator does not accept missing values;
      `dropna_from_series` only drops the training rows.

    `backtest()` checks every fold before running: the target (see
    `validate_backtest_windows`) and the exogenous columns (see
    `validate_backtest_exog`). This advice does not cover several series,
    whose backtest drops the missing values of the target per series (its
    checks cover their exogenous columns and the windows of
    ForecasterDirectMultiVariate), nor ForecasterStats and
    ForecasterFoundation.

    Parameters
    ----------
    plan : ForecastPlan
        Plan a strategy is built for.
    profile : DataProfile
        Profile of the data.

    Returns
    -------
    missing_values : BacktestMissingValues, None
        None when the backtest cannot fail on missing values.
    """

    if profile.n_series != 1 or not isinstance(profile.target, str):
        return None
    lags = plan.forecaster in AUTOREG_FORECASTERS
    if not lags and plan.forecaster != "ForecasterEquivalentDate":
        return None

    target = bool(profile.missing_target) or profile.has_gaps
    tolerant = plan.estimator in NAN_TOLERANT_ESTIMATORS
    cannot_predict = None
    if target and not lags:
        cannot_predict = f"{plan.forecaster} repeats it as a missing prediction"
    elif target and not tolerant:
        cannot_predict = (
            f"{plan.forecaster} with {plan.estimator} cannot predict from a "
            f"missing value"
        )
    exog = [
        column for column in profile.exog_columns
        if profile.missing_exog.get(column)
    ] if lags and plan.use_exog and not tolerant else []
    order = int(plan.forecaster_kwargs.get("differentiation") or 0) if lags else 0
    # With an estimator that accepts missing values, no differentiation and
    # the training rows kept, the missing values of the target fail nowhere:
    # the metrics leave out those of the test folds.
    target = target and (
        cannot_predict is not None or order > 0 or _drops_training_rows(plan)
    )
    if not target and not exog:
        return None

    return BacktestMissingValues(
        values         = target and bool(profile.missing_target),
        gaps           = target and profile.has_gaps,
        closed_days    = list(profile.closed_weekdays),
        cannot_predict = cannot_predict,
        order          = order,
        exog           = exog,
        estimator      = (
            nan_tolerant_estimator(plan, profile)
            if lags and not tolerant else None
        ),
    )


def backtest_missing_values_messages(
    missing_values: BacktestMissingValues,
    plan: ForecastPlan,
) -> list[str]:
    """
    Describe when the backtest of a plan fails on the missing values of the
    data and what avoids it, without the data: each case is worded as a
    condition, since where the values are is not known. The target and the
    exogenous columns get a message each, which keeps every one within the
    length of a notice of the MCP server.

    Parameters
    ----------
    missing_values : BacktestMissingValues
        What can make the backtest fail (see `backtest_missing_values`).
    plan : ForecastPlan
        Plan a strategy is built for.

    Returns
    -------
    messages : list of str
        Texts of the warnings of `create_cv()`: the one of the target, then
        the one of the exogenous columns, each when it applies.
    """

    messages = []
    sentences = []
    if missing_values.target:
        when = []
        if missing_values.cannot_predict is not None:
            when.append(
                f"a test fold is predicted from one, since "
                f"{missing_values.cannot_predict}"
            )
        if missing_values.order:
            when.append(
                f"one of the last {missing_values.order} value(s) before a test "
                f"fold is missing, whatever the estimator, since the inverse of "
                f"the differentiation starts from them"
            )
        if missing_values.cannot_predict is None and _drops_training_rows(plan):
            # Said of the estimators that cannot predict from them below.
            when.append(
                "every training row of a fold reads one, since "
                "`dropna_from_series` drops those rows"
            )
        listed = (
            when[0] if len(when) == 1
            else "; when ".join(when[:-1]) + "; and when " + when[-1]
        )
        what = target_missing_phrase(missing_values.values, missing_values.gaps)
        sentences.append(
            f"The target has {what}, and `backtest()` checks every test fold "
            f"before running: it raises, naming the dates, when {listed}. A "
            f"test date without a value does not raise: the metrics leave it "
            f"out."
        )
        if missing_values.cannot_predict is not None and missing_values.estimator:
            sentences.append(
                f"`dropna_from_series` only drops the training rows that read "
                f"one, and a training window left without rows raises too. "
                f"{_capitalized(tolerant_estimator_phrase(missing_values.estimator))} "
                f"{TOLERANT_ESTIMATOR_SCOPE}."
            )
        impute = "impute the target to backtest every fold."
        if missing_values.closed_days:
            # The days of the profile, which every missing timestamp falls
            # on: the longest message still fits in a notice of the server.
            sentences.append(
                f"{closed_days_remedy(weekday_names(missing_values.closed_days))}"
                f", or {impute}"
            )
        else:
            sentences.append(_capitalized(impute))
        messages.append(" ".join(sentences))
    if missing_values.exog:
        columns = _exog_columns_phrase(missing_values.exog)
        them = "it" if len(missing_values.exog) == 1 else "them"
        messages.append(
            f"The exogenous {columns} {'has' if them == 'it' else 'have'} "
            f"missing values, and {plan.forecaster} with {plan.estimator} cannot "
            f"predict from them: `backtest()` checks every test fold before "
            f"running and raises, naming the dates, when the rows it predicts "
            f"have one, and `dropna_from_series` only drops them from the "
            f"training data. "
            f"{_capitalized(tolerant_estimator_phrase(missing_values.estimator))} "
            f"predicts from them; otherwise, fill them in the data, after asking "
            f"the user, or leave {them} out of `exog_columns` when profiling."
        )

    return messages


def missing_values_advice(
    profile: DataProfile,
    forecaster: str,
    estimator: str | None,
    task_type: str,
    differentiation: int | None = None,
) -> tuple[str, str] | None:
    """
    Advise on the missing values of the data for a forecaster that predicts
    from lags (the reason and the code snippet of the preprocessing step
    `handle_missing_values`), saying only what works.

    `dropna_from_series` drops the training rows that read a missing value,
    which the plan already sets for an estimator that does not accept them:
    it neither predicts from a missing value nor scores one. With an
    estimator that does not accept them, only a prediction whose lags read
    a missing value of the target fails: `forecast()` and `backtest()`
    raise for it (ForecasterRecursiveMultiSeries leaves the series out of
    that fold of a backtest), and the advice says it as a condition, since
    where the values are is not known here. What avoids it: an estimator
    that accepts missing values (the one of the rules), filling the values
    in (after asking the user, who owns them) and, for the exogenous
    columns, leaving them out. The metrics of a backtest and of the
    evaluation of `test_size` leave out a test date without a value, and
    with the differentiation a missing value among the last values before
    a prediction fails with any estimator.

    ForecasterStats has neither an estimator to choose nor
    `dropna_from_series`: it fails on a missing value of the target among
    the dates it trains on (in a backtest, those before the last test fold
    and its gap, see `_check_evaluated_target`), and filling the values in
    is what avoids it.

    Parameters
    ----------
    profile : DataProfile
        Profile the plan is built from (without the exogenous columns when
        the plan does not use them).
    forecaster : str
        Name of the skforecast forecaster class.
    estimator : str, None
        Name of the estimator of the plan.
    task_type : str
        Forecasting task category of the plan.
    differentiation : int, default None
        Order of the differentiation of the plan.

    Returns
    -------
    advice : tuple, None
        The reason and the code snippet, or None when nothing is missing.
    """

    target = bool(profile.missing_target) or profile.has_gaps
    exog = [
        column for column in profile.exog_columns
        if profile.missing_exog.get(column)
    ]
    if not target and not exog:
        return None

    if forecaster == "ForecasterStats":
        # No estimator or `dropna_from_series` to choose: the model fails
        # on a missing value of the target that it trains on and predicts a
        # missing value from a missing exogenous value. skforecast refits it
        # in every fold of a backtest, each fold on the dates before its gap
        # and its test dates, so only the last test fold and its gap are not
        # trained on. Worded as a condition, as for the other
        # forecasters: the plan does not know where they are.
        sentences = []
        if target:
            sentences.append(
                "ForecasterStats fails on a missing value of the target among "
                "the dates it trains on: all the data in `forecast()`, the "
                "dates before the test dates of `test_size`, and in "
                "`backtest()` the dates before the last test fold and its gap "
                "(each fold trains on the dates before its gap and its test "
                "dates). The plan does not know where they are."
            )
        if exog:
            sentences.append(
                f"{'It' if target else forecaster} gives missing predictions "
                f"from a missing value of the exogenous "
                f"{_exog_columns_phrase(exog)}."
            )
        leave = (
            ", or leave the exogenous columns out of `exog_columns` when "
            "profiling" if exog else ""
        )
        sentences.append(
            f"Impute them in the data, after asking the user{leave}."
        )
        if target:
            # Said last, as for the other forecasters: it is not an error
            # that imputing avoids.
            sentences.append(
                "If a test date that it does not train on has no value, the "
                "metrics of a backtest or of `test_size` leave it out."
            )
        snippet = (
            "# Impute the missing values in the data, after asking the user,\n"
            "# for example: data[column] = data[column].interpolate()"
        )
        return " ".join(sentences), snippet

    tolerant = estimator in NAN_TOLERANT_ESTIMATORS
    suggested = None if tolerant else select_nan_tolerant_estimator(
        task_type, estimator_n_observations(task_type, profile)
    )
    phrase = tolerant_estimator_phrase(suggested)
    # Without the estimator of the plan, what the forecaster cannot do is
    # said of the estimators that do not accept missing values.
    who = (
        f"{forecaster} with {estimator}" if estimator is not None
        else f"{forecaster} with an estimator that does not accept them"
    )
    sentences = []
    if target:
        what = target_missing_phrase(bool(profile.missing_target), profile.has_gaps)
        # A backtest and the evaluation of `test_size` leave them out of
        # their metrics (per series with several). Worded as a condition:
        # where the values are is not known here, and a reader took the
        # sentence for a date that had been left out. Said last: it is not
        # an error that imputing avoids.
        scored = (
            "If a test date has no value, the metrics of a backtest or of "
            "`test_size` leave it out."
        )
        if tolerant:
            sentences.append(
                f"The target has {what}: {estimator} trains and predicts with "
                f"them."
            )
        else:
            # Only a prediction whose lags read one fails: elsewhere the
            # training rows that read one are dropped and the forecast runs,
            # which a reader took for a problem left unsolved (0.6.0 paid
            # check). Worded as a condition: the plan does not know where
            # they are. ForecasterRecursiveMultiSeries alone leaves a series
            # out of a fold of a backtest instead of raising.
            if forecaster == "ForecasterRecursiveMultiSeries":
                fails = (
                    "`forecast()` raises, naming the dates, if one is among the "
                    "last values of a series before the dates it predicts, "
                    "those that the lags read (at the end of the data or of the "
                    "training dates of `test_size`), and a backtest leaves the "
                    "series out of the folds whose predictions would read one."
                )
            else:
                fails = (
                    "`forecast()` and `backtest()` raise, naming the dates, if "
                    "one is among the last values before the dates they "
                    "predict, those that the lags read (at the end of the data, "
                    "of the training dates of `test_size` or before a test "
                    "fold)."
                )
            sentences.append(
                f"The target has {what}: `dropna_from_series` drops the "
                f"training rows that read one, but {who} cannot predict from "
                f"one. {fails} The plan does not know where they are. "
                f"{_capitalized(phrase)} predicts from them."
            )
        if differentiation:
            sentences.append(
                f"With the differentiation, a missing value among the last "
                f"{differentiation} value(s) before a prediction gives missing "
                f"predictions whatever the estimator."
            )
        if not tolerant or differentiation:
            sentences.append(
                "Imputing the target, after asking the user, avoids these "
                "errors."
            )
        sentences.append(scored)
    if exog:
        columns = _exog_columns_phrase(exog)
        if tolerant:
            sentences.append(
                f"The exogenous {columns} {'has' if len(exog) == 1 else 'have'} "
                f"missing values: {estimator} trains and predicts with them."
            )
        else:
            sentences.append(
                f"The exogenous {columns} {'has' if len(exog) == 1 else 'have'} "
                f"missing values: {who} cannot predict from them, and "
                f"`dropna_from_series` only drops the training rows that have "
                f"one. {_capitalized(phrase)} predicts from them; otherwise, fill "
                f"them in the data, after asking the user, or leave "
                f"{'it' if len(exog) == 1 else 'them'} out of `exog_columns` when "
                f"profiling."
            )

    if tolerant:
        snippet = (
            f"# {estimator} accepts missing values. Impute them only if needed,\n"
            f"# after asking the user, for example:\n"
            f"# data[column] = data[column].interpolate()"
        )
    else:
        snippet = (
            f"# Option 1: an estimator that accepts missing values, "
            f"estimator={suggested!r}\n"
            f"# Option 2: impute them in the data, after asking the user"
        )
        if exog:
            snippet += (
                "\n# Option 3: leave the exogenous columns with missing values "
                "out of exog_columns"
            )

    return " ".join(sentences), snippet
