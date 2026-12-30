################################################################################
#                       Recommendations: backtesting                           #
#                                                                              #
# Cross-validation strategy recommendation for backtesting                     #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import copy
import re
import warnings
import pandas as pd
from skforecast.exceptions import IgnoredArgumentWarning
from skforecast.model_selection import TimeSeriesFold
from .._constants import (
    AUTOREG_FORECASTERS,
    DIRECT_FORECASTERS,
    INTERVAL_RESIDUAL_BINS,
    MIN_RESIDUALS_PER_BIN,
    ML_TASK_TYPES,
)
from .._dates import aware_index
from ..schemas import DataProfile, ForecastingProfile, ForecastPlan
from ..exceptions import InvalidInputError, InvalidInputTypeError


def derive_cv_defaults(
    profile: ForecastingProfile,
    plan: ForecastPlan,
) -> dict:
    """
    Compute deterministic defaults for `TimeSeriesFold` parameters.

    Parameters
    ----------
    profile : ForecastingProfile
        Profiled dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan.

    Returns
    -------
    cv_params : dict
        Dictionary of `TimeSeriesFold` keyword arguments with
        recommended defaults.
    """

    steps = plan.steps
    initial_train_size = default_initial_train_size(profile, plan)["value"]

    return {
        "steps": steps,
        "initial_train_size": initial_train_size,
        # Train once, as skforecast does by default: refitting in every fold
        # multiplies the cost by the number of folds, which grows with the
        # series length (hours for a direct forecaster on hourly data).
        "refit": False,
        "fixed_train_size": False,
        "gap": 0,
        "fold_stride": None,
        "skip_folds": None,
        "allow_incomplete_fold": True,
    }


def default_initial_train_size(
    profile: ForecastingProfile,
    plan: ForecastPlan,
) -> dict:
    """
    Compute the default `initial_train_size` of a strategy and the rule
    that fixed it, so the result of `create_cv()` can say why.

    The default is 70% of the observations, raised to the minimum the
    forecaster of the plan needs (`_compute_min_train_size`) and then
    lowered so that two folds of `steps` remain; the last bound wins. It
    is written as a date when the data has dates and a frequency.

    Parameters
    ----------
    profile : ForecastingProfile
        Profiled dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan.

    Returns
    -------
    default : dict
        `value` (the default, a date string or a number of observations),
        `position` (the same as a number of observations), `rule`
        (`'share'`, `'minimum'` or `'two_folds'`, the last one applied),
        and the numbers of the rules: `n_observations`, `share` (70% of
        them), `minimum` (what the rule reserves for the forecaster),
        `needed` (the fewest observations skforecast runs it with, None
        without a window), `window_size` (None without one) and `steps`.
    """

    span_index_length = profile.data_profile.span_index_length
    steps = plan.steps

    # Compute initial_train_size as an integer first (with floor/ceiling)
    share = int(0.7 * span_index_length)
    position = share
    rule = "share"
    min_train_size = _compute_min_train_size(plan)
    if min_train_size > position:
        position = min_train_size
        rule = "minimum"

    # Ensure initial_train_size leaves room for at least 2 folds
    max_train_size = span_index_length - 2 * steps
    if 0 < max_train_size < position:
        position = max_train_size
        rule = "two_folds"

    # Convert to a date string when datetime info is available
    value = _position_to_date(
        position=position,
        start_date=profile.data_profile.span_start_date,
        frequency=profile.data_profile.frequency,
        time_zone=profile.data_profile.time_zone,
        with_time=profile.data_profile.dates_have_time,
    )

    # What skforecast needs to run, which is less than the minimum the rule
    # reserves: more than the window, plus the steps for a direct
    # forecaster (`first_window_issue`). None without a window.
    window_size = plan_window_size(plan)
    needed = None
    if window_size is not None:
        needed = window_size + (steps if plan.forecaster in DIRECT_FORECASTERS else 1)

    return {
        "value": value,
        "position": position,
        "rule": rule,
        "n_observations": span_index_length,
        "share": share,
        "minimum": min_train_size,
        "needed": needed,
        "window_size": window_size,
        "steps": steps,
    }


def check_default_folds_fit(
    plan: ForecastPlan,
    data_profile: DataProfile,
) -> None:
    """
    Raise when the data cannot hold two folds of `steps` after the default
    `initial_train_size`.

    `default_initial_train_size` lowers the default so that two folds of
    `steps` remain, a bound that does not apply when `steps` is at least
    half the observations: the default then falls outside the data and
    skforecast rejects an `initial_train_size` that the caller did not
    pass. Checked before the strategy is built, when `initial_train_size`
    is left to the default.

    Parameters
    ----------
    plan : ForecastPlan
        Plan of the strategy.
    data_profile : DataProfile
        Profile of the data.

    Returns
    -------
    None
    """
    n_observations = data_profile.span_index_length
    steps = plan.steps
    if n_observations - 2 * steps >= 1:
        return

    # The longest horizon whose two folds leave the first training window
    # the forecaster needs (`training_length_needed`, which grows with the
    # steps of a direct forecaster), one observation without a window.
    needed = training_length_needed(plan)
    if needed is None:
        max_steps = (n_observations - 1) // 2
    elif plan.forecaster in DIRECT_FORECASTERS:
        max_steps = (n_observations - (needed[0] - steps)) // 3
    else:
        max_steps = (n_observations - needed[0]) // 2
    fewer = (
        f"Keeping the rest of the plan, at most {max_steps} `steps` leave two "
        f"folds and the first training window it needs: make a plan with that "
        f"horizon, or use more data. "
        if max_steps >= 1 else "Use more data. "
    )
    raise InvalidInputError(
        f"The data has {n_observations} observations, too few for a backtest "
        f"of {steps} steps: its two folds take {2 * steps}, and at least one "
        f"observation is needed before them to train on.",
        code  = "insufficient_data",
        field = "plan",
        hint  = (
            f"{fewer}To evaluate a single window, the last `steps` "
            f"observations, use `forecast` with `test_size` instead: one "
            f"hold-out, not a backtest."
        ),
    )


def cv_fields_without_effect(
    overridden: list[str],
    cv: TimeSeriesFold,
    plan: ForecastPlan | None,
) -> list[str]:
    """
    Return the strategy parameters the user passed that have no effect on
    the forecaster that runs, so they are not reported as requested.

    Parameters
    ----------
    overridden : list of str
        Names of the parameters the user passed to `create_cv()`.
    cv : TimeSeriesFold
        Splitter with the parameters as they were given.
    plan : ForecastPlan, None
        Plan that runs the strategy. None for the strategy shared by the
        candidates of a comparison, each with its own forecaster.

    Returns
    -------
    without_effect : list of str
        `refit` and `fixed_train_size` when the model is not trained
        (`ForecasterFoundation`); for `ForecasterStats`, which skforecast
        always refits (`cv_as_executed`), `fixed_train_size` when `refit` is
        falsy and `refit` when the window that runs is the fixed one with
        or without it; `fixed_train_size` when any other forecaster is
        trained once. Empty for a comparison
        (`plan=None`), where the effect depends on each candidate.
    """

    if plan is None:
        # The candidates of a comparison have their own forecasters, and
        # the effect depends on each: a window that does nothing for one
        # trained once is the one ForecasterStats is refitted on. Nothing
        # is reported as without effect; the comparison states how each
        # kind of candidate runs the strategy.
        ineffective = set()
    elif plan.task_type == "foundation":
        ineffective = {"refit", "fixed_train_size"}
    elif plan.forecaster == "ForecasterStats":
        # skforecast refits it in every fold whatever `refit` says, on a
        # fixed window when `refit` is falsy and on the window given
        # otherwise. A parameter has no effect when the strategy that runs
        # is the same without it: `fixed_train_size` when `refit` is falsy,
        # and `refit` when the window it selects is the fixed one anyway.
        executed = cv_as_executed(cv, plan.forecaster)
        ineffective = set()
        if not cv.refit:
            ineffective.add("fixed_train_size")
        if not cv.refit or executed.fixed_train_size:
            ineffective.add("refit")
    elif not cv.refit:
        # The window type only matters when the forecaster is refitted.
        ineffective = {"fixed_train_size"}
    else:
        ineffective = set()

    return [name for name in overridden if name in ineffective]


