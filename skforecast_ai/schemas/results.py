################################################################################
#                             Result schemas                                   #
#                                                                              #
# Result schemas: workflow outputs from forecast_code, ask, and forecast       #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import traceback
from typing import TYPE_CHECKING, Any, ClassVar, Literal, get_args
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)
from .._display import (
    DisplayMixin,
    render_cv_config,
    render_dataframe,
    render_explanation,
    render_llm_check,
    render_metrics,
    render_plan,
    render_profile,
)
from ..exceptions import InvalidInputError, InvalidInputTypeError
from ._compat import PickleDefaultsMixin
from ._types import JSONFrame, JSONTimeSeriesFold, OptionalJSONFrame
from .explainable import ExplainableResult
from .plans import ForecastPlan
from .profiles import ForecastingProfile

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

# Parameters of a cross-validation strategy that the user can pass to
# `create_cv()`, in the order of its signature. `steps` is not among them:
# it always comes from the plan.
CVOverrideName = Literal[
    "initial_train_size",
    "fold_stride",
    "refit",
    "fixed_train_size",
    "gap",
    "skip_folds",
    "allow_incomplete_fold",
]

# The same names as a tuple, in their canonical order.
CV_OVERRIDE_NAMES: tuple[str, ...] = get_args(CVOverrideName)


def _with_defaults(explanation: str, defaults_explanation: str) -> str:
    """
    Join the explanation of a strategy with the reasons of its defaults,
    which the results keep apart so the first one stays the same text
    whoever built the strategy.
    """
    if not defaults_explanation:
        return explanation

    return f"{explanation} {defaults_explanation}"


def _ordered_cv_names(value: list[str] | None) -> list[str] | None:
    """
    Keep each name once, in the canonical order of `CV_OVERRIDE_NAMES`, so
    two strategies with the same decisions compare equal. None stays None.
    """
    if value is None:
        return None

    return [name for name in CV_OVERRIDE_NAMES if name in value]


class RenderedScript(BaseModel):
    """
    Structured representation of a rendered forecasting script.

    Splits the rendered script into logical sections so that
    `forecast()` can exec the core logic while `forecast_code()`
    returns the full standalone script.

    Attributes
    ----------
    imports : str
        Import statements required by the script.
    data_loading : str
        Code that loads data from CSV and sets up the index.
    core : str
        Core execution logic (preprocessing, split, fit, predict,
        metrics). Operates on a pre-existing `data` DataFrame variable.
    """

    imports: str
    data_loading: str
    core: str

    @property
    def full_script(self) -> str:
        """Return the complete standalone script (imports + loading + core)."""
        return self.imports + "\n" + self.data_loading + "\n" + self.core

    @property
    def executable(self) -> str:
        """Return code suitable for exec() (imports + core, no CSV loading)."""
        return self.imports + "\n" + self.core


