################################################################################
#                          Forecasting Runner                                  #
#                                                                              #
# Programmatic execution of forecasting workflows using skforecast APIs        #
# Render the forecasting code as a string and code via exec()                  #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
from typing import Any, Callable
import pandas as pd

from .._constants import N_EVALUATED_COLUMN
from ..rendering._helpers import _metric_info
from ..profiling.data_profile import compact_dates_as_text, series_ids_as_text
from ..recommendation.missing_values import holdout_masks_missing
from ..schemas import DataProfile, ForecastPlan, FutureExogFile, RenderedScript

from ..rendering.single_series import render_forecast_single_series
from ..rendering.multi_series import render_forecast_multi_series, render_forecast_multivariate
from ..rendering.statistical import render_forecast_statistical
from ..rendering.foundation import render_forecast_foundation
from ..rendering.baseline import render_forecast_baseline
from ..exceptions import InvalidInputError
from ._exec import exec_rendered

# Series named one by one in the description of a hold-out evaluation; the
# rest are counted.
_SHOWN_SERIES = 5

_RENDER_DISPATCH: dict[str, Callable[..., RenderedScript]] = {
    "single_series": render_forecast_single_series,
    "multi_series": render_forecast_multi_series,
    "multivariate": render_forecast_multivariate,
    "statistical": render_forecast_statistical,
    "foundation": render_forecast_foundation,
    "baseline": render_forecast_baseline,
}


def render_forecast_script(
    profile: DataProfile,
    plan: ForecastPlan,
    exog_file: FutureExogFile | None = None,
) -> RenderedScript:
    """
    Render structured code from a plan and data profile.

    Parameters
    ----------
    profile : DataProfile
        Profile of the input dataset.
    plan : ForecastPlan
        Validated forecast plan.
    exog_file : FutureExogFile, default None
        File the script reads the future exogenous variables from, with its
        dialect and the format of its dates (see `future_exog_file`). If
        None, `exog_future.csv` as `to_csv()` writes it, whose dates pandas
        reads without a format.

    Returns
    -------
    rendered : RenderedScript
        Structured code split into imports, data_loading, and core
        sections.
    """
    render_fn = _RENDER_DISPATCH.get(plan.task_type)
    if render_fn is None:
        supported = list(_RENDER_DISPATCH.keys())
        raise InvalidInputError(
            f"Unsupported task_type '{plan.task_type}'. "
            f"Supported types: {supported}",
            field = "task_type",
        )
    return render_fn(plan, profile, exog_file=exog_file)