def _quoted_names(names: list[str]) -> str:
    """Write parameter names as code, joined as an English list."""
    quoted = [f"`{name}`" for name in names]
    if len(quoted) <= 2:
        return " and ".join(quoted)

    return ", ".join(quoted[:-1]) + f" and {quoted[-1]}"


def build_cv_defaults_explanation(
    default: dict,
    cv_config: dict,
    plan: ForecastPlan | None,
    overridden: list[str],
    without_effect: list[str],
    llm_configured: bool = False,
    created_for: ForecastPlan | None = None,
    n_observations: int | None = None,
    created_for_row: str | None = None,
) -> str:
    """
    Explain why the parameters of a strategy that the user did not pass
    have their value, and name the ones the user passed.

    The explanation of a strategy (`build_cv_explanation`) states what it
    is; this text states where each value comes from. Only the defaults
    with a rule get a reason: `initial_train_size` and `refit`.

    Parameters
    ----------
    default : dict
        Default `initial_train_size` and the rule that fixed it, as
        returned by `default_initial_train_size` for the plan the strategy
        was created for.
    cv_config : dict
        Resolved parameters of the strategy as it runs (`n_folds`).
    plan : ForecastPlan, None
        Plan that runs the strategy. None for the strategy shared by the
        candidates of a comparison.
    overridden : list of str
        Names of the parameters the user passed to `create_cv()`.
    without_effect : list of str
        Names in `overridden` without effect, see
        `cv_fields_without_effect`.
    llm_configured : bool, default False
        Whether the LLM of `create_cv(prompt=...)` set the parameters the
        user did not pass. No default is explained then: its reasoning,
        which the explanation of the strategy starts with, does it.
    created_for : ForecastPlan, default None
        Plan the strategy was created for, when it is not the one that
        runs it: the default depended on that plan.
    n_observations : int, default None
        Observations of the data the strategy runs on. When they are not
        the ones it was created on, the text says so: the default was
        computed on those.
    created_for_row : str, default None
        Row of a comparison that runs `created_for`. When given, the text
        names it, so the plan is not looked for in another row.

    Returns
    -------
    explanation : str
        Sentences joined by a space. Empty when there is nothing to say.
    """

    parts: list[str] = []
    trains = plan is None or plan.task_type != "foundation"
    forecaster = plan.forecaster if plan is not None else None
    if created_for is not None:
        estimator = f" + {created_for.estimator}" if created_for.estimator else ""
        # A comparison has no plan of its own: its candidates have theirs.
        which = "another plan" if plan is not None else "the plan"
        same_model = (
            plan is not None
            and plan.forecaster == created_for.forecaster
            and plan.estimator == created_for.estimator
        )
        # The same forecaster and estimator: what differs is the horizon,
        # the lags, the window features or the differentiation order.
        detail = (
            f"{created_for.forecaster}{estimator} with another configuration"
            if same_model else f"{created_for.forecaster}{estimator}"
        )
        if plan is None and created_for_row is not None:
            which = f"the plan of row '{created_for_row}'"
        parts.append(f"The strategy was created for {which} ({detail}).")

    # A reason is given only for a value that is the default: a result
    # whose splitter was changed after `create_cv()` keeps its list of
    # names, so each value is checked against what runs.
    runs_default_size = (
        "initial_train_size" not in cv_config
        or str(cv_config["initial_train_size"])
        in (str(default["value"]), str(default["position"]))
    )
    if (
        not llm_configured
        and "initial_train_size" not in overridden
        and runs_default_size
    ):
        steps = default["steps"]
        steps_text = f"{steps} step{'s' if steps != 1 else ''}"
        lead = (
            "Initial training size by default:" if trains
            else "First fold start by default:"
        )
        # The rule reserves more than skforecast needs: the window plus
        # the steps (or twice the steps), where a recursive forecaster runs
        # with one observation more than its window.
        reserves = (
            "the rule reserves for the forecaster of that plan"
            if created_for is not None
            else "the rule reserves for the forecaster"
        )
        share = (
            f"70% of the {default['n_observations']} observations "
            f"({default['share']})"
        )
        date = (
            f", up to {default['value']}"
            if isinstance(default["value"], str) else ""
        )
        window_size = default["window_size"]
        if window_size and default["minimum"] == window_size + steps:
            minimum = f"its window of {window_size} plus the {steps_text}"
        else:
            minimum = f"twice the {steps_text}"
        raised = default["minimum"] > default["share"]
        if default["rule"] == "share":
            parts.append(f"{lead} {share}{date}.")
        elif default["rule"] == "minimum":
            parts.append(
                f"{lead} {share} is less than what {reserves}, so it is "
                f"raised to {default['position']}, {minimum}{date}."
            )
        else:
            start = (
                f"the {default['minimum']} observations {reserves} ({minimum})"
                if raised else share
            )
            sentence = (
                f"{lead} {start} is lowered to {default['position']} so that "
                f"two folds of {steps_text} remain{date}."
            )
            # Said only when the backtest cannot run, as `create_cv()` warns.
            needed = default.get("needed")
            if needed is not None and default["position"] < needed:
                whose = (
                    "the forecaster of that plan" if created_for is not None
                    else "the forecaster"
                )
                sentence += (
                    f" That is less than the {needed} observations {whose} "
                    f"needs to run."
                )
            parts.append(sentence)
        if n_observations is not None and n_observations != default["n_observations"]:
            parts.append(
                f"It was computed when the strategy was created, on "
                f"{default['n_observations']} observations; the data it runs on "
                f"have {n_observations}."
            )

    refit_is_default = (
        not llm_configured
        and "refit" not in overridden
        and trains
        and forecaster != "ForecasterStats"
        and not cv_config.get("refit")
    )
    if refit_is_default:
        n_folds = cv_config.get("n_folds")
        folds = (
            f"the {n_folds} fold{'s' if n_folds != 1 else ''}" if n_folds
            else "the number of folds"
        )
        # In a comparison the sentence is about the shared strategy: a
        # ForecasterStats candidate is refitted in every fold and a
        # foundation one is not trained, which the comparison states.
        subject = "Trained once" if plan is not None else "The shared strategy trains once"
        parts.append(
            f"{subject} by default: refitting in every fold would "
            f"multiply the training cost by {folds}."
        )

    requested = [name for name in overridden if name not in without_effect]
    if requested:
        parts.append(f"{_quoted_names(requested)} as requested.")
    ineffective = [name for name in overridden if name in without_effect]
    if ineffective:
        verb = "was passed but has" if len(ineffective) == 1 else "were passed but have"
        parts.append(
            f"{_quoted_names(ineffective)} {verb} no effect on this forecaster."
        )

    return " ".join(parts)


def resolve_cv_provenance(
    created_profile: ForecastingProfile,
    created_plan: ForecastPlan,
    cv: TimeSeriesFold,
    cv_config: dict,
    plan: ForecastPlan | None,
    overridden: list[str],
    llm_configured: bool,
    n_observations: int | None = None,
    created_for_row: str | None = None,
) -> tuple[list[str], str]:
    """
    Resolve, for the plan that runs a strategy of `create_cv()`, which of
    the parameters the user passed have no effect and the text that
    explains where the values come from.

    `create_cv()` calls it with its own plan; `backtest()` and `compare()`
    call it with the plan that runs the strategy, which can be another
    one: the effect of `refit` and `fixed_train_size` depends on the
    forecaster, while the default `initial_train_size` was computed for
    the plan of `create_cv()`, and the text says so.

    Parameters
    ----------
    created_profile : ForecastingProfile
        Profile the strategy was created from (`CVResult.profile`).
    created_plan : ForecastPlan
        Plan the strategy was created for (`CVResult.plan`).
    cv : TimeSeriesFold
        Splitter with the parameters as they were given.
    cv_config : dict
        Resolved parameters of the strategy as it runs.
    plan : ForecastPlan, None
        Plan that runs the strategy. None for the strategy shared by the
        candidates of a comparison.
    overridden : list of str
        Names of the parameters the user passed to `create_cv()`.
    llm_configured : bool
        Whether the LLM of `create_cv(prompt=...)` set the others.
    n_observations : int, default None
        Observations of the data the strategy runs on, when they may not
        be the ones it was created on (`backtest()`, `compare()`).
    created_for_row : str, default None
        Row of a comparison that runs the plan the strategy was created
        for, which the text names. None when no row runs it.

    Returns
    -------
    without_effect : list of str
        Names in `overridden` without effect, see
        `cv_fields_without_effect`.
    defaults_explanation : str
        Text of `build_cv_defaults_explanation`.
    """

    without_effect = cv_fields_without_effect(overridden, cv, plan)
    # The default depended on these decisions of the plan and on no other:
    # a plan that only changes the metric or the interval is the same one
    # for the strategy.
    same_plan = plan is not None and all(
        getattr(plan, name) == getattr(created_plan, name)
        for name in ("forecaster", "estimator", "task_type", "steps", "forecaster_kwargs")
    )
    defaults_explanation = build_cv_defaults_explanation(
        default         = default_initial_train_size(created_profile, created_plan),
        cv_config       = cv_config,
        plan            = plan,
        overridden      = overridden,
        without_effect  = without_effect,
        llm_configured  = llm_configured,
        created_for     = None if same_plan else created_plan,
        n_observations  = n_observations,
        created_for_row = created_for_row,
    )

    return without_effect, defaults_explanation