class LLMContext(BaseModel):
    """
    Everything `ask()` needs in order to explain a result object.

    Produced by `ExplainableResult._build_llm_context`. Keeping the four
    fields in a single object means `ask()` never reads a result's own
    attributes, so a new kind of result can be explained without touching
    `ask()`.

    Attributes
    ----------
    text : str
        Rendered plain-text context block inserted into the user message.
    profile : ForecastingProfile, default None
        Profile echoed back on `AskResult` and used to select skills.
    plan : ForecastPlan, default None
        Plan echoed back on `AskResult`.
    code : str, default None
        Generated script echoed back on `AskResult`. When not None,
        `ask()` strips code blocks from the LLM response, since a
        validated script already exists.
    sends_result_values : bool, default True
        Whether `text` ships values the result owns (predictions or
        metrics), which `ask()` sends regardless of `send_data_to_llm`.
        `ask()` emits `DataSentToLLMWarning` only when this is True and
        `send_data_to_llm` is False, so a result that holds no such values
        (for example a generated script) does not warn about data it never
        sends. Defaults to True so a result type that does not declare it
        keeps the warning.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    text: str
    profile: ForecastingProfile | None = None
    plan: ForecastPlan | None = None
    code: str | None = None
    sends_result_values: bool = True


class CodeGenerationResult(
    PickleDefaultsMixin, DisplayMixin, ExplainableResult, BaseModel
):
    """
    Result of the `forecast_code` workflow.

    Attributes
    ----------
    profile : ForecastingProfile
        Profile of the input dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan.
    code : str
        Generated Python script.
    """

    profile: ForecastingProfile
    plan: ForecastPlan
    code: str

    def _build_llm_context(
        self,
        *,
        send_data: bool,
        for_describe: bool = False,
        send_observed: bool = False,
    ) -> LLMContext:
        """
        Describe the generated script to the LLM.

        Parameters
        ----------
        send_data : bool
            Whether raw data values may be included. Has no effect here:
            a generated script carries no predictions, only the profile
            and plan it was rendered from. The parameter is part of the
            `ExplainableResult` interface.
        for_describe : bool, default False
            Whether the context is built for `describe()`, which leaves out
            the sentences addressed to the LLM of `ask()`.
        send_observed : bool, default False
            Whether values of the dataset that the result carries may be
            included. Has no effect here: the result carries none. The
            parameter is part of the `ExplainableResult` interface.

        Returns
        -------
        context : LLMContext
            Context block covering the dataset, the profile decisions, and
            the plan behind the script.
        """

        # Deferred import: `llm.context` imports from this package, so a
        # module-level import here would be circular.
        from ..llm.context import (
            backtest_cv_from_code,
            join_sections,
            render_cv_section,
            render_dataset_section,
            render_plan_section,
            render_profile_decision_section,
            render_script_section,
        )
        from ..recommendation.backtesting import resolve_cv_config

        # A script of `backtest_code()` is described as a backtest: its
        # strategy is read from the script and counted over the data, as
        # `backtest()` counts it.
        trains = self.plan.task_type != "foundation"
        cv_config = None
        cv = backtest_cv_from_code(self.code)
        if cv is not None:
            # A strategy that cannot be counted (an `initial_train_size`
            # date outside the data, which skforecast cannot split) is
            # described without its counts, and the mode line says so,
            # rather than failing a description that worked before.
            try:
                cv_config, _ = resolve_cv_config(
                    cv,
                    self.profile.data_profile,
                    trains     = trains,
                    forecaster = self.plan.forecaster,
                )
            except (TypeError, ValueError):
                cv_config = None
            # The script writes `fixed_train_size` only when the forecaster
            # is refitted; otherwise it has no effect and its value cannot
            # be read from the script.
            if cv_config is not None and not cv_config["refit"]:
                del cv_config["fixed_train_size"]

        # The script itself is not sent; its contract (mode, files, outputs,
        # packages) is, so "what do I need to run it" has an answer.
        return LLMContext(
            text                = join_sections([
                                      render_dataset_section(
                                          self.profile,
                                          for_describe = for_describe,
                                          plan         = self.plan,
                                      ),
                                      render_profile_decision_section(
                                          self.profile, for_describe=for_describe
                                      ),
                                      render_plan_section(
                                          self.plan, for_describe=for_describe
                                      ),
                                      render_cv_section(cv_config, trains=trains),
                                      render_script_section(
                                          self.plan,
                                          self.code,
                                          for_describe = for_describe,
                                          cv_config    = cv_config,
                                      ),
                                  ]),
            profile             = self.profile,
            plan                = self.plan,
            code                = self.code,
            sends_result_values = False,
        )

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_profile(self.profile)
        yield render_plan(self.plan)


class SingleRunResult(
    PickleDefaultsMixin, DisplayMixin, ExplainableResult, BaseModel
):
    """
    Shared base for the result of a single forecasting or backtesting run.

    Declares the fields that every single run produces, and renders them
    into an LLM context block through `_build_llm_context`. Concrete
    results (for example `ForecastResult` and `BacktestResult`) inherit
    from this class and add the fields specific to them.

    Aggregate results that wrap several runs (for example
    `ComparisonResult`) do not inherit from this class; they implement
    `ExplainableResult` directly so they can send a compact summary rather
    than a concatenation of everything they wrap.

    Every result serializes to JSON with `model_dump(mode="json")` or
    `model_dump_json()`: DataFrames become lists of row records with the
    index as a leading column. `model_dump()` keeps the live DataFrames.

    Attributes
    ----------
    profile : ForecastingProfile
        Profile of the input dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan that was executed.
    code : str
        Generated Python script equivalent to the execution.
    predictions : pandas DataFrame
        Forecasted values produced by the run.
    metrics : pandas DataFrame
        Evaluation metrics produced by the run.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    profile: ForecastingProfile
    plan: ForecastPlan
    code: str
    predictions: JSONFrame
    metrics: OptionalJSONFrame

    def _build_llm_context(
        self,
        *,
        send_data: bool,
        for_describe: bool = False,
        send_observed: bool = False,
    ) -> LLMContext:
        """
        Describe a single run to the LLM.

        Parameters
        ----------
        send_data : bool
            Whether raw prediction values may be included.
        for_describe : bool, default False
            Whether the context is built for `describe()`, which leaves out
            the sentences addressed to the LLM of `ask()`.
        send_observed : bool, default False
            Whether the observed values of a backtest (`y_true` of the
            predictions), values of the dataset, may be included. `ask()`
            passes `send_data_to_llm`; when False the context says that
            the column exists and is not shown.

        Returns
        -------
        context : LLMContext
            Context block covering the profile, plan, cross-validation
            configuration, deterministic summary, metrics, and predictions
            of this run.
        """

        # Deferred import: `llm.context` imports from this package, so a
        # module-level import here would be circular.
        from ..llm.context import (
            join_sections,
            render_cv_section,
            render_dataset_section,
            render_deterministic_summary_section,
            render_metrics_section,
            render_plan_section,
            render_predictions_section,
            render_profile_decision_section,
        )

        # Only runs that were cross-validated carry these fields. Sending
        # the deterministic explanation matters: it already states facts
        # such as the fold count, which the LLM would otherwise try to
        # re-derive from the truncated prediction table.
        cv_config = getattr(self, "cv_config", None)
        explanation = getattr(self, "explanation", None)
        if explanation is not None:
            explanation = _with_defaults(
                explanation, getattr(self, "cv_defaults_explanation", "")
            )

        return LLMContext(
            text    = join_sections([
                          render_dataset_section(
                              self.profile,
                              for_describe = for_describe,
                              plan         = self.plan,
                          ),
                          render_profile_decision_section(
                              self.profile, for_describe=for_describe
                          ),
                          render_plan_section(
                              self.plan, for_describe=for_describe
                          ),
                          render_cv_section(
                              cv_config,
                              trains         = self.plan.task_type != "foundation",
                              overridden     = getattr(
                                  self, "cv_overridden_fields", None
                              ),
                              without_effect = getattr(
                                  self, "cv_fields_without_effect", None
                              ),
                              llm_configured = getattr(
                                  self, "cv_llm_configured", False
                              ),
                          ),
                          render_deterministic_summary_section(explanation),
                          render_metrics_section(
                              self.metrics,
                              has_predictions = self.predictions is not None,
                              for_describe    = for_describe,
                              plan            = (
                                  self.plan if cv_config is None else None
                              ),
                          ),
                          render_predictions_section(
                              self.predictions,
                              send_data     = send_data,
                              send_observed = send_observed,
                          ),
                      ]),
            profile = self.profile,
            plan    = self.plan,
            code    = self.code,
        )