def run_forecast(
    data: pd.DataFrame,
    profile: DataProfile,
    plan: ForecastPlan,
    exog: pd.DataFrame | None = None,
    exog_file: FutureExogFile | None = None,
) -> dict[str, Any]:
    """
    Execute a forecasting workflow by running the generated code.

    The code executed is identical to what `forecast_code()` produces
    (minus the CSV loading preamble). This guarantees that the
    `ForecastResult.code` field always reflects exactly what was run.

    The behavior depends on `plan.end_train`:

    - Evaluation mode (`plan.end_train` is set): the data is split, the
      forecaster is trained on the training portion, the test portion is
      predicted and metrics are computed.
    - Prediction mode (`plan.end_train` is None): the forecaster is
      trained on all the data and forecasts the future. Future exogenous
      variables, when required, are supplied through `exog`.

    Parameters
    ----------
    data : pandas DataFrame
        Input dataset with the target series and optional exogenous
        variables.
    profile : DataProfile
        Profiled dataset metadata.
    plan : ForecastPlan
        Validated forecast plan produced by the recommendation engine.
    exog : pandas DataFrame, default None
        Future exogenous variables covering the forecast horizon. Used
        only in prediction mode; injected into the executed code as the
        `exog_future` variable.
    exog_file : FutureExogFile, default None
        File `exog` was read from (see `future_exog_file`): the script of
        the result reads it with its dialect, and the executed code reads
        the dates of `exog` with its format.

    Returns
    -------
    result : dict
        Dictionary with keys `'metrics'`, `'predictions'`, and
        `'rendered_code'`. In prediction mode `'metrics'` is None. When
        prediction intervals are requested, the interval columns are
        included in `'predictions'`.

    Notes
    -----
    `'metrics'` has the columns of the metrics of a backtest of the same
    plan: one per metric, named as the metric, and `levels` with several
    series and with ForecasterDirectMultiVariate. The script of several
    series builds that table (`metrics_df`); with one series, the script
    computes one variable per metric and the table is built from them.
    When the script leaves out the test dates without an observed value
    (see `holdout_masks_missing`), the last column is `n_evaluated`, the
    number of test dates each row is measured on, as in a backtest.
    """
    rendered = render_forecast_script(profile, plan, exog_file)
    if exog is not None:
        exog = exog_as_injected(exog, profile)

    # Execute the rendered code with `data` (and optional future `exog`)
    # pre-loaded in the namespace. The future exog is injected as it was
    # checked (`exog_as_injected`: the date column of the data, the series
    # ids as text, as the CSV file of the script reads them), not prepared;
    # the rendered core code prepares it (same steps as `data`, the ids
    # turned into text again), so that preparation is both shown in
    # `result.code` and actually run. Dates of whole numbers (20200131) are
    # injected as text, as the script turns them after reading the CSV file.
    data = compact_dates_as_text(data, profile.date_column)
    namespace = _exec_rendered_code(rendered, data, exog)

    # Extract standard results from the executed namespace
    predictions = namespace.get("predictions")

    evaluate_mode = plan.end_train is not None

    if not evaluate_mode:
        # Prediction mode forecasts the future; there is no ground truth
        # to compare against, so no metrics are produced.
        metrics = None
    else:
        # The columns are those of the metrics of a backtest of the same
        # plan, so a reader of one reads the other.
        metrics_df = namespace.get("metrics_df")
        if metrics_df is not None:
            metrics = metrics_df
        else:
            # The backtesting of ForecasterDirectMultiVariate names its one
            # level in `levels`; that of a single series has no such column.
            row: dict[str, object] = {}
            if plan.task_type == "multivariate":
                target_name = profile.target
                if isinstance(target_name, list):
                    target_name = target_name[0]
                row["levels"] = target_name
            for m in plan.metrics_to_compute:
                row[m] = namespace.get(_metric_info(m)["var"])
            # The script that leaves out the test dates without a value
            # counts the dates it measures, as the backtesting does.
            if holdout_masks_missing(profile, plan):
                row[N_EVALUATED_COLUMN] = int(namespace["n_evaluated"])
            metrics = pd.DataFrame([row])

    # Ensure predictions is a DataFrame
    if isinstance(predictions, pd.Series):
        predictions = predictions.to_frame()

    return {
        "metrics": metrics,
        "predictions": predictions,
        "rendered_code": rendered,
    }