def build_cv_explanation(
    cv_params: dict,
    n_observations: int,
    n_folds: int,
    trains: bool = True,
    n_fits: int | None = None,
    forecaster: str | None = None,
    inference_windows: int | None = None,
    last_fold_steps: int | None = None,
) -> str:
    """
    Build a human-readable explanation of the cross-validation strategy.

    Parameters
    ----------
    cv_params : dict
        Resolved `TimeSeriesFold` parameters.
    n_observations : int
        Total number of observations in the dataset.
    n_folds : int
        Number of folds produced by the configuration.
    trains : bool, default True
        Whether the forecaster is trained. A foundation model is not: each
        fold forecasts from the observations before it, so the training
        window and the refit settings do not apply and are not described.
    n_fits : int, default None
        Number of folds in which the forecaster is trained, see
        `count_cv_fits`. Stated when the forecaster is refitted. None when
        unknown.
    forecaster : str, default None
        Name of the forecaster the strategy is applied to. For a direct
        forecaster, which fits one estimator per step, the total number of
        estimator fits is also stated, and for `ForecasterStats` that it is
        refitted in every fold (see `cv_as_executed`). None when the
        strategy is shared by several forecasters.
    inference_windows : int, default None
        Number of inference windows of a foundation model (one per series
        and fold, see `count_inference_windows`), stated when `trains` is
        False. None when unknown.
    last_fold_steps : int, default None
        Steps the last fold predicts. Stated next to the number of folds
        when it is fewer than `steps` (an incomplete last fold), so the
        folds are not all read as full horizons. None when unknown.

    Returns
    -------
    explanation : str
        Multi-sentence description of the CV configuration.
    """

    initial_train_size = cv_params["initial_train_size"]
    steps = cv_params["steps"]
    refit = cv_params["refit"]
    fixed_train_size = cv_params["fixed_train_size"]
    gap = cv_params["gap"]
    folds_desc = f"{n_folds} folds"
    if last_fold_steps is not None and 0 < last_fold_steps < steps:
        step_word = "step" if last_fold_steps == 1 else "steps"
        folds_desc += f" (the last one has only {last_fold_steps} {step_word})"

    if not trains:
        if isinstance(initial_train_size, str):
            first_desc = f"First fold forecasts from the data up to {initial_train_size}"
        else:
            pct = round(100 * initial_train_size / n_observations)
            first_desc = (
                f"First fold forecasts from {pct}% of data "
                f"({initial_train_size} observations)"
            )
        parts = [
            first_desc,
            "no training (each fold forecasts from the observations before it)",
            f"{steps}-step horizon",
        ]
        if n_folds > 0:
            parts.append(folds_desc)
        if gap > 0:
            parts.append(f"gap of {gap} observations")
        explanation = ", ".join(parts) + "."
        if inference_windows is not None:
            explanation += (
                f" The model forecasts each series in each fold where it "
                f"has data (up to {inference_windows} inference windows)."
            )
        return explanation

    if isinstance(initial_train_size, str):
        train_desc = f"Initial training up to {initial_train_size}"
    else:
        pct = round(100 * initial_train_size / n_observations)
        train_desc = (
            f"Using {pct}% of data ({initial_train_size} observations) for"
            f" initial training"
        )
    trainings = f" ({n_fits} trainings)" if n_fits is not None else ""
    if refit is True:
        refit_desc = f"refit every fold{trainings}"
    elif isinstance(refit, int) and not isinstance(refit, bool) and refit > 0:
        refit_desc = f"refit every {refit} folds{trainings}"
    else:
        refit_desc = "trained once (no refit)"

    # The window type only matters when the forecaster is refitted.
    parts = [train_desc]
    if refit_desc != "trained once (no refit)":
        parts.append("fixed window" if fixed_train_size else "expanding window")
    parts += [refit_desc, f"{steps}-step horizon"]

    if n_folds > 0:
        parts.append(folds_desc)

    if gap > 0:
        parts.append(f"gap of {gap} observations")

    explanation = ", ".join(parts) + "."
    if forecaster == "ForecasterStats":
        explanation += (
            " ForecasterStats is refitted in every fold whatever `refit` "
            "says: skforecast requires it for ARIMA models."
        )
    if forecaster in DIRECT_FORECASTERS and n_fits is not None:
        explanation += (
            f" {forecaster} fits one estimator per step, so each training "
            f"fits {steps} estimators "
            f"({count_estimator_fits(n_fits, forecaster, steps)} fits in all)."
        )

    return explanation


def _local_index(
    start_date: str,
    n_observations: int,
    frequency: str,
    time_zone: str | None,
) -> pd.DatetimeIndex:
    """
    Rebuild the dates of the data, as local times without time zone.

    Without a time zone it is the regular grid from `start_date`. With one,
    the grid is built in that zone and its local times are returned: they
    skip an hour at the spring daylight saving change and repeat one in
    autumn, as the dates of the data do, so the position of a date is the
    one it has in the data. A zone pandas cannot use gives the regular grid.
    """
    aware = aware_index(start_date, n_observations, frequency, time_zone)
    if aware is None:
        return pd.date_range(
            start=start_date, periods=n_observations, freq=frequency
        )

    return aware.tz_localize(None)


