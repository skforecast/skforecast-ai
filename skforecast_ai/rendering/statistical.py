################################################################################
#                       Rendering for statistical forecasting                  #
#                                                                              #
# Script rendering for statistical forecasting (Auto-ARIMA)                    #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from ..schemas import DataProfile, ForecastPlan, FutureExogFile, RenderedScript
from .._validation import resolve_arima_kwargs, validate_kwarg_names
from ..recommendation.missing_values import holdout_masks_missing
from ._helpers import (
    _comment_text,
    _emit_aligned_kwargs,
    _emit_end_train,
    _emit_future_exog_index_setup,
    _emit_future_exog_loading,
    _emit_imports_statistical,
    _emit_loading_and_index,
    _emit_metrics_section,
    _emit_preprocessing_steps,
    _emit_production_note,
    _emit_split_dates,
    _format_int,
    _get_interval_repr,
    _get_numeric_exog,
    _get_seasonal_period,
    _get_target_str,
)


def _emit_exog_features_statistical(
    lines: list[str],
    profile: DataProfile,
) -> None:
    """
    Append the `exog_features` assignment used by ForecasterStats.

    Statistical models (ARIMA, SARIMAX, ETS) only accept numeric
    exogenous variables, so categorical columns are excluded and the
    exclusion is documented in the generated code.

    Parameters
    ----------
    lines : list of str
        Code lines to append to (modified in place).
    profile : DataProfile
        Profiled dataset metadata.

    Returns
    -------
    None
    """
    if profile.categorical_exog:
        lines.append(_comment_text(
            f"# Categorical exog excluded ({', '.join(profile.categorical_exog)}): "
            f"statistical models only accept numeric exogenous variables"
        ))
    lines.append(f"exog_features = {repr(_get_numeric_exog(profile))}")


def _emit_forecaster_creation_statistical(
    lines: list[str],
    plan: ForecastPlan,
    profile: DataProfile,
) -> None:
    """
    Append ForecasterStats construction code.

    The orders are selected automatically (Auto-ARIMA) unless the plan gives
    `order`. A given `order` without `seasonal_order` is written with
    `seasonal_order=(0, 0, 0)`, with a comment that says so: skforecast
    fits no given model otherwise, and the script shows what it fits.
    """

    m = _get_seasonal_period(profile.frequency)
    validate_kwarg_names(plan.estimator_kwargs)
    arima_kwargs, seasonal_order_defaulted = resolve_arima_kwargs(
        plan.estimator_kwargs, m
    )
    arima_params = ", ".join(f"{k}={repr(v)}" for k, v in arima_kwargs.items())
    estimator_str = f"Arima({arima_params})"

    if arima_kwargs["order"] is None:
        lines.append("# Create forecaster (Auto-ARIMA)")
    else:
        lines.append("# Create forecaster (ARIMA with the given order)")
        if seasonal_order_defaulted:
            lines.append(
                "# `seasonal_order` was not given, so the model has no "
                "seasonal component"
            )
    lines.append("forecaster = ForecasterStats(")
    lines.append(f"    estimator = {estimator_str},")
    lines.append(")")
    lines.append("")


def render_forecast_statistical(
    plan: ForecastPlan,
    profile: DataProfile,
    exog_file: FutureExogFile | None = None,
) -> RenderedScript:
    """Render code for ForecasterStats (Auto-ARIMA).

    Parameters
    ----------
    plan : ForecastPlan
        Validated forecast plan.
    profile : DataProfile
        Profile of the data.
    exog_file : FutureExogFile, default None
        File the script reads the future exogenous variables from, with its
        dialect and the format of its dates (see `future_exog_file`). If
        None, `exog_future.csv` as `to_csv()` writes it.

    Returns
    -------
    script : RenderedScript
        Imports, data loading and core sections of the forecasting script.
    """

    target = _get_target_str(profile)
    exog_columns = _get_numeric_exog(profile)

    import_lines: list[str] = []
    loading_lines: list[str] = []
    core_lines: list[str] = []

    # --- Imports ---
    evaluate = plan.end_train is not None
    use_exog = bool(plan.use_exog and exog_columns)

    _emit_imports_statistical(import_lines, plan, include_metrics=evaluate)

    # --- Load data and index setup ---
    _emit_loading_and_index(loading_lines, core_lines, profile)
    if not evaluate and use_exog:
        _emit_future_exog_loading(loading_lines, profile, exog_file)
        _emit_future_exog_index_setup(
            core_lines, profile, exog_file=exog_file
        )

    # --- Preprocessing steps ---
    _emit_preprocessing_steps(core_lines, plan, profile)

    # --- Train/test split (evaluation mode) ---
    if evaluate:
        core_lines.append("# Train/test split")
        _emit_end_train(core_lines, plan)
        core_lines.append("data_train = data.loc[:end_train]")
        core_lines.append("data_test  = data.loc[data.index > end_train]")
        if use_exog:
            _emit_exog_features_statistical(core_lines, profile)
        core_lines.append("")
        _emit_split_dates(core_lines)
    elif use_exog:
        _emit_exog_features_statistical(core_lines, profile)
        core_lines.append("")

    # --- Create forecaster ---
    _emit_forecaster_creation_statistical(core_lines, plan, profile)

    train_var = "data_train" if evaluate else "data"
    exog_pred = "data_test[exog_features]" if evaluate else "exog_future[exog_features]"

    # --- Fit & Predict ---
    core_lines.append("# Fit")
    if use_exog:
        core_lines.append(
            f"forecaster.fit(y={train_var}[{repr(target)}], "
            f"exog={train_var}[exog_features])"
        )
    else:
        core_lines.append(f"forecaster.fit(y={train_var}[{repr(target)}])")
    core_lines.append("")

    if plan.interval_method is not None:
        interval_repr = _get_interval_repr(plan)
        core_lines.append("# Predict intervals (native)")
        core_lines.append(f"steps = {_format_int(plan.steps, 'steps')}")
        predict_kwargs: list[tuple[str, str]] = []
        predict_kwargs.append(("steps", "steps"))
        if use_exog:
            predict_kwargs.append(("exog", exog_pred))
        predict_kwargs.append(("interval", interval_repr))
        _emit_aligned_kwargs(
            core_lines, "predictions = forecaster.predict_interval(", predict_kwargs
        )
    else:
        core_lines.append("# Predict")
        core_lines.append(f"steps = {_format_int(plan.steps, 'steps')}")
        if use_exog:
            core_lines.append(
                f"predictions = forecaster.predict(steps=steps, exog={exog_pred})"
            )
        else:
            core_lines.append("predictions = forecaster.predict(steps=steps)")
    core_lines.append("print(predictions)")
    core_lines.append("")

    if evaluate:
        pred_expr = "predictions['pred']" if plan.interval_method else "predictions"
        _emit_metrics_section(
            core_lines,
            actual_expr=f"data_test[{repr(target)}].iloc[:steps]",
            pred_expr=pred_expr,
            train_expr=f"data_train[{repr(target)}]",
            metrics_to_compute=plan.metrics_to_compute,
            masked=holdout_masks_missing(profile, plan),
        )
        core_lines.append("")
        _emit_production_note(core_lines, use_exog=use_exog)
        core_lines.append("")

    return RenderedScript(
        imports="\n".join(import_lines),
        data_loading="\n".join(loading_lines),
        core="\n".join(core_lines),
    )
