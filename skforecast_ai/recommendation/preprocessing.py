################################################################################
#                       Recommendations: preprocesing                          #
#                                                                              #
# Transformer, NaN handling, exog usage, kwargs, and preprocessing step rules  #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
from typing import TYPE_CHECKING, Any
from .._constants import (
    AUTOREG_FORECASTERS,
    BASELINE_FORECASTERS,
    DIRECT_FORECASTERS,
    CATEGORICAL_FORECASTERS,
    DROPNA_FORECASTERS,
    DROP_DUPLICATE_INDEX_SNIPPET,
    DROP_DUPLICATE_ROWS_SNIPPET,
    ENCODE_TARGET_SNIPPET,
    MAX_DESCRIBE_ITEMS,
    PROVIDE_DATETIME_INDEX_SNIPPET,
    REQUIRES_DATETIME_FREQ,
    TREE_BASED_ESTIMATORS,
    NAN_TOLERANT_ESTIMATORS,
)
from ..schemas import DataProfile, PreprocessingStep
from .forecaster_selection import select_task_type_from_forecaster
from .missing_values import missing_values_advice, target_missing_phrase

if TYPE_CHECKING:
    from skforecast.foundation import FoundationModelInfo


def select_transformer_series(
    estimator: str | None,
    task_type: str,
) -> str | None:
    """
    Choose the target series transformer based on estimator type.

    Linear models benefit from scaling the target series to have zero
    mean and unit variance. Tree-based models are invariant to
    monotonic transformations and do not require scaling.

    The returned value maps to `transformer_y` for single-series
    forecasters and `transformer_series` for multi-series forecasters.

    Parameters
    ----------
    estimator : str, None
        Name of the scikit-learn compatible estimator.
    task_type : str
        Forecasting task category.

    Returns
    -------
    transformer_series : str, None
        `'StandardScaler'` when scaling is recommended, `None` otherwise.

    Notes
    -----
    Source: `skforecast_ai/skills/feature-engineering/SKILL.md`,
    `skforecast_ai/skills/forecasting-single-series/SKILL.md`.
    """
    if task_type in ("statistical", "foundation", "baseline"):
        return None
    if estimator is None:
        return None
    if estimator in TREE_BASED_ESTIMATORS:
        return None
    return "StandardScaler"


def select_transformer_exog(
    estimator: str | None,
    task_type: str,
    exog_columns: list[str],
    categorical_exog: list[str],
) -> str | None:
    """
    Choose the exogenous variable transformer based on estimator type.

    Linear models benefit from scaling numeric exogenous variables.
    Tree-based models do not require scaling. Categorical columns are
    handled separately by `categorical_features='auto'`.

    Parameters
    ----------
    estimator : str, None
        Name of the scikit-learn compatible estimator.
    task_type : str
        Forecasting task category.
    exog_columns : list of str
        Names of all exogenous columns.
    categorical_exog : list of str
        Names of categorical exogenous columns.

    Returns
    -------
    transformer_exog : str, None
        `'StandardScaler'` when scaling is recommended for numeric exog
        columns, `None` otherwise.

    Notes
    -----
    Source: `skforecast_ai/skills/feature-engineering/SKILL.md`.

    When `'StandardScaler'` is returned, it means the numeric exogenous
    columns should be scaled. The code generator is responsible for
    building the appropriate `ColumnTransformer` that leaves categorical
    columns untouched.
    """
    if task_type in ("statistical", "foundation", "baseline"):
        return None
    if estimator is None:
        return None
    if not exog_columns:
        return None
    # Only numeric exog columns need scaling
    numeric_exog = [c for c in exog_columns if c not in categorical_exog]
    if not numeric_exog:
        return None
    if estimator in TREE_BASED_ESTIMATORS:
        return None
    return "StandardScaler"


def select_dropna_from_series(
    estimator: str | None,
    missing_target: dict[str, int],
    missing_exog: dict[str, int],
    task_type: str,
    has_gaps: bool = False,
) -> bool | None:
    """
    Determine whether to drop NaN rows from training matrices.

    Parameters
    ----------
    estimator : str, None
        Name of the scikit-learn compatible estimator.
    missing_target : dict
        Mapping of target/series name to NaN count.
    missing_exog : dict
        Mapping of exogenous column name to count of missing values.
    task_type : str
        Forecasting task category.
    has_gaps : bool, default False
        Whether the index has missing timestamps. `asfreq()` inserts them
        as rows with missing values, so they count as missing values.

    Returns
    -------
    dropna_from_series : bool, None
        `None` for forecasters without the parameter. `True` when NaN
        rows must be dropped. `False` when the estimator handles NaN
        natively or no missing values exist.

    Notes
    -----
    Source: `skforecast_ai/skills/troubleshooting-common-errors/SKILL.md`,
    `skforecast_ai/resources/llms-base.txt` (NaN handling section).
    """

    if task_type in ("statistical", "foundation", "baseline"):
        return None
    has_missing = bool(missing_target) or bool(missing_exog) or has_gaps
    if not has_missing:
        return False
    if estimator in NAN_TOLERANT_ESTIMATORS:
        return False
    return True