def _split_folds(
    cv: TimeSeriesFold,
    n_observations: int,
    start_date: str | None = None,
    frequency: str | None = None,
    time_zone: str | None = None,
) -> list:
    """
    Split a throwaway index the way a cross-validation splitter would.

    Builds a throwaway index of the given length and runs `cv.split` on
    it, so folds and refits can be counted before any data is loaded. A
    date-based `initial_train_size` (string or pandas Timestamp) needs a
    DatetimeIndex so `cv.split` can locate the split date; integer sizes
    are split on a plain RangeIndex. This is the single place where a
    date-based `initial_train_size` is checked against the dataset.

    The `window_size` of `cv` is unset here (no forecaster attached yet),
    so skforecast emits an `IgnoredArgumentWarning` about the last window.
    It is irrelevant for counting folds and is suppressed. The `verbose`
    setting of `cv` is also temporarily disabled so a user-supplied
    splitter does not print its fold report, and restored on exit.

    Parameters
    ----------
    cv : TimeSeriesFold
        Configured cross-validation fold splitter.
    n_observations : int
        Number of observations spanned by the dataset.
    start_date : str, default None
        First date of the dataset, used to build a DatetimeIndex when
        `cv.initial_train_size` is a date string or a pandas Timestamp.
        Required in that case; a `ValueError` is raised otherwise.
    frequency : str, default None
        Index frequency, used together with `start_date` to build the
        DatetimeIndex. Required when `cv.initial_train_size` is a date;
        without it the split date cannot be located on the real index, so
        a `ValueError` is raised rather than counting folds on a guessed
        index.
    time_zone : str, default None
        Time zone of the dates of the dataset (`DataProfile.time_zone`),
        to place a date on their local times (see `_local_index`), or on
        the dates in their zone when the date has a time zone of its own.

    Returns
    -------
    folds : list
        Folds as returned by `cv.split(as_pandas=False)`; the last element
        of each fold says whether the forecaster is trained in it.
    """
    its = cv.initial_train_size
    if isinstance(its, (str, pd.Timestamp)):
        if start_date is None or frequency is None:
            raise InvalidInputError(
                f"`initial_train_size` is a date ({its!r}) but the dataset has "
                f"no datetime index with a known frequency, so the split date "
                f"cannot be located. Pass an integer number of observations "
                f"instead.",
                field = "initial_train_size",
            )
        if isinstance(its, str):
            try:
                pd.Timestamp(its)
            except (ValueError, TypeError) as exc:
                raise InvalidInputError(
                    f"`initial_train_size` date {its!r} could not be parsed. "
                    f"Use an ISO date such as '2023-03-01'.",
                    field = "initial_train_size",
                ) from exc
        index = pd.date_range(
                    start   = start_date,
                    periods = n_observations,
                    freq    = frequency,
                )
        # skforecast places a date by the frequency of the index, which the
        # local times of a zone with daylight saving changes do not keep:
        # the date is counted on them here, as the backtesting script
        # counts it on the data (`_cv_in_time_zone`).
        local = _local_index(start_date, n_observations, frequency, time_zone)
        date = pd.Timestamp(its)
        aware = None
        if date.tz is not None:
            aware = aware_index(start_date, n_observations, frequency, time_zone)
        if aware is not None:
            # A date with its own time zone is placed by skforecast on the
            # dates in their zone, as in the script, which gets it as given.
            index = aware
        elif (
            not local.equals(index)
            and date.tz is None
            and local[0] <= date <= local[-1]
        ):
            cv = copy.deepcopy(cv)
            cv.set_params({"initial_train_size": int((local <= date).sum())})
            index = pd.RangeIndex(n_observations)
    else:
        index = pd.RangeIndex(n_observations)

    # `cv` may be user-supplied with `verbose=True`, in which case `split`
    # prints a full fold report. Counting folds is an internal diagnostic,
    # so silence it and restore the original setting afterwards.
    original_verbose = cv.verbose
    cv.verbose = False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", category=IgnoredArgumentWarning)
            folds = cv.split(X=index, as_pandas=False)
    finally:
        cv.verbose = original_verbose

    return folds



def count_cv_folds(
    cv: TimeSeriesFold,
    n_observations: int,
    start_date: str | None = None,
    frequency: str | None = None,
    time_zone: str | None = None,
) -> int:
    """
    Count the folds a cross-validation splitter produces over a dataset.

    A date-based `initial_train_size` is checked against the dataset here,
    for splitters built by `build_cv` as well as for user-supplied ones
    described by `resolve_cv_config`.

    Parameters
    ----------
    cv : TimeSeriesFold
        Configured cross-validation fold splitter.
    n_observations : int
        Number of observations spanned by the dataset.
    start_date : str, default None
        First date of the dataset. Required when `cv.initial_train_size`
        is a date string or a pandas Timestamp.
    frequency : str, default None
        Index frequency. Required when `cv.initial_train_size` is a date.
    time_zone : str, default None
        Time zone of the dates (`DataProfile.time_zone`).

    Returns
    -------
    n_folds : int
        Number of folds produced by the configuration.
    """

    return len(_split_folds(cv, n_observations, start_date, frequency, time_zone))


def count_cv_fits(
    cv: TimeSeriesFold,
    n_observations: int,
    start_date: str | None = None,
    frequency: str | None = None,
    time_zone: str | None = None,
) -> int:
    """
    Count how many folds train the forecaster under a splitter.

    Reads the training flag that `TimeSeriesFold.split` sets on each fold:
    the first fold always trains, and the rest follow `refit` (never with
    False, every fold with True, every n folds with an integer).

    Parameters
    ----------
    cv : TimeSeriesFold
        Configured cross-validation fold splitter.
    n_observations : int
        Number of observations spanned by the dataset.
    start_date : str, default None
        First date of the dataset. Required when `cv.initial_train_size`
        is a date string or a pandas Timestamp.
    frequency : str, default None
        Index frequency. Required when `cv.initial_train_size` is a date.
    time_zone : str, default None
        Time zone of the dates (`DataProfile.time_zone`).

    Returns
    -------
    n_fits : int
        Number of folds in which the forecaster is trained.
    """

    folds = _split_folds(cv, n_observations, start_date, frequency, time_zone)

    return sum(bool(fold[-1]) for fold in folds)


def count_estimator_fits(
    n_fits: int,
    forecaster: str,
    steps: int,
    n_folds: int | None = None,
) -> int:
    """
    Count the estimator fits of a backtest, the measure of its cost.

    Parameters
    ----------
    n_fits : int
        Number of folds in which the forecaster is trained, see
        `count_cv_fits`.
    forecaster : str
        Name of the skforecast forecaster class.
    steps : int
        Forecast horizon of each fold.
    n_folds : int, default None
        Number of folds of the strategy, see `count_cv_folds`. skforecast
        refits `ForecasterStats` in every fold whatever `refit` says (see
        `cv_as_executed`), so its count is `n_folds` when given. None when
        `n_fits` already counts the folds of the strategy as executed.

    Returns
    -------
    estimator_fits : int
        Number of times an estimator is fitted: `n_fits * steps` for the
        direct forecasters, which fit one estimator per step, 0 for
        `ForecasterFoundation` (never trained) and
        `ForecasterEquivalentDate` (no estimator), `n_folds` (or `n_fits`
        when it is None) for `ForecasterStats`, and `n_fits` otherwise.
    """

    if forecaster in ("ForecasterFoundation", "ForecasterEquivalentDate"):
        return 0
    if forecaster in DIRECT_FORECASTERS:
        return n_fits * steps
    if forecaster == "ForecasterStats" and n_folds is not None:
        return n_folds

    return n_fits


def count_inference_windows(
    n_folds: int,
    n_series: int,
    forecaster: str,
) -> int:
    """
    Count the inference windows of a backtest, the measure of the cost of a
    foundation model.

    A foundation model is never trained: it loads its weights once and
    forecasts each series in each fold, so its time grows with the number
    of series times the number of folds.

    Parameters
    ----------
    n_folds : int
        Number of folds of the strategy, see `count_cv_folds`.
    n_series : int
        Number of series of the data.
    forecaster : str
        Name of the skforecast forecaster class.

    Returns
    -------
    inference_windows : int
        `n_folds * n_series` for `ForecasterFoundation`, 0 for any other
        forecaster (their cost is counted in estimator fits, see
        `count_estimator_fits`). With long data whose series start on
        different dates, a series absent from a fold is counted all the
        same, so it is an upper bound.
    """

    if forecaster != "ForecasterFoundation":
        return 0

    return n_folds * n_series


def count_trainings(
    n_fits: int,
    forecaster: str,
    n_folds: int,
) -> int:
    """
    Count the trainings of a forecaster in a backtest, as skforecast runs
    it.

    Parameters
    ----------
    n_fits : int
        Number of folds in which a forecaster is trained under the
        strategy, see `count_cv_fits`.
    forecaster : str
        Name of the skforecast forecaster class.
    n_folds : int
        Number of folds of the strategy, see `count_cv_folds`.

    Returns
    -------
    trainings : int
        0 for `ForecasterFoundation` (never trained), `n_folds` for
        `ForecasterStats` (refitted in every fold whatever `refit` says,
        see `cv_as_executed`), and `n_fits` otherwise. It is the `n_fits`
        of the `cv_config` of the backtest of that forecaster.
    """

    if forecaster == "ForecasterFoundation":
        return 0
    if forecaster == "ForecasterStats":
        return n_folds

    return n_fits


def cv_as_executed(
    cv: TimeSeriesFold,
    forecaster: str | None,
) -> TimeSeriesFold:
    """
    Return the splitter that skforecast runs for a forecaster.

    `backtesting_stats` refits in every fold unless all the estimators are
    `skforecast.stats.Sarimax`, and `ForecasterStats` plans always use
    `Arima`: a `refit` other than `True` (or 1) is replaced by `True`, with
    the warning silenced by `suppress_warnings=True` in the script. The
    script writes `fixed_train_size` only when `refit` is set, so after a
    `refit=False` the training window has the fixed size that is the
    default of `TimeSeriesFold`. The copy returned states both, so the
    script, `cv_config` and the explanation describe what runs; the
    metrics do not change. Any other forecaster runs `cv` as it is.

    Parameters
    ----------
    cv : TimeSeriesFold
        Configured cross-validation fold splitter. It is not modified.
    forecaster : str, None
        Name of the forecaster the strategy is applied to. None when the
        strategy is shared by several forecasters.

    Returns
    -------
    cv : TimeSeriesFold
        `cv` itself, or for `ForecasterStats` with a `refit` other than
        `True` (or 1) a shallow copy with `refit=True` and the
        `fixed_train_size` that runs.
    """

    if forecaster != "ForecasterStats" or cv.refit == 1:
        return cv

    executed = copy.copy(cv)
    executed.fixed_train_size = bool(cv.fixed_train_size) if cv.refit else True
    executed.refit = True

    return executed