class ForecastResult(SingleRunResult):
    """
    Result of the `forecast` workflow (executes the pipeline end-to-end).

    Attributes
    ----------
    profile : ForecastingProfile
        Profile of the input dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan that was executed.
    code : str
        Generated Python script equivalent to the execution.
    metrics : pandas DataFrame, None
        Evaluation metrics, with the metric columns of a backtest of the
        same plan: one column per metric of `plan.metrics_to_compute`,
        named as the metric (by default `mean_absolute_error`,
        `root_mean_squared_error` and `mean_absolute_scaled_error`, plus
        `mean_absolute_percentage_error` when the target of no series takes
        values at or around zero). For single-series tasks this contains
        one row; for multi-series tasks one row per series, named in a
        `levels` column, which ForecasterDirectMultiVariate also has for
        its one row. When the target has missing values or missing
        timestamps, or the series do not all cover the same dates, the
        metrics leave out the test dates without an observed value, as a
        backtest does, and the last column is `n_evaluated`, which is not a
        metric: the number of test dates each row is measured on (0, with
        missing metrics, for a series without an observed value on any test
        date). Without missing values there is no `n_evaluated` column.
        None in prediction mode (`test_size=None`), where there is no
        ground truth to evaluate against.
    predictions : pandas DataFrame
        Forecasted values for the requested steps. When prediction
        intervals (or quantiles) are requested, the corresponding
        bound columns are included alongside the point predictions.
    """

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        # Deferred import: `execution` imports this package.
        from ..execution.forecast_runner import describe_holdout_evaluation

        yield render_profile(self.profile)
        yield render_plan(self.plan)
        if self.metrics is not None:
            yield render_metrics(self.metrics, title="Forecast Metrics")
            note = describe_holdout_evaluation(self.metrics, self.plan.steps)
            if note is not None:
                yield render_explanation(note, title="Hold-out Evaluation")
        yield render_dataframe(self.predictions, title="Predictions")


class BacktestResult(SingleRunResult):
    """
    Result of the `backtest` workflow.

    Attributes
    ----------
    profile : ForecastingProfile
        Profile of the input dataset and high-level modeling decisions.
    plan : ForecastPlan
        Detailed forecasting plan that was executed.
    cv_config : dict
        Resolved `TimeSeriesFold` parameters plus the resulting `n_folds`
        and `n_fits` (trainings), for traceability. For a
        `ForecasterFoundation` plan, also `inference_windows`, its cost:
        one forecast per series and fold. When the last fold predicts
        fewer steps than the horizon, also `last_fold_steps`.
    metrics : pandas DataFrame
        Backtesting metric values returned by skforecast. The last column,
        `n_evaluated`, is not a metric: it is the number of points each row
        is measured on (predictions with an observed value), summed in the
        aggregated rows of several series.
    predictions : pandas DataFrame
        Full backtest predictions across all folds, with the columns of
        skforecast: `level` (several series), `fold`, `step` (the step of
        the horizon of each prediction), `y_true` (the observed value, from
        the data), `pred` and the interval bounds (`lower_bound` and
        `upper_bound`, or for a foundation model the quantiles of the
        bounds, such as `q_0.1` and `q_0.9`). `y_true` reaches the LLM of
        `ask()` only with `send_data_to_llm=True`.
    error_by_step : pandas DataFrame, None
        Mean absolute error by step of the horizon, computed by the script
        from `predictions` (column `mean_absolute_error`, one row per
        `step`, and per `level` and step with several series). Every
        prediction with an observed value counts, also a date that
        overlapping folds predict at two steps. None for a result saved
        with an earlier version.
    code : str
        Generated Python script reproducing the backtesting workflow.
    explanation : str
        Human-readable explanation of the backtesting configuration
        and results summary.
    cv_overridden_fields : list, None
        Names of the strategy parameters the user passed to `create_cv()`
        instead of its defaults (`CVResult.overridden_fields`). None when
        `backtest()` received a `TimeSeriesFold`, whose origin is not
        known.
    cv_fields_without_effect : list
        Names in `cv_overridden_fields` that have no effect on the
        forecaster that ran.
    cv_llm_configured : bool
        Whether the LLM of `create_cv(prompt=...)` set the parameters the
        user did not pass.
    cv_defaults_explanation : str
        Why the strategy parameters that the user did not pass have their
        value, and which ones the user passed. Shown after `explanation`
        by `describe()`, `ask()` and the rich display. Empty when
        `cv_overridden_fields` is None.
    """

    cv_config: dict
    explanation: str
    error_by_step: OptionalJSONFrame = None
    cv_overridden_fields: list[CVOverrideName] | None = None
    cv_fields_without_effect: list[CVOverrideName] = Field(default_factory=list)
    cv_llm_configured: bool = False
    cv_defaults_explanation: str = ""

    _explanation_title: ClassVar[str] = "Backtest Explanation"

    _order_cv_names = field_validator(
        "cv_overridden_fields", "cv_fields_without_effect", mode="after"
    )(_ordered_cv_names)

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_explanation(
            _with_defaults(self.explanation, self.cv_defaults_explanation),
            title="Backtest Explanation",
        )
        yield render_cv_config(self.cv_config)
        yield render_metrics(self.metrics, title="Backtest Metrics")
        if self.error_by_step is not None:
            yield render_dataframe(self.error_by_step, title="Error by Step")
        yield render_dataframe(self.predictions, title="Backtest Predictions")
        yield render_profile(self.profile)
        yield render_plan(self.plan)