def check_exog_usage(exog_columns: list[str]) -> bool:
    """
    Determine whether exogenous variables should be included.

    Parameters
    ----------
    exog_columns : list of str
        Names of detected exogenous columns.

    Returns
    -------
    use_exog : bool
        `True` if at least one exogenous column is available.
    """
    return len(exog_columns) > 0


def build_forecaster_kwargs(
    forecaster: str,
    task_type: str,
    steps: int,
    lags: list[int] | None,
    window_features: list | None = None,
    calendar_features: dict | None = None,
    transformer_series: str | None = None,
    transformer_exog: str | None = None,
    dropna_from_series: bool | None = None,
    differentiation: int | None = None,
) -> dict[str, Any]:
    """
    Build the keyword arguments dict for instantiating a forecaster.

    The returned dict can be unpacked directly into the forecaster
    constructor (minus `estimator`, which requires import/instantiation
    logic handled separately).

    Parameters
    ----------
    forecaster : str
        Name of the skforecast forecaster class.
    task_type : str
        Forecasting task category.
    steps : int
        Forecast horizon.
    lags : list of int, None
        Lag indices. None for statistical/foundation forecasters.
    window_features : list, default None
        Window feature objects (e.g. `RollingFeatures` instances). None
        when not applicable.
    calendar_features : dict, default None
        Calendar feature configuration with keys `'features'` (list of
        feature names) and `'encoding'` (encoding name or None). None
        when no calendar features are recommended or the forecaster does
        not support the `calendar_features` parameter.
    transformer_series : str, default None
        Name of the scaler class for the target series (e.g.
        `'StandardScaler'`). None when no scaling is needed. Stored as
        `transformer_y` for single-series or `transformer_series` for
        multi-series forecasters in the returned dict.
    transformer_exog : str, default None
        Name of the scaler class for numeric exogenous variables (e.g.
        `'StandardScaler'`). None when no scaling is needed.
    dropna_from_series : bool, default None
        NaN handling flag. None for statistical/foundation forecasters.
    differentiation : int, default None
        Differentiation order of the target, written only when given and
        the forecaster is a machine learning one.

    Returns
    -------
    kwargs : dict
        Keyword arguments for the forecaster constructor.

    Notes
    -----
    Source: `skforecast_ai/skills/choosing-a-forecaster/SKILL.md`.
    """
    if task_type in ("statistical", "foundation", "baseline"):
        return {}

    kwargs: dict[str, Any] = {}

    if forecaster in AUTOREG_FORECASTERS:
        kwargs["lags"] = lags
        kwargs["window_features"] = window_features
        kwargs["calendar_features"] = calendar_features

    if forecaster in DIRECT_FORECASTERS:
        kwargs["steps"] = steps

    if forecaster == "ForecasterRecursiveMultiSeries":
        kwargs["encoding"] = "ordinal"

    if transformer_series is not None:
        if forecaster in (
            "ForecasterRecursiveMultiSeries",
            "ForecasterDirectMultiVariate",
        ):
            kwargs["transformer_series"] = transformer_series
        else:
            kwargs["transformer_y"] = transformer_series

    if transformer_exog is not None:
        kwargs["transformer_exog"] = transformer_exog

    if forecaster in CATEGORICAL_FORECASTERS:
        kwargs["categorical_features"] = "auto"

    if forecaster in DROPNA_FORECASTERS and dropna_from_series is not None:
        kwargs["dropna_from_series"] = dropna_from_series

    if forecaster in AUTOREG_FORECASTERS and differentiation is not None:
        kwargs["differentiation"] = differentiation

    return kwargs