def build_cv(
    cv_params: dict,
    data_profile: DataProfile,
    min_folds: int = 2,
) -> TimeSeriesFold:
    """
    Build a `TimeSeriesFold` from resolved parameters and validate it.

    Single construction path shared by `create_cv` (deterministic defaults
    plus explicit overrides) and the LLM configuration loop, so a
    configuration accepted in one place cannot fail in the other. Resolves
    `initial_train_size` (a fraction becomes an absolute count, a pandas
    Timestamp becomes a date string), builds the splitter and counts the
    folds it produces over the dataset with `count_cv_folds`, which also
    checks that a date-based size can be located on the dataset index. A
    `ValueError` is raised when fewer than `min_folds` folds result.

    An argument that `TimeSeriesFold` rejects raises `InvalidInputError`
    (`InvalidInputTypeError` for a wrong type) naming it in `field` when
    its message names a single one, and a list of `skip_folds` with
    indexes beyond the folds of the strategy, which `TimeSeriesFold`
    ignores, raises too.

    Parameters
    ----------
    cv_params : dict
        Resolved `TimeSeriesFold` parameters with keys `'steps'`,
        `'initial_train_size'`, `'refit'`, `'fixed_train_size'`, `'gap'`,
        `'fold_stride'`, `'skip_folds'` and `'allow_incomplete_fold'`. Keys
        starting with an underscore (such as the LLM `'_reasoning'`) are
        ignored. `'initial_train_size'` is normalised in place.
    data_profile : DataProfile
        Profile of the dataset the splitter is applied to.
    min_folds : int, default 2
        Minimum number of folds the configuration must produce.

    Returns
    -------
    cv : TimeSeriesFold
        Validated fold splitter.
    """

    cv_params["initial_train_size"] = _resolve_initial_train_size(
        value        = cv_params["initial_train_size"],
        data_profile = data_profile,
    )

    try:
        cv = TimeSeriesFold(
            steps                 = cv_params["steps"],
            initial_train_size    = cv_params["initial_train_size"],
            refit                 = cv_params["refit"],
            fixed_train_size      = cv_params["fixed_train_size"],
            gap                   = cv_params["gap"],
            fold_stride           = cv_params.get("fold_stride"),
            skip_folds            = cv_params.get("skip_folds"),
            allow_incomplete_fold = cv_params.get("allow_incomplete_fold", True),
            verbose               = False,
        )

        n_folds = count_cv_folds(
                      cv             = cv,
                      n_observations = data_profile.span_index_length,
                      start_date     = data_profile.span_start_date,
                      frequency      = data_profile.frequency,
                      time_zone      = data_profile.time_zone,
                  )
    except InvalidInputError:
        raise
    except (ValueError, TypeError) as exc:
        raise _strategy_error(exc) from exc

    _check_skip_folds(cv, data_profile)
    if n_folds < min_folds:
        public_params = {
            key: value for key, value in cv_params.items()
            if not key.startswith("_")
        }
        raise InvalidInputError(
            f"The resolved CV configuration produces only "
            f"{n_folds} fold(s). At least {min_folds} are required. "
            f"Resolved parameters: {public_params}.",
            code = "insufficient_data",
            hint = (
                f"To evaluate a single window, the last `steps` observations, "
                f"use `forecast` with `test_size` instead: one hold-out, not a "
                f"backtest. A backtest needs at least {min_folds} folds: a "
                f"smaller `initial_train_size` (or leave it out for the "
                f"default), a smaller `fold_stride` or a plan with fewer "
                f"`steps`."
            ),
        )

    return cv


# Arguments of `TimeSeriesFold` that its error messages name in backticks.
_CV_ARGUMENT = re.compile(
    r"`(initial_train_size|fold_stride|gap|skip_folds|refit|fixed_train_size"
    r"|allow_incomplete_fold|steps)\b"
)


def _strategy_error(exc: Exception) -> InvalidInputError:
    """
    Turn an error of skforecast while it builds or splits a cross-validation
    strategy into an `InvalidInputError` naming the argument at fault.

    `TimeSeriesFold` checks its arguments (`gap >= 0`, `fold_stride >= 1`,
    an `initial_train_size` inside the data, ...) with a `ValueError` or a
    `TypeError` of its own; the message, which quotes sizes and dates of
    the index but no value of the data, is kept on one line, and a
    `TypeError` stays one (`InvalidInputTypeError`).
    """
    message = " ".join(str(exc).split()) or type(exc).__name__
    # A message that names several arguments (`initial_train_size + gap`)
    # does not say which one to change.
    named = set(_CV_ARGUMENT.findall(message))
    error_class = (
        InvalidInputTypeError if isinstance(exc, TypeError) else InvalidInputError
    )
    field = named.pop() if len(named) == 1 else None
    # The folds are the remedy only when the strategy does not fit in the
    # data; a value `TimeSeriesFold` rejects by itself (`gap=-1`,
    # `refit='yes'`) is fixed in its own argument.
    if field not in (None, "initial_train_size", "steps"):
        hint = f"Pass a value that `TimeSeriesFold` accepts for `{field}`."
    else:
        hint = (
            "Change the arguments of the strategy (`initial_train_size`, "
            "`fold_stride`, `gap`, `skip_folds`) or the `steps` of the plan "
            "so that at least two folds fit in the data."
        )

    return error_class(
        f"The cross-validation strategy cannot be built: {message}",
        field = field,
        hint  = hint,
    )


def _check_skip_folds(cv: TimeSeriesFold, data_profile: DataProfile) -> None:
    """
    Reject a list of `skip_folds` with indexes beyond the folds of `cv`,
    which `TimeSeriesFold` ignores without an error.
    """
    skip_folds = cv.skip_folds
    if not isinstance(skip_folds, list) or not skip_folds:
        return
    unskipped = copy.copy(cv)
    unskipped.skip_folds = None
    n_folds = count_cv_folds(
                  cv             = unskipped,
                  n_observations = data_profile.span_index_length,
                  start_date     = data_profile.span_start_date,
                  frequency      = data_profile.frequency,
                  time_zone      = data_profile.time_zone,
              )
    beyond = [index for index in skip_folds if index >= n_folds]
    if beyond:
        shown = (
            f"{beyond[:5]} and {len(beyond) - 5} more" if len(beyond) > 5
            else f"{beyond}"
        )
        raise InvalidInputError(
            f"`skip_folds` names folds that do not exist ({shown}): the "
            f"strategy has {n_folds} folds, numbered from 0 to {n_folds - 1}.",
            field = "skip_folds",
        )


def _resolve_initial_train_size(
    value: int | float | str | pd.Timestamp,
    data_profile: DataProfile,
) -> int | str:
    """
    Normalise an `initial_train_size` value to what `TimeSeriesFold` stores.

    A float in (0, 1) is a fraction of the dataset span and becomes an
    absolute count. A pandas Timestamp becomes its string form, so the
    rendered `TimeSeriesFold(...)` snippet stays valid Python and the
    resolved configuration serializes to JSON. A `bool` is rejected because
    `TimeSeriesFold` would silently read it as the integer 1. Integers and
    date strings pass through; `TimeSeriesFold` validates the former and
    `count_cv_folds` the latter.

    Parameters
    ----------
    value : int, float, str, pandas Timestamp
        Requested initial training size.
    data_profile : DataProfile
        Profile of the dataset, used to resolve a fraction.

    Returns
    -------
    initial_train_size : int, str
        Normalised value.
    """

    if isinstance(value, bool):
        raise InvalidInputError(
            f"`initial_train_size` must be an int, a float in (0, 1), a date "
            f"string or a pandas Timestamp, got {value!r}.",
            field = "initial_train_size",
        )
    if isinstance(value, float):
        if not (0 < value < 1):
            raise InvalidInputError(
                f"initial_train_size as float must satisfy "
                f"0 < value < 1, got {value}.",
                field = "initial_train_size",
            )
        return int(value * data_profile.span_index_length)
    if isinstance(value, pd.Timestamp):
        return _timestamp_to_str(value, data_profile.dates_have_time)
    return value