class CVResult(PickleDefaultsMixin, DisplayMixin, ExplainableResult, BaseModel):
    """
    Result of the `create_cv` workflow (a cross-validation strategy).

    Wraps the `TimeSeriesFold` splitter together with the resolved
    parameters, the fold count, the snippet that builds the splitter, and
    the explanation of the choices. Pass it to `backtest()`,
    `backtest_code()` or `compare()` as `cv`, or to `ask()` as `context`.

    Attributes
    ----------
    profile : ForecastingProfile
        Profile of the input dataset and high-level modeling decisions
        the strategy was derived from.
    plan : ForecastPlan
        Forecasting plan the strategy was derived from (its `steps` is the
        fold horizon).
    cv : TimeSeriesFold
        Configured cross-validation fold splitter.
    cv_config : dict
        Resolved `TimeSeriesFold` parameters plus the resulting `n_folds`
        and `n_fits` (trainings). For a `ForecasterFoundation` plan, also
        `inference_windows`, its cost: one forecast per series and fold.
        When the last fold predicts fewer steps than the horizon, also
        `last_fold_steps`. For a `ForecasterStats` plan, the strategy skforecast runs:
        `refit=True` (it refits ARIMA in every fold) and, when `cv` does
        not refit, `fixed_train_size=True`.
    code : str
        Python snippet that builds the `TimeSeriesFold` of `cv_config`,
        the one the backtesting script embeds.
    explanation : str
        Human-readable explanation of the chosen configuration. When the
        strategy was derived from a prompt, the LLM reasoning comes first.
    overridden_fields : list
        Names of the parameters the user passed to `create_cv()` with a
        value other than None, instead of its defaults: among
        `initial_train_size`, `fold_stride`, `refit`, `fixed_train_size`,
        `gap`, `skip_folds` and `allow_incomplete_fold`. A value equal to
        the default counts. It holds names only; the values are those of
        `cv`. Empty for a result built without `create_cv()`.
    fields_without_effect : list
        Names in `overridden_fields` that have no effect on the forecaster
        of `plan`: `fixed_train_size` when the forecaster is trained once,
        and `refit` or `fixed_train_size` when skforecast runs another
        value for a `ForecasterStats` plan or when the model is not trained
        (`ForecasterFoundation`).
    llm_configured : bool
        Whether the LLM of `create_cv(prompt=...)` set the parameters the
        user did not pass. False without a prompt and when the LLM call
        failed and the deterministic defaults were used.
    defaults_explanation : str
        Why the parameters that the user did not pass have their value
        (the rule that fixed `initial_train_size`, and why the forecaster
        is trained once), and which ones the user passed. It is kept apart
        from `explanation`, which only states the strategy; `describe()`,
        `ask()` and the rich display show one after the other.

    Notes
    -----
    `create_cv()` used to return a `(TimeSeriesFold, str)` tuple. A
    `CVResult` is not iterable, so unpacking it raises a `TypeError` that
    points to the `cv` and `explanation` attributes.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    profile: ForecastingProfile
    plan: ForecastPlan
    cv: JSONTimeSeriesFold
    cv_config: dict
    code: str
    explanation: str
    overridden_fields: list[CVOverrideName] = Field(default_factory=list)
    fields_without_effect: list[CVOverrideName] = Field(default_factory=list)
    llm_configured: bool = False
    defaults_explanation: str = ""

    _explanation_title: ClassVar[str] = "Cross-Validation Explanation"

    _order_cv_names = field_validator(
        "overridden_fields", "fields_without_effect", mode="after"
    )(_ordered_cv_names)

    def __iter__(self):
        # Pydantic models iterate over (field, value) pairs, which would let
        # the old `cv, explanation = create_cv(...)` silently unpack the
        # wrong things (or fail with a puzzling "too many values" error).
        raise InvalidInputTypeError(
            "`create_cv()` returns a `CVResult`, not a tuple. Use "
            "`result.cv` for the TimeSeriesFold and `result.explanation` "
            "for the explanation, or pass the result itself as `cv` to "
            "`backtest()`, `backtest_code()` or `compare()`."
        )

    def _build_llm_context(
        self,
        *,
        send_data: bool,
        for_describe: bool = False,
        send_observed: bool = False,
    ) -> LLMContext:
        """
        Describe the cross-validation strategy to the LLM.

        Parameters
        ----------
        send_data : bool
            Whether raw data values may be included. Has no effect here:
            a strategy carries no predictions or metrics. The parameter is
            part of the `ExplainableResult` interface.
        for_describe : bool, default False
            Whether the context is built for `describe()`, which leaves out
            the sentences addressed to the LLM of `ask()`.
        send_observed : bool, default False
            Whether values of the dataset that the result carries may be
            included. Has no effect here: the result carries none. The
            parameter is part of the `ExplainableResult` interface.

        Returns
        -------
        context : LLMContext
            Context block covering the dataset, the profile decisions, the
            plan, the resolved cross-validation parameters, and the
            deterministic explanation.
        """

        # Deferred import: `llm.context` imports from this package, so a
        # module-level import here would be circular.
        from ..llm.context import build_context_message

        return LLMContext(
            text                = build_context_message(
                                      profile      = self.profile,
                                      plan         = self.plan,
                                      cv_config    = self.cv_config,
                                      explanation  = _with_defaults(
                                          self.explanation,
                                          self.defaults_explanation,
                                      ),
                                      for_describe = for_describe,
                                      cv_overridden     = self.overridden_fields,
                                      cv_without_effect = self.fields_without_effect,
                                      cv_llm_configured = self.llm_configured,
                                  ),
            profile             = self.profile,
            plan                = self.plan,
            code                = self.code,
            sends_result_values = False,
        )

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_explanation(
            _with_defaults(self.explanation, self.defaults_explanation),
            title=self._explanation_title,
        )
        yield render_cv_config(self.cv_config)


class AskResult(DisplayMixin, BaseModel):
    """
    Result of the `ask` workflow (requires LLM).

    Attributes
    ----------
    profile : ForecastingProfile, default None
        Profile of the input dataset and high-level modeling decisions,
        if data was provided.
    plan : ForecastPlan, default None
        Detailed forecasting plan, if the agent produced one.
    code : str, default None
        Generated Python script, if the agent produced one.
    explanation : str
        LLM-generated explanation or response.
    skills : list of str, default []
        Names of the skill documents sent to the model, after any
        trimming to fit the context budget; a skill sent without its
        references ends with `'/SKILL.md'`, and one sent with some of
        them names them after it, joined by `'+'`. Recorded because the budget
        depends on the profile and context size at call time, so the
        selection cannot be re-derived from the question alone.
    """

    profile: ForecastingProfile | None = None
    plan: ForecastPlan | None = None
    code: str | None = None
    explanation: str
    skills: list[str] = Field(default_factory=list)

    _explanation_title: ClassVar[str] = "Assistant Response"

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_explanation(self.explanation, title="Assistant Response")


class LLMCheckResult(DisplayMixin, BaseModel):
    """
    Outcome of `ForecastingAssistant.check_llm()`.

    Reports how the LLM configuration resolves before any workflow runs:
    which provider and model the string names, where the credentials
    come from, what `base_url` means for that provider, whether the
    optional dependencies are installed and, for Ollama, whether the
    server answers. Credential values are never stored, so the result
    can be printed or serialized safely.

    Attributes
    ----------
    llm : str
        Provider string as given, in the format `'provider:model_name'`.
    provider : str, None
        Provider prefix, None when the string could not be parsed.
    model_name : str, None
        Model name, None when the string could not be parsed.
    credential_source : str
        Where credentials come from: `'api_key'` (explicit argument),
        `'env_var'` (the provider environment variable read by
        pydantic-ai), `'aws_credential_chain'` (Bedrock), `'none'`
        (Ollama, no credentials needed) or `'unknown'` (a prefix that is
        not built in, resolved by pydantic-ai at call time).
    env_var : str, None
        Name of the environment variable that would be read, when the
        provider has one.
    env_var_set : bool, None
        Whether that variable is set. None when it is not consulted
        (explicit `api_key`, Ollama, unknown provider) or, for Bedrock,
        when no AWS variable is set and the credential chain may still
        succeed through a profile or an instance role.
    credential_note : str, None
        Plain-language description of the credential resolution.
    base_url : str, None
        Endpoint that will be used, after applying the provider default
        (Ollama) or dropping a value the provider ignores.
    base_url_note : str, None
        What `base_url` means for this provider, or why it was dropped.
    dependencies_ok : bool
        Whether every module the provider needs is importable.
    missing_dependencies : list of str
        Modules that are not importable, with the extra that installs them.
    reachable : bool, None
        For Ollama, whether the server answered. None for other providers.
    call_ok : bool, None
        Whether the round-trip call of `test_call=True` succeeded. None
        when no call was attempted.
    error : str, None
        First failure found, None when every check passed.
    ok : bool
        True when no check failed (computed).
    """

    llm: str
    provider: str | None = None
    model_name: str | None = None
    credential_source: Literal[
        "api_key", "env_var", "aws_credential_chain", "none", "unknown"
    ] = "unknown"
    env_var: str | None = None
    env_var_set: bool | None = None
    credential_note: str | None = None
    base_url: str | None = None
    base_url_note: str | None = None
    dependencies_ok: bool = True
    missing_dependencies: list[str] = Field(default_factory=list)
    reachable: bool | None = None
    call_ok: bool | None = None
    error: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def ok(self) -> bool:
        """Return True when no check failed."""
        return (
            self.error is None
            and self.dependencies_ok
            and self.env_var_set is not False
            and self.reachable is not False
            and self.call_ok is not False
        )

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_llm_check(self)


class CandidateFailure(BaseModel):
    """
    Reason why a single `compare()` candidate failed to run.

    Holds a plain-data snapshot of the failure instead of the live
    exception. An exception object keeps its traceback frames alive, and
    those frames reference the execution namespace (which contains a copy
    of the dataset, the fitted forecaster and the predictions), so
    retaining one per failed candidate would pin an unbounded amount of
    memory. The formatted traceback carries the same debugging
    information at a fixed, small cost, and keeps `ComparisonResult`
    serializable.

    Attributes
    ----------
    error_type : str
        Class name of the root-cause exception, for example `'ImportError'`
        or `'InvalidInputError'`.
    message : str
        Message of the root-cause exception.
    traceback : str
        Full formatted traceback of the failure.
    generated_code : str, default None
        Generated script that failed, when the failure happened while
        executing rendered code. `None` for failures raised before
        execution, such as an invalid plan.
    """

    error_type: str
    message: str
    traceback: str
    generated_code: str | None = None

    @classmethod
    def from_exception(cls, exc: Exception) -> CandidateFailure:
        """
        Build a `CandidateFailure` from the exception a candidate raised.

        A `ForecastExecutionError` wraps the generated code and the
        formatted execution traceback; it is unwrapped to its
        `original_error` root cause so the failure reports the underlying
        reason rather than the verbose execution-context message.

        Parameters
        ----------
        exc : Exception
            Exception raised while evaluating a candidate.

        Returns
        -------
        failure : CandidateFailure
            Plain-data snapshot of the failure.
        """

        from ..exceptions import ForecastExecutionError

        if isinstance(exc, ForecastExecutionError):
            root = exc.original_error
            formatted = exc.execution_traceback
            generated_code = exc.generated_code
        else:
            root = exc
            formatted = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
            generated_code = None

        return cls(
            error_type     = type(root).__name__,
            message        = str(root),
            traceback      = formatted,
            generated_code = generated_code,
        )

    def summary(self, max_length: int = 200) -> str:
        """
        Build a concise one-line `"ErrorType: message"` summary.

        Parameters
        ----------
        max_length : int, default 200
            Maximum length of the returned summary. Longer summaries are
            truncated with a trailing ellipsis.

        Returns
        -------
        summary : str
            Single-line summary of the failure.
        """

        return _one_line_summary(self.error_type, self.message, max_length)


class CompareProgress(BaseModel):
    """
    Progress event that `compare()` passes to its `progress_callback`.

    `compare()` sends one event when a candidate starts (`status`
    `'started'`) and one when it ends (`'succeeded'` or `'failed'`), so
    every comparison of `total` candidates sends `2 * total` events.

    Attributes
    ----------
    candidate : str
        Name of the candidate the event refers to, as in the `name`
        column of `ComparisonResult.results`.
    status : {'started', 'succeeded', 'failed'}
        Whether the candidate is about to run, ran, or failed.
    completed : int
        Number of candidates that have ended so far, this one included
        when `status` is not `'started'`.
    total : int
        Number of candidates the comparison runs, the baseline included.
    error : str, default None
        One-line summary of the failure, the same text as the `error`
        column of the results table. Only set when `status` is
        `'failed'`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate: str
    status: Literal["started", "succeeded", "failed"]
    completed: int = Field(ge=0)
    total: int = Field(ge=1)
    error: str | None = None