def derive_preprocessing_steps(
    profile: DataProfile,
    forecaster: str,
    foundation_model: FoundationModelInfo | None = None,
    estimator: str | None = None,
    task_type: str | None = None,
    differentiation: int | None = None,
) -> list[PreprocessingStep]:
    """
    Determine required preprocessing steps for a given profile and forecaster.

    Each step maps an incompatibility between the data (as described by
    the profile) and the requirements of the selected skforecast
    forecaster.

    Standard data-loading operations (to_datetime, set_index, asfreq,
    sort_index/sort_values) are handled deterministically by the code
    generation templates and are NOT included here.

    Parameters
    ----------
    profile : DataProfile
        Universal data profile from Stage 1.
    forecaster : str
        Name of the skforecast forecaster class.
    foundation_model : FoundationModelInfo, default None
        Capabilities of the foundation model of a `ForecasterFoundation`
        plan. They decide how missing values are handled and whether
        categorical exogenous variables are consumed natively, excluded,
        or not used at all. Required when `forecaster` is
        `'ForecasterFoundation'`.
    estimator : str, default None
        Name of the estimator of the plan. The advice on missing values
        depends on whether it accepts them (see `missing_values_advice`).
    task_type : str, default None
        Forecasting task category of the plan, which sizes the estimator
        the advice recommends. None takes the one of `forecaster`.
    differentiation : int, default None
        Order of the differentiation of the plan.

    Returns
    -------
    steps : list of PreprocessingStep
        Ordered preprocessing steps. Blocking steps are emitted into the
        generated script; non-blocking steps are informational and only
        describe how the forecaster or the data already handles the issue.
    """
    steps: list[PreprocessingStep] = []
    if task_type is None:
        task_type = select_task_type_from_forecaster(forecaster)

    # --- Duplicate timestamps ---
    # Only identical rows reach this point (profiling raises when repeated
    # rows differ). Long-format data still holds the dates in a column when
    # the step runs, before the series are reshaped, so it deduplicates on
    # the identifier and date columns instead of the index.
    if profile.has_duplicate_timestamps:
        if (
            profile.data_format == "long"
            and profile.series_id_column is not None
            and profile.date_column is not None
        ):
            code_snippet = DROP_DUPLICATE_ROWS_SNIPPET
        else:
            code_snippet = DROP_DUPLICATE_INDEX_SNIPPET
        steps.append(PreprocessingStep(
            action="drop_duplicates",
            reason=(
                "Timestamps repeated in identical rows are removed: skforecast "
                "needs one row per timestamp."
            ),
            code_snippet=code_snippet,
            blocking=True,
        ))

    # --- No datetime index and no date column (unresolvable) ---
    if forecaster in REQUIRES_DATETIME_FREQ:
        if profile.index_type != "datetime" and profile.date_column is None:
            steps.append(PreprocessingStep(
                action="provide_datetime_index",
                reason=(
                    "Provide a DatetimeIndex or date column for "
                    "time-based features."
                ),
                code_snippet=PROVIDE_DATETIME_INDEX_SNIPPET,
                blocking=True,
            ))

        if profile.has_gaps and profile.frequency is not None:
            steps.append(PreprocessingStep(
                action="handle_gaps",
                reason=(
                    "The series has missing timestamps. After asfreq(), "
                    "gaps become NaN rows."
                ),
                code_snippet=(
                    "# After asfreq(), missing timestamps become NaN, handled\n"
                    "# as missing values of the target (handle_missing_values)."
                ),
                blocking=False,
            ))

    # --- Target dtype ---
    if profile.target_dtype != "numeric":
        steps.append(PreprocessingStep(
            action="encode_target",
            reason=(
                "The target column is not numeric. Regression forecasters "
                "require a numeric target."
            ),
            code_snippet=ENCODE_TARGET_SNIPPET,
            blocking=True,
        ))

    # --- Missing values ---
    if forecaster in BASELINE_FORECASTERS:
        # The baseline ignores the exogenous variables and has neither
        # `dropna_from_series` nor an estimator, so only imputing the target
        # helps.
        if profile.missing_target or profile.has_gaps:
            steps.append(PreprocessingStep(
                action="handle_missing_values",
                reason=(
                    "Impute the missing target values before training. "
                    "ForecasterEquivalentDate repeats past values, so a "
                    "missing value at an equivalent date becomes a missing "
                    "prediction and the metrics cannot be computed."
                ),
                code_snippet=(
                    "# Impute missing target values, for example:\n"
                    "# data[target] = data[target].interpolate()"
                ),
                blocking=False,
            ))
    elif foundation_model is not None and (
        profile.missing_target or profile.has_gaps or profile.missing_exog
    ):
        # A foundation model is not trained: `dropna_from_series` and
        # NaN-tolerant estimators do not apply, only what the backend accepts.
        parts: list[str] = []
        if profile.missing_target or profile.has_gaps:
            if profile.has_gaps:
                # The rows are not in the data, so the reader is told why the
                # sentence on missing values that follows is about them.
                what = target_missing_phrase(
                    bool(profile.missing_target), profile.has_gaps
                )
                parts.append(f"The target has {what}.")
            if foundation_model.supports_nan_in_series:
                parts.append(
                    f"'{foundation_model.model_id}' accepts missing values in the "
                    f"series used as context, so they are passed as they are."
                )
            else:
                parts.append(
                    f"'{foundation_model.model_id}' does not accept missing values "
                    f"in the series used as context: impute them before fitting."
                )
        if profile.missing_exog:
            parts.append(
                "Missing values in the exogenous variables are passed to the "
                "model unchanged; impute them to control how they are filled."
            )
        steps.append(PreprocessingStep(
            action="handle_missing_values",
            reason=" ".join(parts),
            code_snippet=(
                "# Impute missing values only if needed, for example:\n"
                "# data[column] = data[column].interpolate()"
            ),
            blocking=False,
        ))
    else:
        # What works for the estimator of the plan: `dropna_from_series`,
        # which the plan already sets when it is needed, only drops training
        # rows, so it is never the advice.
        advice = missing_values_advice(
            profile         = profile,
            forecaster      = forecaster,
            estimator       = estimator,
            task_type       = task_type,
            differentiation = differentiation,
        )
        if advice is not None:
            steps.append(PreprocessingStep(
                action="handle_missing_values",
                reason=advice[0],
                code_snippet=advice[1],
                blocking=False,
            ))

    # --- Categorical exogenous variables ---
    # The baseline uses no exogenous variables, so there is nothing to encode.
    if profile.categorical_exog and forecaster not in BASELINE_FORECASTERS:
        # Cut where the reason is built: it is free text, which neither
        # `describe()` nor `ask()` can cut, so its length would grow with the
        # number of categorical columns.
        categorical = profile.categorical_exog
        listed = str(categorical[:MAX_DESCRIBE_ITEMS])
        if len(categorical) > MAX_DESCRIBE_ITEMS:
            listed += f" (first {MAX_DESCRIBE_ITEMS} of {len(categorical)})"
        detected = f"Categorical exogenous variables detected: {listed}."
        if forecaster == "ForecasterStats":
            steps.append(PreprocessingStep(
                action="handle_categorical_exog",
                reason=(
                    f"{detected} Statistical models only accept numeric "
                    f"exogenous variables, so these columns are excluded. "
                    f"Encode them manually to include them."
                ),
                code_snippet=(
                    "# Categorical exog is excluded from the statistical model.\n"
                    "# To include it, encode it as numeric first, e.g.:\n"
                    "# data = pd.get_dummies(data, columns=[...], dtype=float)"
                ),
                blocking=False,
            ))
        elif forecaster in CATEGORICAL_FORECASTERS:
            steps.append(PreprocessingStep(
                action="handle_categorical_exog",
                reason=(
                    f"{detected} These are handled automatically by "
                    f"skforecast (categorical_features='auto')."
                ),
                code_snippet=(
                    "# skforecast handles categorical variables automatically\n"
                    "# with categorical_features='auto' (default)."
                ),
                blocking=False,
            ))
        elif foundation_model is None:
            raise ValueError(
                f"`foundation_model` is required to derive the preprocessing "
                f"steps of '{forecaster}'."
            )
        elif not foundation_model.allow_exog:
            # No exogenous variable reaches the model; the plan explanation
            # says so, and there is nothing to encode.
            pass
        elif foundation_model.supports_categorical_covariates:
            steps.append(PreprocessingStep(
                action="handle_categorical_exog",
                reason=(
                    f"{detected} '{foundation_model.model_id}' consumes "
                    f"categorical covariates natively, so no encoding is "
                    f"needed."
                ),
                code_snippet=(
                    f"# '{foundation_model.model_id}' consumes categorical "
                    f"covariates natively."
                ),
                blocking=False,
            ))
        else:
            steps.append(PreprocessingStep(
                action="handle_categorical_exog",
                reason=(
                    f"{detected} '{foundation_model.model_id}' only accepts "
                    f"numeric covariates, so these columns are excluded. "
                    f"Encode them manually to include them."
                ),
                code_snippet=(
                    "# Categorical exog is excluded from the foundation model.\n"
                    "# To include it, encode it as numeric first, e.g.:\n"
                    "# data = pd.get_dummies(data, columns=[...], dtype=float)"
                ),
                blocking=False,
            ))

    return steps