def _timestamp_to_str(ts: pd.Timestamp, with_time: bool = False) -> str:
    """
    Render a Timestamp as a date string, keeping the time only when set.

    Parameters
    ----------
    ts : pandas Timestamp
        Timestamp to render.
    with_time : bool, default False
        Whether to write the time also at midnight: True when the dates of
        the data have a time of day (`DataProfile.dates_have_time`), where
        the date alone was read as a time that is missing.

    Returns
    -------
    text : str
        `'YYYY-MM-DD'` when the time component is midnight and `with_time`
        is False, otherwise the full `'YYYY-MM-DD HH:MM:SS'` form, without
        UTC offset for a Timestamp without time zone (the local times of a
        strategy). A Timestamp with a time zone keeps the full form with
        its UTC offset, also at midnight: the date alone would be read in
        the time zone of the data.
    """

    if (
        with_time or ts.tz is not None
        or ts.hour != 0 or ts.minute != 0 or ts.second != 0
    ):
        return str(ts)
    return str(ts.date())


def resolve_cv_config(
    cv: TimeSeriesFold,
    data_profile: DataProfile,
    trains: bool = True,
    forecaster: str | None = None,
) -> tuple[dict, str]:
    """
    Describe a cross-validation splitter as applied to a profiled dataset.

    Counts the folds `cv` produces over the dataset span and returns the
    `TimeSeriesFold` parameters together with that count, plus the
    human-readable explanation built from them. `n_folds` is stored next
    to the parameters because it is the fact a reader (or the LLM)
    actually needs; without it the count had to be re-derived from the
    prediction row count.

    Parameters
    ----------
    cv : TimeSeriesFold
        Configured cross-validation fold splitter.
    data_profile : DataProfile
        Profile of the dataset the splitter is applied to.
    trains : bool, default True
        Whether the forecaster is trained; False for a foundation model,
        whose explanation does not describe a training window or refits.
    forecaster : str, default None
        Name of the forecaster the strategy is applied to, used to state
        the estimator fits of a direct forecaster. For `ForecasterStats`
        the strategy is described as skforecast runs it, refitted in every
        fold (see `cv_as_executed`). None when the strategy is shared by
        several forecasters.

    Returns
    -------
    cv_config : dict
        Resolved `TimeSeriesFold` parameters (`steps`,
        `initial_train_size`, `refit`, `fixed_train_size`, `gap`,
        `fold_stride`, `skip_folds`, `allow_incomplete_fold`) plus `n_folds`
        and `n_fits` (folds in which the forecaster is trained, 0 when it is
        not trained), for `ForecasterFoundation` `inference_windows`
        (one per series and fold, see `count_inference_windows`), and
        `last_fold_steps` when the last fold predicts fewer steps than
        `steps`.
    explanation : str
        Multi-sentence description of the strategy, see
        `build_cv_explanation`.
    """

    cv = cv_as_executed(cv, forecaster)
    span_index_length = data_profile.span_index_length
    folds = _split_folds(
                cv             = cv,
                n_observations = span_index_length,
                start_date     = data_profile.span_start_date,
                frequency      = data_profile.frequency,
                time_zone      = data_profile.time_zone,
            )
    n_folds = len(folds)
    n_fits = sum(bool(fold[-1]) for fold in folds) if trains else 0
    # Positions predicted by the last fold, after the gap.
    last_fold_steps = folds[-1][4][1] - folds[-1][4][0] if folds else None
    cv_config = {
        "steps": cv.steps,
        # A Timestamp as text, as `build_cv` stores it: the configuration
        # serializes to JSON and the explanation reads a date.
        "initial_train_size": (
            _timestamp_to_str(cv.initial_train_size, data_profile.dates_have_time)
            if isinstance(cv.initial_train_size, pd.Timestamp)
            else cv.initial_train_size
        ),
        "refit": cv.refit,
        "fixed_train_size": cv.fixed_train_size,
        "gap": cv.gap,
        "fold_stride": cv.fold_stride,
        "skip_folds": cv.skip_folds,
        "allow_incomplete_fold": cv.allow_incomplete_fold,
        "n_folds": n_folds,
        "n_fits": n_fits,
    }
    inference_windows = None
    if forecaster == "ForecasterFoundation":
        inference_windows = count_inference_windows(
                                n_folds    = n_folds,
                                n_series   = data_profile.n_series,
                                forecaster = forecaster,
                            )
        cv_config["inference_windows"] = inference_windows
    # Only when the last fold is shorter than the horizon, as the
    # explanation says it: the section of a backtest script reads the folds
    # from here, and "N folds of M steps" alone was read as full folds.
    if last_fold_steps is not None and 0 < last_fold_steps < cv.steps:
        cv_config["last_fold_steps"] = last_fold_steps
    explanation = build_cv_explanation(
                      cv_params         = cv_config,
                      n_observations    = span_index_length,
                      n_folds           = n_folds,
                      trains            = trains,
                      n_fits            = n_fits,
                      forecaster        = forecaster,
                      inference_windows = inference_windows,
                      last_fold_steps   = last_fold_steps,
                  )

    return cv_config, explanation


def plan_window_size(plan: ForecastPlan) -> int | None:
    """
    Return the window size of the forecaster of a plan, as skforecast
    computes it: the observations it reads before its first prediction.

    For the machine learning forecasters, the largest lag or window feature
    plus the differentiation order; for the baseline, `offset * n_offsets`.
    None for the forecasters whose window is not checked here
    (`ForecasterStats`, `ForecasterFoundation`).

    Parameters
    ----------
    plan : ForecastPlan
        Detailed forecasting plan.

    Returns
    -------
    window_size : int, None
        Window size of the forecaster, or None.
    """
    kwargs = plan.forecaster_kwargs
    if plan.task_type in ML_TASK_TYPES:
        lags = kwargs.get("lags")
        if isinstance(lags, int):
            max_lag = lags
        elif isinstance(lags, list):
            max_lag = max(lags, default=0)
        else:
            max_lag = 0
        max_window = 0
        for entry in kwargs.get("window_features") or []:
            sizes = entry.get("window_size")
            sizes = sizes if isinstance(sizes, list) else [sizes]
            max_window = max(
                [max_window, *(size for size in sizes if isinstance(size, int))]
            )
        return max(max_lag, max_window) + (kwargs.get("differentiation") or 0)
    if plan.task_type == "baseline":
        offset = kwargs.get("offset", 1)
        if isinstance(offset, int):
            return offset * kwargs.get("n_offsets", 1)

    return None


def training_length_needed(plan: ForecastPlan) -> tuple[int, str] | None:
    """
    Fewest observations the forecaster of a plan can be trained on, and why.

    skforecast needs more observations than the window size of the
    forecaster (`plan_window_size`), and a direct forecaster, which trains
    one estimator per step, at least the window size plus `steps`.

    Parameters
    ----------
    plan : ForecastPlan
        Plan to train.

    Returns
    -------
    needed : tuple of (int, str), None
        The number of observations and the reason, written to follow
        "needs at least N"; None for the forecasters without a window
        (ForecasterStats and the foundation models).
    """
    window_size = plan_window_size(plan)
    if window_size is None:
        return None
    if plan.forecaster in DIRECT_FORECASTERS:
        return window_size + plan.steps, (
            f"its window size, {window_size}, plus the {plan.steps} steps it "
            f"is trained to predict"
        )

    return window_size + 1, f"more than its window size, {window_size}"