class CandidateCost(BaseModel):
    """
    Cost of one candidate of `compare()` on the shared strategy, counted
    before it runs.

    Attributes
    ----------
    forecaster : str
        Name of the forecaster of the candidate.
    n_fits : int
        Trainings of the forecaster, as skforecast runs them: 0 for
        `ForecasterFoundation`, one per fold for `ForecasterStats`.
    estimator_fits : int
        Fits of an estimator: a direct forecaster fits one per step in
        every training; 0 for `ForecasterFoundation` and
        `ForecasterEquivalentDate`.
    inference_windows : int
        Cost of `ForecasterFoundation`, never trained: up to one forecast
        per series and fold. 0 for the other forecasters.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    forecaster: str
    n_fits: int = Field(ge=0)
    estimator_fits: int = Field(ge=0)
    inference_windows: int = Field(ge=0)


# Totals of `ComparisonCost`, computed from its candidates.
_COST_TOTALS = ("n_fits", "estimator_fits", "inference_windows")


class ComparisonCost(BaseModel):
    """
    Cost of a comparison: every candidate on the shared strategy, the
    baseline included, counted from the plan and the strategy before
    anything runs (`count_comparison_cost`).

    `compare()` applies the thresholds of an expensive run to these totals
    (`confirm_cost`). The count is made once the plans of the candidates
    are built and before any of them runs: a candidate whose plan cannot be
    built runs nothing and is not counted, and one that fails while it runs
    is counted all the same.

    Attributes
    ----------
    n_folds : int
        Folds of the shared strategy, the same for every candidate.
    candidates : dict
        Mapping of candidate name to its `CandidateCost`, in the order the
        candidates run.
    n_fits : int
        Trainings of all the candidates together.
    estimator_fits : int
        Estimator fits of all the candidates together.
    inference_windows : int
        Inference windows of all the candidates together.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    n_folds: int = Field(ge=0)
    candidates: dict[str, CandidateCost]

    @model_validator(mode="before")
    @classmethod
    def _check_totals(cls, data: Any) -> Any:
        """
        Accept the totals that `model_dump()` writes, so a dumped cost
        validates again, when they are the sums of the candidates; other
        totals raise instead of being dropped.
        """

        if not isinstance(data, dict):
            return data
        totals = {key: data[key] for key in _COST_TOTALS if key in data}
        if not totals:
            return data
        data = {key: value for key, value in data.items() if key not in totals}
        try:
            candidates = list(data["candidates"].values())
            sums = {
                key: sum(
                    candidate[key] if isinstance(candidate, dict)
                    else getattr(candidate, key)
                    for candidate in candidates
                )
                for key in totals
            }
        except (AttributeError, KeyError, TypeError):
            # The candidates themselves are invalid: their validation says
            # why.
            return data
        wrong = [key for key, value in totals.items() if value != sums[key]]
        if wrong:
            raise InvalidInputError(
                f"{', '.join(wrong)} must be the sum of the candidates "
                f"({', '.join(f'{key}={sums[key]}' for key in wrong)}).",
                field = wrong[0],
            )

        return data

    @computed_field  # type: ignore[prop-decorator]
    @property
    def n_fits(self) -> int:
        """Return the trainings of all the candidates together."""
        return sum(cost.n_fits for cost in self.candidates.values())

    @computed_field  # type: ignore[prop-decorator]
    @property
    def estimator_fits(self) -> int:
        """Return the estimator fits of all the candidates together."""
        return sum(cost.estimator_fits for cost in self.candidates.values())

    @computed_field  # type: ignore[prop-decorator]
    @property
    def inference_windows(self) -> int:
        """Return the inference windows of all the candidates together."""
        return sum(cost.inference_windows for cost in self.candidates.values())


