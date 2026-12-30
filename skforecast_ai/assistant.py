################################################################################
#                          ForecastingAssistant                                #
#                                                                              #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import contextlib
import hashlib
import json
import numbers
import re
import sys
import warnings
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd

if sys.version_info >= (3, 12):
    from typing import Unpack
else:
    from typing_extensions import Unpack
from skforecast.exceptions import IgnoredArgumentWarning, LongTrainingWarning
from skforecast.model_selection import TimeSeriesFold
from ._constants import (
    AUTOREG_FORECASTERS,
    BASELINE_FORECASTERS,
    DIRECT_FORECASTERS,
    FORECASTER_TASK_TYPES,
    MAX_FEATURE_FRACTION,
    N_EVALUATED_COLUMN,
    OLLAMA_MAX_CONTEXT_TOKENS,
    REQUIRES_DATETIME_FREQ,
    SUPPORTED_TRANSFORMERS,
)
from ._validation import (
    check_estimator_installed,
    warn_estimator_not_installed,
    validate_calendar_override,
    validate_estimator,
    resolve_arima_kwargs,
    validate_estimator_kwargs,
    validate_confirm_cost,
    validate_interval,
    resolve_metric_override,
    validate_steps,
)
from .exceptions import (
    AllCandidatesFailedError,
    CandidateFailedWarning,
    DataSentToLLMWarning,
    FoldsLeftOutWarning,
    IntervalCoverageWarning,
    InvalidInputError,
    InvalidInputTypeError,
    LLMCallError,
    LLMRequiredError,
    MissingBackendWarning,
    PlanEditsDiscardedWarning,
    PredictionDatesWarning,
    SkforecastAIError,
    UnrecommendedForecasterWarning,
)
from .execution import run_backtest, run_forecast
from .execution.backtesting_runner import render_backtesting_script
from .execution.baseline_search import search_baseline
from .execution.comparison import (
    STRATEGY_PLAN_NAME,
    add_baseline_candidate,
    aggregate_metrics,
    build_comparison_explanation,
    build_comparison_table,
    compare_sort_key,
    count_comparison_cost,
    keep_baseline_config,
    match_strategy_plan,
    resolve_compare_candidates,
    resolve_default_candidates,
)
from .execution.forecast_runner import render_forecast_script
from .execution.interval_coverage import (
    INTERVAL_METRICS,
    describe_low_coverage_candidates,
    warn_low_coverage,
)
from .execution.prediction_dates import describe_candidates_not_in_data
from .rendering.backtesting import _emit_cv_configuration
from .llm import (
    build_ollama_settings,
    compute_skill_token_budget,
    create_model,
    ensure_ollama_reachable,
    estimate_context_tokens,
    estimate_prompt_tokens,
    select_skills,
)
from .llm.diagnostics import check_llm_config
from .llm.refinement import configure_cv_with_llm, refine_features_with_llm
from .llm.runtime import run_agent_sync
from .profiling import (
    count_test_observations,
    create_data_profile,
    resolve_end_train,
)
from .profiling.data_profile import (
    _validate_target_format,
    check_multiindex_levels,
    unused_columns_note,
    validate_target_numeric,
)
from .recommendation import (
    BaselineOption,
    _build_profile_explanation,
    baseline_missing_values_note,
    build_cv,
    build_estimator_explanation,
    build_foundation_explanation,
    build_metric_override_explanation,
    build_plan_explanation,
    build_forecaster_kwargs,
    check_default_folds_fit,
    check_exog_usage,
    check_first_window,
    check_metric_domain,
    compute_series_pacf,
    cv_as_executed,
    derive_cv_defaults,
    derive_preprocessing_steps,
    describe_series_near_zero,
    constant_calendar_features,
    drop_colliding_calendar_features,
    estimator_n_observations,
    finalize_lags,
    resolve_cv_config,
    resolve_cv_provenance,
    select_baseline_config,
    select_calendar_encoding,
    select_calendar_features,
    select_dropna_from_series,
    select_estimator_and_candidates,
    select_forecaster_and_candidates,
    select_metric,
    select_nan_tolerant_estimator,
    select_task_type_from_forecaster,
    select_transformer_exog,
    select_transformer_series,
    select_window_features,
    warn_first_window,
    warn_interval_residuals,
    with_baseline_config,
)
from .recommendation.autoregressive import arima_seasonal_period
from .recommendation.missing_values import tolerant_estimator_phrase
from .schemas import (
    CV_OVERRIDE_NAMES,
    OVERRIDE_NAMES,
    REFINE_PLAN_OVERRIDE_KEYS,
    AskResult,
    BacktestResult,
    CandidateConfig,
    CandidateFailure,
    CodeGenerationResult,
    CompareProgress,
    ComparisonCost,
    ComparisonResult,
    CVResult,
    DataProfile,
    ExplainableResult,
    ForecastingProfile,
    ForecastPlan,
    ForecastResult,
    LLMCheckResult,
    RefinePlanOverrides,
)
from ._foundation import foundation_exog_columns, validate_foundation_plan
from ._future_exog import (
    as_exog_frame,
    future_exog_file,
    read_future_exog,
    used_exog_columns,
    validate_future_exog,
)
from ._last_window import (
    describe_left_out_candidates,
    series_left_out_of_folds,
    validate_backtest_exog,
    validate_backtest_windows,
    warn_backtest_missing_values,
    validate_evaluation_partition,
    validate_infinite_target,
    validate_last_window,
    validate_series_lengths,
    validate_training_rows,
)
from ._utils import (
    _check_direct_gap,
    _check_stats_skip_folds,
    _check_cv_matches_profile,
    _check_evaluated_target,
    _check_holdout_target,
    _check_plan_matches_profile,
    _check_feature_name_collisions,
    _cv_in_time_zone,
    _flatten_multiindex,
    _warn_direct_gap,
    _warn_window_without_refit,
    _resolve_data_and_target,
    _resolve_inputs_with_profile,
    _strip_code_blocks,
    _unwrap_cv,
    _with_data_path,
    _validate_forecast_mode,
    resolve_interval_method,
    _validate_lags,
    _max_window_size,
    _validate_max_window_size,
    _validate_task_input,
    _validate_window_features,
    _apply_interval_to_plan,
    _check_plan_overrides,
    KNOWN_DATE_FORMAT,
    _data_path_of_run,
    _STRATEGY_PLAN_CHOSEN,
    _dialect_read,
    with_read_notes,
    _revalidate_plan,
    discarded_plan_edits,
    dropped_plan_decisions,
    STATS_FEWER_FOLDS,
    stats_skip_folds_issue,
    plan_override_value,
    recorded_data_path,
    structure_differences,
    check_backtest_cost,
    check_exog_covers_horizon,
    check_comparison_cost,
)


# Decisions added in 0.4.0, which `refine_plan()` carries over only when the
# user chose them (`ForecastPlan.overridden_fields`).
_CHOSEN_DECISIONS = (
    "metric",
    "use_exog",
    "differentiation",
    "calendar_features",
    "target_transformer",
    "dropna_from_series",
)


def _cv_provenance_fields(
    cv_result: CVResult | None,
    cv: TimeSeriesFold,
    cv_config: dict,
    plan: ForecastPlan | None,
    profile: ForecastingProfile,
    created_for_row: str | None = None,
) -> dict[str, object]:
    """
    Fields of a `BacktestResult` or a `ComparisonResult` that say where the
    values of its strategy come from, for the plan that ran it.

    Empty when the strategy was received as a `TimeSeriesFold`: who chose
    its values is not known, which is not the same as all of them being
    defaults, so the results keep `cv_overridden_fields=None`.

    Parameters
    ----------
    cv_result : CVResult, None
        Result of `create_cv()` the strategy came in, or None.
    cv : TimeSeriesFold
        Splitter of the strategy, with its parameters as given.
    cv_config : dict
        Resolved parameters of the strategy as it runs.
    plan : ForecastPlan, None
        Plan that ran the strategy. None for a comparison.
    profile : ForecastingProfile
        Profile of the data that ran, which can have more observations
        than the ones the strategy was created on.
    created_for_row : str, default None
        Row of a comparison that runs the plan the strategy was created
        for, named by the text. None when no row runs it.

    Returns
    -------
    fields : dict
        Keyword arguments of the result.
    """

    if cv_result is None:
        return {}

    without_effect, defaults_explanation = resolve_cv_provenance(
        created_profile = cv_result.profile,
        created_plan    = cv_result.plan,
        cv              = cv,
        cv_config       = cv_config,
        plan            = plan,
        overridden      = list(cv_result.overridden_fields),
        llm_configured  = cv_result.llm_configured,
        n_observations  = profile.data_profile.span_index_length,
        created_for_row = created_for_row,
    )

    return {
        "cv_overridden_fields": list(cv_result.overridden_fields),
        "cv_fields_without_effect": without_effect,
        "cv_llm_configured": cv_result.llm_configured,
        "cv_defaults_explanation": defaults_explanation,
    }


def _carried_plan_arguments(
    plan: ForecastPlan,
    target_forecaster: str,
) -> dict[str, object]:
    """
    Arguments of `plan()` that `refine_plan()` carries over from a plan,
    for a refined plan of `target_forecaster`.

    A value is carried over only when the new forecaster can use it: lags
    and window features only by the autoregressive forecasters, an
    estimator (and its keyword arguments) only within its own family (an
    ML regressor is not an ARIMA order, and the baseline has none). Into
    or out of `ForecasterDirectMultiVariate`, an estimator is carried over
    only when the user chose it or its keyword arguments: one the rules
    chose is chosen again, on the count of the new forecaster
    (`estimator_n_observations`). The metric, `use_exog`,
    `differentiation`, `calendar_features`, `target_transformer` and
    `dropna_from_series` are carried over only when they are in
    `plan.overridden_fields` (the last four only to the autoregressive
    forecasters).

    Parameters
    ----------
    plan : ForecastPlan
        Plan being refined.
    target_forecaster : str
        Forecaster of the refined plan.

    Returns
    -------
    arguments : dict
        Keyword arguments of `plan()` other than `profile`.
    """

    target_task_type = FORECASTER_TASK_TYPES.get(target_forecaster, plan.task_type)
    inherits_features = target_forecaster in AUTOREG_FORECASTERS
    inherits_estimator = target_task_type == plan.task_type or (
        inherits_features and plan.forecaster in AUTOREG_FORECASTERS
    )
    # The rules size the estimator of ForecasterDirectMultiVariate on the
    # dates the series share and that of ForecasterRecursiveMultiSeries on
    # the series pooled, so an estimator they chose is chosen again rather
    # than carried into or out of ForecasterDirectMultiVariate. One the user
    # chose, or wrote keyword arguments for, is carried over.
    if (
        "multivariate" in (target_task_type, plan.task_type)
        and "estimator" not in plan.overridden_fields
        and "estimator_kwargs" not in plan.overridden_fields
    ):
        inherits_estimator = False
    kwargs = plan.forecaster_kwargs

    return {
        "steps": plan.steps,
        "forecaster": plan.forecaster,
        "estimator": plan.estimator if inherits_estimator else None,
        "estimator_kwargs": (
            (plan.estimator_kwargs or None) if inherits_estimator else None
        ),
        "interval": plan.interval,
        "lags": kwargs.get("lags") if inherits_features else None,
        "window_features": kwargs.get("window_features") if inherits_features else None,
        # The decisions added by the overrides of 0.4.0 are carried over
        # only when the user made them; otherwise the rule decides again.
        "metric": (
            plan_override_value(plan, "metric")
            if "metric" in plan.overridden_fields
            else None
        ),
        # Leaving the exogenous variables out applies to every forecaster;
        # using them is carried over only to one that the rule does not
        # leave without them (the baseline, a foundation model).
        "use_exog": (
            plan.use_exog
            if "use_exog" in plan.overridden_fields
            and (
                not plan.use_exog
                or target_task_type not in ("baseline", "foundation")
            )
            else None
        ),
        **{
            name: (
                plan_override_value(plan, name)
                if name in plan.overridden_fields and inherits_features
                else None
            )
            for name in _CHOSEN_DECISIONS[2:]
        },
    }


def _chosen_calendar_features(
    features: list[str],
    encoding: str | None,
    data_profile: DataProfile,
    use_exog: bool,
) -> dict | None:
    """
    Calendar features chosen with `plan(calendar_features=...)`, as the
    `forecaster_kwargs` entry, or None for an empty list.

    Unlike the rule, which leaves out a calendar feature whose column is an
    exogenous column, a chosen feature is never dropped: the collision
    raises (10.4), and so does a choice on data without a datetime index.
    """

    if not features:
        return None
    if data_profile.index_type != "datetime":
        raise InvalidInputError(
            f"`calendar_features` {features} need a datetime index, and the "
            f"data has none. Omit them, or pass the dates as `date_column`.",
            field = "calendar_features",
        )
    if use_exog:
        _, colliding = drop_colliding_calendar_features(
            features     = features,
            encoding     = encoding,
            exog_columns = data_profile.exog_columns,
        )
        if colliding:
            raise InvalidInputError(
                f"Calendar features {colliding} create columns already among "
                f"the exogenous columns {data_profile.exog_columns}. Leave "
                f"them out of `calendar_features`, or rename the exogenous "
                f"columns.",
                field = "calendar_features",
            )

    return {"features": features, "encoding": encoding}


def _check_backtest_run(
    data: pd.DataFrame,
    profile: ForecastingProfile,
    plan: ForecastPlan,
    cv: TimeSeriesFold,
) -> None:
    """
    Make the checks of `backtest()` that depend on the plan, before anything
    runs: the target the plan reads, the missing values of the test folds
    for ForecasterStats, the gap of a direct forecaster, the folds
    ForecasterStats skips, the first training window, the series no
    fold forecasts, the windows and the exogenous values of each fold, and
    the estimator installed. `compare()` makes them for every
    candidate before counting the cost, so a candidate that would fail on
    one of them fails before any candidate runs.
    """

    data_profile = profile.data_profile
    validate_infinite_target(
        data       = data,
        profile    = data_profile,
        plan       = plan,
        prediction = False,
    )
    if plan.forecaster == "ForecasterStats":
        # The metrics leave out the test dates without a value, but
        # ForecasterStats cannot train on one, and each fold trains on the
        # dates before its gap and its test dates.
        _check_evaluated_target(
            data         = data,
            data_profile = data_profile,
            cv           = cv,
            forecaster   = plan.forecaster,
        )
    _check_direct_gap(plan, cv)
    _check_stats_skip_folds(plan, cv)
    check_first_window(plan, cv, data_profile)
    # After the first training window: a window too short for every
    # series is reported by that check, with its own remedies.
    validate_series_lengths(
        data    = data,
        profile = data_profile,
        plan    = plan,
        cv      = _cv_in_time_zone(cv, data, data_profile),
    )
    validate_backtest_windows(
        data    = data,
        profile = data_profile,
        plan    = plan,
        cv      = cv,
    )
    validate_backtest_exog(
        data    = data,
        profile = data_profile,
        plan    = plan,
        cv      = _cv_in_time_zone(cv, data, data_profile),
    )
    check_estimator_installed(plan.estimator, plan.task_type)


def _choose_baseline(
    data: pd.DataFrame,
    profile: DataProfile,
    plan: ForecastPlan,
    cv: TimeSeriesFold,
    options: list[BaselineOption],
    metric: str,
) -> tuple[BaselineOption, list[str]]:
    """
    Choose the baseline of `compare()` by its error on the folds, and name
    those it was chosen among (see `search_baseline`).

    When none can be measured, the simplest one is the baseline and no name
    is returned: its row then shows why (it fails, or has no finite error).
    """

    try:
        chosen, measured = search_baseline(
            data    = data,
            profile = profile,
            plan    = plan,
            cv      = _cv_in_time_zone(cv, data, profile),
            options = options,
            metric  = metric,
        )
    except Exception as exc:
        warnings.warn(
            f"The baselines could not be compared with each other ("
            f"{type(exc).__name__}: {exc}), so the baseline is the simplest "
            f"one, '{options[0].name}'.",
            UserWarning,
            stacklevel=3,
        )
        return options[0], []

    return chosen or options[0], [option.name for option in measured]


def _candidate_failed(name: str, exc: Exception) -> CandidateFailure:
    """
    Record the failure of a candidate of `compare()`, whether its plan or
    its backtest failed, and warn about it (`CandidateFailedWarning`).
    """

    failure = CandidateFailure.from_exception(exc)
    warnings.warn(
        f"Candidate '{name}' failed and is ranked last: "
        f"{failure.summary()}. The full traceback is available in "
        f"`ComparisonResult.failures['{name}'].traceback`.",
        CandidateFailedWarning,
        stacklevel=3,
    )

    return failure


# Start of the warning about a MAPE asked for on a target at or around zero,
# which `compare()` silences in the plan of each candidate to give it once.
_MEANINGLESS_MAPE = (
    "`mean_absolute_percentage_error` has no meaning on this data"
)


def _meaningless_mape_message(
    metrics: list[str] | None,
    data_profile: DataProfile,
) -> str | None:
    """
    Say that the MAPE asked for has no meaning on a target that takes values
    at or around zero, the target the rules leave it out for. None when the
    metrics were not chosen, do not include MAPE, or the target is away
    from zero.
    """

    if metrics is None or "mean_absolute_percentage_error" not in metrics:
        return None
    near_zero = describe_series_near_zero(data_profile)
    if near_zero is None:
        return None

    return (
        f"{_MEANINGLESS_MAPE}: it divides each error by the actual value, and "
        f"{near_zero}, so its value can reach the trillions. It is computed "
        f"as requested; judge the model by a metric that does not divide by "
        f"the actual value, such as `mean_absolute_error`."
    )


def _check_frequency_known(forecaster: str, data_profile: DataProfile) -> None:
    """
    Reject a datetime index without a frequency for a forecaster that needs
    one.

    Without a frequency the datetime index cannot be regularized, and every
    forecaster that needs one fails inside the script with a skforecast
    error that does not say why. The message is about the spacing of the
    dates, not about how they are written: profiling reads day-first dates
    day first and rejects those whose order cannot be told.
    """
    if data_profile.index_type == "datetime" and data_profile.frequency is None:
        raise InvalidInputError(
            f"The frequency of the datetime index could not be inferred: the "
            f"dates are not regularly spaced, or there are too few of them, "
            f"and '{forecaster}' needs a regular DatetimeIndex. Missing dates "
            f"are filled in only when the other dates follow a regular "
            f"frequency and fill at least half of its periods.",
            field = "profile",
            hint  = (
                "Give the data a regular frequency: one row per period (day, "
                "week, month), with an empty value where a period has none, or "
                "values aggregated to a frequency the dates follow."
            ),
        )


def _profile_values(data_profile: DataProfile) -> dict[str, str]:
    """
    Return the fields of a data profile that describe the values of the
    data, each as text, to tell whether two profiles describe the same data.

    `data_path`, `csv_sep`, `csv_decimal`, `csv_thousands`, `csv_encoding`,
    `date_format`, `warnings` and `unused_columns` are left out: the path
    and how its file is written (also its dates) are set by the caller and
    by how the data are passed (a DataFrame read from the file holds dates
    already parsed), the warnings derive from the values (and hold the
    note of an earlier refresh), and the columns the data holds besides
    those of the profile are compared by `_refresh_profile` itself. The
    column lists are sorted, as `structure_differences` reads them, and NaN
    statistics (the standard deviation of a target with an infinite value)
    compare equal through their text.

    Parameters
    ----------
    data_profile : DataProfile
        Data profile to read.

    Returns
    -------
    values : dict
        Text of each field, by field name.
    """

    values = data_profile.model_dump(
        exclude={
            "data_path", "csv_sep", "csv_decimal", "csv_thousands",
            "csv_encoding", "date_format", "warnings", "unused_columns",
        }
    )
    for name in ("exog_columns", "categorical_exog"):
        values[name] = sorted(values[name])
    if isinstance(values["target"], list):
        values["target"] = sorted(values["target"])

    return {
        name: json.dumps(value, sort_keys=True, default=str)
        for name, value in values.items()
    }


# Data profiles kept by `_refresh_profile`, at most (a few datasets in turn).
_MAX_FRESH_PROFILES = 8


def _frame_fingerprint(frame: pd.DataFrame) -> str | None:
    """
    Return a digest that changes whenever the values, labels, dtypes or
    index of a frame change, or None when it cannot be told reliably.

    It is the hash of every row (`pandas.util.hash_pandas_object`, index
    included) with the shape, labels, dtypes, index type, names and
    frequency, the categories of categorical columns, the local times of
    dates with a time zone, and which missing marker (`None`, `NaN`,
    `pd.NA`) each missing object value is, since pandas hashes them alike. pandas also hashes an object value through
    its text, so `1` and `'1'` would hash alike: frames with object values
    (or categories) that are not all text get None, as do a MultiIndex and
    values that cannot be hashed.

    Parameters
    ----------
    frame : pandas DataFrame
        Data to fingerprint.

    Returns
    -------
    fingerprint : str, None
        Hexadecimal SHA-256, or None.
    """

    if isinstance(frame.columns, pd.MultiIndex) or isinstance(
        frame.index, pd.MultiIndex
    ):
        return None
    texts = ("string", "empty")
    try:
        digest = hashlib.sha256(repr((
            frame.shape,
            list(frame.columns),
            [repr(dtype) for dtype in frame.dtypes],
            type(frame.index).__name__,
            repr(frame.index.dtype),
            frame.index.name,
            getattr(frame.index, "freqstr", None),
        )).encode())
        arrays = [frame.index, *(frame.iloc[:, i] for i in range(frame.shape[1]))]
        for values in arrays:
            if isinstance(values.dtype, pd.CategoricalDtype):
                # The repr of a categorical dtype is cut after a few
                # categories: they are hashed in full, with their order.
                categories = values.dtype.categories
                if pd.api.types.is_object_dtype(categories.dtype) and (
                    pd.api.types.infer_dtype(categories) not in texts
                ):
                    return None
                digest.update(repr(values.dtype.ordered).encode())
                digest.update(
                    pd.util.hash_pandas_object(categories, index=False)
                    .to_numpy().tobytes()
                )
            elif isinstance(values.dtype, pd.DatetimeTZDtype):
                # pandas hashes the instants, and the repr of the dtype
                # names the zone: two zones of the same name with other
                # rules ('CET' and a fixed offset called 'CET') differ in
                # their local times, which are hashed too.
                local = pd.DatetimeIndex(values).tz_localize(None)
                digest.update(local.asi8.tobytes())
            elif pd.api.types.is_object_dtype(values.dtype):
                if pd.api.types.infer_dtype(values) not in texts:
                    return None
                array = np.asarray(values, dtype=object)
                missing = np.flatnonzero(pd.isna(array))
                digest.update(missing.tobytes())
                digest.update(
                    repr([type(array[i]).__name__ for i in missing]).encode()
                )
        digest.update(
            pd.util.hash_pandas_object(frame, index=True).to_numpy().tobytes()
        )
    except (TypeError, ValueError):
        # Values pandas cannot hash, or text it cannot encode (a lone
        # surrogate): the data are profiled every time, as before.
        return None

    return digest.hexdigest()