def describe_holdout_evaluation(
    metrics: pd.DataFrame | None,
    steps: int,
) -> str | None:
    """
    Say which test dates the metrics of a hold-out evaluation (`forecast()`
    with `test_size`) leave out because they have no observed value, from
    the `n_evaluated` column of its metrics. With several series, also the
    series without an observed value on any test date, whose metrics are
    missing. The result of `forecast()` shows the text next to its metrics,
    in Python, in the CLI and in its description for the LLM and the MCP
    server.

    Parameters
    ----------
    metrics : pandas DataFrame, None
        Metrics of the evaluation.
    steps : int
        Number of test dates of each series (the horizon of the plan).

    Returns
    -------
    text : str, None
        The sentences, or None without an `n_evaluated` column: the script
        of data without missing values scores every test date and does not
        count them.
    """

    if metrics is None or N_EVALUATED_COLUMN not in metrics.columns:
        return None
    counts = [int(count) for count in metrics[N_EVALUATED_COLUMN]]

    # One row: a single series, or the level of ForecasterDirectMultiVariate.
    if "levels" not in metrics.columns or len(metrics) == 1:
        left_out = steps - counts[0]
        if left_out == 0:
            return (
                "Every test date has an observed value of the target: the "
                "metrics leave none out."
            )
        return (
            f"The metrics leave out {left_out} of the {steps} test dates, "
            f"without an observed value of the target, and are measured on "
            f"the other {counts[0]} (n_evaluated)."
        )

    names = [str(name) for name in metrics["levels"]]
    partial = [
        (name, steps - count)
        for name, count in zip(names, counts) if 0 < count < steps
    ]
    without = [name for name, count in zip(names, counts) if count == 0]
    if not partial and not without:
        return (
            "Every test date has an observed value in every series: the "
            "metrics leave none out."
        )

    sentences = []
    if partial:
        listed = ", ".join(
            f"{name!r} ({left_out} of {steps})"
            for name, left_out in partial[:_SHOWN_SERIES]
        )
        if len(partial) > _SHOWN_SERIES:
            listed += f" and {len(partial) - _SHOWN_SERIES} more series"
        sentences.append(
            f"The metrics leave out the test dates without an observed value "
            f"of the target, and n_evaluated counts the dates measured. Test "
            f"dates left out: {listed}."
        )
    if without:
        listed = ", ".join(repr(name) for name in without[:_SHOWN_SERIES])
        if len(without) > _SHOWN_SERIES:
            listed += f" and {len(without) - _SHOWN_SERIES} more"
        sentences.append(
            f"Series without an observed value on any test date, so without "
            f"metrics (n_evaluated 0): {listed}."
        )

    return " ".join(sentences)


def exog_as_injected(exog: pd.DataFrame, profile: DataProfile) -> pd.DataFrame:
    """
    Return the future exogenous variables as they are injected into the
    executed code.

    The rendered code prepares the future exog exactly like `data` (sort and
    asfreq, plus `set_index` when a date column is used). When the data uses
    a date column, `data` is injected with that column present, so the
    injected future exog must expose the same column for the shared
    preparation code to run identically. Users typically pass exog
    pre-indexed by datetime, so that index is moved back to a named column.
    In long format the series ids become text, as the series ids of the
    data (see `series_ids_as_text`): the rendered code turns them too, so
    a CSV file read with them as text and a DataFrame with integer ids
    name the same series. Dates of whole numbers (20200131) become text, as
    the script turns them (see `compact_dates_as_text`).

    Parameters
    ----------
    exog : pandas DataFrame
        Future exogenous variables.
    profile : DataProfile
        Profiled dataset metadata.

    Returns
    -------
    exog : pandas DataFrame
        Future exogenous variables, with the date column of the data when
        the data uses one.
    """
    if profile.date_column and profile.date_column not in exog.columns:
        exog = exog.copy()
        exog.index.name = profile.date_column
        exog = exog.reset_index()
    if profile.data_format == "long":
        exog = series_ids_as_text(exog, profile.series_id_column)

    return compact_dates_as_text(exog, profile.date_column)


def _exec_rendered_code(
    rendered: RenderedScript,
    data: pd.DataFrame,
    exog: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """
    Execute the rendered code with data injected into the namespace.

    Parameters
    ----------
    rendered : RenderedScript
        Structured rendered code.
    data : pandas DataFrame
        Input dataset to inject as the `data` variable.
    exog : pandas DataFrame, default None
        Future exogenous variables to inject as the `exog_future`
        variable (prediction mode only).

    Returns
    -------
    namespace : dict
        Executed namespace containing all variables produced by the code.
    """
    namespace: dict[str, Any] = {"data": data.copy()}
    if exog is not None:
        namespace["exog_future"] = exog.copy()

    return exec_rendered(rendered.executable, namespace, "<forecast>")