def _one_line_summary(error_type: str, message: str, max_length: int = 200) -> str:
    """
    Summarize an error as `'ErrorType: first non-empty line of the message'`,
    truncated to `max_length` characters with a trailing ellipsis. Shared by
    `CandidateFailure.summary()` and `ErrorInfo`, so both describe the same
    exception with the same text.
    """

    lines = [line.strip() for line in message.splitlines() if line.strip()]
    first_line = lines[0] if lines else ""
    summary = f"{error_type}: {first_line}" if first_line else error_type
    if len(summary) > max_length:
        summary = summary[: max_length - 3].rstrip() + "..."

    return summary


class ComparisonResult(
    PickleDefaultsMixin, DisplayMixin, ExplainableResult, BaseModel
):
    """
    Result of the `compare` workflow (ranks several forecasters).

    Backtests several forecaster/estimator configurations with the same
    cross-validation strategy and returns a metric-ranked leaderboard
    plus the winning configuration as a reusable `BacktestResult`.

    Attributes
    ----------
    profile : ForecastingProfile
        Shared profile used for every candidate.
    cv_config : dict
        Resolved `TimeSeriesFold` parameters plus the resulting `n_folds`
        and `n_fits`, applied identically to every candidate: `n_fits` is
        the number of folds in which the strategy trains a forecaster, not
        the trainings of the comparison, which `cost` adds up.
    results : pandas DataFrame
        Ranked comparison table, one row per candidate sorted best to
        worst by `ranking_metric`. Columns are
        `['rank', 'name', 'forecaster', 'estimator', <metric columns...>]`,
        plus `'coverage'` and `'interval_width'` after the metrics when the
        comparison has an interval (measured by skforecast, averaged
        across series with several; they do not rank), then
        `'n_evaluated'`, the number of points each candidate was measured
        on (a nullable integer, summed across series with several; it is
        not a metric and does not rank), and an `'error'` column when at
        least one candidate failed.
    candidates : dict
        Mapping of candidate name to the full `BacktestResult` of every
        candidate that ran successfully, ordered best to worst. Never
        empty, so `best_name` and `best_candidate` are always resolvable.
    failures : dict
        Mapping of candidate name to a `CandidateFailure` describing why
        it failed, in the order the candidates were evaluated. Empty when
        every candidate succeeded. Each entry carries the root-cause type
        and message, the full formatted traceback, and the generated code
        that failed.
    ranking_metric : str
        Name of the metric used to sort `results`.
    explanation : str
        Human-readable summary of the comparison.
    baseline_name : str, default None
        Name of the `ForecasterEquivalentDate` candidate that serves as
        the naive reference, ranked like any other row. The one that
        `compare()` adds is the best of those it tries on the folds, and its
        name says what it repeats, such as `'Baseline (last week)'`. None
        when the comparison has no baseline (`baseline=False`, multi-series
        data, or a target with missing values).
    cv_overridden_fields : list, None
        Names of the strategy parameters the user passed to `create_cv()`
        instead of its defaults (`CVResult.overridden_fields`). None when
        `compare()` received a `TimeSeriesFold`, whose origin is not
        known.
    cv_fields_without_effect : list
        Names in `cv_overridden_fields` that have no effect on the shared
        strategy.
    cv_llm_configured : bool
        Whether the LLM of `create_cv(prompt=...)` set the parameters the
        user did not pass.
    cv_defaults_explanation : str
        Why the strategy parameters that the user did not pass have their
        value, and which ones the user passed. Shown after `explanation`
        by `describe()`, `ask()` and the rich display. Empty when
        `cv_overridden_fields` is None.
    strategy_plan_name : str, default None
        Name of the row that runs the plan the strategy was created for
        (`CVResult.plan`) in a comparison without explicit `candidates`:
        `'Strategy plan'` when that plan is none of the candidates the
        profile recommends and runs as one more row, else the name of the
        candidate that makes the same decisions. None when `compare()`
        received a `TimeSeriesFold` or explicit `candidates`, or when the
        plan belongs to a forecaster family that cannot be ranked with the
        candidates.
    cost : ComparisonCost, default None
        Cost of every candidate on the shared strategy and the totals,
        counted before anything runs. None for a result built by hand or
        saved by a version without it.
    best_name : str
        Name of the top-ranked candidate.
    best_candidate : BacktestResult
        Top-ranked candidate. Always present: a comparison in which every
        candidate fails raises `AllCandidatesFailedError` instead of
        returning a result.

    Notes
    -----
    Every candidate name appears in exactly one of `candidates` and
    `failures`, never in both and never in neither. The two mappings
    therefore partition the candidates that were evaluated, and their
    union matches the `'name'` column of `results`.

    `best_name` is a computed field, so it is included by `model_dump()`;
    `best_candidate` is a plain property, so the winning `BacktestResult`
    is not serialized a second time.

    Every result serializes to JSON with `model_dump(mode="json")` or
    `model_dump_json()`: DataFrames become lists of row records with the
    index as a leading column. `model_dump()` keeps the live DataFrames.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    profile: ForecastingProfile
    cv_config: dict
    results: JSONFrame
    candidates: dict[str, BacktestResult] = Field(min_length=1)
    failures: dict[str, CandidateFailure] = Field(default_factory=dict)
    ranking_metric: str
    explanation: str
    baseline_name: str | None = None
    cv_overridden_fields: list[CVOverrideName] | None = None
    cv_fields_without_effect: list[CVOverrideName] = Field(default_factory=list)
    cv_llm_configured: bool = False
    cv_defaults_explanation: str = ""
    strategy_plan_name: str | None = None
    cost: ComparisonCost | None = None

    _explanation_title: ClassVar[str] = "Comparison Explanation"

    _order_cv_names = field_validator(
        "cv_overridden_fields", "cv_fields_without_effect", mode="after"
    )(_ordered_cv_names)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def best_name(self) -> str:
        """Return the name of the top-ranked candidate."""
        return next(iter(self.candidates))

    @property
    def best_candidate(self) -> BacktestResult:
        """Return the `BacktestResult` of the top-ranked candidate."""
        return self.candidates[self.best_name]

    def _build_llm_context(
        self,
        *,
        send_data: bool,
        for_describe: bool = False,
        send_observed: bool = False,
    ) -> LLMContext:
        """
        Describe the comparison to the LLM.

        Sends the leaderboard, the shared profile and cross-validation
        strategy, one line per failure, and the winning candidate's plan.
        The non-winning candidates' plans, code, and predictions are
        withheld: the leaderboard already carries the numbers a ranking
        question needs, so the payload does not grow with the number of
        candidates. A specific candidate can still be explained by passing
        `candidates['<name>']` to `ask()` directly.

        Parameters
        ----------
        send_data : bool
            Whether raw data values may be included. Has no effect here:
            a comparison renders aggregated leaderboard metrics only,
            never row-level predictions. The parameter is part of the
            `ExplainableResult` interface.
        for_describe : bool, default False
            Whether the context is built for `describe()`, which leaves out
            the sentences addressed to the LLM of `ask()`.
        send_observed : bool, default False
            Whether values of the dataset that the result carries may be
            included. Has no effect here: the result carries none. The
            parameter is part of the `ExplainableResult` interface.

        Returns
        -------
        context : LLMContext
            Context block for the comparison. The echoed `plan` and `code`
            are the winning candidate's, since that is the actionable
            output of a comparison.
        """

        # Deferred import: `llm.context` imports from this package, so a
        # module-level import here would be circular.
        from ..llm.context import build_comparison_context

        best = self.best_candidate

        return LLMContext(
            text    = build_comparison_context(
                          self, for_describe=for_describe
                      ),
            profile = self.profile,
            plan    = best.plan,
            code    = best.code,
        )

    def _rich_body(
        self, console: Console, options: ConsoleOptions
    ) -> RenderResult:
        yield render_explanation(
            _with_defaults(self.explanation, self.cv_defaults_explanation),
            title="Comparison Explanation",
        )
        yield render_dataframe(self.results, title="Comparison Results")