def first_training_length(
    cv: TimeSeriesFold,
    forecaster: str,
    data_profile: DataProfile,
) -> int | None:
    """
    Count the observations of the first training window of a strategy.

    Parameters
    ----------
    cv : TimeSeriesFold
        Strategy of the backtest.
    forecaster : str
        Forecaster class name, which decides the strategy that runs (see
        `cv_as_executed`).
    data_profile : DataProfile
        Profile of the data, to place a date `initial_train_size`.

    Returns
    -------
    n_train : int, None
        Number of observations, or None when the strategy has no folds.
    """
    # skforecast splits the dates of every series, from the earliest first
    # date in long format, where `start_date` is the latest one.
    folds = _split_folds(
        cv             = cv_as_executed(cv, forecaster),
        n_observations = data_profile.span_index_length,
        start_date     = data_profile.span_start_date,
        frequency      = data_profile.frequency,
        time_zone      = data_profile.time_zone,
    )
    if not folds:
        return None
    train_start, train_end = folds[0][1]

    return train_end - train_start


def first_window_issue(
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    data_profile: DataProfile,
) -> str | None:
    """
    Say why the first training window of a strategy is too short for the
    forecaster of a plan, or return None when it is not.

    skforecast needs more observations in the first training window than
    the window size of the forecaster (`plan_window_size`), and a direct
    forecaster, which trains one estimator per step, at least the window
    size plus `steps`. A strategy whose horizon leaves fewer, such as
    `steps=100` on 204 observations (2 folds take 200), is valid for
    `TimeSeriesFold` and fails when the forecaster is backtested.

    Parameters
    ----------
    plan : ForecastPlan
        Plan to backtest.
    cv : TimeSeriesFold
        Strategy of the backtest.
    data_profile : DataProfile
        Profile of the data, to place a date `initial_train_size`.

    Returns
    -------
    issue : str, None
        What fails, or None.
    """
    needed = training_length_needed(plan)
    if needed is None:
        return None
    needed, reason = needed
    n_train = first_training_length(cv, plan.forecaster, data_profile)
    if n_train is None or n_train >= needed:
        return None

    return (
        f"The first training window of the strategy has {n_train} "
        f"observations, and {plan.forecaster} needs at least {needed} "
        f"({reason}), so skforecast would fail"
    )


def check_first_window(
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    data_profile: DataProfile,
    strict: bool = True,
) -> None:
    """
    Raise when the first training window of a strategy is too short for the
    forecaster of a plan (see `first_window_issue`).

    Parameters
    ----------
    plan : ForecastPlan
        Plan to backtest.
    cv : TimeSeriesFold
        Strategy of the backtest.
    data_profile : DataProfile
        Profile of the data.
    strict : bool, default True
        Whether a strategy that skforecast cannot split on the dates of the
        profile (a date `initial_train_size` outside the data) raises an
        `InvalidInputError` with the message of skforecast. When False it
        is left to where the strategy runs (`backtest_code()` returns its
        script).

    Returns
    -------
    None
    """
    try:
        issue = first_window_issue(plan, cv, data_profile)
    except (ValueError, TypeError) as exc:
        if strict:
            raise _strategy_error(exc) from exc
        return
    if issue is not None:
        features = (
            ", fewer lags or smaller window features"
            if plan.forecaster in AUTOREG_FORECASTERS else ""
        )
        raise InvalidInputError(
            f"{issue}. Use a later `initial_train_size`, or a shorter "
            f"horizon (`steps`){features}.",
            field = "cv",
            code  = "insufficient_data",
        )


def warn_first_window(
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    data_profile: DataProfile,
) -> None:
    """
    Warn when a strategy is built whose first training window is too short
    for the forecaster of its plan: its backtest raises (see
    `check_first_window`), but the strategy can still serve forecasters
    with a smaller window in `compare()`.

    Parameters
    ----------
    plan : ForecastPlan
        Plan the strategy is built for.
    cv : TimeSeriesFold
        Strategy built.
    data_profile : DataProfile
        Profile of the data.

    Returns
    -------
    None
    """
    try:
        issue = first_window_issue(plan, cv, data_profile)
    except ValueError:
        # A strategy that cannot be split is reported by `build_cv()`.
        return
    if issue is not None:
        warnings.warn(
            f"{issue}: `backtest()` of this plan with this strategy raises. "
            f"The strategy can still serve the candidates of `compare()` "
            f"with a smaller window; use a later `initial_train_size`, or a "
            f"shorter horizon, to backtest this plan.",
            UserWarning,
            stacklevel = 3,
        )


# Forecasters whose intervals come from binned residuals of the training rows.
_RESIDUAL_INTERVAL_FORECASTERS = (
    "ForecasterRecursive", "ForecasterDirect", "ForecasterEquivalentDate",
    "ForecasterRecursiveMultiSeries", "ForecasterDirectMultiVariate",
)

# Series named in the residuals warning of several series.
_SHOWN_SERIES = 5


def _series_span_positions(
    data_profile: DataProfile,
) -> dict[str, tuple[int, int]]:
    """
    Locate each series on the span of the data, where the folds are counted.

    skforecast splits the union index of the series, from the earliest first
    date (`span_start_date`), so a series that starts later has fewer
    observations in a training window than the window itself. A series of
    long format spans its own dates, and one of wide format the dates from
    its first to its last value, on the dates of the frame. Every other
    series, and the series whose span cannot be rebuilt on their dates (no
    dates or frequency, dates that mix time zones, a span counted as the
    longest series), spans the whole of it.

    Parameters
    ----------
    data_profile : DataProfile
        Profile of the data.

    Returns
    -------
    positions : dict
        Mapping of series name to the positions of its first date and of the
        one after its last date on the span.
    """
    n_observations = data_profile.span_index_length
    whole = {name: (0, n_observations) for name in data_profile.series_lengths}
    if (
        data_profile.data_format not in ("long", "wide")
        or data_profile.frequency is None
    ):
        return whole
    infos = data_profile.series_lengths
    if any(info.start is None or info.end is None for info in infos.values()):
        return whole
    try:
        starts = {name: pd.Timestamp(info.start) for name, info in infos.items()}
        ends = {name: pd.Timestamp(info.end) for name, info in infos.items()}
        first, last = min(starts.values()), max(ends.values())
        # As in `span_start_date`: the dates carry the UTC offset of their
        # day, and the span is rebuilt on the local times of the zone.
        aware = data_profile.time_zone is not None and first.tzinfo is not None
        if aware:
            starts = {
                name: date.tz_convert(data_profile.time_zone)
                for name, date in starts.items()
            }
            ends = {
                name: date.tz_convert(data_profile.time_zone)
                for name, date in ends.items()
            }
            first, last = min(starts.values()), max(ends.values())
        if data_profile.data_format == "wide":
            # The series of wide data are on the dates of the frame, which
            # can start before the first value of every series.
            span = (
                aware_index(
                    data_profile.span_start_date, n_observations,
                    data_profile.frequency, data_profile.time_zone,
                )
                if aware else None
            )
            if span is None:
                span = pd.date_range(
                    start   = data_profile.span_start_date,
                    periods = n_observations,
                    freq    = data_profile.frequency,
                )
        else:
            span = pd.date_range(start=first, end=last, freq=data_profile.frequency)
        if len(span) != n_observations or first < span[0] or last > span[-1]:
            return whole
        return {
            name: (
                int(span.searchsorted(starts[name])),
                int(span.searchsorted(ends[name], side="right")),
            )
            for name in infos
        }
    except (ValueError, TypeError):
        return whole