class ForecastingAssistant:
    """
    Time series forecasting assistant built on skforecast.

    Analyses a time series dataset, selects a forecaster and estimator,
    produces a ready-to-run Python script, and optionally executes it,
    returning predictions, metrics, and the exact code that generated them.

    All modeling decisions are deterministic and reproducible. An optional
    LLM explains them and answers questions. On request, it also proposes
    lags and window features (`refine_plan()`) or a cross-validation
    strategy (`create_cv()`), which are validated before they are used.

    Parameters
    ----------
    llm : str, default None
        LLM provider string in format `'provider:model_name'`. If None,
        only deterministic methods are available.
    base_url : str, default None
        Custom base URL for the LLM provider (used for Ollama or
        OpenAI-compatible endpoints).
    api_key : str, default None
        Explicit API key for the LLM provider. When None, Pydantic AI
        resolves credentials from environment variables (e.g.
        `OPENAI_API_KEY`, `GOOGLE_API_KEY`). Use this for notebook
        workflows or multi-tenant scenarios.
    send_data_to_llm : bool, default False
        Acknowledges that the values a result owns (its predictions and
        metrics) are sent to the LLM when the result is passed to
        `ask()` as `context`. When False, `ask()` still sends them but
        emits `DataSentToLLMWarning`; when True the warning is silenced.
        It also lets `ask()` send the observed values that the predictions
        of a backtest carry (`y_true`, values of the dataset); when False
        the context says that the column exists and gives none of them. No
        other value of the input data is sent in either mode: profiles
        carry summary statistics only, and a result holds the model's
        output, not the data it was fitted on.

    Attributes
    ----------
    llm : str, None
        LLM provider string or None for deterministic-only mode.
    base_url : str, None
        Custom base URL for the LLM provider.
    api_key : str, None
        Explicit API key or None (resolve from environment).
    send_data_to_llm : bool
        Whether sending result values to the LLM has been acknowledged.

    Notes
    -----
    Four workflows are available:

    Fast path: call a single method that handles everything internally:

    - `forecast_code()` profiles the data, builds a plan, and returns a
    ready-to-run Python script.
    - `forecast()` does the same and also executes the forecast,
    returning predictions and metrics.

    Step-by-step path: for full control over each stage:

    - `profile()` inspects the dataset and selects the recommended
    forecaster and estimator (with alternative candidates).
    - `plan()` takes the profile and derives the detailed configuration
    (lags, metric, preprocessing, intervals, NaN handling).
    - `refine_plan()` adjusts an existing plan with user overrides, or with
    LLM guidance when a `prompt` is provided (if desired).
    - `forecast_code()` generates a Python script (accepts pre-computed
    `profile` and `plan` for full control).
    - `forecast()` executes the workflow from a pre-computed profile and
    plan, returning predictions and metrics.

    Backtesting path: evaluate model performance with time series
    cross-validation:

    - `create_cv()` produces a `TimeSeriesFold` with smart defaults
    (optionally guided by an LLM prompt). Requires a profile and plan.
    - `backtest_code()` generates a backtesting script without executing
    it (accepts pre-computed `profile` and `plan`).
    - `backtest()` runs backtesting using the CV strategy and returns
    metrics, predictions, and reproducible code.

    Comparison path: evaluate several configurations side by side:

    - `compare()` backtests a set of candidate configurations with the
    same cross-validation strategy and returns a metric-ranked
    leaderboard plus the winning configuration as a reusable
    `BacktestResult`.

    `ask()` is an LLM-powered method (requires `llm` to be configured)
    available in any workflow. Pass it the object to explain as `context`
    (a profile, a generated script, a cross-validation strategy, or a
    result), or nothing to ask a general forecasting question.

    `check_llm()` reports how the LLM configuration resolves (provider,
    credentials, endpoint, installed extras) before any workflow runs.

    """

    def __init__(
        self,
        llm: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        send_data_to_llm: bool = False,
    ) -> None:
        
        self.llm              = llm
        self.base_url         = base_url
        self.api_key          = api_key
        self.send_data_to_llm = send_data_to_llm
        self._model           = None
        self._agent           = None
        self._cv_agent        = None
        self._plan_refinement_agent = None
        # Data profiles that `_refresh_profile` computed, by the fingerprint
        # of the data and the columns of the saved profile: a workflow
        # passes the same data with the same profile to every method.
        self._fresh_profiles: OrderedDict[tuple, DataProfile] = OrderedDict()

    def profile(
        self,
        data: pd.Series | pd.DataFrame | str | Path,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        *,
        exog_columns: list[str] | None = None,
        sep: str | None = None,
        decimal: str | None = None,
        thousands: str | None = None,
        dayfirst: bool | None = None,
    ) -> ForecastingProfile:
        """
        Profile a dataset and select the recommended forecaster and estimator.

        Assembles the data profile and selects the recommended forecaster,
        estimator, and their compatible candidates. The returned
        `ForecastingProfile` carries the `DataProfile` plus the coarse
        modeling decisions.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path
            Input dataset, a single series, or path to a CSV file. When a
            pandas Series is passed, the target is derived from its name.
        target : str, list of str, default None
            Name of the column to forecast. For wide-format multi-series,
            pass a list of column names where each column is a series, each
            named once, without `series_id_column` and without a
            MultiIndex. Optional only when
            `data` is a pandas Series, in which case the Series name is used (or `'y'` when the Series has no name).
        date_column : str, default None
            Name of the column containing timestamps.
        series_id_column : str, default None
            Name of the column identifying individual series. The ids are
            text, as the generated script reads them: a CSV file keeps
            `'001'` as written, and integer ids of a DataFrame become text
            (`1` becomes `'1'`).
        exog_columns : list of str, default None
            Columns to use as exogenous variables. If None, every column that
            is not the target, the date or the series id. Otherwise a subset
            of them, kept in the order of the data (an empty list for none):
            the other columns are listed in `DataProfile.unused_columns`,
            with a note in `DataProfile.warnings`, and neither the plan nor
            the generated script uses them. A plan built from this profile
            records the selection (`ForecastPlan.exog_columns`), so it runs
            on the same columns when it is given without its profile.
        sep : str, default None
            Separator of the fields of a CSV file: `','`, `';'` or a
            tabulator (`'\\t'`). If None, it is detected from the first
            lines of the file. Ignored for data passed in memory.
        decimal : str, default None
            Decimal mark of a CSV file: `'.'` or `','` (only when the
            separator is not `','`). If None, it is detected from the
            first lines of the file. Ignored for data passed in memory.
        thousands : str, default None
            Thousands separator of a CSV file: `'.'`, with `','` as decimal
            mark (`'1.705,11'`). If None, it is detected from the first
            lines of the file, and the file has none when `decimal` is
            `'.'`. Ignored for data passed in memory.
        dayfirst : bool, default None
            Order of the day and the month of dates written as text that
            read in both (`'01/02/2020'` in every row), those of a CSV file
            or the text `date_column` of a DataFrame: True for day first
            (`'31/01/2024'`), False for month first (`'01/31/2024'`). If
            None, it is told from the dates (see Notes). Ignored for dates
            whose format leaves no doubt (`'2020-02-01'`, `'01 Feb 2020'`);
            for data passed in memory whose dates are not text (already
            datetime), an `IgnoredArgumentWarning` says that it does not
            apply.

        Returns
        -------
        profile : ForecastingProfile
            Dataset profile + recommended forecaster + estimator
            (with alternative candidates) + analysis context.

        Notes
        -----
        The separator, the decimal mark and the thousands separator of a
        CSV file are recorded in the profile (`DataProfile.csv_sep`,
        `DataProfile.csv_decimal` and `DataProfile.csv_thousands`): the
        generated script reads the file with them. A file that reads with
        more than one separator, or that holds numbers written with both
        decimal marks, raises `InvalidInputError` (code `'data_unreadable'`)
        instead of guessing: pass `sep` and `decimal`. So does a file whose
        numbers with a `'.'` all read both as thousands and as numbers with
        three decimals (`'1.705'`): pass `thousands='.'` or `decimal='.'`.
        `'.'` is read as thousands separator when the file says so: numbers
        such as `'1.705,11'` or `'1.234.567'`, a column with `'870'` and
        `'1.020'`, or `','` as decimal mark. The other methods read the file
        a profile was built from as that profile says, so what is given
        here holds for them; another file is read as it is written, and as
        the profile says only when that cannot be told.

        A CSV file that is not UTF-8 (with or without a byte order mark) is
        read as cp1252 (Windows-1252, the "CSV" that Excel saves on
        Windows), recorded in `DataProfile.csv_encoding`, and the generated
        script reads it with `encoding='cp1252'`. That encoding cannot be
        checked, so a note in `DataProfile.warnings` says so and asks for
        the file saved as UTF-8 when names or categories show wrong
        characters. The encoding is told again every time the file is read.
        A file in UTF-16 or UTF-32, with null bytes, or with a byte that
        cp1252 does not define raises `InvalidInputError` (code
        `'data_unreadable'`).

        Dates that write the day and the month as numbers before the year
        are read in the only order that reads every date (a day after the
        12th, `'13/01/2020'`, settles day first), and the profile records
        the format the generated script reads them with
        (`DataProfile.date_format`). When every date reads in both orders
        (monthly data on the first of each month), `dayfirst` gives the
        order; without it, the dates are read in both, and when only one
        of the readings has a regular frequency (five years of monthly
        data), it is the order, with a note in `DataProfile.warnings` that
        says so and how to give the other one. When both readings have one
        (a few dates, daily and monthly) or neither has, the order is not
        guessed: `InvalidInputError` (code `'data_unreadable'`) until
        `dayfirst` gives it. Dates written as whole numbers of eight digits
        (`20200131`) are read as dates, with `'%Y%m%d'`: those of a CSV file
        and the `date_column` of a DataFrame. With `'.'` as
        thousands separator, the date column is read as text, so dates such
        as `'15.01.2020'` keep their points.

        Long-format data can also be a DataFrame indexed by a
        `(series_id, date)` MultiIndex: its two levels are read as the
        columns of the same name, as the generated script reads the frame
        saved with `to_csv()`. A MultiIndex of another number of levels, or
        with a level without a name or not named with text, raises
        `InvalidInputError`; name the levels with
        `data.rename_axis(['series_id', 'date'])`.
        """

        data_path = recorded_data_path(data)
        data, target = _resolve_data_and_target(
                           data             = data,
                           target           = target,
                           date_column      = date_column,
                           sep              = sep,
                           decimal          = decimal,
                           thousands        = thousands,
                           series_id_column = series_id_column,
                           dayfirst         = dayfirst,
                       )
        # How the file was read, which the script repeats; nothing for data
        # passed in memory, whose dates are read below, in the order of
        # `dayfirst` (or of a saved profile, when a refresh profiles them
        # again).
        read = _dialect_read(data_path)
        sep, decimal, thousands, date_format = read[:4]
        if date_format is None:
            date_format = KNOWN_DATE_FORMAT.get()
        # The levels of a MultiIndex become columns here, not only inside
        # `create_data_profile`: the check of the target and the PACF then
        # read the flat frame the profile describes, whose series ids are
        # text (ordered '1', '10', '2', as in the profile).
        # Before the levels fill `series_id_column`, so a list of targets
        # with a MultiIndex is not reported as one with `series_id_column`.
        _validate_target_format(data, target, series_id_column)
        data, date_column, series_id_column = _flatten_multiindex(
            data, date_column, series_id_column
        )

        data_profile = create_data_profile(
            data             = data,
            target           = target,
            date_column      = date_column,
            series_id_column = series_id_column,
            data_path        = data_path,
            exog_columns     = exog_columns,
            sep              = sep,
            decimal          = decimal,
            thousands        = thousands,
            # The dates of a file were read with it already.
            dayfirst         = dayfirst if read.sep is None else None,
            date_format      = date_format,
            encoding         = read.encoding,
        )
        data_profile = with_read_notes(data_profile, read.notes)
        validate_target_numeric(data, data_profile.target)

        forecaster, forecaster_candidates = select_forecaster_and_candidates(data_profile)
        task_type = select_task_type_from_forecaster(forecaster)

        series_pacf = compute_series_pacf(data=data, profile=data_profile)
        window_features = select_window_features(
                              task_type      = task_type,
                              n_observations = data_profile.span_index_length,
                              frequency      = data_profile.frequency,
                          )

        calendar_features = select_calendar_features(
                                task_type      = task_type,
                                frequency      = data_profile.frequency,
                                n_observations = data_profile.span_index_length,
                            )

        estimator, estimator_candidates = select_estimator_and_candidates(
            task_type      = task_type,
            n_observations = estimator_n_observations(task_type, data_profile),
        )

        explanation = _build_profile_explanation(
            task_type             = task_type,
            forecaster            = forecaster,
            forecaster_candidates = forecaster_candidates,
            estimator             = estimator,
            estimator_candidates  = estimator_candidates,
            data_profile          = data_profile,
        )

        return ForecastingProfile(
            data_profile          = data_profile,
            task_type             = task_type,
            forecaster            = forecaster,
            forecaster_candidates = forecaster_candidates,
            estimator             = estimator,
            estimator_candidates  = estimator_candidates,
            series_pacf           = series_pacf,
            window_features       = window_features,
            calendar_features     = calendar_features,
            explanation           = explanation,
        )

    def plan(
        self,
        profile: ForecastingProfile,
        steps: int,
        interval: list[float] | None = None,
        forecaster: str | None = None,
        estimator: str | None = None,
        estimator_kwargs: dict | None = None,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        *,
        metric: str | list[str] | None = None,
        use_exog: bool | None = None,
        differentiation: int | None = None,
        calendar_features: list[str] | None = None,
        target_transformer: str | None = None,
        dropna_from_series: bool | None = None,
    ) -> ForecastPlan:
        """
        Build a detailed `ForecastPlan` from a `ForecastingProfile`.

        Performs the fine-grained configuration (lags, prediction
        intervals, NaN handling, exogenous usage, preprocessing steps)
        without re-evaluating the coarse decisions already encoded in
        `profile`.

        Parameters
        ----------
        profile : ForecastingProfile
            Output of `profile()`.
        steps : int
            Forecast horizon (number of steps ahead to predict): an integer
            greater than or equal to 1. An integral float (`12.0`) is
            accepted and stored as an int.
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` (e.g. `[0.1, 0.9]` for 80 % interval). If
            None, no prediction intervals are computed.
        forecaster : str, default None
            Explicit forecaster class name to override the profile
            recommendation. When it is not in
            `profile.forecaster_candidates` but is a supported
            forecaster, it is used anyway and an
            `UnrecommendedForecasterWarning` is issued.
            `'ForecasterEquivalentDate'` builds a seasonal naive baseline
            (single series only) without that warning: it is a reference
            to compare against, not a recommendation. Its offset is
            chosen from the frequency, and it takes no `estimator`,
            `estimator_kwargs`, `lags` or `window_features`.
        estimator : str, default None
            Explicit estimator class name to override the profile
            recommendation (e.g. `'HistGradientBoostingRegressor'`). For
            `ForecasterFoundation` it is the Hugging Face model ID of a
            foundation model supported by skforecast (e.g.
            `'google/timesfm-3.0-pytorch'`); the default is
            `'amazon/chronos-3-small'`.
        estimator_kwargs : dict, default None
            Keyword arguments for the estimator constructor (e.g.
            `{'n_estimators': 200, 'learning_rate': 0.05}`). Merged
            on top of built-in defaults (`random_state`, silencing
            flags). User values take precedence. For
            `ForecasterFoundation` they are passed to `FoundationModel`
            (e.g. `{'context_length': 1024}`), and the model ID goes in
            `estimator`, not here.
        lags : int, list of int, default None
            Explicit lag configuration. If provided, bypasses the
            deterministic PACF-based lag selection. Only the ML forecasters
            take lags: passing them for `ForecasterStats`,
            `ForecasterFoundation` or `ForecasterEquivalentDate` raises
            `ValueError`.
        window_features : list of dict, default None
            Explicit window (rolling) features configuration. Each dict
            must contain the keys `'stats'` (a list of rolling statistics)
            and `'window_size'` (a scalar int applied to every stat in
            that same dict), for example `[{'stats': ['mean', 'std'],
            'window_size': 3}, {'stats': ['mean'], 'window_size': 24},
            {'stats': ['mean'], 'window_size': 168}]`. To combine several
            window sizes, add one dict per size. Allowed stats are
            `'mean'`, `'std'`, `'min'`, `'max'`, `'sum'`, `'median'`,
            `'ratio_min_max'`, `'coef_variation'`, and `'ewm'`. If
            provided, bypasses the deterministic window feature selection.
            Like `lags`, raises `ValueError` for a forecaster without
            window features.
        metric : str, list of str, default None
            Metric(s) the plan computes, among the regression metrics of
            skforecast (`'mean_absolute_error'`, `'mean_squared_error'`,
            ...), with the semantics of `compare()`: the first one is the
            primary metric (`plan.metric`) and only the ones given are
            computed (`plan.metrics_to_compute`). MAPE on a target that
            takes values at or around zero is computed, with a
            `UserWarning` whose text also goes to `plan.warnings`: it
            divides by the actual value, so its value means nothing there.
            `'mean_squared_log_error'` on a target with values at or below
            -1, outside the domain of its logarithm, raises `ValueError`.
            If None, the metric is selected from the data (MAE for one
            series, MASE for several) and the default panel is computed:
            MAE, RMSE, MASE and MAPE, without MAPE when the target of any
            series touches or crosses zero (the explanation says why).
        use_exog : bool, default None
            Whether the plan uses the exogenous columns of the profile.
            False leaves them out (`forecast()` then takes no `exog`); True
            raises `ValueError` when the data has no exogenous columns or
            the forecaster cannot use them (`ForecasterEquivalentDate`, a
            foundation model without covariate support, `ForecasterStats`
            when every exogenous column is categorical). Columns left out
            do not shape the plan (their missing values and categories need
            no handling). If None, they are used whenever the forecaster can
            use them.
        differentiation : int, default None
            Order of differencing applied to the target before training (an
            integer of at least 1); predictions are integrated back. Only
            the machine learning forecasters take it. The order counts in
            the window of the forecaster, so the lags selected leave room
            for it, the default window features without room for it are
            left out, and explicit lags and window features must fit with
            it.
            If None, the target is not differenced.
        calendar_features : list of str, default None
            Calendar features generated from the dates, among `'year'`,
            `'month'`, `'week'`, `'day_of_week'`, `'day_of_month'`,
            `'day_of_year'`, `'weekend'`, `'hour'`, `'minute'`, `'second'`
            and `'quarter'`; an empty list for none. Only the machine
            learning forecasters take them, and only with a datetime index.
            A feature whose column is already an exogenous column used by
            the plan raises `ValueError` (the rule leaves those out). A
            feature finer than the frequency whose column takes a single
            value on the data (`'hour'` on daily data, `'day_of_week'` on
            weekly data) is kept, with a `UserWarning` whose text also goes
            to `plan.warnings`. The encoding follows the estimator. If None,
            they are selected from the frequency.
        target_transformer : str, default None
            Scaler of the target series of the machine learning
            forecasters: `'StandardScaler'`, or `'none'` for no scaling.
            Written as `transformer_y` or `transformer_series` depending on
            the forecaster. If None, the target is scaled for the
            estimators that need it (not the tree-based ones).
        dropna_from_series : bool, default None
            Whether the machine learning forecasters drop the training rows
            with missing values. False with missing values in the data and
            an estimator that does not accept them raises `ValueError`. If
            None, rows are dropped only when the data has missing values and
            the estimator does not accept them.

        Returns
        -------
        plan : ForecastPlan
            Detailed forecasting plan. Its `warnings` hold the text of the
            warnings this call emitted, in the order they were emitted
            (except the `MissingBackendWarning`, which depends on where the
            plan is made), and its `overridden_fields` the arguments passed
            with a value other than None (an empty `estimator_kwargs` is the
            default).

        Warns
        -----
        MissingBackendWarning
            When the estimator needs a package that is not installed
            (XGBoost, CatBoost): the plan is made, since its script may run
            on another machine, but running it here fails before anything
            runs.

        Raises
        ------
        ValueError
            If `steps` is not an integer greater than or equal to 1, if
            `forecaster` is not supported, if the input does not fit its
            task type, or if an argument does not apply to it: `lags` and
            `window_features` for `ForecasterStats`, `ForecasterFoundation`
            and `ForecasterEquivalentDate`, and also `estimator` and
            `estimator_kwargs` for `ForecasterEquivalentDate`. For
            `ForecasterFoundation`, also if `estimator` is not a model
            supported by skforecast, if `estimator_kwargs` contains
            `'model_id'`, or if the model cannot predict `interval`. Also if
            `metric` is empty, repeats a metric, names one outside the
            regression metrics of skforecast, or includes
            `'mean_squared_log_error'` on a target with values at or below
            -1.
        TypeError
            If `metric` is not a str or a list of str.
        """

        # Checked first, so an invalid horizon fails before anything is
        # derived from it (a bool or a string would otherwise be coerced).
        steps = validate_steps(steps)
        metric_override = resolve_metric_override(metric)
        if use_exog is not None and not isinstance(use_exog, bool):
            raise InvalidInputTypeError(
                f"`use_exog` must be True, False or None, got {use_exog!r}.",
                field = "use_exog",
            )
        use_exog_override = use_exog
        if differentiation is not None:
            error = (
                InvalidInputTypeError
                if isinstance(differentiation, bool)
                or not isinstance(differentiation, numbers.Integral)
                else InvalidInputError if differentiation < 1 else None
            )
            if error is not None:
                raise error(
                    f"`differentiation` must be an integer greater than or "
                    f"equal to 1, got {differentiation!r}.",
                    field = "differentiation",
                )
        differentiation = None if differentiation is None else int(differentiation)
        calendar_override = validate_calendar_override(calendar_features)
        if target_transformer is not None and (
            target_transformer != "none"
            and target_transformer not in SUPPORTED_TRANSFORMERS
        ):
            raise InvalidInputError(
                f"`target_transformer` must be one of "
                f"{[*SUPPORTED_TRANSFORMERS, 'none']}, got {target_transformer!r}.",
                field = "target_transformer",
            )
        if dropna_from_series is not None and not isinstance(dropna_from_series, bool):
            raise InvalidInputTypeError(
                f"`dropna_from_series` must be True, False or None, got "
                f"{dropna_from_series!r}.",
                field = "dropna_from_series",
            )
        dropna_override = dropna_from_series

        data_profile = profile.data_profile
        if metric_override is not None:
            check_metric_domain(metric_override, data_profile)

        fc = profile.forecaster
        unrecommended = False
        if forecaster is not None:
            if (
                forecaster not in profile.forecaster_candidates
                and forecaster not in BASELINE_FORECASTERS
            ):
                if forecaster not in FORECASTER_TASK_TYPES:
                    raise InvalidInputError(
                        f"Forecaster '{forecaster}' is not compatible with this "
                        f"profile. Available candidates: "
                        f"{profile.forecaster_candidates}.",
                        field = "forecaster",
                    )
                unrecommended = True
            fc = forecaster

        task_type = select_task_type_from_forecaster(fc)

        # Reject inputs incompatible with the resolved task type
        # (single-series tasks with multi-series input; multivariate with
        # series of different lengths or on long-format data).
        _validate_task_input(data_profile, task_type)

        # Arguments the forecaster has no use for are rejected rather than
        # silently ignored, so the plan never differs from what was asked.
        if task_type in ("statistical", "foundation", "baseline"):
            inapplicable = [("lags", lags), ("window_features", window_features)]
            if task_type == "baseline":
                inapplicable = [
                    ("estimator", estimator),
                    ("estimator_kwargs", estimator_kwargs),
                    *inapplicable,
                ]
                reason = (
                    "is a baseline that repeats past values: it has no "
                    "estimator and no lag or window features"
                )
            else:
                reason = (
                    "models the past values itself: it takes no lag or "
                    "window features"
                )
            given = [name for name, value in inapplicable if value is not None]
            if given:
                raise InvalidInputError(
                    f"'{fc}' {reason}, so {given} cannot be applied. Omit them.",
                    field = given[0],
                )
            # Arguments of the machine learning forecasters only.
            given = [
                name for name, value in (
                    ("differentiation", differentiation),
                    ("calendar_features", calendar_override),
                    ("target_transformer", target_transformer),
                    ("dropna_from_series", dropna_override),
                )
                if value is not None
            ]
            if given:
                raise InvalidInputError(
                    f"{given} only apply to the machine learning forecasters "
                    f"({sorted(AUTOREG_FORECASTERS)}), not to '{fc}'. Omit "
                    f"them.",
                    field = given[0],
                )

        # The baseline needs a frequency too (its offset counts periods of
        # it); checked before its warning about missing values.
        if task_type == "baseline":
            _check_frequency_known(fc, data_profile)

        # Every warning this call emits is also kept in `plan.warnings`, with
        # the same text, so it travels with the plan where Python warnings
        # are not seen (a server, JSON output, a saved plan).
        plan_warnings: list[str] = []

        if task_type == "baseline":
            missing_note = baseline_missing_values_note(data_profile)
            if missing_note is not None:
                message = (
                    f"'{fc}' cannot handle missing values: {missing_note}. "
                    f"Impute the target before fitting, or the predictions "
                    f"and metrics will contain missing values."
                )
                warnings.warn(message, UserWarning, stacklevel=2)
                plan_warnings.append(message)

        # Recompute the estimator only when the task type changed, on the
        # count of the new task type: the series pooled for
        # ForecasterRecursiveMultiSeries, the dates they share for
        # ForecasterDirectMultiVariate. The profile explanation gives the
        # reason of its own estimator, so this one is explained here.
        estimator_explanation = None
        if task_type != profile.task_type:
            est, _ = select_estimator_and_candidates(
                task_type      = task_type,
                n_observations = estimator_n_observations(task_type, data_profile),
            )
            if estimator is None:
                estimator_explanation = build_estimator_explanation(
                    forecaster         = fc,
                    estimator          = est,
                    task_type          = task_type,
                    data_profile       = data_profile,
                    profile_forecaster = profile.forecaster,
                    profile_estimator  = profile.estimator,
                )
        else:
            est = profile.estimator

        if estimator is not None:
            est = estimator

        # The estimator name and its keyword arguments are written into the
        # generated script, so they are checked before anything is derived.
        validate_estimator(
            estimator        = est,
            estimator_kwargs = estimator_kwargs,
            task_type        = task_type,
        )
        plan_warnings += validate_estimator_kwargs(
            est,
            estimator_kwargs,
            seasonal_period = arima_seasonal_period(data_profile.frequency),
        )

        # The foundation model is validated before anything else is derived,
        # so an unsupported model ID or interval fails with its own message.
        foundation_model = None
        if task_type == "foundation":
            foundation_model = validate_foundation_plan(
                estimator        = est,
                estimator_kwargs = estimator_kwargs,
                interval         = interval,
            )
        else:
            validate_interval(
                interval   = interval,
                task_type  = task_type,
                forecaster = fc,
            )

        if fc in REQUIRES_DATETIME_FREQ:
            _check_frequency_known(fc, data_profile)

        # The baseline cannot take exogenous variables; the explanation says
        # they are left out. A foundation model uses the columns its backend
        # accepts, so a model without covariate support uses none.
        if task_type == "foundation":
            use_exog = bool(foundation_exog_columns(
                info             = foundation_model,
                exog_columns     = data_profile.exog_columns,
                categorical_exog = data_profile.categorical_exog,
            ))
        else:
            use_exog = (
                task_type != "baseline"
                and check_exog_usage(data_profile.exog_columns)
            )
        if use_exog_override is True and not use_exog:
            if not data_profile.exog_columns and data_profile.unused_columns:
                reason = (
                    "the profile has no exogenous columns (`exog_columns` of "
                    "profile() left them out)"
                )
            elif not data_profile.exog_columns:
                reason = "the data has no exogenous columns"
            elif task_type == "baseline":
                reason = f"'{fc}' only repeats past values of the target"
            else:
                reason = (
                    f"'{est}' does not accept the exogenous columns of the "
                    f"data as covariates"
                )
            raise InvalidInputError(
                f"`use_exog=True` cannot be applied: {reason}. Omit it, or "
                f"pass False.",
                field = "use_exog",
            )
        if (
            use_exog_override is True
            and task_type == "statistical"
            and set(data_profile.exog_columns) <= set(data_profile.categorical_exog)
        ):
            # The ARIMA script leaves categorical columns out, so it would
            # use none while `forecast()` asked for their future values.
            raise InvalidInputError(
                f"`use_exog=True` cannot be applied: '{fc}' only uses numeric "
                f"exogenous columns, and {data_profile.exog_columns} are "
                f"categorical. Omit it, or pass False.",
                field = "use_exog",
            )
        rule_use_exog = use_exog
        if use_exog_override is not None:
            use_exog = use_exog_override
        # The exogenous columns the user leaves out do not shape the plan:
        # their missing values and categories need no handling. (A plan the
        # rule leaves without them keeps its notes, as before.)
        planned_profile = data_profile.model_copy(
            update={"exog_columns": [], "categorical_exog": [], "missing_exog": {}}
        ) if use_exog_override is False else data_profile

        baseline_explanation = None
        skipped_calendar_features: list[str] = []
        dropped_windows: list[int] = []
        if task_type in ("statistical", "foundation", "baseline"):
            final_lags = None
            final_window_features = None
            transformer_series = None
            transformer_exog = None
            dropna_from_series = None
            calendar_features = None
        else:
            # Explicit lag/window overrides (manual or LLM-supplied) bypass the
            # deterministic PACF selection and its budget guard, so validate
            # them against the data budget before building the forecaster.
            if lags is not None:
                _validate_lags(lags)

            if window_features is not None:
                _validate_window_features(window_features)

            if lags is not None or window_features is not None:
                _validate_max_window_size(
                    lags              = lags,
                    window_features   = window_features,
                    span_index_length = data_profile.span_index_length
                )

            if lags is not None:
                final_lags = lags
            else:
                # Direct forecasters lose `steps - 1` extra rows beyond the
                # `window_size` (the last-step regressor needs the target at
                # t + steps), so reserve them from the lag budget. Recursive
                # forecasters reserve nothing.
                n_reserved_rows = steps - 1 if fc in DIRECT_FORECASTERS else 0
                # The differentiation order adds to the window as well.
                n_reserved_rows += differentiation or 0
                final_lags = finalize_lags(
                    series_pacf     = profile.series_pacf,
                    task_type       = task_type,
                    n_observations  = data_profile.span_index_length,
                    frequency       = data_profile.frequency,
                    n_reserved_rows = n_reserved_rows,
                )

            if window_features is not None:
                final_window_features = window_features
            else:
                final_window_features = profile.window_features
                if differentiation is not None and final_window_features:
                    # The rule sized the windows for the whole budget; those
                    # that leave no room for the order are dropped, as the
                    # lags selected leave room for it.
                    max_window = (
                        int(data_profile.span_index_length * MAX_FEATURE_FRACTION)
                        - differentiation
                    )
                    kept = [
                        entry for entry in final_window_features
                        if _max_window_size(None, [entry]) <= max_window
                    ]
                    dropped_windows = [
                        _max_window_size(None, [entry])
                        for entry in final_window_features
                        if entry not in kept
                    ]
                    final_window_features = kept or None

            if differentiation is not None:
                _validate_max_window_size(
                    lags              = final_lags,
                    window_features   = final_window_features,
                    span_index_length = data_profile.span_index_length,
                    differentiation   = differentiation,
                )

            if calendar_override is not None:
                calendar_features = _chosen_calendar_features(
                    features     = calendar_override,
                    encoding     = select_calendar_encoding(est, task_type),
                    data_profile = data_profile,
                    use_exog     = use_exog,
                )
            elif profile.calendar_features:
                calendar_encoding = select_calendar_encoding(est, task_type)
                calendar_names = list(profile.calendar_features)
                if use_exog:
                    # A generated column named like an exogenous column makes
                    # skforecast fail with duplicated feature names; the
                    # user's column is kept and the calendar feature skipped.
                    calendar_names, skipped_calendar_features = (
                        drop_colliding_calendar_features(
                            features     = calendar_names,
                            encoding     = calendar_encoding,
                            exog_columns = data_profile.exog_columns,
                        )
                    )
                if calendar_names:
                    calendar_features = {
                        "features": calendar_names,
                        "encoding": calendar_encoding,
                    }
                else:
                    calendar_features = None
            else:
                calendar_features = None

            if target_transformer is not None:
                transformer_series = (
                    None if target_transformer == "none" else target_transformer
                )
            else:
                transformer_series = select_transformer_series(est, task_type)

            transformer_exog = select_transformer_exog(
                estimator        = est,
                task_type        = task_type,
                exog_columns     = data_profile.exog_columns,
                categorical_exog = data_profile.categorical_exog,
            ) if use_exog else None

            rule_dropna = select_dropna_from_series(
                estimator        = est,
                missing_target   = data_profile.missing_target,
                missing_exog     = planned_profile.missing_exog,
                task_type        = task_type,
                has_gaps         = data_profile.has_gaps,
            )
            if dropna_override is False and rule_dropna:
                # The rule drops the rows only when there are missing values
                # and the estimator does not accept them: it would fail.
                tolerant = select_nan_tolerant_estimator(
                    task_type      = task_type,
                    n_observations = estimator_n_observations(
                                         task_type, data_profile
                                     ),
                )
                raise InvalidInputError(
                    f"`dropna_from_series=False` cannot be applied: the data "
                    f"has missing values and '{est}' does not accept them. "
                    f"Omit it, impute the missing values, or choose "
                    f"{tolerant_estimator_phrase(tolerant)}.",
                    field = "dropna_from_series",
                )
            dropna_from_series = (
                rule_dropna if dropna_override is None else dropna_override
            )

        forecaster_kwargs = build_forecaster_kwargs(
            forecaster         = fc,
            task_type          = task_type,
            steps              = steps,
            lags               = final_lags,
            window_features    = final_window_features,
            calendar_features  = calendar_features,
            transformer_series = transformer_series,
            transformer_exog   = transformer_exog,
            dropna_from_series = dropna_from_series,
            differentiation    = differentiation,
        )

        if task_type == "baseline":
            forecaster_kwargs, baseline_explanation = select_baseline_config(
                data_profile
            )

        interval_method = resolve_interval_method(task_type, interval)

        preprocessing_steps = derive_preprocessing_steps(
            profile          = planned_profile,
            forecaster       = fc,
            foundation_model = foundation_model,
            estimator        = est,
            task_type        = task_type,
            differentiation  = differentiation,
        )

        if metric_override is None:
            metric, metric_explanation, metrics_to_compute = select_metric(
                data_profile = data_profile,
            )
        else:
            metric = metric_override[0]
            metrics_to_compute = metric_override
            metric_explanation = build_metric_override_explanation(metric_override)

        # `dropna_from_series=False` also means that no value is missing
        # (missing timestamps become missing values after `asfreq()`), and
        # then there is no NaN handling to explain: saying the rows are kept
        # because the estimator tolerates NaN would be wrong for Ridge.
        has_missing = (
            bool(data_profile.missing_target)
            or bool(planned_profile.missing_exog)
            or data_profile.has_gaps
        )
        given_arima_orders = None
        if task_type == "statistical":
            arima_kwargs, seasonal_order_defaulted = resolve_arima_kwargs(
                estimator_kwargs,
                arima_seasonal_period(data_profile.frequency),
            )
            if arima_kwargs["order"] is not None:
                given_arima_orders = (
                    arima_kwargs["order"],
                    arima_kwargs["seasonal_order"],
                    seasonal_order_defaulted,
                )
        explanation = build_plan_explanation(
            forecaster                = fc,
            estimator                 = est,
            lags                      = final_lags,
            window_features           = final_window_features,
            interval_method           = interval_method,
            dropna_from_series        = dropna_from_series if has_missing else None,
            use_exog                  = use_exog,
            metric_explanation        = metric_explanation,
            calendar_features         = calendar_features,
            task_type                 = task_type,
            skipped_calendar_features = skipped_calendar_features,
            given_arima_orders        = given_arima_orders,
        )
        if estimator_explanation is not None:
            explanation = f"{explanation} {estimator_explanation}"
        if foundation_model is not None:
            foundation_explanation = build_foundation_explanation(
                foundation_model = foundation_model,
                exog_columns     = data_profile.exog_columns,
                context_length   = (estimator_kwargs or {}).get(
                    "context_length", foundation_model.default_context_length
                ),
                n_observations   = max(
                    info.length for info in data_profile.series_lengths.values()
                ),
                n_series         = data_profile.n_series,
            )
            explanation = f"{explanation} {foundation_explanation}"
        if differentiation is not None:
            explanation += (
                f" The target is differenced (order {differentiation}) before "
                f"training, as requested, and the predictions are integrated "
                f"back."
            )
            if dropped_windows:
                explanation += (
                    f" Window features of size {dropped_windows} are left out: "
                    f"with the differentiation they exceed the data budget."
                )
        if calendar_override is not None:
            explanation += (
                " Calendar features as requested." if calendar_override
                else " No calendar features, as requested."
            )
        if target_transformer is not None:
            explanation += (
                " Target not scaled, as requested." if target_transformer == "none"
                else f" Target scaled with {target_transformer}, as requested."
            )
        if dropna_override is not None:
            explanation += (
                " Training rows with missing values are dropped, as requested."
                if dropna_override
                else " Training rows with missing values are kept, as requested."
            )
        if use_exog_override is False and rule_use_exog:
            explanation += (
                f" Exogenous variables {data_profile.exog_columns} are not "
                f"used, as requested."
            )
        if fc == "ForecasterDirectMultiVariate":
            # Its script predicts one series, the first of the target, which
            # the plan did not say.
            explanation += (
                f" It predicts '{data_profile.target[0]}', the first series of "
                f"the target, from the lags of all the series."
                if isinstance(data_profile.target, list)
                else f" It predicts '{data_profile.target}'."
            )
        if baseline_explanation is not None:
            explanation = f"{explanation} {baseline_explanation}"
            if data_profile.exog_columns:
                explanation += (
                    f" Exogenous variables {data_profile.exog_columns} are "
                    f"not used: the baseline only repeats past target values."
                )

        unrecommended_message = None
        if unrecommended:
            unrecommended_message = (
                f"Forecaster '{forecaster}' is not among the recommended "
                f"candidates for this profile "
                f"({profile.forecaster_candidates}), but it is used as "
                f"requested. It may be slow or perform poorly on this data."
            )
            plan_warnings.append(unrecommended_message)

        # A chosen calendar feature finer than the frequency (`hour` on daily
        # data) gives a constant column: skforecast accepts it, so it is a
        # warning and not an error (decision 5 of 19.1).
        constant_calendar_message = None
        constant = constant_calendar_features(
            calendar_override or [], data_profile
        )
        if constant:
            constant_calendar_message = (
                f"Calendar features {constant} are finer than the frequency "
                f"of the data ('{data_profile.frequency}'): each one gives a "
                f"column with a single value, from which the model learns "
                f"nothing. Leave them out of `calendar_features`."
            )
            plan_warnings.append(constant_calendar_message)

        # MAPE asked for by the caller on a target the rules leave it out
        # for: their choice, so it is computed, but its value means nothing.
        mape_message = _meaningless_mape_message(metric_override, data_profile)
        if mape_message is not None:
            plan_warnings.append(mape_message)

        # The decisions the caller made instead of the rules: None asks for
        # the rule, and empty keyword arguments are the defaults.
        overridden_fields = [
            name
            for name, value in (
                ("forecaster", forecaster),
                ("estimator", estimator),
                ("estimator_kwargs", estimator_kwargs or None),
                ("lags", lags),
                ("window_features", window_features),
                ("metric", metric_override),
                ("use_exog", use_exog_override),
                ("differentiation", differentiation),
                ("calendar_features", calendar_override),
                ("target_transformer", target_transformer),
                ("dropna_from_series", dropna_override),
            )
            if value is not None
        ]

        plan = ForecastPlan(
            task_type           = task_type,
            forecaster          = fc,
            forecaster_kwargs   = forecaster_kwargs,
            estimator           = est,
            estimator_kwargs    = estimator_kwargs or {},
            steps               = steps,
            frequency           = data_profile.frequency,
            interval            = interval,
            interval_method     = interval_method,
            metric              = metric,
            metrics_to_compute  = metrics_to_compute,
            use_exog            = use_exog,
            preprocessing_steps = preprocessing_steps,
            warnings            = plan_warnings,
            overridden_fields   = overridden_fields,
            # Recorded only when the profile left columns out: without its
            # profile, the plan would run on every column of the data.
            exog_columns        = (
                list(data_profile.exog_columns)
                if data_profile.unused_columns else None
            ),
            explanation         = explanation,
        )

        _check_feature_name_collisions(plan, data_profile)

        # Warned once the plan exists, so a forecaster that a later check
        # rejects (the shape of the data, an argument it has no use for, a
        # foundation model or an interval it cannot serve) is never said to
        # be "used as requested", and with warnings raised as errors the
        # warning never hides that error.
        if unrecommended_message is not None:
            warnings.warn(unrecommended_message, UnrecommendedForecasterWarning)
        if constant_calendar_message is not None:
            warnings.warn(constant_calendar_message, UserWarning, stacklevel=2)
        if mape_message is not None:
            warnings.warn(mape_message, UserWarning, stacklevel=2)
        # Not kept in `plan.warnings`: it depends on where the plan is made,
        # not on the plan, and its script may run on another machine.
        warn_estimator_not_installed(plan.estimator, plan.task_type)

        return plan

    def refine_plan(
        self,
        profile: ForecastingProfile,
        plan: ForecastPlan,
        prompt: str | None = None,
        **overrides: Unpack[RefinePlanOverrides],
    ) -> ForecastPlan:
        """
        Re-derive a forecast plan applying user overrides or LLM guidance.

        Operates in two modes:

        - Deterministic mode (`prompt=None`): takes an existing plan and a
          set of overrides, then calls `plan()` with the merged parameters.
          Only the overridden fields change; everything else is re-derived
          deterministically from the original profile.
        - LLM mode (`prompt` provided): a specialized agent interprets the
          natural-language domain knowledge and suggests `lags` and
          `window_features`, which are merged on top of the deterministic
          plan. The agent's reasoning is appended to the returned plan's
          `explanation`.

        Supported overrides: `forecaster`, `estimator`, `estimator_kwargs`, `steps`,
        `interval`, `lags`, `window_features`, `metric`, `use_exog`, `differentiation`,
        `calendar_features`, `target_transformer`, `dropna_from_series` (see
        `RefinePlanOverrides`). What matters is whether a key is passed: an omitted
        key keeps the value of `plan`, while a key passed as None asks for the
        deterministic default (`interval=None` removes the prediction intervals,
        `lags=None` re-runs the PACF-based selection, `estimator_kwargs=None` resets the
        hyperparameters).

        Note that `lags` and `window_features` default to the values
        already stored in `plan.forecaster_kwargs`, so refining an
        unrelated field (e.g. `steps`) preserves the existing features
        rather than re-running the PACF-based selection. A value the new
        forecaster cannot use is not carried over: switching to a
        forecaster without lags (`ForecasterStats`, `ForecasterFoundation`,
        `ForecasterEquivalentDate`) drops `lags` and `window_features`,
        switching to another forecaster family drops `estimator` and
        `estimator_kwargs`, which are then re-derived, and changing the
        `estimator` without passing `estimator_kwargs` drops the kwargs of
        the previous estimator. The decisions added in 0.4.0 (`metric`,
        `use_exog`, `differentiation`, `calendar_features`,
        `target_transformer`, `dropna_from_series`) are carried over only
        when they are in `plan.overridden_fields` (and when the new forecaster can apply
        them); otherwise the rules decide them again. What is left out
        this way is named in a `PlanEditsDiscardedWarning` when it changes
        the plan: a value with an effect that the user chose (or the LLM
        refined, for `lags` and `window_features`), or a decision about the
        data that the rules made (`use_exog`, `differentiation`,
        `calendar_features`, `target_transformer`, `dropna_from_series`, and
        the `transformer_exog` and `categorical_features` of the exogenous
        columns it read) and the new forecaster cannot take. The
        `llm_refined_fields` marks of the original plan are kept for the
        fields whose value is carried over unchanged. The `end_train` split
        boundary is not kept: a refined plan starts in prediction mode, so
        pass `test_size` again to evaluate it.

        In LLM mode, explicit `lags`/`window_features` overrides take
        precedence over the LLM suggestion (a `UserWarning` is emitted for
        each shadowed field, and a note recording the overridden field(s) is
        appended to the explanation). When both are supplied explicitly, the
        LLM has nothing left to decide and is not called. LLM mode does not
        apply when the refined plan's `task_type` is `'statistical'`,
        `'foundation'` or `'baseline'`, which do not use lags or window
        features; the prompt is ignored with a `UserWarning` and the LLM is
        not called. When the agent omits a field, or the LLM call fails or
        its suggestion is invalid (non-positive, duplicated or empty lags,
        malformed window features) or cannot satisfy the data budget, that
        field keeps the plan's existing value (a `UserWarning` is emitted on
        failure).

        Parameters
        ----------
        profile : ForecastingProfile
            Original profile that produced the plan.
        plan : ForecastPlan
            Existing plan to refine.
        prompt : str, default None
            Natural-language domain knowledge used to guide LLM refinement of
            `lags` and `window_features`. When None, only the explicit
            overrides are applied. Requires an LLM to be configured.
        **overrides : Unpack[RefinePlanOverrides]
            Keyword arguments to override. Accepted keys:
            `forecaster`, `estimator`, `estimator_kwargs`, `steps`,
            `interval`, `lags`, `window_features`, `metric`, `use_exog`,
            `differentiation`, `calendar_features`, `target_transformer`,
            `dropna_from_series`. Typed through
            `RefinePlanOverrides`, so editors autocomplete them and type
            checkers reject unknown names; unknown keys also raise
            `ValueError` at run time.

        Returns
        -------
        plan : ForecastPlan
            Updated plan with overrides (and any LLM refinement) applied. In
            LLM mode, the agent's reasoning is appended to `plan.explanation`.
            The plan is rebuilt with `plan()`, so its `warnings` are those of
            that call (the ones of `plan` are not carried over), plus the
            text of the `PlanEditsDiscardedWarning`; the warnings about the
            `prompt` that this method emits are not added to them. Its
            `overridden_fields` names the overrides passed with a value and
            those of `plan` whose value the refined plan keeps.

        Warns
        -----
        PlanEditsDiscardedWarning
            When `plan` holds values that `plan()` does not build from what
            is carried over (values edited by hand, such as a key of
            `forecaster_kwargs`, or a metric that is not passed as `metric`):
            the refined plan does not keep them.
            The split boundary, the explanation, the warnings, the marks
            and the exogenous columns (recorded from the profile) are not
            compared, nor the fields overridden in the call. Also when the
            refined plan leaves out decisions of `plan` that its forecaster
            or its estimator cannot take (the `estimator_kwargs` of
            another estimator, the differentiation, calendar features,
            target transformer, lags refined by the LLM, or the
            `transformer_exog` and `categorical_features` of an
            autoregressive plan switched to `ForecasterStats`,
            `ForecasterFoundation` or the baseline): it names them and who
            chose them. A value without effect (no differencing, an empty
            list of calendar features, `'none'`) and one the rules decide
            again are not named, nor the lags, window features and
            estimator the rules chose. Both are said in a single warning.
        """

        allowed_keys = REFINE_PLAN_OVERRIDE_KEYS
        invalid_keys = set(overrides) - allowed_keys
        if invalid_keys:
            raise InvalidInputError(
                f"Invalid override keys: {sorted(invalid_keys)}. "
                f"Allowed keys: {sorted(allowed_keys)}.",
                field = sorted(invalid_keys)[0],
            )
        # Snapshot taken before the LLM branch injects its suggestions into
        # `overrides`, so that an inherited LLM mark is dropped only for a
        # field the caller overrode explicitly.
        explicit_keys = set(overrides)

        # The forecaster of the refined plan, not the one of `plan`, decides
        # whether the LLM has lags and window features to refine and which
        # values of `plan` still apply.
        target_forecaster = (
            overrides.get("forecaster", plan.forecaster) or profile.forecaster
        )
        target_task_type = FORECASTER_TASK_TYPES.get(
            target_forecaster, plan.task_type
        )

        reasoning = None
        shadowed_fields: list[str] = []
        llm_applied_fields: list[str] = []
        if prompt is not None:
            if self.llm is None:
                raise LLMRequiredError("refine_plan")

            if target_task_type in ("statistical", "foundation", "baseline"):
                warnings.warn(
                    f"LLM plan refinement does not apply to task_type "
                    f"'{target_task_type}' (no lags/window_features to refine). "
                    f"Ignoring prompt.",
                    UserWarning,
                    stacklevel=2,
                )
            elif "lags" in overrides and "window_features" in overrides:
                warnings.warn(
                    "Prompt ignored: both lags and window_features were set "
                    "explicitly, leaving nothing for the LLM to decide.",
                    UserWarning,
                    stacklevel=2,
                )
            else:
                # Fail fast when an explicit lags/window_features override
                # already exceeds the data budget, so an LLM call is not spent
                # only for self.plan() to reject the explicit value afterwards.
                explicit_lags = overrides.get("lags")
                explicit_window_features = overrides.get("window_features")
                if explicit_lags is not None:
                    _validate_lags(explicit_lags)
                if explicit_window_features is not None:
                    _validate_window_features(explicit_window_features)
                if explicit_lags is not None or explicit_window_features is not None:
                    _validate_max_window_size(
                        lags              = explicit_lags,
                        window_features   = explicit_window_features,
                        span_index_length = profile.data_profile.span_index_length,
                    )

                # pydantic-ai builds the provider with the agent, so a
                # missing API key fails here, before any call: it degrades
                # like a failed call. A missing package stays an
                # ImportError, which names the extra to install.
                try:
                    refinement_agent = self._resolve_plan_refinement_agent()
                except ImportError:
                    raise
                except Exception as exc:
                    warnings.warn(
                        f"LLM plan refinement failed ({exc}). Returning "
                        f"deterministic plan.",
                        UserWarning,
                        stacklevel=2,
                    )
                    llm_lags = llm_window_features = reasoning = None
                else:
                    llm_lags, llm_window_features, reasoning = (
                        refine_features_with_llm(
                            agent   = refinement_agent,
                            profile = profile,
                            plan    = plan,
                            prompt  = prompt,
                        )
                    )
                # Category-A precedence: an explicit lags/window_features
                # override wins over the LLM suggestion (warn and record each
                # shadowed field). Otherwise inject the LLM value only when the
                # agent actually suggested one; a field the agent omitted
                # (None), or a failed call (reasoning=None), preserves the
                # plan's existing value rather than re-running the
                # deterministic selection.
                if reasoning is not None:
                    llm_features = {
                        "lags": llm_lags,
                        "window_features": llm_window_features,
                    }
                    for field, value in llm_features.items():
                        if value is None:
                            continue
                        if field in overrides:
                            shadowed_fields.append(field)
                            warnings.warn(
                                f"Explicit {field} override shadowed the LLM "
                                f"suggestion.",
                                UserWarning,
                                stacklevel=2,
                            )
                        else:
                            overrides[field] = value
                            llm_applied_fields.append(field)

        carried = _carried_plan_arguments(plan, target_forecaster)
        # A differentiation order passed here takes room from the lags and
        # the window features. Those the rules chose are chosen again with
        # that order, as `plan()` does, instead of being carried over as
        # explicit values that no longer fit.
        if overrides.get("differentiation") is not None:
            for field in ("lags", "window_features"):
                if (
                    field not in overrides
                    and field not in plan.overridden_fields
                    and field not in plan.llm_refined_fields
                ):
                    carried[field] = None
        inherited_estimator = carried["estimator"]
        inherited_lags = carried["lags"]
        inherited_window_features = carried["window_features"]

        estimator = overrides.get("estimator", inherited_estimator)
        # Keyword arguments belong to the estimator they were written for
        # (`alpha` of Ridge, `cross_learning` of Chronos-3), so a different
        # estimator starts from its own defaults unless new ones are passed.
        if estimator != inherited_estimator:
            carried["estimator_kwargs"] = None
        plan_arguments = {"profile": profile, **carried, **overrides}
        try:
            refined_plan = self.plan(**plan_arguments)
        except InvalidInputError as exc:
            if (
                exc.field in _CHOSEN_DECISIONS
                and exc.field not in explicit_keys
                and carried.get(exc.field) is not None
            ):
                # A decision of `plan` that no longer applies (dropna False
                # with another estimator, say) is not dropped silently: the
                # error says where it came from and how to clear it.
                raise type(exc)(
                    f"{exc} `{exc.field}` was carried over from the plan, where "
                    f"the user chose it (`plan.overridden_fields`); pass "
                    f"`{exc.field}=None` to let the rule decide.",
                    code  = exc.code,
                    field = exc.field,
                    hint  = exc.hint,
                ) from exc
            if not llm_applied_fields:
                raise
            # A suggestion of the LLM that the plan rejects (lags named like
            # an exogenous column, too long for the data) falls back to the
            # values the plan had, which are valid on their own.
            warnings.warn(
                f"The LLM suggestion for {llm_applied_fields} was rejected "
                f"({exc}); the refined plan keeps the previous values.",
                UserWarning,
                stacklevel=2,
            )
            plan_arguments["lags"] = inherited_lags
            plan_arguments["window_features"] = inherited_window_features
            llm_applied_fields = []
            reasoning = None
            refined_plan = self.plan(**plan_arguments)
        # `plan()` takes no `offset`, and the baseline that `compare()` chose
        # is not the one `plan()` gives.
        refined_plan = keep_baseline_config(refined_plan, plan)

        # `self.plan()` returns a fresh plan that knows nothing about the
        # original one, so its LLM marks would otherwise be lost. A mark is
        # inherited only when the marked value itself was carried over: the
        # field was neither overridden explicitly nor re-suggested by the
        # LLM, and the refined plan still holds the same value. Switching to
        # a forecaster family without lags drops the value and the mark.
        inherited_fields = [
            field
            for field in plan.llm_refined_fields
            if field not in explicit_keys
            and field not in llm_applied_fields
            and plan.forecaster_kwargs.get(field) is not None
            and refined_plan.forecaster_kwargs.get(field)
            == plan.forecaster_kwargs.get(field)
        ]
        refined_plan.llm_refined_fields = inherited_fields + llm_applied_fields

        # `self.plan()` records every value passed to it, carried over or
        # suggested by the LLM. A decision of the user is one passed in this
        # call, or one of `plan` whose value the refined plan still holds.
        refined_plan.overridden_fields = [
            name
            for name in OVERRIDE_NAMES
            if (
                name in explicit_keys
                and overrides[name] is not None
                and overrides[name] != {}
            )
            or (
                name not in explicit_keys
                and name in plan.overridden_fields
                and plan_override_value(refined_plan, name)
                == plan_override_value(plan, name)
            )
        ]

        # Values edited by hand in `plan`, which `self.plan()` does not
        # rebuild, are lost: said, not dropped silently.
        discarded = self._discarded_edits(profile, plan, overrides, explicit_keys)
        message = None
        if discarded is None:
            message = (
                "refine_plan() rebuilds the plan with plan(), which rejects "
                "the values of the plan for this profile, so values edited by "
                "hand in the plan may have been discarded without being "
                "compared."
            )
        elif discarded:
            message = (
                f"refine_plan() rebuilds the plan with plan(), so these values "
                f"of the plan, which differ from what plan() builds for it, "
                f"were discarded: {discarded}. Pass the ones that "
                f"`refine_plan()` accepts ({sorted(REFINE_PLAN_OVERRIDE_KEYS)}) "
                f"as overrides to keep them."
            )
        # Decisions of `plan` that the refined forecaster or estimator
        # cannot take are not carried over: said, not dropped silently.
        dropped = dropped_plan_decisions(
            plan          = plan,
            refined       = refined_plan,
            explicit_keys = explicit_keys,
            discarded     = discarded or [],
            data_profile  = profile.data_profile,
        )
        # One warning for everything the refined plan leaves out.
        texts = [text for text in (message, dropped) if text is not None]
        if texts:
            message = " ".join(texts)
            refined_plan.warnings.append(message)
            warnings.warn(message, PlanEditsDiscardedWarning, stacklevel=2)

        if reasoning is not None:
            refined_plan.explanation += (
                f"\n\nLLM Refinement Reasoning:\n{reasoning}"
            )
            if shadowed_fields:
                # The LLM's narrative may describe a field that an explicit
                # override replaced. Record which fields actually took
                # precedence so the persisted explanation is not misleading.
                refined_plan.explanation += (
                    f"\n\nNote: explicit override(s) took precedence over the "
                    f"LLM suggestion for: {', '.join(shadowed_fields)}."
                )
            if llm_applied_fields:
                # LLM-suggested features are hypotheses, not measured
                # improvements. Make the lack of validation explicit so the
                # user does not read the plan as a proven accuracy gain.
                refined_plan.explanation += (
                    "\n\nNote: the LLM-suggested "
                    f"{' and '.join(llm_applied_fields)} are hypotheses, not "
                    "validated improvements. Confirm any expected accuracy "
                    "gain before relying on them."
                )

        return refined_plan

    def forecast_code(
        self,
        data: pd.Series | pd.DataFrame | str | Path | None = None,
        steps: int | None = None,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        exog: pd.DataFrame | pd.Series | str | Path | None = None,
        interval: list[float] | None = None,
        test_size: int | float | str | pd.Timestamp | None = None,
        forecaster: str | None = None,
        estimator: str | None = None,
        estimator_kwargs: dict | None = None,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        profile: ForecastingProfile | None = None,
        plan: ForecastPlan | None = None,
        *,
        metric: str | list[str] | None = None,
        use_exog: bool | None = None,
        differentiation: int | None = None,
        calendar_features: list[str] | None = None,
        target_transformer: str | None = None,
        dropna_from_series: bool | None = None,
    ) -> CodeGenerationResult:
        """
        Profile, plan, and generate a complete forecasting script.

        Convenience wrapper that chains `profile()`, `plan()`,
        and code generation in a single call. Pre-computed `profile`
        and/or `plan` can be passed to skip those stages (e.g. after
        modifying the plan with `refine_plan()`).

        The method operates in one of two modes depending on `test_size`:

        - Evaluation mode (`test_size` is set): the data is split into
        train and test sets, the forecaster is trained on the training
        set, predictions are made for the test set and metrics are
        computed against the held-out observations.
        - Prediction mode (`test_size` is None, the default): the
        forecaster is trained on all available data and forecasts the
        future. No metrics are returned because there is no ground
        truth to compare against. When the data contains exogenous
        variables, future values must be supplied through `exog`.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path, default None
            Input dataset, a single series, or path to a CSV file. Required
            when `profile` is not provided. When a pandas Series is passed,
            the target is derived from its name.
            A CSV path or URL is the file the generated script loads, also
            with a `profile` built from another file; with a DataFrame the
            script loads the path recorded in the profile.
        steps : int, default None
            Forecast horizon (number of steps ahead to predict). Required
            when `plan` is not provided. When a `plan` is given it defaults
            to `plan.steps` and must match it if given.
        target : str, list of str, default None
            Name of the column to forecast. Required when `profile`
            is not provided, unless `data` is a pandas Series (the Series
            name is used instead). For wide-format multi-series, pass a
            list of column names where each column is a series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        date_column : str, default None
            Name of the column containing timestamps. When None, the
            index of `data` is assumed to be a DatetimeIndex.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        series_id_column : str, default None
            Name of the column identifying individual series (long-format
            multi-series input). When None, the data is treated as
            single-series or wide-format multi-series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        exog : pandas DataFrame, pandas Series, str, Path, default None
            Future exogenous variables covering the forecast horizon, in
            memory or as the path of a CSV file, as in `forecast()`.
            Because this method only generates code, `exog` is optional
            here and is used only to validate the inputs and to tell which
            file the script reads: the path of a file, which the script
            reads by that path with its separator, decimal mark, thousands
            separator, encoding and format of the dates (read from the file
            here, as `forecast()` reads it), or `'exog_future.csv'` for
            values in memory and when `exog` is None. It must not be
            combined with `test_size`, and it must not be supplied when the
            data has no exogenous columns.
            Unlike `forecast()`, its dates and values are not checked, nor
            are the last values of the target: the script reads them when
            it runs.
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` (e.g. `[0.1, 0.9]` for 80 % interval). When
            None, no prediction intervals are computed. With a pre-built
            `plan`, a value replaces `plan.interval` and None keeps the
            intervals of the plan.
        test_size : int, float, str, pandas Timestamp, default None
            Size or start of the test set, selecting the evaluation or
            prediction mode described above.

            - int: the last `test_size` observations form the test set.
            - float in `(0, 1)`: the last fraction `test_size` of the
            observations form the test set.
            - str or pandas Timestamp: the first timestamp of the test
            set (the split boundary).

            When None (default), the method runs in prediction mode.
        forecaster : str, default None
            Explicit forecaster class name to use instead of the
            recommended one (e.g. `'ForecasterRecursive'`,
            `'ForecasterDirect'`, `'ForecasterRecursiveMultiSeries'`).
            When None, the most suitable forecaster is selected
            automatically from the characteristics of the data.
        estimator : str, default None
            Explicit regressor class name to use instead of the
            recommended one (e.g. `'HistGradientBoostingRegressor'`,
            `'LGBMRegressor'`). When None, a suitable estimator is
            selected automatically based on the dataset size.
        estimator_kwargs : dict, default None
            Keyword arguments for the estimator constructor (e.g.
            `{'n_estimators': 200, 'learning_rate': 0.05}`). Merged on
            top of built-in defaults (`random_state` and silencing
            flags), with user values taking precedence. When None, only
            the built-in defaults are used.
        lags : int, list of int, default None
            Explicit lag configuration. An integer uses lags 1 to `lags`;
            a list uses the specified lags. When None, lags are selected
            automatically from the partial autocorrelation of the series.
            Raises `ValueError` for a forecaster without lags
            (`ForecasterStats`, `ForecasterFoundation`,
            `ForecasterEquivalentDate`).
        window_features : list of dict, default None
            Explicit window (rolling) features configuration. Each dict
            must contain the keys `'stats'` (a list of rolling statistics)
            and `'window_size'` (a scalar int applied to every stat in
            that same dict), for example `[{'stats': ['mean', 'std'],
            'window_size': 3}, {'stats': ['mean'], 'window_size': 24},
            {'stats': ['mean'], 'window_size': 168}]`. To combine several
            window sizes, add one dict per size. Allowed stats are
            `'mean'`, `'std'`, `'min'`, `'max'`, `'sum'`, `'median'`,
            `'ratio_min_max'`, `'coef_variation'`, and `'ewm'`. When None,
            window features are selected automatically from the
            characteristics of the data.
        profile : ForecastingProfile, default None
            Pre-computed profile. If None, profiling is performed from
            `data`. When given, it is usually the profile the plan was
            built from. `data` is profiled again with its target, date and
            series id columns: data of another structure (another
            frequency, an exogenous column missing) raise `ValueError`, and
            data with other values (new rows or a new series, for example)
            run with the new profile, which says so in
            `DataProfile.warnings`. Columns the profile does not name are
            not used.
        plan : ForecastPlan, default None
            Pre-computed plan to skip planning. If None, a plan is
            generated from the profile. Requires `profile` to also be
            provided. `forecaster`, `estimator`, `estimator_kwargs`,
            `lags` and `window_features` are fixed by the plan: a value
            equal to the plan's is accepted and a different one raises
            `ValueError`, pointing to `refine_plan()`. The plan is validated
            again before the script is rendered, so one edited with
            `model_copy(update=...)` or by assignment raises
            `ValidationError` unless it is still a valid `ForecastPlan`.
            A plan built for data of another frequency or shape, or that
            uses exogenous variables the data does not have, raises
            `ValueError`.
        metric : str, list of str, default None
            Metric(s) the plan computes, as in `plan()`: the first one is
            the primary metric and only the ones given are computed. When
            None, they are selected from the data. With `plan`, a value
            equal to what the plan computes is accepted and a different one
            raises `ValueError`, pointing to `refine_plan()`.
        use_exog : bool, default None
            Whether the plan uses the exogenous columns, as in `plan()`.
            When None, the rule decides. With `plan`, it must match
            `plan.use_exog`.
        differentiation : int, default None
            Order of differencing of the target, as in `plan()`. With
            `plan`, it must match the order of the plan.
        calendar_features : list of str, default None
            Calendar features, as in `plan()`; an empty list for none.
        target_transformer : str, default None
            `'StandardScaler'` or `'none'`, as in `plan()`.
        dropna_from_series : bool, default None
            Whether to drop the training rows with missing values, as in
            `plan()`. With `plan`, these three must match the plan.

        Returns
        -------
        result : CodeGenerationResult
            Generated forecasting script and the decisions behind it.
            Contains the following attributes:

            - profile: profile of the input dataset and high-level
            modeling decisions.
            - plan: detailed forecasting plan.
            - code: generated Python script.
        """

        # A supplied profile is what the script is rendered from. When data
        # is supplied as well, check it is the dataset the profile describes.
        data_df = data
        if profile is not None and data is not None:
            data_df, *_ = _resolve_inputs_with_profile(
                data, target, date_column, series_id_column, profile
            )

        profile, plan = self._prepare_forecast(
            data             = data_df,
            target           = target,
            date_column      = date_column,
            series_id_column = series_id_column,
            steps            = steps,
            exog             = exog,
            interval         = interval,
            test_size        = test_size,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            lags             = lags,
            window_features  = window_features,
            profile          = profile,
            plan             = plan,
            require_exog     = False,
            overrides        = {
                "metric": metric,
                "use_exog": use_exog,
                "differentiation": differentiation,
                "calendar_features": calendar_features,
                "target_transformer": target_transformer,
                "dropna_from_series": dropna_from_series,
            },
        )
        profile = _with_data_path(profile, data)

        # The script reads the file the future values given were read from,
        # with its dialect, or `exog_future.csv` in the format of their
        # dates, which need not be those of the data.
        exog_file = None
        if plan.end_train is None and used_exog_columns(plan, profile.data_profile):
            if isinstance(exog, (str, Path)):
                # Read for how it is written; its values are not checked.
                _, exog_file = read_future_exog(
                                   path    = exog,
                                   data    = None,
                                   profile = profile.data_profile,
                               )
            else:
                exog_file = future_exog_file(
                                as_exog_frame(exog), profile.data_profile
                            )
        code = render_forecast_script(
                   profile   = profile.data_profile,
                   plan      = plan,
                   exog_file = exog_file,
               ).full_script

        return CodeGenerationResult(
            profile = profile,
            plan    = plan,
            code    = code,
        )

    def forecast(
        self,
        data: pd.Series | pd.DataFrame | str | Path,
        steps: int | None = None,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        exog: pd.DataFrame | pd.Series | str | Path | None = None,
        interval: list[float] | None = None,
        test_size: int | float | str | pd.Timestamp | None = None,
        forecaster: str | None = None,
        estimator: str | None = None,
        estimator_kwargs: dict | None = None,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        profile: ForecastingProfile | None = None,
        plan: ForecastPlan | None = None,
        *,
        metric: str | list[str] | None = None,
        use_exog: bool | None = None,
        differentiation: int | None = None,
        calendar_features: list[str] | None = None,
        target_transformer: str | None = None,
        dropna_from_series: bool | None = None,
    ) -> ForecastResult:
        """
        Execute a full forecasting workflow end-to-end.

        Convenience wrapper that chains `profile()`, `plan()`,
        validation and programmatic execution. Pre-computed `profile`
        and/or `plan` can be passed to skip those stages (e.g. after
        modifying the plan with `refine_plan()`).

        The method operates in one of two modes depending on `test_size`:

        - Evaluation mode (`test_size` is set): the data is split into
        train and test sets, the forecaster is trained on the training
        set, predictions are made for the test set and metrics are
        computed against the held-out observations. Before running, a
        missing value of the training set that the predictions read
        follows the rule of the prediction mode below (its last dates are
        not final rows: `test_size` sets them), and with
        `ForecasterRecursiveMultiSeries` every series needs a value on the
        last training date and on the test dates.
        A plan that carries the `end_train` of an earlier evaluation
        raises `ValueError` when `test_size` is not passed, instead of
        evaluating the same dates again: pass `test_size` to evaluate.
        - Prediction mode (`test_size` is None, the default): the
        forecaster is trained on all available data and forecasts the
        future. No metrics are returned because there is no ground
        truth to compare against. When the data contains exogenous
        variables, future values must be supplied through `exog`.
        Before running, final rows without a target value raise
        `InvalidInputError` (`ForecasterRecursiveMultiSeries`, which
        ignores them, gives a warning), and so does a missing value of the
        target that the lags read when the estimator does not tolerate
        missing values (a warning when it does), or that
        `ForecasterEquivalentDate` or the inverse of the differentiation
        reads. A missing value that no lag reads for the `steps` asked, or
        that only the rolling statistics read (they skip it), is left to
        the warning of skforecast: the predictions do not use it.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path
            Input dataset, a single series, or path to a CSV file. When a
            pandas Series is passed, the target is derived from its name.
            A CSV path or URL is the file the generated script loads, also
            with a `profile` built from another file; with a DataFrame the
            script loads the path recorded in the profile.
        steps : int, default None
            Forecast horizon (number of steps ahead to predict). Required
            when `plan` is not provided. When a `plan` is given it defaults
            to `plan.steps` and must match it if given.
        target : str, list of str, default None
            Name of the column to forecast. Optional only when `data` is a
            pandas Series (the Series name is used instead). For
            wide-format multi-series, pass a list of column names where
            each column is a series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        date_column : str, default None
            Name of the column containing timestamps. When None, the
            index of `data` is assumed to be a DatetimeIndex.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        series_id_column : str, default None
            Name of the column identifying individual series (long-format
            multi-series input). When None, the data is treated as
            single-series or wide-format multi-series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        exog : pandas DataFrame, pandas Series, str, Path, default None
            Future exogenous variables covering the forecast horizon: a
            row for each of the `steps` dates that follow the last date of
            the data (in long format, for each series, with the series id
            column), indexed or keyed by date as the data. A named pandas
            Series is one variable. Data without dates (a RangeIndex) take
            a row for each step, indexed by the positions that follow the
            last row of the data.

            A str or Path is a CSV file with them, read as the data are
            read (its separator, decimal mark, thousands separator and
            encoding are detected) with what the profile says of the data:
            the dates in the date column of the data, the series ids in its
            series id column, and dates whose day and month read in both
            orders in the order of the data. The generated script reads
            that same file by its path, with how it is written; values in
            memory are read by the script from `'exog_future.csv'`. In a
            file for data without dates, the rows are the steps of the
            horizon in order; a first column without a name (the index
            that `to_csv()` writes) holds their positions, which must
            follow the last row of the data.

            Used only in prediction mode (`test_size=None`) and required
            there when the plan uses exogenous variables. Must not be
            combined with `test_size`: in evaluation mode the test-set
            exogenous values are taken from the split. Its columns, dates
            (or positions) and values are checked
            before running: a missing date raises `InvalidInputError`, and
            a new category or a missing value raises when the estimator
            does not tolerate missing values and gives a warning when it
            does.
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` (e.g. `[0.1, 0.9]` for 80 % interval). When
            None, no prediction intervals are computed. With a pre-built
            `plan`, a value replaces `plan.interval` and None keeps the
            intervals of the plan.
        test_size : int, float, str, pandas Timestamp, default None
            Size or start of the test set, selecting the evaluation or
            prediction mode described above.

            - int: the last `test_size` observations form the test set.
            - float in `(0, 1)`: the last fraction `test_size` of the
            observations form the test set.
            - str or pandas Timestamp: the first timestamp of the test
            set (the split boundary).

            When None (default), the method runs in prediction mode.
        forecaster : str, default None
            Explicit forecaster class name to use instead of the
            recommended one (e.g. `'ForecasterRecursive'`,
            `'ForecasterDirect'`, `'ForecasterRecursiveMultiSeries'`).
            When None, the most suitable forecaster is selected
            automatically from the characteristics of the data.
        estimator : str, default None
            Explicit regressor class name to use instead of the
            recommended one (e.g. `'HistGradientBoostingRegressor'`,
            `'LGBMRegressor'`). When None, a suitable estimator is
            selected automatically based on the dataset size.
        estimator_kwargs : dict, default None
            Keyword arguments for the estimator constructor (e.g.
            `{'n_estimators': 200, 'learning_rate': 0.05}`). Merged on
            top of built-in defaults (`random_state` and silencing
            flags), with user values taking precedence. When None, only
            the built-in defaults are used.
        lags : int, list of int, default None
            Explicit lag configuration. An integer uses lags 1 to `lags`;
            a list uses the specified lags. When None, lags are selected
            automatically from the partial autocorrelation of the series.
            Raises `ValueError` for a forecaster without lags
            (`ForecasterStats`, `ForecasterFoundation`,
            `ForecasterEquivalentDate`).
        window_features : list of dict, default None
            Explicit window (rolling) features configuration. Each dict
            must contain the keys `'stats'` (a list of rolling statistics)
            and `'window_size'` (a scalar int applied to every stat in
            that same dict), for example `[{'stats': ['mean', 'std'],
            'window_size': 3}, {'stats': ['mean'], 'window_size': 24},
            {'stats': ['mean'], 'window_size': 168}]`. To combine several
            window sizes, add one dict per size. Allowed stats are
            `'mean'`, `'std'`, `'min'`, `'max'`, `'sum'`, `'median'`,
            `'ratio_min_max'`, `'coef_variation'`, and `'ewm'`. When None,
            window features are selected automatically from the
            characteristics of the data.
        profile : ForecastingProfile, default None
            Pre-computed profile. If None, profiling is performed from
            `data`. When given, it is usually the profile the plan was
            built from. `data` is profiled again with its target, date and
            series id columns: data of another structure (another
            frequency, an exogenous column missing) raise `ValueError`, and
            data with other values (new rows or a new series, for example)
            run with the new profile, which says so in
            `DataProfile.warnings`. Columns the profile does not name are
            not used.
        plan : ForecastPlan, default None
            Pre-computed plan to skip planning. If None, a plan is
            generated from the profile. Requires `profile` to also be
            provided. `forecaster`, `estimator`, `estimator_kwargs`,
            `lags` and `window_features` are fixed by the plan: a value
            equal to the plan's is accepted and a different one raises
            `ValueError`, pointing to `refine_plan()`. The plan is validated
            again before the script is rendered, so one edited with
            `model_copy(update=...)` or by assignment raises
            `ValidationError` unless it is still a valid `ForecastPlan`.
            A plan built for data of another frequency or shape, or that
            uses exogenous variables the data does not have, raises
            `ValueError`.
        metric : str, list of str, default None
            Metric(s) the plan computes, as in `plan()`: the first one is
            the primary metric and only the ones given are computed. When
            None, they are selected from the data. With `plan`, a value
            equal to what the plan computes is accepted and a different one
            raises `ValueError`, pointing to `refine_plan()`.
        use_exog : bool, default None
            Whether the plan uses the exogenous columns, as in `plan()`.
            When None, the rule decides. With `plan`, it must match
            `plan.use_exog`.
        differentiation : int, default None
            Order of differencing of the target, as in `plan()`. With
            `plan`, it must match the order of the plan.
        calendar_features : list of str, default None
            Calendar features, as in `plan()`; an empty list for none.
        target_transformer : str, default None
            `'StandardScaler'` or `'none'`, as in `plan()`.
        dropna_from_series : bool, default None
            Whether to drop the training rows with missing values, as in
            `plan()`. With `plan`, these three must match the plan.

        Returns
        -------
        result : ForecastResult
            Executed forecast and the decisions behind it. Contains the
            following attributes:

            - profile: profile of the input dataset and high-level
            modeling decisions.
            - plan: detailed forecasting plan that was executed.
            - code: generated Python script equivalent to the execution.
            - predictions: forecasted values for the requested steps,
            including the interval columns when `interval` is set.
            - metrics: evaluation metrics, with the columns of the
            metrics of `backtest()`: one per metric, named as the metric,
            and `levels` with several series. None in prediction mode
            (`test_size=None`), where there is no ground truth to evaluate
            against.

        Notes
        -----
        This method executes the same code that `forecast_code()`
        produces, ensuring perfect fidelity between the inspectable
        script (`ForecastResult.code`) and the actual execution.
        """

        # A path is read once the profile of the data is known, which says
        # how (its date column, the order of its dates).
        exog_path = exog if isinstance(exog, (str, Path)) else None
        exog = exog if exog_path is not None else as_exog_frame(exog)
        data_df, target, date_column, series_id_column = (
            _resolve_inputs_with_profile(
                data, target, date_column, series_id_column, profile
            )
        )

        profile, plan = self._prepare_forecast(
            data             = data_df,
            target           = target,
            date_column      = date_column,
            series_id_column = series_id_column,
            steps            = steps,
            exog             = exog,
            interval         = interval,
            test_size        = test_size,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            lags             = lags,
            window_features  = window_features,
            profile          = profile,
            plan             = plan,
            require_exog     = True,
            overrides        = {
                "metric": metric,
                "use_exog": use_exog,
                "differentiation": differentiation,
                "calendar_features": calendar_features,
                "target_transformer": target_transformer,
                "dropna_from_series": dropna_from_series,
            },
        )
        profile = _with_data_path(profile, data)

        exog_file = None
        if plan.end_train is not None:
            _check_holdout_target(
                data         = data_df,
                data_profile = profile.data_profile,
                plan         = plan,
            )
        elif exog is not None:
            # The future values are read from their own file, with its
            # dialect and the format of its dates, not those of the data: a
            # file saved with `to_csv()` has ISO 8601 dates.
            if exog_path is not None:
                exog, read_file = read_future_exog(
                                      path    = exog_path,
                                      data    = data_df,
                                      profile = profile.data_profile,
                                  )
                check_exog_covers_horizon(exog, plan.steps)
            else:
                read_file = None
            if used_exog_columns(plan, profile.data_profile):
                exog_file = (
                    read_file if read_file is not None
                    else future_exog_file(exog, profile.data_profile)
                )
            validate_future_exog(
                exog      = exog,
                data      = data_df,
                profile   = profile.data_profile,
                plan      = plan,
                exog_file = exog_file,
            )
        validate_infinite_target(
            data       = data_df,
            profile    = profile.data_profile,
            plan       = plan,
            prediction = plan.end_train is None,
        )
        validate_series_lengths(
            data      = data_df,
            profile   = profile.data_profile,
            plan      = plan,
            end_train = plan.end_train,
        )
        validate_training_rows(
            data    = data_df,
            profile = profile.data_profile,
            plan    = plan,
        )
        # Last of the checks: it can warn, and a warning is not given for a
        # forecast that a later check rejects.
        validate_evaluation_partition(
            data    = data_df,
            profile = profile.data_profile,
            plan    = plan,
        )

        check_estimator_installed(plan.estimator, plan.task_type)

        result = run_forecast(
            data             = data_df,
            profile          = profile.data_profile,
            plan             = plan,
            exog             = exog,
            exog_file        = exog_file,
        )

        return ForecastResult(
            profile     = profile,
            plan        = plan,
            code        = result["rendered_code"].full_script,
            metrics     = result["metrics"],
            predictions = result["predictions"],
        )

    def create_cv(
        self,
        profile: ForecastingProfile,
        plan: ForecastPlan,
        prompt: str | None = None,
        initial_train_size: int | str | pd.Timestamp | None = None,
        fold_stride: int | None = None,
        refit: bool | int | None = None,
        fixed_train_size: bool | None = None,
        gap: int | None = None,
        skip_folds: int | list[int] | None = None,
        allow_incomplete_fold: bool | None = None,
    ) -> CVResult:
        """
        Generate a time series cross-validation strategy for backtesting.

        Produces a `TimeSeriesFold` [1]_ configured with smart defaults
        derived from the profile and plan. 
        
        Explicit keyword arguments override defaults. If None, they are 
        automatically determined based on the profile and plan characteristics.

        Parameters
        ----------
        profile : ForecastingProfile
            Output of `profile()`.
        plan : ForecastPlan
            Output of `plan()`.
        prompt : str, default None
            Natural language description of the evaluation scenario.
            Requires an LLM to be configured. If None or no LLM is
            available, deterministic defaults are used.
        initial_train_size : int, str, pandas Timestamp, default None
            Number of observations used for initial training. 
            
            - If `None`, initial training size is automatically determined based 
            on the profile and plan.
            - If an integer, the number of observations used for initial training.
            - If a date string (ISO format, e.g. `'2023-03-01'`) or pandas 
            Timestamp, it is the last date included in the initial training set. 
            Requires a datetime index with a known frequency; a `ValueError` is 
            raised otherwise, or when the date cannot be parsed.

            When the first training window is shorter than the forecaster
            of `plan` needs (more than its window: its largest lag or window
            feature plus the differentiation order, or the offsets of the
            baseline; plus `steps` for a direct forecaster), for example
            with a horizon that leaves no room for it, a `UserWarning` says
            that `backtest()` of this plan raises (`backtest_code()` raises
            too); the strategy can still serve forecasters with a smaller
            window in `compare()`.
        fold_stride : int, default None
            Number of observations that the start of the test set advances between
            consecutive folds.

            - If `None`, it defaults to the same value as `steps`, meaning that folds
            are placed back-to-back without overlap.
            - If `fold_stride < steps`, test sets overlap and multiple forecasts will
            be generated for the same observations.
            - If `fold_stride > steps`, gaps are left between consecutive test sets.
            **New in version 0.18.0**
        refit : bool, int, default None
            Whether to refit the forecaster in each fold.

            - If `None`, the forecaster is trained once, in the first fold
            (`False`, the skforecast default). Refitting multiplies the
            training cost by the number of folds, which the explanation
            states.
            - If `True`, the forecaster is refitted in each fold.
            - If `False`, the forecaster is trained only in the first fold.
            - If an integer, the forecaster is trained in the first fold and then refitted
            every `refit` folds.
        fixed_train_size : bool, default None
            Whether the training size is fixed or increases in each fold.
            Only applies when the forecaster is refitted: with `refit=False`
            (explicit or by default) it has no effect and an
            `IgnoredArgumentWarning` says so, except for `ForecasterStats`,
            which is always refitted.
        gap : int, default None
            Number of observations between the end of the training set and the start of the
            test set. A direct forecaster cannot be backtested with a gap
            (each fold would ask it for `steps + gap` steps): for a direct
            plan, a `UserWarning` says that its `backtest()` and
            `backtest_code()` raise, while the strategy can still serve the
            candidates of `compare()` that are not direct.
        skip_folds : int, list, default None
            Number of folds to skip.

            - If an integer, every 'skip_folds'-th is returned.
            - If a list, the indexes of the folds to skip.

            For example, if `skip_folds=3` and there are 10 folds, the returned folds are
            0, 3, 6, and 9. If `skip_folds=[1, 2, 3]`, the returned folds are 0, 4, 5, 6, 7,
            8, and 9. A list with an index beyond the folds of the strategy
            raises `ValueError`. So does any value, an empty list included,
            for a `ForecasterStats` plan: skforecast refits it in every fold
            and rejects `skip_folds`.
        allow_incomplete_fold : bool, default None
            Whether to allow the last fold to include fewer observations than `steps`.
            If `False`, the last fold is excluded if it is incomplete.

        Returns
        -------
        result : CVResult
            Cross-validation strategy and the decisions behind it. Pass it
            as `cv` to `backtest()`, `backtest_code()` or `compare()`, or
            as `context` to `ask()`. Contains the following attributes:

            - profile: profile the strategy was derived from.
            - plan: plan the strategy was derived from.
            - cv: configured `TimeSeriesFold` fold splitter.
            - cv_config: resolved `TimeSeriesFold` parameters plus the
            resulting `n_folds`. For a `ForecasterStats` plan, the
            strategy skforecast runs: `refit=True` (it refits ARIMA in
            every fold) and, when `cv` does not refit,
            `fixed_train_size=True`.
            - code: Python snippet that builds the `TimeSeriesFold` of
            `cv_config`, the one the backtesting script embeds.
            - explanation: human-readable explanation of the chosen
            configuration (LLM reasoning first when a prompt was used).
            - overridden_fields: names of the parameters passed with a
            value other than None, instead of the defaults.
            - fields_without_effect: names in `overridden_fields` that have
            no effect on the forecaster of the plan.
            - llm_configured: whether the LLM set the parameters that were
            not passed (False when its call failed).
            - defaults_explanation: why the parameters that were not passed
            have their value, and which ones were passed.

        References
        ----------
        [1] Skforecast `TimeSeriesFold` API Reference:
            https://skforecast.org/latest/api/model_selection#skforecast.model_selection._split.TimeSeriesFold
        
        """

        # -----------------------------------------------------------------
        # LLM path: when prompt is provided, use LLM for CV configuration
        # -----------------------------------------------------------------
        if prompt is not None and self.llm is None:
            raise LLMRequiredError("create_cv")
        # The default `initial_train_size` cannot leave two folds when the
        # horizon is half the data or more: say so instead of the error of
        # skforecast on an `initial_train_size` that was not passed.
        if initial_train_size is None:
            check_default_folds_fit(plan, profile.data_profile)

        # All CV parameters the LLM would otherwise decide. When every one is
        # set explicitly, the LLM has nothing left to decide, so skip the call.
        llm_decidable = (
            initial_train_size,
            refit,
            fixed_train_size,
            gap,
            fold_stride,
            skip_folds,
            allow_incomplete_fold,
        )
        use_llm = prompt is not None
        if use_llm and all(param is not None for param in llm_decidable):
            warnings.warn(
                "Prompt ignored: all CV parameters were set explicitly, "
                "leaving nothing for the LLM to decide.",
                UserWarning,
                stacklevel=2,
            )
            use_llm = False

        cv_agent = None
        if use_llm:
            # pydantic-ai builds the provider with the agent, so a missing
            # API key fails here, before any call: it degrades like a
            # failed call. A missing package stays an ImportError, which
            # names the extra to install.
            try:
                cv_agent = self._resolve_cv_agent()
            except ImportError:
                raise
            except Exception as exc:
                warnings.warn(
                    f"LLM CV configuration failed ({exc}). Falling back to "
                    f"deterministic defaults.",
                    UserWarning,
                    stacklevel=2,
                )
                use_llm = False

        if use_llm:
            defaults = configure_cv_with_llm(
                           agent    = cv_agent,
                           profile  = profile,
                           plan     = plan,
                           prompt   = prompt,
                           explicit = frozenset(
                               name for name, value in {
                                   "initial_train_size": initial_train_size,
                                   "refit": refit,
                                   "fixed_train_size": fixed_train_size,
                                   "gap": gap,
                                   "fold_stride": fold_stride,
                                   "skip_folds": skip_folds,
                                   "allow_incomplete_fold": allow_incomplete_fold,
                               }.items()
                               if value is not None
                           ),
                       )
        else:
            # Compute deterministic defaults
            defaults = derive_cv_defaults(profile=profile, plan=plan)

        # Apply explicit overrides
        overrides = {
            "initial_train_size": initial_train_size,
            "refit": refit,
            "fixed_train_size": fixed_train_size,
            "gap": gap,
            "fold_stride": fold_stride,
            "skip_folds": skip_folds,
            "allow_incomplete_fold": allow_incomplete_fold,
        }
        for key, value in overrides.items():
            if value is not None:
                defaults[key] = value

        # The parameters the caller chose instead of the defaults: None asks
        # for the default, any other value is applied above, an empty list
        # of folds to skip included. In the canonical order, the one the
        # result keeps, so the text built here names them as `backtest()`
        # and `compare()` do.
        overridden_fields = [
            name for name in CV_OVERRIDE_NAMES if overrides[name] is not None
        ]
        # Present when the LLM configured the strategy, absent when its call
        # failed and the deterministic defaults were used instead.
        llm_configured = "_reasoning" in defaults

        # The LLM narrative is not a TimeSeriesFold parameter: keep it out
        # of the splitter and prepend it to the explanation.
        reasoning = defaults.pop("_reasoning", None)

        # With the `refit` that runs, which the LLM may have chosen.
        _warn_window_without_refit(
            fixed_train_size = fixed_train_size,
            refit            = defaults.get("refit"),
            forecaster       = plan.forecaster,
        )
        # skforecast rejects it when the plan is backtested, a call later.
        issue = stats_skip_folds_issue(plan.forecaster, defaults.get("skip_folds"))
        if issue is not None:
            raise InvalidInputError(
                f"{issue}. Leave `skip_folds` out to backtest this plan.",
                field = "skip_folds",
                hint  = STATS_FEWER_FOLDS,
            )

        # Same construction and validation path the LLM loop uses, so a
        # configuration that passed there cannot fail here. Resolves a
        # fractional or Timestamp initial_train_size, checks a date-based
        # one against the dataset index and requires at least 2 folds.
        cv = build_cv(cv_params=defaults, data_profile=profile.data_profile)
        _warn_direct_gap(plan, cv.gap)
        warn_first_window(plan, cv, profile.data_profile)
        warn_backtest_missing_values(plan, profile.data_profile)
        warn_interval_residuals(plan, cv, profile.data_profile)
        cv_config, cv_explanation = resolve_cv_config(
            cv,
            profile.data_profile,
            trains     = plan.task_type != "foundation",
            forecaster = plan.forecaster,
        )

        if reasoning:
            cv_explanation = f"{reasoning} {cv_explanation}"

        # skforecast refits ForecasterStats in every fold whatever `refit`
        # says. The script, `cv_config` and the explanation say what runs;
        # an argument the user passed and that does not run is also warned
        # about, so it is not replaced without notice.
        executed = cv_as_executed(cv, plan.forecaster)
        ignored = [
            f"`{name}={value!r}`"
            for name, value, ran in (
                ("refit", refit, executed.refit),
                ("fixed_train_size", fixed_train_size, executed.fixed_train_size),
            )
            if value is not None and value != ran
        ]
        if ignored:
            warnings.warn(
                f"{' and '.join(ignored)} do not apply to ForecasterStats: "
                f"skforecast refits it in every fold, so its backtest runs "
                f"with `refit=True` and "
                f"`fixed_train_size={executed.fixed_train_size}`. Pass those "
                f"values to avoid this warning.",
                IgnoredArgumentWarning,
                stacklevel = 2,
            )

        # The same snippet the backtesting script embeds, so the strategy
        # can be inspected and reproduced on its own. For ForecasterStats it
        # is the strategy skforecast runs, while `cv` keeps the parameters
        # as given, so reusing it with another forecaster does not change
        # how that one is trained.
        code_lines = ["from skforecast.model_selection import TimeSeriesFold", ""]
        _emit_cv_configuration(code_lines, executed)

        # Where each value comes from, kept apart from the explanation of
        # the strategy, which `backtest()` rebuilds from the splitter alone.
        fields_without_effect, defaults_explanation = resolve_cv_provenance(
            created_profile = profile,
            created_plan    = plan,
            cv              = cv,
            cv_config       = cv_config,
            plan            = plan,
            overridden      = overridden_fields,
            llm_configured  = llm_configured,
        )

        return CVResult(
            profile               = profile,
            plan                  = plan,
            cv                    = cv,
            cv_config             = cv_config,
            code                  = "\n".join(code_lines).rstrip("\n") + "\n",
            explanation           = cv_explanation,
            overridden_fields     = overridden_fields,
            fields_without_effect = fields_without_effect,
            llm_configured        = llm_configured,
            defaults_explanation  = defaults_explanation,
        )

    def backtest_code(
        self,
        data: pd.Series | pd.DataFrame | str | Path | None,
        cv: TimeSeriesFold | CVResult,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        interval: list[float] | None = None,
        forecaster: str | None = None,
        estimator: str | None = None,
        estimator_kwargs: dict | None = None,
        profile: ForecastingProfile | None = None,
        plan: ForecastPlan | None = None,
        *,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        metric: str | list[str] | None = None,
        use_exog: bool | None = None,
        differentiation: int | None = None,
        calendar_features: list[str] | None = None,
        target_transformer: str | None = None,
        dropna_from_series: bool | None = None,
    ) -> CodeGenerationResult:
        """
        Profile, plan, and generate a complete backtesting script.

        Convenience wrapper that chains `profile()`, `plan()`, and
        backtesting code generation in a single call. Pre-computed
        `profile` and/or `plan` can be passed to skip those stages.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path, None
            Input dataset, a single series, or path to a CSV file. When a
            pandas Series is passed, the target is derived from its name.
            A CSV path or URL is the file the generated script loads, also
            with a `profile` built from another file. None is accepted when
            `profile` and `plan` are given: the script is rendered from the
            profile and loads the data path recorded in it.
        cv : TimeSeriesFold, CVResult
            Time series cross-validation fold splitter (output of
            `create_cv()` or user-constructed) [1]_.
            The differentiation order comes from the plan (skforecast takes
            it from the window of the forecaster): a strategy serves plans
            with any order, and its `differentiation`, deprecated in
            skforecast 0.27, is not read.
            The `CVResult` returned by `create_cv()` is accepted as well;
            its `cv` splitter is used.
            Without `plan` and the arguments of the model (`forecaster`,
            `estimator`, `estimator_kwargs`, `interval` and the
            keyword-only overrides), its plan is the one run. Its profile must
            describe data of the same structure (format, target, series,
            frequency, exogenous columns), or `ValueError` is raised. A
            direct forecaster with a `gap` raises `ValueError`: each fold
            would ask it for `steps + gap` steps. So does a `ForecasterStats`
            plan with any `skip_folds`, which skforecast rejects for it, and
            a first training
            window with fewer observations than the forecaster needs: more
            than its window size, or at least its window size plus `steps`
            for a direct forecaster.
        target : str, list of str, default None
            Name of the column(s) to forecast. Optional only when `data`
            is a pandas Series (the Series name is used instead). For
            wide-format multi-series, pass a list of column names where
            each column is a series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        date_column : str, default None
            Name of the column containing timestamps. When None, the
            index of `data` is assumed to be a DatetimeIndex.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        series_id_column : str, default None
            Name of the column identifying individual series (long-format
            multi-series input). When None, the data is treated as
            single-series or wide-format multi-series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` (e.g. `[0.1, 0.9]` for 80 % interval). When
            None, no prediction intervals are computed. With a pre-built
            `plan`, a value replaces `plan.interval` and None keeps the
            intervals of the plan.
        forecaster : str, default None
            Explicit forecaster class name to use instead of the
            recommended one (e.g. `'ForecasterRecursive'`,
            `'ForecasterDirect'`, `'ForecasterRecursiveMultiSeries'`).
            When None, the most suitable forecaster is selected
            automatically from the characteristics of the data.
        estimator : str, default None
            Explicit regressor class name to use instead of the
            recommended one (e.g. `'HistGradientBoostingRegressor'`,
            `'LGBMRegressor'`). When None, a suitable estimator is
            selected automatically based on the dataset size.
        estimator_kwargs : dict, default None
            Keyword arguments for the estimator constructor (e.g.
            `{'n_estimators': 200, 'learning_rate': 0.05}`). Merged on
            top of built-in defaults (`random_state` and silencing
            flags), with user values taking precedence. When None, only
            the built-in defaults are used.
        profile : ForecastingProfile, default None
            Pre-computed profile, usually the profile the plan was built
            from. `data` is profiled again with its target, date and
            series id columns: data of another structure (another
            frequency, an exogenous column missing) raise `ValueError`, and
            data with other values (new rows or a new series, for example)
            run with the new profile, which says so in
            `DataProfile.warnings`. Columns the profile does not name are
            not used.
        plan : ForecastPlan, default None
            Pre-computed plan to skip planning. `forecaster`, `estimator`
            and `estimator_kwargs` are fixed by the plan: a value equal
            to the plan's is accepted and a different one raises
            `ValueError`, pointing to `refine_plan()`. The plan is validated
            again before the script is rendered, so one edited with
            `model_copy(update=...)` or by assignment raises
            `ValidationError` unless it is still a valid `ForecastPlan`.
        lags : int, list of int, default None
            Explicit lag configuration, as in `plan()`. With `plan`, it
            must match the plan.
        window_features : list of dict, default None
            Explicit window features configuration, as in `plan()`. With
            `plan`, it must match the plan.
        metric : str, list of str, default None
            Metric(s) the plan computes, as in `plan()`: the first one is
            the primary metric and only the ones given are computed. When
            None, they are selected from the data. With `plan`, a value
            equal to what the plan computes is accepted and a different one
            raises `ValueError`, pointing to `refine_plan()`.
        use_exog : bool, default None
            Whether the plan uses the exogenous columns, as in `plan()`.
            When None, the rule decides. With `plan`, it must match
            `plan.use_exog`.
        differentiation : int, default None
            Order of differencing of the target, as in `plan()`. With
            `plan`, it must match the order of the plan.
        calendar_features : list of str, default None
            Calendar features, as in `plan()`; an empty list for none.
        target_transformer : str, default None
            `'StandardScaler'` or `'none'`, as in `plan()`.
        dropna_from_series : bool, default None
            Whether to drop the training rows with missing values, as in
            `plan()`. With `plan`, these three must match the plan.

        Returns
        -------
        result : CodeGenerationResult
            Generated backtesting script and the decisions behind it.
            Contains the following attributes:

            - profile: profile of the input dataset and high-level
            modeling decisions.
            - plan: detailed forecasting plan.
            - code: generated Python backtesting script.

        Notes
        -----
        `lags` and `window_features` can be passed here, but the strategy of
        `create_cv()` was sized for the window of the plan it was built
        from, and a first training window too short for the window of the
        forecaster raises (see `cv`).

        To keep both consistent, build the plan with `plan()` (or
        `refine_plan()`), pass it via `plan`, and build a matching `cv` with
        `create_cv()`.

        References
        ----------
        [1] Skforecast `TimeSeriesFold` API Reference:
            https://skforecast.org/latest/api/model_selection#skforecast.model_selection._split.TimeSeriesFold

        """

        cv_result = cv if isinstance(cv, CVResult) else None
        cv = _unwrap_cv(cv)
        # Read once, as `backtest()` does: the dates give the time zone of
        # the strategy the script runs.
        data_df = data
        if data is not None:
            data_df, target, date_column, series_id_column = (
                _resolve_inputs_with_profile(
                    data, target, date_column, series_id_column, profile
                )
            )

        profile, plan = self._prepare_backtest(
            data             = data_df,
            target           = target,
            cv               = cv,
            date_column      = date_column,
            series_id_column = series_id_column,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            interval         = interval,
            profile          = profile,
            plan             = plan,
            cv_result        = cv_result,
            lags             = lags,
            window_features  = window_features,
            overrides        = {
                "metric": metric,
                "use_exog": use_exog,
                "differentiation": differentiation,
                "calendar_features": calendar_features,
                "target_transformer": target_transformer,
                "dropna_from_series": dropna_from_series,
            },
        )
        profile = _with_data_path(profile, data)
        # The script would fail, as `backtest()` says before running it.
        _check_direct_gap(plan, cv)
        _check_stats_skip_folds(plan, cv)
        check_first_window(plan, cv, profile.data_profile, strict=False)

        code = render_backtesting_script(
            profile = profile.data_profile,
            plan    = plan,
            cv      = _cv_in_time_zone(cv, data_df, profile.data_profile),
        ).full_script

        return CodeGenerationResult(
            profile = profile,
            plan    = plan,
            code    = code,
        )

    def backtest(
        self,
        data: pd.Series | pd.DataFrame | str | Path,
        cv: TimeSeriesFold | CVResult,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        interval: list[float] | None = None,
        forecaster: str | None = None,
        estimator: str | None = None,
        estimator_kwargs: dict | None = None,
        profile: ForecastingProfile | None = None,
        plan: ForecastPlan | None = None,
        show_progress: bool = True,
        *,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        metric: str | list[str] | None = None,
        use_exog: bool | None = None,
        differentiation: int | None = None,
        calendar_features: list[str] | None = None,
        target_transformer: str | None = None,
        dropna_from_series: bool | None = None,
        confirm_cost: bool | int = False,
    ) -> BacktestResult:
        """
        Execute backtesting with a pre-configured time series cross-validation 
        strategy (`TimeSeriesFold` [1]_).

        Chains `profile()`, `plan()`, and backtesting execution
        using the provided `TimeSeriesFold`. The `steps` parameter is
        inferred from `cv.steps`.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path
            Input dataset, a single series, or path to a CSV file. When a
            pandas Series is passed, the target is derived from its name.
            A CSV path or URL is the file the generated script loads, also
            with a `profile` built from another file; with a DataFrame the
            script loads the path recorded in the profile.
        cv : TimeSeriesFold, CVResult
            Time series cross-validation fold splitter (output of `create_cv()`
            or user-constructed) [1]_.
            The differentiation order comes from the plan (skforecast takes
            it from the window of the forecaster): a strategy serves plans
            with any order, and its `differentiation`, deprecated in
            skforecast 0.27, is not read.
            The `CVResult` returned by `create_cv()` is accepted as well;
            its `cv` splitter is used.
            Without `plan` and the arguments of the model (`forecaster`,
            `estimator`, `estimator_kwargs`, `interval` and the
            keyword-only overrides), its plan is the one run. Its profile must
            describe data of the same structure (format, target, series,
            frequency, exogenous columns), or `ValueError` is raised. A
            direct forecaster with a `gap` raises `ValueError`: each fold
            would ask it for `steps + gap` steps. So does a `ForecasterStats`
            plan with any `skip_folds`, which skforecast rejects for it, and
            a first training
            window with fewer observations than the forecaster needs: more
            than its window size, or at least its window size plus `steps`
            for a direct forecaster.
        target : str, list of str, default None
            Name of the column(s) to forecast. Optional only when `data`
            is a pandas Series (the Series name is used instead). For
            wide-format multi-series, pass a list of column names where
            each column is a series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        date_column : str, default None
            Name of the column containing timestamps. When None, the
            index of `data` is assumed to be a DatetimeIndex.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        series_id_column : str, default None
            Name of the column identifying individual series (long-format
            multi-series input). When None, the data is treated as
            single-series or wide-format multi-series.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` (e.g. `[0.1, 0.9]` for 80 % interval). When
            None, no prediction intervals are computed. With a pre-built
            `plan`, a value replaces `plan.interval` and None keeps the
            intervals of the plan.
        forecaster : str, default None
            Explicit forecaster class name to use instead of the
            recommended one (e.g. `'ForecasterRecursive'`,
            `'ForecasterDirect'`, `'ForecasterRecursiveMultiSeries'`).
            When None, the most suitable forecaster is selected
            automatically from the characteristics of the data.
        estimator : str, default None
            Explicit regressor class name to use instead of the
            recommended one (e.g. `'HistGradientBoostingRegressor'`,
            `'LGBMRegressor'`). When None, a suitable estimator is
            selected automatically based on the dataset size.
        estimator_kwargs : dict, default None
            Keyword arguments for the estimator constructor (e.g.
            `{'n_estimators': 200, 'learning_rate': 0.05}`). Merged on
            top of built-in defaults (`random_state` and silencing
            flags), with user values taking precedence. When None, only
            the built-in defaults are used.
        profile : ForecastingProfile, default None
            Pre-computed profile, usually the profile the plan was built
            from. `data` is profiled again with its target, date and
            series id columns: data of another structure (another
            frequency, an exogenous column missing) raise `ValueError`, and
            data with other values (new rows or a new series, for example)
            run with the new profile, which says so in
            `DataProfile.warnings`. Columns the profile does not name are
            not used.
        plan : ForecastPlan, default None
            Pre-computed plan to skip planning. `forecaster`, `estimator`
            and `estimator_kwargs` are fixed by the plan: a value equal
            to the plan's is accepted and a different one raises
            `ValueError`, pointing to `refine_plan()`. The plan is validated
            again before the script is rendered, so one edited with
            `model_copy(update=...)` or by assignment raises
            `ValidationError` unless it is still a valid `ForecastPlan`.
        show_progress : bool, default True
            Whether to display a progress bar during backtesting.
        lags : int, list of int, default None
            Explicit lag configuration, as in `plan()`. With `plan`, it
            must match the plan.
        window_features : list of dict, default None
            Explicit window features configuration, as in `plan()`. With
            `plan`, it must match the plan.
        metric : str, list of str, default None
            Metric(s) the plan computes, as in `plan()`: the first one is
            the primary metric and only the ones given are computed. When
            None, they are selected from the data. With `plan`, a value
            equal to what the plan computes is accepted and a different one
            raises `ValueError`, pointing to `refine_plan()`.
        use_exog : bool, default None
            Whether the plan uses the exogenous columns, as in `plan()`.
            When None, the rule decides. With `plan`, it must match
            `plan.use_exog`.
        differentiation : int, default None
            Order of differencing of the target, as in `plan()`. With
            `plan`, it must match the order of the plan.
        calendar_features : list of str, default None
            Calendar features, as in `plan()`; an empty list for none.
        target_transformer : str, default None
            `'StandardScaler'` or `'none'`, as in `plan()`.
        dropna_from_series : bool, default None
            Whether to drop the training rows with missing values, as in
            `plan()`. With `plan`, these three must match the plan.
        confirm_cost : bool, int, default False
            Confirmation of an expensive run: a backtest that fits more than
            50 estimators (a direct forecaster fits one per step in every
            training) or, for a foundation model, forecasts more than 500
            inference windows (one per series and fold) raises
            `CostNotConfirmedError` before anything runs, with its cost and
            the changes that lower it, unless it is confirmed: pass True to
            run it once you have read that cost. An integer confirms it only
            when it is the figure of its cost (`CostNotConfirmedError.figure`:
            the estimator fits, or the inference windows of a foundation
            model), so it no longer runs once the strategy or the plan
            change that cost; it is the form the MCP server asks of an
            agent. Below those thresholds it is not read.

        Returns
        -------
        result : BacktestResult
            Backtesting outcome and the decisions behind it. Contains the
            following attributes:

            - profile: profile of the input dataset and high-level
            modeling decisions.
            - plan: detailed forecasting plan that was executed.
            - cv_config: resolved `TimeSeriesFold` parameters plus the
            resulting `n_folds`.
            - metrics: backtesting metric values returned by skforecast.
            With an interval, skforecast adds `coverage` (share of the
            actual values inside it) and `interval_width` (its mean width,
            in the units of the series) after the requested metrics. The
            last column, `n_evaluated`, is not a metric: the number of
            points each row is measured on, summed in the aggregated rows.
            - predictions: full backtest predictions across all folds, with
            the `fold`, the `step` of the horizon and the observed value
            (`y_true`) of each prediction.
            - error_by_step: mean absolute error by step of the horizon
            (`mean_absolute_error` by `step`, and by `level` with several
            series), computed by the script from the predictions.
            - code: generated Python script reproducing the workflow.
            - explanation: human-readable summary of the configuration
            and results, with the coverage and the width of the interval
            of each series next to its nominal coverage.
            - cv_overridden_fields: names of the strategy parameters passed
            to `create_cv()` instead of its defaults. None when `cv` is a
            `TimeSeriesFold`, whose origin is not known.
            - cv_fields_without_effect: names in `cv_overridden_fields`
            that have no effect on the forecaster that ran.
            - cv_llm_configured: whether the LLM of `create_cv()` set the
            parameters that were not passed.
            - cv_defaults_explanation: why the strategy parameters that
            were not passed have their value, and which ones were passed.

        Raises
        ------
        CostNotConfirmedError
            If the backtest is above the thresholds of an expensive run and
            `confirm_cost` does not confirm it (see `confirm_cost`). Raised
            after every other check, before anything runs.

        Notes
        -----
        The `data` DataFrame must include exogenous columns if the plan
        uses them. Exogenous variables are extracted automatically from
        `profile.data_profile.exog_columns`.

        `lags` and `window_features` can be passed here, but the strategy of
        `create_cv()` was sized for the window of the plan it was built
        from, and a first training window too short for the window of the
        forecaster raises (see `cv`).

        To keep both consistent, build the plan with `plan()` (or
        `refine_plan()`), pass it via `plan`, and build a matching `cv` with
        `create_cv()`.

        An `IntervalCoverageWarning` is emitted when the prediction interval
        of any series covers clearly less than its nominal level
        (`upper - lower`): more than two binomial standard errors for the
        number of predictions, and at least 5 percentage points, below it.

        With several series (`ForecasterRecursiveMultiSeries`, or a
        `ForecasterFoundation` model), skforecast leaves a series out of a
        fold it cannot forecast (one that starts late, say) without a
        warning. The folds that forecast each series are read from the
        `level` and `fold` of the predictions: when a series was not
        forecast in some test fold where it has a value to evaluate, its
        metrics, and the average across series, use fewer folds than the
        others, and a `FoldsLeftOutWarning` and the explanation name it with
        those folds. A series that no fold forecasts raises before running.

        With dates in a time zone, skforecast can date the predictions that
        follow a daylight saving time change one hour away from the dates of
        the data (daily data at 01:00 in `Europe/Madrid`, say). Those
        predictions have no observed value: their `step` and `y_true` are
        missing in `predictions`, the metrics leave them out, and a
        `PredictionDatesWarning` and the explanation say how many they are
        and what to do (pass the dates without their time zone when they
        follow the local calendar).

        References
        ----------
        [1] Skforecast `TimeSeriesFold` API Reference:
            https://skforecast.org/latest/api/model_selection#skforecast.model_selection._split.TimeSeriesFold
        
        """

        validate_confirm_cost(confirm_cost)
        cv_result = cv if isinstance(cv, CVResult) else None
        cv = _unwrap_cv(cv)

        data_df, target, date_column, series_id_column = (
            _resolve_inputs_with_profile(
                data, target, date_column, series_id_column, profile
            )
        )

        profile, plan = self._prepare_backtest(
            data             = data_df,
            target           = target,
            cv               = cv,
            date_column      = date_column,
            series_id_column = series_id_column,
            interval         = interval,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            profile          = profile,
            plan             = plan,
            cv_result        = cv_result,
            lags             = lags,
            window_features  = window_features,
            overrides        = {
                "metric": metric,
                "use_exog": use_exog,
                "differentiation": differentiation,
                "calendar_features": calendar_features,
                "target_transformer": target_transformer,
                "dropna_from_series": dropna_from_series,
            },
        )
        profile = _with_data_path(profile, data)

        _check_evaluated_target(
            data         = data_df,
            data_profile = profile.data_profile,
            cv           = cv,
        )
        _check_backtest_run(
            data    = data_df,
            profile = profile,
            plan    = plan,
            cv      = cv,
        )

        # Resolved CV parameters (with the fold and training counts) and their
        # explanation, which states the cost of the backtest.
        cv_config, cv_explanation = resolve_cv_config(
            cv,
            profile.data_profile,
            trains     = plan.task_type != "foundation",
            forecaster = plan.forecaster,
        )
        # Last of the checks, so a run that would fail does not ask first for
        # a confirmation of its cost.
        check_backtest_cost(
            confirm_cost = confirm_cost,
            cv_config    = cv_config,
            forecaster   = plan.forecaster,
            steps        = plan.steps,
            n_series     = profile.data_profile.n_series,
        )

        result = run_backtest(
            data           = data_df,
            profile        = profile.data_profile,
            plan           = plan,
            cv             = _cv_in_time_zone(
                                 cv, data_df, profile.data_profile
                             ),
            cv_explanation = cv_explanation,
            show_progress  = show_progress,
        )
        # The coverage is measured by skforecast; only the reading of it
        # against the nominal level is done here.
        warn_low_coverage(
            metrics     = result["metrics"],
            predictions = result["predictions"],
            interval    = plan.interval,
        )
        if result["left_out_of_folds"] is not None:
            warnings.warn(
                result["left_out_of_folds"], FoldsLeftOutWarning, stacklevel=2
            )
        if result["not_in_data"] is not None:
            warnings.warn(
                result["not_in_data"], PredictionDatesWarning, stacklevel=2
            )

        return BacktestResult(
            profile       = profile,
            plan          = plan,
            cv_config     = cv_config,
            metrics       = result["metrics"],
            predictions   = result["predictions"],
            error_by_step = result["error_by_step"],
            code          = result["rendered_code"].full_script,
            explanation   = result["explanation"],
            **_cv_provenance_fields(cv_result, cv, cv_config, plan, profile),
        )

    def compare(
        self,
        data: pd.Series | pd.DataFrame | str | Path,
        cv: TimeSeriesFold | CVResult,
        target: str | list[str] | None = None,
        date_column: str | None = None,
        series_id_column: str | None = None,
        candidates: list[tuple[str, CandidateConfig]] | None = None,
        metric: str | list[str] | None = None,
        interval: list[float] | None = None,
        profile: ForecastingProfile | None = None,
        show_progress: bool = True,
        baseline: bool = True,
        progress_callback: Callable[[CompareProgress], None] | None = None,
        confirm_cost: bool | int = False,
    ) -> ComparisonResult:
        """
        Compare several forecaster configurations on the same data.

        Backtests each candidate configuration with the **same**
        cross-validation strategy and returns a metric-ranked leaderboard
        plus the winning configuration as a reusable `BacktestResult`.

        The dataset is profiled once and the profile is shared across all
        candidates; only the plan varies per candidate. Each candidate is
        evaluated through the same `plan()` + `backtest()` path, so every
        row carries a reproducible `code`. Ranking is a pure ascending sort
        of the metric column (all default metrics are error metrics where
        lower is better); the LLM never influences the outcome.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path
            Input dataset, a single series, or path to a CSV file. When a
            pandas Series is passed, the target is derived from its name.
            A CSV path or URL is the file the generated script loads, also
            with a `profile` built from another file; with a DataFrame the
            script loads the path recorded in the profile.
        cv : TimeSeriesFold, CVResult
            Cross-validation strategy applied identically to every
            candidate. The `steps` value is inferred from `cv.steps`.
            Candidates with different differentiation orders share it:
            skforecast takes the order from the window of each forecaster,
            and the `differentiation` of `cv`, deprecated in skforecast
            0.27, is not read.
            The `CVResult` returned by `create_cv()` is accepted as well;
            its `cv` splitter is used and, when `candidates` is None, its
            plan runs too (see `candidates`).
            Its profile must describe data of the same structure (format,
            target, series, frequency, exogenous columns), or `ValueError`
            is raised.
        target : str, list of str, default None
            Name of the column(s) to forecast. Optional only when `data`
            is a pandas Series (the Series name is used instead). For
            wide-format multi-series, pass a list of column names.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        date_column : str, default None
            Name of the column containing timestamps. When None, the index
            of `data` is assumed to be a DatetimeIndex.
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        series_id_column : str, default None
            Name of the column identifying individual series (long-format
            multi-series input).
            When `profile` is provided, defaults to the value recorded in
            the profile and must match it if given.
        candidates : list of tuple of (str, CandidateConfig), default None
            Configurations to compare. Each entry is a `(name, config)`
            tuple, where `name` labels the row in the results table and
            `config` holds the forecaster/estimator settings. The `config`
            dict accepts the same override keys understood by `plan()`:
            `'forecaster'`, `'estimator'`, `'estimator_kwargs'`, `'lags'`,
            `'window_features'`, `'use_exog'`, `'differentiation'`,
            `'calendar_features'`, `'target_transformer'` and
            `'dropna_from_series'` (see `CandidateConfig`). Names must be
            unique, and every candidate must belong to the same forecaster
            family: a multivariate forecaster is scored on the single series
            it predicts, a multi-series forecaster on the average across all
            series, so the two are never ranked together.
            `ForecasterFoundation` belongs to the family of the data: it
            is ranked with the single-series forecasters on one series and
            with `ForecasterRecursiveMultiSeries` on several. When None,
            the set is built from the profile's forecaster candidates of
            the same family as the recommended forecaster (with several
            series, `ForecasterRecursiveMultiSeries` and
            `ForecasterFoundation`); when that leaves a single forecaster,
            its estimator candidates are compared instead. `ForecasterStats`
            is left out, with a `UserWarning`, when `cv` has `skip_folds`,
            which skforecast does not allow for it. When `cv` is a
            `CVResult` created for a plan that makes other decisions than
            all of those candidates (one refined with another estimator,
            lags or window features, for example), that plan runs too, as
            the row `'Strategy plan'`, with its decisions and the `metric`
            and `interval` of the comparison, and the explanation says
            where it ranks. `strategy_plan_name` names the row that runs
            that plan, which is one of the candidates when it makes the
            same decisions. A plan of a forecaster family that cannot be
            ranked with the candidates is left out with a warning. Explicit
            `candidates` run as given, and that plan is not added: when one
            of them makes its decisions, the text of the strategy
            (`cv_defaults_explanation`) names its row; otherwise a
            `UserWarning` and the explanation say that it was not compared.
            The name `'Strategy plan'` is reserved.
        metric : str, list of str, default None
            Metric(s) computed per candidate. When a list is passed, the
            first metric is used to rank the table. When None, the plan
            default metric (and its metric panel) is used. MAPE on a target
            that takes values at or around zero is computed, with one
            `UserWarning` for the comparison (the `warnings` of the plan of
            each candidate keep it).
        interval : list of float, default None
            Prediction interval quantiles as a two-element list
            `[lower, upper]` computed for every candidate. When None, no
            prediction intervals are computed. With an interval, the table
            carries the `coverage` and the `interval_width` that skforecast
            measured after the metrics, which do not rank, and an
            `IntervalCoverageWarning` names the candidates whose interval
            covers clearly less than its nominal level in any series.
        profile : ForecastingProfile, default None
            Pre-computed profile, shared by every candidate. `data` is
            profiled again with its target, date and series id columns:
            data of another structure (another frequency, an exogenous
            column missing) raise `ValueError`, and data with other
            values (new rows or a new series, for example) run with the
            new profile, which says so in `DataProfile.warnings`. Columns
            the profile does not name are not used.
        show_progress : bool, default True
            Whether to display a progress bar across candidates.
        baseline : bool, default True
            Whether to add a `ForecasterEquivalentDate` baseline as one more
            row, ranked like the other candidates. It is the best of up to
            four, tried on the same folds with the ranking metric: the last
            value, the last short cycle of the frequency (the day for hourly
            data), the last long one (the week) and the mean of the last
            cycles (up to four). Those that do not fit in the first training
            window are left out, and the simplest one wins a tie. Its name
            says what it repeats, `'Baseline (last week)'` for example, and
            the explanation which ones were tried. The explanation states
            how many configurations beat it, which ones, and by how much
            the best one does. It is
            not added for multi-series data, which it cannot forecast, nor
            when the target has missing values or missing timestamps, which
            it would repeat as missing predictions (the explanation says
            why), nor with an asymmetric `interval`, which it cannot
            predict, nor when `candidates` already contains a
            `ForecasterEquivalentDate` (that candidate is then the
            baseline, as it is, and no other is tried).
        progress_callback : Callable, default None
            Function called with a `CompareProgress` when each candidate
            starts and when it ends, for example to report progress
            outside a notebook. An exception it raises is not recorded as
            a candidate failure: it stops the comparison and propagates
            to the caller, so raising from it cancels the remaining
            candidates. When None, no events are sent.
        confirm_cost : bool, int, default False
            Confirmation of an expensive run: a comparison whose candidates
            together (the baseline included) fit more than 50 estimators,
            or whose `ForecasterFoundation` candidates forecast more than
            500 inference windows, raises `CostNotConfirmedError` before
            any candidate runs, with the total, what each candidate adds and
            the changes that lower it, unless it is confirmed: pass True to
            run it once you have read that cost. An integer confirms it only
            when it is the figure of its cost (`CostNotConfirmedError.figure`:
            the estimator fits of all the candidates, or their inference
            windows when only those are above), so it no longer runs once
            the strategy or the candidates change that cost; it is the form
            the MCP server asks of an agent. Below those thresholds it is not
            read.

        Returns
        -------
        result : ComparisonResult
            Ranked comparison of the candidate configurations. Contains
            the following attributes:

            - profile: shared profile used for every candidate.
            - cv_config: resolved `TimeSeriesFold` parameters plus the
            resulting `n_folds`, applied
            identically to every candidate.
            - results: ranked comparison table, one row per candidate
            sorted best to worst by `ranking_metric`. Its `n_evaluated`
            column, the number of points each candidate was measured on,
            does not rank.
            - candidates: mapping of candidate name to the full
            `BacktestResult` of every candidate that ran successfully,
            ordered best to worst.
            - failures: mapping of candidate name to a `CandidateFailure`
            describing why it failed. Empty when all candidates succeed.
            - ranking_metric: name of the metric used to sort `results`.
            - explanation: human-readable summary of the comparison.
            - baseline_name: name of the baseline candidate, or None.
            - cv_overridden_fields: names of the strategy parameters passed
            to `create_cv()` instead of its defaults. None when `cv` is a
            `TimeSeriesFold`, whose origin is not known.
            - cv_fields_without_effect: names in `cv_overridden_fields`
            that have no effect on the shared strategy.
            - cv_llm_configured: whether the LLM of `create_cv()` set the
            parameters that were not passed.
            - cv_defaults_explanation: why the strategy parameters that
            were not passed have their value, and which ones were passed.
            - strategy_plan_name: name of the row that runs the plan of
            the `CVResult`, or None.
            - cost: cost of every candidate on the shared strategy and the
            totals, counted before any candidate runs, without the
            candidates whose plan cannot be built or that fail the checks
            `backtest()` makes before running (they run nothing).
            - best_name: name of the top-ranked candidate.
            - best_candidate: top-ranked candidate as a `BacktestResult`.

        Raises
        ------
        AllCandidatesFailedError
            If every candidate fails to run. The individual failures are
            available on the `failures` attribute of the raised error.
        CostNotConfirmedError
            If the candidates together are above the thresholds of an
            expensive run and `confirm_cost` does not confirm it (see
            `confirm_cost`). Raised after the plans of the candidates are
            built, before any of them runs.
        TypeError
            If `progress_callback` is not callable.
        ValueError
            If `metric` is an empty list or repeats a metric, if it includes
            `'mean_squared_log_error'` on a target with values at or below
            -1 (the plan of every candidate would fail), or if
            `candidates` is empty,
            contains a malformed entry, repeats a name, mixes forecaster
            families whose metrics are not comparable (multi-series with
            multivariate), or uses a reserved name (one that starts with
            `'Baseline ('` when a baseline is added, or `'Strategy plan'`),
            or if `data` does not have the structure
            of `profile`.

        Warns
        -----
        CandidateFailedWarning
            Once per failed candidate.
        PlanEditsDiscardedWarning
            When `candidates` is None and the plan of the `CVResult` runs
            without values that `plan()` does not rebuild from its
            decisions (values edited by hand, for example).
        UserWarning
            When `candidates` is None and the plan of the `CVResult` is left
            out: a forecaster family whose metrics cannot be ranked with the
            candidates. With explicit `candidates`, when none of them makes
            the decisions of that plan, which is then not compared.
        FoldsLeftOutWarning
            Once for the comparison, naming the candidates whose backtest
            left series out of some test folds where they have values to
            evaluate (see `backtest()`), whose metrics use fewer folds of
            those series; the explanation says it too.
        PredictionDatesWarning
            Once for the comparison, naming the candidates whose backtest
            has predictions dated at times that are not in the data (see
            `backtest()`), which their metrics leave out; the explanation
            says it too.
        MissingBackendWarning
            When `candidates` is None and a candidate needs a package that
            is not installed, so it is left out of the comparison: the
            backend of the default foundation model (`ForecasterFoundation`)
            or the library of an estimator (`XGBRegressor`, with several
            series).
        LongTrainingWarning
            When `candidates` is None and an automatic candidate is left out
            for exceeding the fit budget.

        Notes
        -----
        If a candidate fails to run, a `CandidateFailedWarning` is issued,
        its row records the error and is sorted last, and a
        `CandidateFailure` carrying the full traceback and the generated
        code is kept in `failures`. One bad configuration therefore never
        aborts the whole comparison. Ties keep input order, so the table
        is deterministic.

        The plans of all the candidates are built before any of them runs,
        so their warnings come first, then the cost is counted and
        checked, and then the candidates run. A candidate whose plan cannot
        be built fails at that point, with its `CandidateFailedWarning`
        before any candidate runs: it is not counted in `cost` and runs
        nothing, and its two `progress_callback` events are sent at its
        turn, in the order of the candidates. So does a candidate that
        fails one of the checks `backtest()` makes before running, with the
        error `backtest()` raises: a series that no fold of the strategy
        forecasts, a missing value that a fold reads (of the target or of
        an exogenous column), a first training window too short for it, a
        gap for a direct forecaster, or an estimator that is not installed.
        The warnings of those checks come when the candidate runs.

        The baselines are tried after the cost is confirmed and before the
        first candidate runs. They train no estimator, so `cost` counts the
        row of the baseline only, not the trials. A `CostNotConfirmedError`
        raised before them names that row by their number,
        `'Baseline (best of 4)'`.

        The winning configuration, `best_candidate`, is a full
        `BacktestResult` carrying both a `profile` and a `plan`, which can
        be fed directly into `forecast()`, `backtest()`, or
        `forecast_code()`.
        """

        if progress_callback is not None and not callable(progress_callback):
            raise InvalidInputTypeError(
                f"`progress_callback` must be callable or None, got "
                f"{type(progress_callback).__name__}.",
                field = "progress_callback",
            )
        validate_confirm_cost(confirm_cost)

        cv_result = cv if isinstance(cv, CVResult) else None
        cv = _unwrap_cv(cv)

        data_df, target, date_column, series_id_column = (
            _resolve_inputs_with_profile(
                data, target, date_column, series_id_column, profile
            )
        )

        if profile is None:
            profile = self.profile(
                data             = data_df,
                target           = target,
                date_column      = date_column,
                series_id_column = series_id_column,
            )
        else:
            profile = self._refresh_profile(data_df, profile)
        if cv_result is not None:
            _check_cv_matches_profile(cv_result, profile.data_profile)
        # Every candidate script loads the file the comparison read.
        profile = _with_data_path(profile, data)
        run_data_path = (
            profile.data_profile.data_path if isinstance(data, (str, Path)) else None
        )

        # Explicit candidates are the user's choice and run as given; they
        # are checked before anything else.
        if candidates is not None:
            candidate_configs = resolve_compare_candidates(candidates, profile)

        # Checked once here: an invalid interval would make every candidate
        # fail. Whether a method needs a symmetric interval is checked per
        # candidate by `plan()`.
        validate_interval(interval)

        # Checked once here: every candidate would fail on the same dates.
        # The dates ForecasterStats trains on are checked per candidate
        # (`_check_backtest_run`).
        _check_evaluated_target(
            data         = data_df,
            data_profile = profile.data_profile,
            cv           = cv,
        )

        # Resolve the ranking metric and the metric columns once, so the
        # table is consistent across candidates regardless of which ones
        # succeed. When `metric` is None the deterministic plan default is
        # used; otherwise the requested metrics override the plan panel.
        if metric is None:
            metric_override = None
            ranking_metric, _, metric_columns = select_metric(
                profile.data_profile
            )
        else:
            metric_override = resolve_metric_override(metric)
            # Checked once here: the plan of every candidate would fail.
            check_metric_domain(metric_override, profile.data_profile)
            ranking_metric = metric_override[0]
            metric_columns = metric_override
        # With an interval, the coverage and the width that skforecast
        # measured follow the metrics in the table, and the number of points
        # each candidate was measured on closes it; they never rank.
        table_columns = [
            *metric_columns,
            *(INTERVAL_METRICS if interval is not None else ()),
            N_EVALUATED_COLUMN,
        ]

        steps = cv.steps

        # Shared CV parameters (with the fold and training counts) and their
        # explanation. The folds are counted before any candidate runs, on
        # the untouched `cv`.
        cv_config, cv_explanation = resolve_cv_config(cv, profile.data_profile)
        n_fits = cv_config["n_fits"]

        # Automatic candidates leave out a foundation model whose backend is
        # not installed and an estimator whose package is not installed,
        # rather than fail on every call, and the
        # alternatives above a fit budget (with a strategy that refits in
        # every fold a direct forecaster can take hours). The plan the
        # strategy was created for is the one the user means to compare: it
        # runs as one more row unless it is one of the candidates of the
        # profile, and the summary names its row. Each note is warned.
        strategy_plan = cv_result.plan if cv_result is not None else None
        strategy_name = None
        backend_note = None
        strategy_note = None
        budget_note = None
        skip_folds_note = None

        def build_plan(config: CandidateConfig) -> ForecastPlan:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return self.plan(
                    profile  = profile,
                    steps    = steps,
                    interval = interval,
                    metric   = metric_override,
                    **config,
                )

        if candidates is None:
            default = resolve_default_candidates(
                          profile       = profile,
                          strategy_plan = strategy_plan,
                          build_plan    = build_plan,
                          n_fits        = n_fits,
                          steps         = steps,
                          n_folds       = cv_config["n_folds"],
                          skip_folds    = cv.skip_folds,
                      )
            candidate_configs = default.candidates
            strategy_name = default.strategy_name
            backend_note = default.backend_note
            strategy_note = default.strategy_note
            budget_note = default.budget_note
            skip_folds_note = default.skip_folds_note
            if backend_note is not None:
                warnings.warn(backend_note, MissingBackendWarning, stacklevel=2)
            if skip_folds_note is not None:
                warnings.warn(skip_folds_note, UserWarning, stacklevel=2)
            if strategy_note is not None:
                # Left out (no row), or run without values edited by hand.
                category = (
                    UserWarning if strategy_name is None
                    else PlanEditsDiscardedWarning
                )
                warnings.warn(strategy_note, category, stacklevel=2)
            if budget_note is not None:
                warnings.warn(budget_note, LongTrainingWarning, stacklevel=2)
        # The row added for that plan, which the summary describes; a
        # candidate of the profile that is that plan keeps its own name.
        strategy_row = strategy_name if strategy_name == STRATEGY_PLAN_NAME else None

        baseline_name = None
        baseline_note = None
        baseline_options: list[BaselineOption] = []
        if baseline:
            candidate_configs, baseline_name, baseline_note, baseline_options = (
                add_baseline_candidate(candidate_configs, profile, interval, cv)
            )

        # Every plan is built before anything runs, so the cost counts only
        # the candidates that run: one whose plan cannot be built fails here,
        # ranked last, and runs nothing.
        plans: dict[str, ForecastPlan] = {}
        # Every plan built, also of the candidates that fail the checks.
        built: dict[str, ForecastPlan] = {}
        failures: dict[str, CandidateFailure] = {}
        # A MAPE with no meaning on this target is a property of the
        # comparison, not of a candidate: it is warned once below, not by
        # the plan of each candidate (its `warnings` keep it).
        mape_message = _meaningless_mape_message(
            metric_override, profile.data_profile
        )
        for name, config in candidate_configs:
            try:
                # The metric of the comparison is a decision of each plan,
                # so it is validated and carried over like any override.
                with warnings.catch_warnings():
                    warnings.filterwarnings(
                        "ignore",
                        message  = re.escape(_MEANINGLESS_MAPE),
                        category = UserWarning,
                    )
                    # An estimator that is not installed fails the checks
                    # below, and its failure says so.
                    warnings.filterwarnings("ignore", category=MissingBackendWarning)
                    cand_plan = self.plan(
                        profile            = profile,
                        steps              = steps,
                        forecaster         = config.get("forecaster"),
                        estimator          = config.get("estimator"),
                        estimator_kwargs   = config.get("estimator_kwargs"),
                        lags               = config.get("lags"),
                        window_features    = config.get("window_features"),
                        use_exog           = config.get("use_exog"),
                        differentiation    = config.get("differentiation"),
                        calendar_features  = config.get("calendar_features"),
                        target_transformer = config.get("target_transformer"),
                        dropna_from_series = config.get("dropna_from_series"),
                        interval           = interval,
                        metric             = metric_override,
                    )
            except Exception as exc:
                failures[name] = _candidate_failed(name, exc)
                continue
            # `plan()` takes no `offset`: see `with_baseline_config()`.
            if name == strategy_row:
                cand_plan = keep_baseline_config(cand_plan, strategy_plan)
            elif baseline_options and name == baseline_name:
                # The simplest one; the others are tried below.
                cand_plan = with_baseline_config(
                    cand_plan, **baseline_options[0].forecaster_kwargs
                )
            # `plan()` records every argument it receives as a decision of
            # the user. The forecaster and the estimator of an automatic
            # candidate and of the baseline are chosen here, by the rules:
            # only the metric of the comparison is the user's.
            # The row of the plan of the strategy keeps the decisions the
            # user made in that plan, and the metric of the comparison.
            if name == strategy_row and name != baseline_name:
                cand_plan.overridden_fields = [
                    field for field in cand_plan.overridden_fields
                    if field == "metric" or field in strategy_plan.overridden_fields
                ]
                cand_plan.llm_refined_fields = [
                    field for field in strategy_plan.llm_refined_fields
                    if cand_plan.forecaster_kwargs.get(field)
                    == strategy_plan.forecaster_kwargs.get(field)
                ]
            elif candidates is None or name == baseline_name:
                cand_plan.overridden_fields = [
                    field for field in cand_plan.overridden_fields
                    if field == "metric"
                ]
            built[name] = cand_plan
            # The checks `backtest()` makes before running, so a candidate
            # that fails one (a series no fold forecasts, a missing value a
            # fold reads) fails here, is not counted in the cost and runs
            # nothing. Their warnings come when the candidate runs.
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    _check_backtest_run(
                        data    = data_df,
                        profile = profile,
                        plan    = cand_plan,
                        cv      = cv,
                    )
            except Exception as exc:
                failures[name] = _candidate_failed(name, exc)
                continue
            plans[name] = cand_plan
        if mape_message is not None:
            warnings.warn(mape_message, UserWarning, stacklevel=2)
        # Explicit candidates run as given: the plan of the strategy is not
        # added, so the summary names the candidate that runs it or says
        # that it was not compared.
        if candidates is not None and strategy_plan is not None:
            strategy_name, strategy_note = match_strategy_plan(
                strategy_plan = strategy_plan,
                plans         = {
                                    name: cand_plan
                                    for name, cand_plan in built.items()
                                    if name != baseline_name
                                },
                profile       = profile,
                build_plan    = build_plan,
            )
            if not _STRATEGY_PLAN_CHOSEN.get():
                # A plan built only to size the strategy (the CLI): the user
                # never chose it, so it not being compared is no news.
                strategy_note = None
            if strategy_note is not None:
                warnings.warn(strategy_note, UserWarning, stacklevel=2)

        # The candidates run one after another, so the thresholds of an
        # expensive run apply to their total, counted once here before
        # anything runs (cheap candidates can add up to an expensive run);
        # the inference windows of the foundation candidates add up likewise.
        # Each backtest() below runs confirmed: its cost is part of this one.
        n_series = profile.data_profile.n_series

        def count_cost() -> ComparisonCost:
            return count_comparison_cost(
                candidate_configs = [
                                        (name, config)
                                        for name, config in candidate_configs
                                        if name in plans
                                    ],
                preferred         = profile.forecaster,
                steps             = steps,
                n_fits            = n_fits,
                n_folds           = cv_config["n_folds"],
                n_series          = n_series,
            )

        cost = count_cost()
        check_comparison_cost(
            confirm_cost = confirm_cost,
            cost         = cost,
            n_fits       = n_fits,
            steps        = steps,
            n_series     = n_series,
            not_counted  = list(failures),
        )

        # The baselines are tried once the cost is confirmed, and before the
        # first candidate runs: the name of the row says which one it is.
        baselines_tried: list[str] = []
        if len(baseline_options) > 1 and baseline_name in plans:
            chosen, baselines_tried = _choose_baseline(
                data    = data_df,
                profile = profile.data_profile,
                plan    = plans[baseline_name],
                cv      = cv,
                options = baseline_options,
                metric  = ranking_metric,
            )
            provisional_name, baseline_name = baseline_name, chosen.name
            plans[baseline_name] = with_baseline_config(
                plans.pop(provisional_name), **chosen.forecaster_kwargs
            )
            candidate_configs = [
                (baseline_name if name == provisional_name else name, config)
                for name, config in candidate_configs
            ]
            cost = count_cost()

        iterator: Any = candidate_configs
        if show_progress:
            from tqdm.auto import tqdm

            iterator = tqdm(candidate_configs, desc="Comparing forecasters")

        rows: list[tuple[dict, float]] = []
        ranked: list[tuple[str, BacktestResult, float]] = []
        # Series each candidate left out of some test folds with values.
        left_out: dict[str, dict[str, tuple[int, int]]] = {}
        n_candidates = len(candidate_configs)

        def notify(event: CompareProgress) -> None:
            # A callback that cancels leaves the loop early, so the progress
            # bar would stay open on a partial count.
            try:
                progress_callback(event)
            except BaseException:
                if show_progress:
                    iterator.close()
                raise

        for position, (name, config) in enumerate(iterator):
            # Called outside the `try` below: an exception raised by the
            # callback cancels the comparison instead of failing a candidate.
            # A candidate whose plan failed has its two events at its turn.
            if progress_callback is not None:
                notify(
                    CompareProgress(
                        candidate = name,
                        status    = "started",
                        completed = position,
                        total     = n_candidates,
                    )
                )

            row: dict[str, Any] = {
                "name": name,
                "forecaster": config.get("forecaster") or profile.forecaster,
                "estimator": config.get("estimator"),
                "error": None,
            }
            for col in table_columns:
                row[col] = float("nan")
            ranking_value = float("nan")

            if name in failures:
                row["error"] = failures[name].summary()
            else:
                cand_plan = plans[name]
                try:
                    row["forecaster"] = cand_plan.forecaster
                    row["estimator"] = cand_plan.estimator

                    # One warning after the loop names the candidates whose
                    # interval covers too little; the one of each backtest
                    # would not say which candidate it is about.
                    with warnings.catch_warnings():
                        warnings.simplefilter(
                            "ignore", category=IntervalCoverageWarning
                        )
                        # Likewise the series left out of some folds.
                        warnings.simplefilter(
                            "ignore", category=FoldsLeftOutWarning
                        )
                        # And the predictions dated at times that are not
                        # in the data.
                        warnings.simplefilter(
                            "ignore", category=PredictionDatesWarning
                        )
                        # The candidate runs on the DataFrame already read;
                        # its script loads the file the comparison read.
                        with _data_path_of_run(run_data_path):
                            bt = self.backtest(
                                data             = data_df,
                                cv               = cv,
                                target           = target,
                                date_column      = date_column,
                                series_id_column = series_id_column,
                                profile          = profile,
                                plan             = cand_plan,
                                show_progress    = False,
                                confirm_cost     = True,
                            )
                    agg = aggregate_metrics(bt.metrics)
                    for col in table_columns:
                        row[col] = agg.get(col, float("nan"))
                    ranking_value = agg.get(ranking_metric, float("nan"))
                    ranked.append((name, bt, ranking_value))
                except Exception as exc:
                    failures[name] = _candidate_failed(name, exc)
                    row["error"] = failures[name].summary()
                else:
                    # Outside the `try`: reading the result of a candidate
                    # that ran never turns it into a failure.
                    left_out[name] = series_left_out_of_folds(
                        data        = data_df,
                        profile     = profile.data_profile,
                        plan        = cand_plan,
                        cv          = _cv_in_time_zone(
                                          cv, data_df, profile.data_profile
                                      ),
                        predictions = bt.predictions,
                    )

            rows.append((row, ranking_value))

            if progress_callback is not None:
                notify(
                    CompareProgress(
                        candidate = name,
                        status    = "failed" if name in failures else "succeeded",
                        completed = position + 1,
                        total     = n_candidates,
                        error     = row["error"],
                    )
                )

        # In the order of the candidates, whether the plan or the run failed.
        failures = {
            name: failures[name] for name, _ in candidate_configs if name in failures
        }
        results = build_comparison_table(
            rows           = rows,
            metric_columns = table_columns,
            any_error      = bool(failures),
            baseline_name  = baseline_name,
        )

        # Order the successful candidates using the same
        # ascending-with-NaN-last, stable ordering as the results table
        # (the baseline wins ties), so the mapping iterates best to worst
        # and its first entry is the winner reported by `best_name` /
        # `best_candidate`.
        ranked_sorted = sorted(
            ranked, key=lambda item: compare_sort_key(item, baseline_name)
        )
        if not ranked_sorted:
            raise AllCandidatesFailedError(failures)
        candidate_results = {name: bt for name, bt, _ in ranked_sorted}
        low_coverage = describe_low_coverage_candidates(
            candidates = candidate_results,
            interval   = interval,
        )
        if low_coverage is not None:
            warnings.warn(low_coverage, IntervalCoverageWarning, stacklevel=2)
        # In the order of the ranking, as the coverage.
        left_out_note = describe_left_out_candidates(
            {name: left_out.get(name, {}) for name in candidate_results}
        )
        if left_out_note is not None:
            warnings.warn(left_out_note, FoldsLeftOutWarning, stacklevel=2)
        not_in_data_note = describe_candidates_not_in_data(candidate_results)
        if not_in_data_note is not None:
            warnings.warn(not_in_data_note, PredictionDatesWarning, stacklevel=2)

        explanation = build_comparison_explanation(
            n_candidates     = len(candidate_configs),
            ranked           = ranked_sorted,
            ranking_metric   = ranking_metric,
            any_error        = bool(failures),
            cv_explanation   = cv_explanation,
            baseline_name    = baseline_name,
            baseline_note    = baseline_note,
            baselines_tried  = baselines_tried,
            backend_note     = backend_note,
            budget_note      = budget_note,
            strategy_row     = strategy_row,
            strategy_note    = strategy_note,
            interval         = interval,
            skip_folds_note  = skip_folds_note,
            left_out_note    = left_out_note,
            not_in_data_note = not_in_data_note,
        )

        return ComparisonResult(
            profile            = profile,
            cv_config          = cv_config,
            results            = results,
            candidates         = candidate_results,
            failures           = failures,
            ranking_metric     = ranking_metric,
            explanation        = explanation,
            baseline_name      = baseline_name,
            # With explicit candidates only the text of the strategy names
            # the candidate that runs its plan: no row was added for it.
            strategy_plan_name = strategy_name if candidates is None else None,
            cost               = cost,
            **_cv_provenance_fields(
                cv_result, cv, cv_config, None, profile, created_for_row=strategy_name
            ),
        )

    def ask(
        self,
        prompt: str,
        context: ExplainableResult | None = None,
        *,
        plan: ForecastPlan | None = None,
        skills: list[str] | None = None,
        include_reference: bool = False,
    ) -> AskResult:
        """
        Ask a forecasting question, optionally about an object to explain.

        Without `context` the LLM answers a general forecasting or
        skforecast question using its skills. With `context`, the object
        renders its own context block (dataset, plan, cross-validation
        strategy, metrics, predictions, or leaderboard, whatever it holds)
        and the LLM explains it. `ask()` never computes anything: profile,
        plan and results are produced by the other methods and handed
        over here.

        Parameters
        ----------
        prompt : str
            Natural-language question or instruction.
        context : ExplainableResult, default None
            Object to explain. Accepts a `ForecastingProfile` (from
            `profile()`), a `CodeGenerationResult` (from `forecast_code()`
            or `backtest_code()`), a `CVResult` (from `create_cv()`), or a
            `ForecastResult`, `BacktestResult` or `ComparisonResult`. The
            returned `profile`, `plan`, and `code` are the context's own;
            for a `ComparisonResult` these are the shared profile and the
            winning candidate's plan and code. The values a result owns
            (its predictions and metrics) are always sent to the LLM,
            regardless of `send_data_to_llm`, since a question about a
            result cannot be answered from summary statistics alone. The
            input data is not sent: the observed values that the
            predictions of a backtest carry (`y_true`) are sent only with
            `send_data_to_llm=True` (otherwise the context says that the
            column exists), a result holds no other value of the data, and
            a profile holds summary statistics only.
        plan : ForecastPlan, default None
            Plan to explain together with the profile passed as
            `context`. The two are rendered into the same script
            `forecast_code()` would produce, so the LLM sees the plan and
            the returned `code` is that script. Not accepted with any
            other kind of context, which already carries its own plan.
            The plan is validated again before the script is rendered, so
            one edited with `model_copy(update=...)` or by assignment
            raises `ValidationError` unless it is still a valid
            `ForecastPlan`.
        skills : list of str, default None
            List of skill names to include in the agent system prompt.
            If None, skills are selected automatically based on the
            task type and question content. See `skforecast_ai.ALL_SKILLS`
            for valid names; append `'/SKILL.md'` to a name to send it
            without its references. A name sends the whole skill: only the
            automatic selection sends `'foundation-forecasting'` with the
            reference files of the models of the question alone.
        include_reference : bool, default False
            Whether to include the skforecast API reference in the
            prompt.

        Returns
        -------
        result : AskResult
            LLM response and the artifacts of the explained context.
            Contains the following attributes:

            - profile: profile of the explained context, when there is
            one.
            - plan: forecasting plan of the explained context, when there
            is one.
            - code: generated Python script of the explained context, when
            there is one.
            - explanation: LLM-generated explanation or response.
            - skills: names of the skill documents sent to the model,
            after trimming to fit the context budget.

        Raises
        ------
        LLMRequiredError
            If no LLM was configured at init time.
        LLMCallError
            If the call to the LLM fails (network, credentials, provider
            error, or a local model that is not reachable). The original
            exception is available as `original_error`. Unlike
            `refine_plan()` and `create_cv()`, `ask()` has no deterministic
            answer to fall back on.
        TypeError
            If `context` is not explainable (a bare `ForecastPlan` is
            not: pass `context=profile, plan=plan`), or if `plan`
            accompanies a context other than a `ForecastingProfile`.
        pydantic.ValidationError
            If `plan` does not pass the validators of `ForecastPlan` (a
            subclass of `ValueError`).

        Warns
        -----
        DataSentToLLMWarning
            If `context` carries values of its own (predictions, metrics)
            while `send_data_to_llm` is False.

        Notes
        -----
        An LLM must be configured at init time. When `llm` is None,
        this method cannot operate and raises `LLMRequiredError`.
        """

        if self.llm is None:
            raise LLMRequiredError("ask")

        if isinstance(context, ForecastPlan):
            raise InvalidInputTypeError(
                "A `ForecastPlan` cannot be explained on its own: it does not "
                "carry the dataset it was derived from. Pass "
                "`context=profile, plan=plan`.",
                field = "context",
            )
        if context is not None and not isinstance(context, ExplainableResult):
            raise InvalidInputTypeError(
                f"`context` must be a `ForecastingProfile` or a workflow "
                f"result (for example `ForecastResult`, `BacktestResult`, "
                f"`ComparisonResult`, `CodeGenerationResult`, or `CVResult`), "
                f"got {type(context).__name__}.",
                field = "context",
            )
        if plan is not None and not isinstance(context, ForecastingProfile):
            raise InvalidInputTypeError(
                "`plan` only accompanies a `ForecastingProfile` passed as "
                "`context`; any other context already carries its own plan.",
                field = "plan",
            )

        # A profile with a plan is explained through the script the two
        # produce together, exactly as `forecast_code()` would render it,
        # after validating the plan again as `forecast_code()` does.
        if isinstance(context, ForecastingProfile) and plan is not None:
            plan = _revalidate_plan(plan)
            context = CodeGenerationResult(
                profile = context,
                plan    = plan,
                code    = render_forecast_script(
                              profile=context.data_profile, plan=plan
                          ).full_script,
            )

        # --- Deterministic stage: the context describes itself ---
        if context is None:
            profile        = None
            plan           = None
            generated_code = None
            text           = ""
        else:
            # The values a result owns are always sent, so the LLM can
            # discuss specific numbers. This overrides `send_data_to_llm`,
            # so say so: a user who set it to False for privacy reasons
            # would otherwise ship predicted values without being told.
            # The context itself reports whether it ships any such values.
            # The observed values of a backtest (`y_true`) are values of the
            # dataset, not of the result: they follow `send_data_to_llm`.
            llm_context = context.to_llm_context(
                send_data     = True,
                send_observed = self.send_data_to_llm,
            )
            if not self.send_data_to_llm and llm_context.sends_result_values:
                warnings.warn(
                    "`send_data_to_llm=False` does not apply to `context`: the "
                    "predicted values it carries are sent to the LLM, because "
                    "a question about a result cannot be answered from "
                    "summary statistics alone. Your input data is not sent: the "
                    "observed values that the predictions of a backtest carry "
                    "(`y_true`) are left out, and a result holds no other "
                    "value of the data it was fitted on. To keep predictions "
                    "local, ask without `context`.",
                    DataSentToLLMWarning,
                    stacklevel=2,
                )
            profile        = llm_context.profile
            plan           = llm_context.plan
            generated_code = llm_context.code
            text           = llm_context.text

        # --- Pre-flight check for Ollama ---
        if self.llm.startswith("ollama:"):
            try:
                ensure_ollama_reachable(self.base_url)
            except ConnectionError as exc:
                raise LLMCallError(self.llm, exc) from exc

        # --- Build user message with context ---
        # The question is delimited so it cannot be mistaken for part of
        # the deterministic context block that precedes it.
        user_message = (
            f"{text}\n\n<question>\n{prompt}\n</question>"
            if text
            else prompt
        )

        # --- Dynamic skill selection when not explicitly provided ---
        resolved_skills = skills
        if resolved_skills is None:
            # The profile gives the data's task type, the plan the one of
            # the forecaster actually used (a statistical model or the
            # baseline chosen over the recommendation). A comparison also
            # ranks its baseline, which the winner's plan does not show.
            task_types: list[str] = []
            if profile is not None:
                task_types.append(profile.task_type)
            if plan is not None and plan.task_type not in task_types:
                task_types.append(plan.task_type)
            if (
                isinstance(context, ComparisonResult)
                and context.baseline_name is not None
                and "baseline" not in task_types
            ):
                task_types.append("baseline")
            # The foundation models the context is about say which adapter
            # references of `foundation-forecasting` are sent: the model of
            # the plan, and those of the candidates of a comparison, where
            # a foundation model that did not win is not in the plan.
            plans = [plan] if plan is not None else []
            if isinstance(context, ComparisonResult):
                plans += [c.plan for c in context.candidates.values()]
            foundation_models: list[str] = []
            for candidate_plan in plans:
                if (
                    candidate_plan.task_type == "foundation"
                    and candidate_plan.estimator not in foundation_models
                ):
                    foundation_models.append(candidate_plan.estimator)
            # Budget the skills against what the request actually sends: the
            # context block, and the API reference only when it goes. The
            # window is the smallest one `ask()` supports, the `num_ctx` of
            # Ollama and the smallest of the hosted models, whose windows
            # are not known up front.
            token_budget = compute_skill_token_budget(
                max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
                context_tokens     = estimate_context_tokens(user_message),
                include_reference  = include_reference,
            )
            resolved_skills = select_skills(
                task_type        = task_types,
                question         = prompt,
                token_budget     = token_budget,
                foundation_model = foundation_models,
            )

        # --- LLM call ---
        from .llm import AskDeps

        # pydantic-ai builds the provider with the agent, so a missing API
        # key fails here, before any call. A missing package stays an
        # ImportError, which names the extra to install.
        try:
            agent = self._resolve_agent()
        except ImportError:
            raise
        except Exception as exc:
            raise LLMCallError(self.llm, exc) from exc
        deps = AskDeps(
            profile           = profile,
            plan              = plan,
            skills            = resolved_skills,
            include_reference = include_reference,
        )

        estimated_tokens = estimate_prompt_tokens(
            resolved_skills, include_reference
        )
        model_settings = build_ollama_settings(
            self.llm, estimated_tokens, user_message
        )

        # Unlike `refine_plan()` and `create_cv()`, which fall back to a
        # valid deterministic output, `ask()` has no answer without the
        # LLM, so a failed call is an error rather than a degraded result.
        try:
            agent_result = run_agent_sync(
                agent,
                user_message,
                deps=deps,
                model_settings=model_settings,
            )
        except Exception as exc:
            raise LLMCallError(self.llm, exc) from exc
        explanation = agent_result.output

        # Strip code blocks when a validated script exists.
        if generated_code is not None:
            explanation = _strip_code_blocks(explanation)

        return AskResult(
            profile     = profile,
            plan        = plan,
            code        = generated_code,
            explanation = explanation,
            skills      = list(resolved_skills),
        )

    def check_llm(self, test_call: bool = False) -> LLMCheckResult:
        """
        Check whether the configured LLM can be used, and report why not.

        Runs the static checks of `check_llm_config()` on the assistant's
        `llm`, `base_url` and `api_key`: the provider string is parsed,
        the credential source is identified (explicit `api_key`, the
        provider environment variable read by pydantic-ai, the AWS
        credential chain, or none for Ollama) and whether the variable is
        set, `base_url` is interpreted as the provider does (endpoint,
        Ollama server, AWS region, or ignored), the required modules are
        probed and, for Ollama, the server is contacted. With
        `test_call=True` and every static check passed, a one-line
        prompt is sent to the model through the same agent `ask()` uses,
        without skills, reference or data. Nothing is raised on a failed
        check: the result reports it. Credential values never appear in
        the result.

        Parameters
        ----------
        test_call : bool, default False
            Whether to send a minimal prompt to the model once the static
            checks pass. Costs one small request.

        Returns
        -------
        result : LLMCheckResult
            Outcome of every check. Contains the following attributes:

            - llm: provider string as given.
            - provider: provider prefix, None when the string is invalid.
            - model_name: model name, None when the string is invalid.
            - credential_source: `'api_key'`, `'env_var'`,
            `'aws_credential_chain'`, `'none'` or `'unknown'`.
            - env_var: environment variable the provider reads, if any.
            - env_var_set: whether it is set, None when not consulted.
            - credential_note: description of the credential resolution.
            - base_url: effective endpoint after provider defaults.
            - base_url_note: what `base_url` means for the provider.
            - dependencies_ok: whether the required modules are installed.
            - missing_dependencies: modules not installed, with the extra
            that installs them.
            - reachable: for Ollama, whether the server answered.
            - call_ok: whether the test call succeeded, None if skipped.
            - error: first failure found, None when all checks passed.
            - ok: True when no check failed.

        Raises
        ------
        LLMRequiredError
            If no LLM was configured at init time.
        """

        if self.llm is None:
            raise LLMRequiredError("check_llm")

        result = check_llm_config(
            llm      = self.llm,
            base_url = self.base_url,
            api_key  = self.api_key,
        )

        if not test_call or not result.ok:
            return result

        message = "Reply with the single word OK."
        try:
            from .llm import AskDeps

            agent = self._resolve_agent()
            deps = AskDeps(
                profile           = None,
                plan              = None,
                skills            = [],
                include_reference = False,
            )
            model_settings = build_ollama_settings(
                self.llm, estimate_prompt_tokens([], False), message
            )
            run_agent_sync(agent, message, deps=deps, model_settings=model_settings)
        except Exception as exc:
            return result.model_copy(
                update={"call_ok": False, "error": str(LLMCallError(self.llm, exc))}
            )

        return result.model_copy(update={"call_ok": True})

    # --------------------------------------------------------------- private
    def _discarded_edits(
        self,
        profile: ForecastingProfile,
        plan: ForecastPlan,
        overrides: dict[str, object],
        explicit_keys: set[str],
    ) -> list[str] | None:
        """
        Fields of `plan` that `refine_plan()` loses: those that differ from
        the plan `plan()` builds, from this profile, with what
        `refine_plan()` carries over (see `discarded_plan_edits`).

        The plan is built without its warnings. When `plan()` rejects the
        values of `plan` (lags too long for this profile, for example), it
        is built again with the explicit overrides of the call other than
        `forecaster`, which replace those values anyway. When that fails
        too, nothing can be compared and None is returned.
        """

        carried = _carried_plan_arguments(plan, plan.forecaster)
        attempts = [
            carried,
            {
                **carried,
                **{
                    key: overrides[key]
                    for key in explicit_keys
                    if key != "forecaster"
                },
            },
        ]
        for arguments in attempts:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    rebuilt = keep_baseline_config(
                        self.plan(profile=profile, **arguments), plan
                    )
            except SkforecastAIError:
                continue
            return discarded_plan_edits(plan, rebuilt, explicit_keys)

        return None

    def _prepare_forecast(
        self,
        data: pd.Series | pd.DataFrame | str | Path | None,
        target: str | list[str] | None,
        date_column: str | None,
        series_id_column: str | None,
        steps: int | None,
        exog: pd.DataFrame | None,
        interval: list[float] | None,
        test_size: int | float | str | pd.Timestamp | None,
        forecaster: str | None,
        estimator: str | None,
        estimator_kwargs: dict | None,
        lags: int | list[int] | None,
        window_features: list[dict[str, list[str] | int]] | None,
        profile: ForecastingProfile | None,
        plan: ForecastPlan | None,
        require_exog: bool,
        overrides: dict[str, object] | None = None,
    ) -> tuple[ForecastingProfile, ForecastPlan]:
        """
        Resolve profile and plan for the forecasting workflows.

        Shared preparation logic used by both `forecast_code()` and
        `forecast()`. Rejects plan-shaping overrides that contradict a
        supplied plan, profiles the data when no profile is given,
        validates the evaluation or prediction mode, builds the plan when
        none is given, and stamps the `end_train` split boundary derived
        from `test_size` onto the plan.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path, None
            Input passed to `profile()` when `profile` is None. Handed over
            as received: a CSV path is recorded in the profile so the
            generated script loads it from that path.
        target : str, list of str, None
            Name of the column(s) to forecast.
        date_column : str, None
            Name of the column containing timestamps.
        series_id_column : str, None
            Name of the column identifying individual series.
        steps : int, None
            Forecast horizon. Required when `plan` is None; otherwise it
            defaults to `plan.steps` and must match it if given.
        exog : pandas DataFrame, None
            Future exogenous variables (prediction mode only).
        interval : list of float, None
            Prediction interval quantiles.
        test_size : int, float, str, pandas Timestamp, None
            Size or start of the test set. When set, the workflow runs in
            evaluation mode.
        forecaster : str, None
            Explicit forecaster class name override.
        estimator : str, None
            Explicit estimator class name override.
        estimator_kwargs : dict, None
            Keyword arguments for the estimator constructor.
        lags : int, list of int, None
            Explicit lag configuration.
        window_features : list of dict, None
            Explicit window features configuration.
        profile : ForecastingProfile, None
            Pre-computed profile.
        plan : ForecastPlan, None
            Pre-computed plan.
        require_exog : bool
            Whether prediction mode must be given `exog` when the data has
            exogenous columns, after the last values of the target are
            checked (`validate_last_window`). True when the workflow executes
            the script, False when it only renders it. When True, a `plan`
            with `end_train` also needs `test_size` (`forecast()` does not
            evaluate a split it was not asked for).
        overrides : dict, default None
            Keyword-only overrides of `plan()` added in 0.4.0 (`metric`,
            `use_exog`, `differentiation`, `calendar_features`,
            `target_transformer`, `dropna_from_series`), passed to `plan()`,
            or checked against a supplied `plan`.

        Returns
        -------
        profile : ForecastingProfile
            Resolved profile.
        plan : ForecastPlan
            Resolved plan, carrying `end_train` when `test_size` is set.

        Raises
        ------
        ValueError
            When `data` does not have the structure of a given `profile`
            (`_refresh_profile`), when a `plan` is given for data of
            another frequency or shape (`_check_plan_matches_profile`), or
            carries `end_train` without `test_size` and `require_exog` is
            True.
        """

        overrides = overrides or {}
        plan = _revalidate_plan(plan)
        _check_plan_overrides(
            plan             = plan,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            lags             = lags,
            window_features  = window_features,
            **overrides,
        )

        # The levels of a MultiIndex of `exog` are read as columns of the
        # same name, as those of the data, so they are checked the same way.
        check_multiindex_levels(exog, field="exog")

        received_profile = profile is not None
        if profile is None:
            profile = self.profile(
                data             = data,
                target           = target,
                date_column      = date_column,
                series_id_column = series_id_column,
                # The columns the plan was built for, when its profile left
                # some out.
                exog_columns     = plan.exog_columns if plan is not None else None,
            )

        # A supplied plan fixes the horizon: the script predicts
        # `plan.steps`, so a different `steps` would be silently ignored.
        # Mirror `_prepare_backtest`, which rejects `cv.steps != plan.steps`.
        if plan is not None:
            if steps is not None and steps != plan.steps:
                raise InvalidInputError(
                    f"`steps` ({steps}) does not match `plan.steps` "
                    f"({plan.steps}). Omit `steps` to use the plan's horizon, "
                    f"or refine the plan with `refine_plan(steps=...)`.",
                    field = "steps",
                )
            steps = plan.steps
        elif steps is None:
            raise InvalidInputError(
                "`steps` is required when `plan` is not provided.",
                field = "steps",
            )

        if received_profile and data is not None:
            profile = self._refresh_profile(data, profile)
        if plan is not None:
            _check_plan_matches_profile(plan, profile.data_profile)
            # The split of an earlier evaluation is not reused without
            # saying so: forecast() would evaluate old dates again when the
            # future was asked for.
            if require_exog and test_size is None and plan.end_train is not None:
                raise InvalidInputError(
                    f"The plan carries the split of an evaluation "
                    f"(`end_train='{plan.end_train}'`) and `test_size` was not "
                    f"passed. Pass `test_size` to evaluate again, or a plan "
                    f"without it, `plan.model_copy(update={{'end_train': None}})`, "
                    f"to forecast the future.",
                    field = "plan",
                )

        has_exog = bool(profile.data_profile.exog_columns)
        # Evaluation mode is driven by `test_size`, or by a pre-built plan
        # that already carries an `end_train` split boundary. Everything
        # else is prediction mode (forecast the future).
        evaluate = test_size is not None or (
            plan is not None and plan.end_train is not None
        )

        if plan is None:
            # Running the plan checks its estimator and raises: the
            # warning of a plan whose estimator is not installed would
            # only come before that error.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=MissingBackendWarning)
                plan = self.plan(
                    profile          = profile,
                    steps            = steps,
                    forecaster       = forecaster,
                    estimator        = estimator,
                    estimator_kwargs = estimator_kwargs,
                    interval         = interval,
                    lags             = lags,
                    window_features  = window_features,
                    **overrides,
                )
        elif interval is not None:
            plan = _apply_interval_to_plan(plan, interval)

        if require_exog and not evaluate:
            # Before `exog` is required: final rows without a target value
            # are the usual reason it is missing (future rows appended to
            # carry the exogenous variables).
            validate_last_window(
                data    = data,
                profile = profile.data_profile,
                plan    = plan,
            )

        # Validated once the plan is known: whether future `exog` is needed
        # depends on the plan using it, not only on the data having it.
        _validate_forecast_mode(
            evaluate     = evaluate,
            exog         = exog,
            has_exog     = has_exog,
            steps        = steps,
            require_exog = require_exog,
            uses_exog    = plan.use_exog,
        )

        # `test_size` is a forecast-only concept, so the split boundary is
        # resolved here rather than in the shared `plan()` method. It is
        # stamped onto the plan whether it was freshly built or supplied.
        if test_size is not None:
            # The span of the data starts at the earliest first date of the
            # series (`start_date` is the latest one in long format), so the
            # test set is counted back from its last date.
            end_train = resolve_end_train(
                start_date     = profile.data_profile.span_start_date,
                frequency      = profile.data_profile.frequency,
                n_observations = profile.data_profile.span_index_length,
                test_size      = test_size,
                time_zone      = profile.data_profile.time_zone,
            )
            plan = plan.model_copy(update={"end_train": end_train}, deep=True)

        # One forecast of `steps` observations is evaluated, so a longer test
        # set would be scored on its first `steps` rows only (without saying
        # so) and a shorter one cannot hold the forecast.
        if evaluate and plan.end_train is not None:
            n_test = count_test_observations(
                start_date     = profile.data_profile.span_start_date,
                frequency      = profile.data_profile.frequency,
                n_observations = profile.data_profile.span_index_length,
                end_train      = plan.end_train,
                time_zone      = profile.data_profile.time_zone,
            )
            if n_test is not None and n_test != plan.steps:
                raise InvalidInputError(
                    f"The test set has {n_test} observations but `steps` is "
                    f"{plan.steps}. forecast() evaluates one forecast of "
                    f"`steps` observations, so the test set must have the "
                    f"same length: pass test_size={plan.steps}. To evaluate "
                    f"over a longer period, use backtest() (create_cv() "
                    f"builds the folds).",
                    field = "test_size",
                )

        # A plan received (saved, or built for other data) is checked
        # against the exogenous columns of this profile, as `plan()` does.
        _check_feature_name_collisions(plan, profile.data_profile)

        return profile, plan

    def _prepare_backtest(
        self,
        data: pd.Series | pd.DataFrame | str | Path | None,
        cv: TimeSeriesFold,
        target: str | list[str] | None,
        date_column: str | None,
        series_id_column: str | None,
        interval: list[float] | None,
        forecaster: str | None,
        estimator: str | None,
        estimator_kwargs: dict | None,
        profile: ForecastingProfile | None,
        plan: ForecastPlan | None,
        cv_result: CVResult | None = None,
        lags: int | list[int] | None = None,
        window_features: list[dict[str, list[str] | int]] | None = None,
        overrides: dict[str, object] | None = None,
    ) -> tuple[ForecastingProfile, ForecastPlan]:
        """
        Resolve profile and plan for backtesting workflows.

        Shared preparation logic used by both `backtest_code()` and
        `backtest()`. Coerces data, auto-generates profile/plan when
        not provided, and validates that `cv.steps` matches `plan.steps`
        when a plan is explicitly passed.

        Parameters
        ----------
        data : pandas Series, pandas DataFrame, str, Path, None
            Input dataset, a single series, or path to a CSV file. None
            only when `profile` is given, for rendering without data.
        cv : TimeSeriesFold
            Cross-validation fold splitter.
        target : str, list of str, None
            Name of the column(s) to forecast. Optional only when `data`
            is a pandas Series (the Series name is used instead).
        date_column : str, None
            Name of the column containing timestamps.
        series_id_column : str, None
            Name of the column identifying individual series.
        interval : list of float, None
            Prediction interval quantiles.
        forecaster : str, None
            Explicit forecaster class name override.
        estimator : str, None
            Explicit estimator class name override.
        estimator_kwargs : dict, None
            Keyword arguments for the estimator constructor.
        profile : ForecastingProfile, None
            Pre-computed profile.
        plan : ForecastPlan, None
            Pre-computed plan.
        cv_result : CVResult, default None
            The `CVResult` passed as `cv`, when it was one. Without `plan`
            and without model arguments (`forecaster`, `estimator`,
            `estimator_kwargs`, `interval`, `lags`, `window_features` and
            the `overrides`), its plan is the one run. Its profile must
            describe data of the same structure.
        lags : int, list of int, default None
            Explicit lag configuration.
        window_features : list of dict, default None
            Explicit window features configuration.
        overrides : dict, default None
            Keyword-only overrides of `plan()` added in 0.4.0 (`metric`,
            `use_exog`, `differentiation`, `calendar_features`,
            `target_transformer`, `dropna_from_series`), passed to `plan()`,
            or checked against a supplied `plan`.

        Returns
        -------
        profile : ForecastingProfile
            Resolved profile.
        plan : ForecastPlan
            Resolved plan.
        """

        overrides = {
            name: value for name, value in (overrides or {}).items()
            if value is not None
        }
        plan = _revalidate_plan(plan)
        _check_plan_overrides(
            plan             = plan,
            forecaster       = forecaster,
            estimator        = estimator,
            estimator_kwargs = estimator_kwargs,
            lags             = lags,
            window_features  = window_features,
            **overrides,
        )
        # A CVResult carries the plan its strategy was created for: without
        # a plan or model arguments, that plan runs instead of a new default
        # one (another estimator, no interval).
        if (
            plan is None
            and cv_result is not None
            and forecaster is None
            and estimator is None
            and estimator_kwargs is None
            and interval is None
            and lags is None
            and window_features is None
            and not overrides
        ):
            plan = _revalidate_plan(cv_result.plan)
        received_plan = plan is not None

        if data is None and profile is None:
            raise InvalidInputError(
                "`data` is required when `profile` is not provided.",
                field = "data",
            )
        if data is not None:
            data_df, target, date_column, series_id_column = (
                _resolve_inputs_with_profile(
                    data, target, date_column, series_id_column, profile
                )
            )
        steps = cv.steps

        if profile is None:
            # Profile the input as received: a CSV path is recorded in the
            # profile so the generated script loads it from that path, as
            # `forecast_code()` does.
            profile = self.profile(
                data             = data,
                target           = target,
                date_column      = date_column,
                series_id_column = series_id_column,
                # The columns the plan was built for, when its profile left
                # some out.
                exog_columns     = plan.exog_columns if plan is not None else None,
            )
        elif data is not None:
            profile = self._refresh_profile(data_df, profile)
        # Before a plan is built: the strategy must fit these data first.
        if cv_result is not None:
            _check_cv_matches_profile(cv_result, profile.data_profile)

        if plan is None:
            # Running the plan checks its estimator and raises: the
            # warning of a plan whose estimator is not installed would
            # only come before that error.
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=MissingBackendWarning)
                plan = self.plan(
                    profile          = profile,
                    steps            = steps,
                    forecaster       = forecaster,
                    estimator        = estimator,
                    estimator_kwargs = estimator_kwargs,
                    interval         = interval,
                    lags             = lags,
                    window_features  = window_features,
                    **overrides,
                )
        else:
            if cv.steps != plan.steps:
                raise InvalidInputError(
                    f"cv.steps ({cv.steps}) does not match plan.steps "
                    f"({plan.steps}). These must be equal: "
                    f"ForecasterDirect and ForecasterDirectMultiVariate "
                    f"model architectures depend on steps.",
                    field = "cv",
                )
            if interval is not None:
                plan = _apply_interval_to_plan(plan, interval)

        if received_plan:
            _check_plan_matches_profile(plan, profile.data_profile)
        # A plan received (saved, or built for other data) is checked
        # against the exogenous columns of this profile, as `plan()` does.
        _check_feature_name_collisions(plan, profile.data_profile)

        return profile, plan

    def _refresh_profile(
        self,
        data: pd.DataFrame,
        profile: ForecastingProfile,
    ) -> ForecastingProfile:
        """
        Profile again the data passed with a saved profile.

        The profile is what the plan, the strategy and the script are built
        on, so it must describe the data that run: daily data run with a
        monthly profile were resampled without an error, and `end_train`,
        `cv_config` and the explanation described the old data. The data
        profile is built with the target, date and series id columns of
        `profile`, and compared with the saved one (`_profile_values`):

        - same structure and values: `profile` is returned unchanged, and the
          warnings of profiling them again are not shown;
        - another structure (`structure_differences`: frequency, target or
          exogenous columns): `InvalidInputError`;
        - same structure, other values (new rows, a changed value, a series
          that appears or disappears in long format, another stamp of the
          same period such as `'ME'` for `'MS'`): the data are profiled with
          `profile()`, whose warnings are shown, and the new profile is
          returned with a note in `DataProfile.warnings` naming the fields
          that changed.

        The data profile of the same data (same fingerprint, see
        `_frame_fingerprint`) with the same columns is computed once per
        assistant and kept (the `_MAX_FRESH_PROFILES` used last), so a workflow
        that passes the data and the profile to every method profiles the
        data once.

        Columns of `data` the profile does not name are left out of both
        profiles and listed in `DataProfile.unused_columns`: the plan and the
        script read the columns of the profile, so the workflow runs as
        without them, and a note in `DataProfile.warnings` names those the
        saved profile did not already leave out (`unused_columns`).

        Parameters
        ----------
        data : pandas DataFrame
            Data the workflow runs on, as read by the caller.
        profile : ForecastingProfile
            Profile passed by the caller.

        Returns
        -------
        profile : ForecastingProfile
            Profile of `data`.
        """

        saved = profile.data_profile
        targets = saved.target if isinstance(saved.target, list) else [saved.target]
        known = {
            *targets, *saved.exog_columns, saved.date_column, saved.series_id_column
        }
        unused = [column for column in data.columns if column not in known]
        if unused:
            data = data.drop(columns=unused)
        frame, target = _resolve_data_and_target(
                            data             = data,
                            target           = saved.target,
                            date_column      = saved.date_column,
                            series_id_column = saved.series_id_column,
                        )
        # The same data profiled with the same columns give the same data
        # profile: it is kept, so a workflow profiles its data once.
        fingerprint = _frame_fingerprint(frame)
        key = (
            fingerprint, repr(target), saved.date_column, saved.series_id_column
        )
        fresh = None
        # Created here when `__init__` did not: a subclass that does not
        # call it, or an assistant pickled by an earlier version.
        kept = self.__dict__.setdefault("_fresh_profiles", OrderedDict())
        if fingerprint is not None:
            # Without a lock (the assistant stays picklable): a lookup that
            # loses a race with another thread profiles the data again.
            fresh = kept.get(key)
            if fresh is not None:
                with contextlib.suppress(KeyError):
                    kept.move_to_end(key)
        if fresh is None:
            # Not shown: the caller saw them when the saved profile was built,
            # and `profile()` shows them below when the values differ.
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fresh = create_data_profile(
                    data             = frame,
                    target           = target,
                    date_column      = saved.date_column,
                    series_id_column = saved.series_id_column,
                    date_format      = saved.date_format,
                )
            if fingerprint is not None:
                kept[key] = fresh
                while len(kept) > _MAX_FRESH_PROFILES:
                    with contextlib.suppress(KeyError):
                        kept.popitem(last=False)

        differences = structure_differences(saved, fresh)
        if differences:
            raise InvalidInputError(
                f"The data do not have the structure of the profile passed "
                f"({'; '.join(differences)}): profile these data and build "
                f"the plan from that profile.",
                field = "profile",
                hint  = (
                    "Profile these data again and build the plan from that "
                    "profile."
                ),
            )

        notes = []
        # Columns the saved profile already leaves out (`exog_columns` of
        # `profile()`, or an earlier refresh) have their note in it.
        left_out = [
            str(column) for column in unused
            if str(column) in saved.unused_columns
        ]
        new_unused = [
            column for column in unused
            if str(column) not in saved.unused_columns
        ]
        if new_unused:
            shown = [str(column) for column in new_unused[:5]]
            more = (
                f" (first 5 of {len(new_unused)})" if len(new_unused) > 5 else ""
            )
            notes.append(
                f"Columns of the data that the profile passed does not name "
                f"are not used: {shown}{more}. Profile the data again to use "
                f"them."
            )

        saved_values = _profile_values(saved)
        fresh_values = _profile_values(fresh)
        changed = [
            name for name in saved_values
            if saved_values[name] != fresh_values[name]
        ]
        if changed:
            # Text dates that read both ways are read in the order of the
            # saved profile, which `dayfirst` gave for its file.
            token = KNOWN_DATE_FORMAT.set(saved.date_format)
            try:
                profile = self.profile(
                    data             = data,
                    target           = saved.target,
                    date_column      = saved.date_column,
                    series_id_column = saved.series_id_column,
                )
            finally:
                KNOWN_DATE_FORMAT.reset(token)
            # Profiled without those columns, the new profile lacks the
            # note of the saved one.
            if left_out:
                notes.insert(0, unused_columns_note(left_out))
            # An index that lost its `freq` attribute (after a filter or a
            # concat) holds the same data: the script needs the new profile
            # to set the frequency, and there is nothing to tell the user.
            changed = [
                name for name in changed
                if name not in ("frequency_is_set", "time_zone")
            ]
            if changed:
                notes.append(
                    f"The data differ in their values from the profile "
                    f"passed (changed: {', '.join(changed)}): the profile was "
                    f"computed again from these data."
                )

        data_profile = profile.data_profile
        # A profile that comes back from a result already has its notes.
        notes = [note for note in notes if note not in data_profile.warnings]
        # The script reads the data as passed, unused columns included, so
        # the profile it is rendered from lists them.
        unused_columns = [str(column) for column in unused]
        if not notes and unused_columns == data_profile.unused_columns:
            return profile

        # The note of the saved profile names the columns it left out; it
        # is rewritten when some of them are no longer in the data.
        kept = data_profile.warnings
        stale = unused_columns_note(saved.unused_columns)
        if left_out != saved.unused_columns and stale in kept:
            kept = [note for note in kept if note != stale]
            if left_out:
                notes.insert(0, unused_columns_note(left_out))

        return profile.model_copy(update={
            "data_profile": data_profile.model_copy(
                update={
                    "warnings":       [*kept, *notes],
                    "unused_columns": unused_columns,
                }
            )
        })

    def _resolve_model(self):
        """
        Resolve the LLM model from the provider string.

        The model is created on the first call and cached for
        subsequent invocations.

        Returns
        -------
        model : str, OllamaModel
            Resolved Pydantic AI model instance.
        """

        if self._model is None:
            self._model = create_model(
                llm=self.llm, base_url=self.base_url, api_key=self.api_key
            )
        
        return self._model

    def _resolve_agent(self):
        """
        Create and cache the pydantic-ai Agent instance.

        The agent is created once per assistant and reused across calls.
        Dynamic behavior (skill selection, reference inclusion) is
        handled via `AskDeps` passed at run time.

        Returns
        -------
        agent : Agent[AskDeps, str]
            Cached agent instance.
        """
        if self._agent is None:
            from .llm.agent import create_forecasting_agent

            model = self._resolve_model()
            self._agent = create_forecasting_agent(model)

        return self._agent

    def _resolve_cv_agent(self):
        """
        Create and cache the CV configuration agent.

        Returns
        -------
        agent : Agent[CVDeps, CVParams]
            Cached CV configuration agent instance.
        """
        if self._cv_agent is None:
            from .llm.agent import create_cv_agent

            model = self._resolve_model()
            self._cv_agent = create_cv_agent(model)

        return self._cv_agent

    def _resolve_plan_refinement_agent(self):
        """
        Create and cache the plan refinement agent.

        Returns
        -------
        agent : Agent[PlanRefinementDeps, PlanOverrides]
            Cached plan refinement agent instance.
        """
        if self._plan_refinement_agent is None:
            from .llm.agent import create_plan_refinement_agent

            model = self._resolve_model()
            self._plan_refinement_agent = create_plan_refinement_agent(model)

        return self._plan_refinement_agent