def warn_interval_residuals(
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    data_profile: DataProfile,
) -> None:
    """
    Warn when a strategy is built whose first training window leaves too few
    rows for the prediction intervals of its plan.

    ForecasterRecursive, ForecasterDirect, ForecasterRecursiveMultiSeries and
    ForecasterDirectMultiVariate (bootstrapping) and ForecasterEquivalentDate
    (conformal) estimate the intervals from the residuals of the training
    rows, which skforecast spreads over up to `INTERVAL_RESIDUAL_BINS` bins
    of the predicted value. With fewer than `MIN_RESIDUALS_PER_BIN`
    residuals per bin the intervals tend to be too narrow (a nominal 95%
    covers 59 to 80% with 2 to 6 per bin, in the simulation skforecast took
    its rule of thumb from), and with a single residual in a bin the lower
    bound equals the upper one, with the prediction outside. skforecast
    warns about it only for out-of-sample residuals, which the generated
    scripts do not use.

    With several series the residuals are counted per series, as skforecast
    bins them: ForecasterRecursiveMultiSeries keeps the residuals and the
    bins of each series apart (all of them together with `encoding=None`),
    counted on the observations of the series in the window, and
    ForecasterDirectMultiVariate those of its level, the only series it
    predicts. The warning names the series with few residuals.

    Parameters
    ----------
    plan : ForecastPlan
        Plan the strategy is built for.
    cv : TimeSeriesFold
        Strategy built.
    data_profile : DataProfile
        Profile of the data, to place a date `initial_train_size`.

    Returns
    -------
    None
    """
    if (
        plan.interval is None
        or plan.interval_method not in ("bootstrapping", "conformal")
        or plan.forecaster not in _RESIDUAL_INTERVAL_FORECASTERS
    ):
        return
    window_size = plan_window_size(plan)
    if window_size is None:
        return
    try:
        folds = _split_folds(
            cv             = cv,
            n_observations = data_profile.span_index_length,
            start_date     = data_profile.span_start_date,
            frequency      = data_profile.frequency,
            time_zone      = data_profile.time_zone,
        )
    except ValueError:
        # A strategy that cannot be split is reported by `build_cv()`.
        return
    if not folds:
        return
    train_start, train_end = folds[0][1]
    n_train = train_end - train_start
    # A direct forecaster trains the estimator of step h on h - 1 rows fewer.
    extra_steps = plan.steps - 1 if plan.forecaster in DIRECT_FORECASTERS else 0
    needed = MIN_RESIDUALS_PER_BIN * INTERVAL_RESIDUAL_BINS
    features = (
        ", or fewer lags or smaller window features"
        if plan.forecaster in AUTOREG_FORECASTERS else ""
    )
    if plan.forecaster == "ForecasterRecursiveMultiSeries":
        _warn_series_residuals(
            plan         = plan,
            data_profile = data_profile,
            train_start  = train_start,
            train_end    = train_end,
            window_size  = window_size,
            needed       = needed,
            features     = features,
        )
        return
    n_rows = n_train - window_size - extra_steps
    # A window that leaves no rows is reported by `warn_first_window()`.
    if n_rows < 1 or n_rows >= needed:
        return
    level = ""
    if plan.forecaster == "ForecasterDirectMultiVariate":
        target = data_profile.target
        name = target[0] if isinstance(target, list) else target
        level = (
            f" for {name!r}, the only series ForecasterDirectMultiVariate "
            f"predicts"
        )
    warnings.warn(
        f"The first training window of the strategy leaves {n_rows} row(s) to "
        f"train on{level} ({n_train} observations for a window size of "
        f"{window_size}), so the prediction intervals are estimated from "
        f"{n_rows} residual(s). skforecast spreads them over up to "
        f"{INTERVAL_RESIDUAL_BINS} bins, and below {MIN_RESIDUALS_PER_BIN} "
        f"residuals per bin ({needed} rows) the intervals tend to be too "
        f"narrow; with a single residual in a bin the lower bound equals the "
        f"upper one. Read them with caution, or use a later "
        f"`initial_train_size`{features}.",
        UserWarning,
        stacklevel = 3,
    )


def _warn_series_residuals(
    plan: ForecastPlan,
    data_profile: DataProfile,
    train_start: int,
    train_end: int,
    window_size: int,
    needed: int,
    features: str,
) -> None:
    """
    Warn about the series of a ForecasterRecursiveMultiSeries plan whose
    first training window leaves few residuals (see
    `warn_interval_residuals`), each counted on its own observations in the
    window. A series without rows in the window is left out: it is not
    trained, so it has no interval in that fold.
    """
    rows = {}
    for name, (start, stop) in _series_span_positions(data_profile).items():
        observed = max(0, min(stop, train_end) - max(start, train_start))
        if observed - window_size >= 1:
            rows[name] = (observed - window_size, observed)
    if not rows:
        return

    def _shown(names: list[str]) -> str:
        found = [
            f"{name!r}: {rows[name][0]} row(s) of {rows[name][1]} observations"
            for name in names
        ]
        shown = "; ".join(found[:_SHOWN_SERIES])
        if len(found) > _SHOWN_SERIES:
            shown += f"; and {len(found) - _SHOWN_SERIES} more series"
        return shown

    n_series = len(data_profile.series_lengths)
    tail = (
        f"spread over up to {INTERVAL_RESIDUAL_BINS} bins, and below "
        f"{MIN_RESIDUALS_PER_BIN} residuals per bin ({needed} rows) the "
        f"intervals tend to be too narrow; with a single residual in a bin "
        f"the lower bound equals the upper one."
    )
    # Without encoding skforecast pools the residuals of every series.
    kwargs = plan.forecaster_kwargs
    if "encoding" in kwargs and kwargs["encoding"] is None:
        total = sum(n_rows for n_rows, _ in rows.values())
        if total >= needed:
            return
        scope = (
            f"its {n_series} series" if len(rows) == n_series
            else f"{len(rows)} of its {n_series} series"
        )
        message = (
            f"The first training window of the strategy leaves {total} row(s) "
            f"to train on across {scope} ({_shown(list(rows))}), for a window "
            f"size of {window_size}. With `encoding=None` skforecast "
            f"estimates the prediction intervals of every series from the "
            f"residuals of all of them together, {tail} Read them with "
            f"caution, or use a later `initial_train_size`{features}."
        )
    else:
        few = sorted(
            (name for name in rows if rows[name][0] < needed),
            key = lambda name: rows[name][0],
        )
        if not few:
            return
        scope = (
            f"all {n_series} series" if len(few) == n_series
            else f"{len(few)} of the {n_series} series"
        )
        message = (
            f"The first training window of the strategy leaves fewer than "
            f"{needed} rows to train on in {scope} ({_shown(few)}), for a "
            f"window size of {window_size}. skforecast estimates the "
            f"prediction intervals of each series from the residuals of its "
            f"own rows, {tail} Read the intervals of those series with "
            f"caution, or use a later `initial_train_size`{features}."
        )
    warnings.warn(message, UserWarning, stacklevel=4)


def _compute_min_train_size(plan: ForecastPlan) -> int:
    """
    Compute the minimum initial training size based on task type.

    The window size of the forecaster is the one skforecast computes
    (`plan_window_size`: the largest lag or window feature plus the
    differentiation order, or `offset * n_offsets` for the baseline).
    `initial_train_size` must exceed it for skforecast to accept the CV
    configuration, so the minimum is the window plus `steps`; without lags
    or window features, and for the forecasters without a window, it is
    twice `steps`.

    Parameters
    ----------
    plan : ForecastPlan
        Detailed forecasting plan.

    Returns
    -------
    min_train_size : int
        Minimum number of observations for the initial training set.
    """

    steps = plan.steps
    window_size = plan_window_size(plan)

    if plan.task_type in ML_TASK_TYPES:
        differentiation = plan.forecaster_kwargs.get("differentiation") or 0
        if window_size == differentiation:
            # No lags nor window features: the order alone is no window.
            return 2 * steps
        return window_size + steps

    if plan.task_type == "baseline" and window_size is not None:
        # ForecasterEquivalentDate needs more observations than
        # `offset * n_offsets` to find every equivalent date.
        return max(window_size + steps, 2 * steps)

    # statistical, foundation
    return 2 * steps


def _position_to_date(
    position: int,
    start_date: str | None,
    frequency: str | None,
    time_zone: str | None = None,
    with_time: bool = False,
) -> int | str:
    """
    Convert an integer position to a date string.

    Uses the start date and frequency to reconstruct the date at the
    given position (1-based count, so the date returned is at index
    `position - 1`).

    Parameters
    ----------
    position : int
        Number of observations (1-based count).
    start_date : str, None
        Start date of the datetime index.
    frequency : str, None
        Pandas frequency string.
    time_zone : str, default None
        Time zone of the dates (`DataProfile.time_zone`): the date is then
        the local time at that position (see `_local_index`).
    with_time : bool, default False
        Whether to write the time also at midnight (see
        `_timestamp_to_str`), without UTC offset.

    Returns
    -------
    result : int or str
        Date string if conversion is possible, otherwise the original
        integer.
    """
    if start_date is None or frequency is None:
        return position

    try:
        idx = _local_index(start_date, position, frequency, time_zone)
        return _timestamp_to_str(idx[-1], with_time)
    except Exception:
        return position
