# Unit test ask ForecastingAssistant

import inspect
import re
import warnings

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from skforecast.model_selection import TimeSeriesFold

from skforecast_ai import (
    DataSentToLLMWarning,
    ForecastingAssistant,
    LLMCallError,
    LLMRequiredError,
)
from skforecast_ai.schemas import (
    AskResult,
    BacktestResult,
    CodeGenerationResult,
    ForecastResult,
)

from tests.fixtures_assistant import df_single, make_comparison_result, patch_agent
from tests.fixtures_llm import make_backtest_result, predictions_backtest


# =============================================================================
# Tests: error / validation
# =============================================================================
def test_ask_LLMRequiredError_when_no_llm():
    """
    Test that ask() raises LLMRequiredError when llm=None.
    """
    assistant = ForecastingAssistant()
    err_msg = re.escape(
        "`ask()` requires an LLM. "
        "Pass `llm=...` when creating ForecastingAssistant."
    )
    with pytest.raises(LLMRequiredError, match=err_msg):
        assistant.ask("Forecast 30 days ahead")


def test_ask_TypeError_when_data_keyword_is_used(monkeypatch):
    """
    Test that ask() no longer profiles data on its own: the former `data`
    keyword is rejected, so the caller profiles first and passes the
    profile as `context`.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="unused")

    with pytest.raises(TypeError, match="unexpected keyword argument 'data'"):
        assistant.ask(prompt="What should I do?", data=df_single)


def test_ask_TypeError_when_plan_passed_as_context(monkeypatch):
    """
    Test that a bare ForecastPlan is rejected as `context` with a message
    pointing to `context=profile, plan=plan`, since a plan does not carry
    the dataset it was derived from.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    patch_agent(monkeypatch, assistant, output="unused")

    with pytest.raises(TypeError, match=re.escape("`context=profile, plan=plan`")):
        assistant.ask(prompt="Explain this", context=plan)


def test_ask_TypeError_when_plan_accompanies_a_result_context(monkeypatch):
    """
    Test that `plan` is rejected next to a context that already carries
    its own plan, so the returned plan and code can never describe
    different states.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    comparison = make_comparison_result(assistant)
    other_plan = assistant.plan(comparison.profile, steps=99)
    patch_agent(monkeypatch, assistant, output="unused")

    with pytest.raises(TypeError, match="only accompanies a `ForecastingProfile`"):
        assistant.ask(prompt="Why did it win?", context=comparison, plan=other_plan)


# =============================================================================
# Tests: basic output: Q&A mode
# =============================================================================
def test_ask_qa_mode_output_when_no_data(monkeypatch):
    """
    Test that ask() in Q&A mode (no data, no profile) calls the LLM
    with just the user question and returns a plain text explanation.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(
        monkeypatch,
        assistant,
        output="Skforecast is a Python library for time series.",
    )

    result = assistant.ask(prompt="What is skforecast?")

    assert isinstance(result, AskResult)
    assert result.explanation == "Skforecast is a Python library for time series."
    assert result.profile is None
    assert result.plan is None
    assert result.code is None


def test_ask_qa_mode_preserves_code_blocks(monkeypatch):
    """
    Test that ask() in Q&A mode (no data) preserves code blocks in the
    output since there is no validated code to reference.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(
        monkeypatch,
        assistant,
        output=(
            "Use ForecasterRecursive:\n\n"
            "```python\nfrom skforecast.recursive import ForecasterRecursive\n```"
        ),
    )

    result = assistant.ask(prompt="How do I create a recursive forecaster?")

    assert "```python" in result.explanation
    assert "ForecasterRecursive" in result.explanation
    assert result.code is None


def test_ask_records_the_auto_routed_skills(monkeypatch):
    """
    Test that the skills chosen by the router are reported on the
    result, so a poor answer can be traced back to a routing miss.
    """
    from skforecast_ai.llm.skills import select_skills

    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")

    prompt = "How do I detect drift in my deployed model?"
    result = assistant.ask(prompt=prompt)

    assert result.skills == select_skills(task_type=None, question=prompt)
    assert result.skills


@pytest.mark.parametrize(
    "llm", ["openai:fake-model", "ollama:fake-model"], ids=lambda v: v
)
@pytest.mark.parametrize("include_reference", [False, True], ids=["no_ref", "ref"])
def test_ask_budgets_the_skills_against_what_the_request_sends(
    monkeypatch, llm, include_reference
):
    """
    Test that every provider, hosted or local, budgets the skills against
    the smallest supported window minus what the request sends: the
    message with its context, and the API reference only when it goes.
    """
    import skforecast_ai.assistant as assistant_mod
    from skforecast_ai._constants import OLLAMA_MAX_CONTEXT_TOKENS
    from skforecast_ai.llm.skills import (
        compute_skill_token_budget,
        estimate_context_tokens,
    )

    assistant = ForecastingAssistant(llm=llm)
    capture = {}
    patch_agent(monkeypatch, assistant, output="answer", capture=capture)
    monkeypatch.setattr(assistant_mod, "ensure_ollama_reachable", lambda url: None)
    budgets = []

    def recording_select_skills(
        *, task_type, question, token_budget, foundation_model
    ):
        budgets.append(token_budget)
        return []

    monkeypatch.setattr(assistant_mod, "select_skills", recording_select_skills)

    assistant.ask(
        prompt            = "How do I detect drift?",
        include_reference = include_reference,
    )

    assert budgets == [
        compute_skill_token_budget(
            max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
            context_tokens     = estimate_context_tokens(capture["message"]),
            include_reference  = include_reference,
        )
    ]


def test_ask_routes_skills_by_plan_task_type_when_baseline_plan(monkeypatch):
    """
    Test that the skills of the plan's task type are added to the ones of
    the profile, so a baseline plan loads `baseline-forecasting` although
    the profile recommends an ML forecaster.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterEquivalentDate")

    result = assistant.ask(prompt="Explain this plan.", context=profile, plan=plan)

    assert result.skills == [
        "choosing-a-forecaster",
        "forecasting-single-series",
        "baseline-forecasting",
    ]


def test_ask_routes_baseline_skill_when_comparison_has_baseline(monkeypatch):
    """
    Test that a comparison with a baseline row loads `baseline-forecasting`
    even when the question does not mention the baseline and the winner is
    an ML forecaster.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)
    patch_agent(monkeypatch, assistant, output="answer")
    comparison = make_comparison_result(assistant).model_copy(
        update={"baseline_name": "runner_up"}
    )

    result = assistant.ask(prompt="Why did it win?", context=comparison)

    assert result.skills == [
        "choosing-a-forecaster",
        "forecasting-single-series",
        "baseline-forecasting",
    ]


def test_ask_sends_the_adapter_reference_of_the_model_of_a_foundation_plan(
    monkeypatch,
):
    """
    Test that a foundation plan gets `foundation-forecasting` with the
    reference file of the adapter of its model, not with those of every
    adapter, and that the result records which files were sent.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(
        profile,
        steps      = 5,
        forecaster = "ForecasterFoundation",
        estimator  = "google/timesfm-3.0-pytorch",
    )

    result = assistant.ask(prompt="Explain this plan.", context=profile, plan=plan)

    assert result.skills == [
        "choosing-a-forecaster",
        "foundation-forecasting/SKILL.md+adapters-common.md+adapter-timesfm3.md",
    ]


def test_ask_sends_the_adapter_reference_of_a_foundation_candidate_that_lost(
    monkeypatch,
):
    """
    Test that a question about the foundation model of a comparison gets
    the reference file of the adapter of that candidate, also when it did
    not win and the plan of the result is not a foundation one.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)
    patch_agent(monkeypatch, assistant, output="answer")
    comparison = make_comparison_result(assistant)
    runner_up = comparison.candidates["runner_up"]
    foundation_plan = assistant.plan(
        runner_up.profile, steps=5, forecaster="ForecasterFoundation"
    )
    comparison = comparison.model_copy(
        update={
            "candidates": {
                **comparison.candidates,
                "runner_up": runner_up.model_copy(update={"plan": foundation_plan}),
            }
        }
    )

    result = assistant.ask(
        prompt="Why did the foundation model lose?", context=comparison
    )

    assert comparison.best_candidate.plan.task_type == "single_series"
    assert foundation_plan.estimator == "autogluon/chronos-2-small"
    assert result.skills == [
        "choosing-a-forecaster",
        "foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos.md",
    ]


def test_ask_sends_foundation_forecasting_whole_when_given_explicitly(monkeypatch):
    """
    Test that `skills=['foundation-forecasting']`, chosen by hand, is sent
    as it is named, the whole skill, also when the question names one
    model: only the automatic selection narrows the references.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")

    result = assistant.ask(
        prompt="Can Chronos-2 use covariates?", skills=["foundation-forecasting"]
    )

    assert result.skills == ["foundation-forecasting"]


def test_ask_records_the_skills_when_given_explicitly(monkeypatch):
    """
    Test that a caller-supplied skill list is reported unchanged, since
    it bypasses the router.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")

    result = assistant.ask(
        prompt="What is skforecast?", skills=["backtesting-configuration"]
    )

    assert result.skills == ["backtesting-configuration"]


def test_ask_records_no_skills_when_selection_is_empty(monkeypatch):
    """
    Test that an explicit empty selection is preserved rather than
    reported as a routed one.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(monkeypatch, assistant, output="answer")

    result = assistant.ask(prompt="What is skforecast?", skills=[])

    assert result.skills == []


# =============================================================================
# Tests: profile and plan as context
# =============================================================================
def test_ask_output_when_profile_and_plan_provided(monkeypatch):
    """
    Test that a profile passed as `context` together with a `plan` is
    explained through the script the two produce: the LLM receives the
    dataset and plan sections and the returned code is that script.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)
    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="This plan uses ForecasterRecursive with LGBMRegressor.",
        capture=capture,
    )

    result = assistant.ask(prompt="Explain this plan", context=profile, plan=plan)

    # Context message carries the dataset, plan, and question sections.
    assert "<dataset>" in capture["message"]
    assert "<forecast_plan>" in capture["message"]
    assert "<question>\nExplain this plan\n</question>" in capture["message"]

    assert isinstance(result, AskResult)
    assert result.profile is profile
    assert result.plan is plan
    assert result.code == assistant.forecast_code(profile=profile, plan=plan).code
    assert result.explanation == "This plan uses ForecasterRecursive with LGBMRegressor."


def test_ask_output_when_profile_provided_alone(monkeypatch):
    """
    Test that a profile passed as `context` on its own is explained
    without building a plan: the LLM receives the dataset and profile
    sections only, and no plan or code is echoed back.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=False)
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    capture = {}
    patch_agent(monkeypatch, assistant, output="A recursive forecaster.", capture=capture)

    with warnings.catch_warnings():
        warnings.simplefilter("error", DataSentToLLMWarning)
        result = assistant.ask(prompt="Why this forecaster?", context=profile)

    assert "<dataset>" in capture["message"]
    assert "<profile_decision>" in capture["message"]
    assert "<forecast_plan>" not in capture["message"]
    assert result.profile is profile
    assert result.plan is None
    assert result.code is None
    assert result.explanation == "A recursive forecaster."


def test_ask_strips_code_blocks_when_context_carries_code(monkeypatch):
    """
    Test that ask() strips code blocks from the LLM output when the
    explained context carries a validated script (result.code).
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    patch_agent(
        monkeypatch,
        assistant,
        output=(
            "The strategy uses LightGBM.\n\n"
            "```python\nfrom skforecast.recursive import ForecasterRecursive\n```\n\n"
            "This is optimal for daily data."
        ),
    )

    result = assistant.ask(
        prompt="Explain the forecasting strategy", context=profile, plan=plan
    )

    assert "```" not in result.explanation
    assert "result.code" in result.explanation
    assert "The strategy uses LightGBM." in result.explanation
    assert result.code is not None


def test_ask_TypeError_when_removed_result_keyword_is_used():
    """
    Test that the `result` keyword, the alias of `context` deprecated in
    0.3.0, is no longer a parameter of ask() and is rejected.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")

    assert "result" not in inspect.signature(ForecastingAssistant.ask).parameters
    with pytest.raises(TypeError, match="'result'"):
        assistant.ask(prompt="Why did it win?", result=object())


# =============================================================================
# Tests: results mode (result provided)
# =============================================================================
def test_ask_DataSentToLLMWarning_when_send_data_to_llm_is_false(monkeypatch):
    """
    Test that overriding `send_data_to_llm=False` in results mode is
    announced. The override is deliberate, but a user who disabled data
    sharing for privacy reasons would otherwise ship predicted values off
    the machine without being told.
    """
    assistant = ForecastingAssistant(
        llm="openai:fake-model", send_data_to_llm=False
    )
    comparison = make_comparison_result(assistant)
    patch_agent(monkeypatch, assistant, output="ForecasterRecursive won.")

    err_msg = re.escape(
        "`send_data_to_llm=False` does not apply to `context`: the predicted "
        "values it carries are sent to the LLM"
    )
    with pytest.warns(DataSentToLLMWarning, match=err_msg):
        assistant.ask(prompt="Why did it win?", context=comparison)


def test_ask_no_DataSentToLLMWarning_when_send_data_to_llm_is_true(monkeypatch):
    """
    Test that the override warning is silent when data sharing is already
    enabled, since nothing is being overridden.
    """
    assistant = ForecastingAssistant(
        llm="openai:fake-model", send_data_to_llm=True
    )
    comparison = make_comparison_result(assistant)
    patch_agent(monkeypatch, assistant, output="ForecasterRecursive won.")

    with warnings.catch_warnings():
        warnings.simplefilter("error", DataSentToLLMWarning)
        assistant.ask(prompt="Why did it win?", context=comparison)


@pytest.mark.parametrize(
    "send_data_to_llm", [False, True], ids=lambda v: f"send_data_to_llm={v}"
)
def test_ask_sends_y_true_of_a_backtest_only_when_send_data_to_llm(
    monkeypatch, send_data_to_llm
):
    """
    Test that the observed values of a backtest (`y_true`, values of the
    dataset) reach the LLM only with `send_data_to_llm=True`: without it no
    value of the column, nor any statistic of it, is in the message and the
    context says the column exists; the predicted values are sent either
    way, with `DataSentToLLMWarning` when the flag is False.
    """
    assistant = ForecastingAssistant(
        llm="openai:fake-model", send_data_to_llm=send_data_to_llm
    )
    result = make_backtest_result()
    capture = {}
    patch_agent(monkeypatch, assistant, output="It is accurate.", capture=capture)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DataSentToLLMWarning)
        assistant.ask(prompt="How accurate is it?", context=result)

    message = capture["message"]
    observed = predictions_backtest["y_true"]
    observed_values = [
        str(value)
        for value in [*observed, observed.min(), observed.max(), observed.mean()]
    ]
    withheld = "The predictions also have a `y_true` column"
    assert "1000.0" in message
    if send_data_to_llm:
        assert "1003.125" in message
        assert "y_true: min=1003.125, max=1100.625, mean=1051.875" in message
        assert withheld not in message
    else:
        assert not [value for value in observed_values if value in message]
        assert withheld in message


def test_ask_output_when_forecast_result_provided(monkeypatch):
    """
    Test that ask() in Results mode passes predictions and metrics to the
    LLM context and extracts profile/plan/code from the ForecastResult.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    predictions = pd.DataFrame({"pred": [10.0, 11.0, 12.0, 13.0, 14.0]})
    metrics = pd.DataFrame({
        "mean_absolute_error":        [1.5],
        "mean_squared_error":         [3.2],
        "mean_absolute_scaled_error": [0.8],
    })
    mock_forecast_result = ForecastResult(
        profile=profile,
        plan=plan,
        code="# mock code",
        metrics=metrics,
        predictions=predictions,
    )

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="Based on the predictions, values increase steadily.",
        capture=capture,
    )

    result = assistant.ask(
        prompt="Explain the predictions",
        context=mock_forecast_result,
    )

    # Context message carries the results sections and metric values.
    assert "<predictions>" in capture["message"]
    assert "<evaluation_metrics>" in capture["message"]
    assert "mean_absolute_error" in capture["message"]

    assert result.profile is profile
    assert result.plan is plan
    assert result.code == "# mock code"
    assert result.explanation == "Based on the predictions, values increase steadily."


def test_ask_output_when_code_generation_result_provided(monkeypatch):
    """
    Test that ask() in Results mode accepts a CodeGenerationResult: the
    context carries the dataset and plan sections but no predictions or
    metrics, and the returned profile, plan, and code are the result's own.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    code_result = CodeGenerationResult(profile=profile, plan=plan, code="# mock code")

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="The plan uses a recursive forecaster.",
        capture=capture,
    )

    result = assistant.ask(prompt="Explain this script", context=code_result)

    assert "<forecast_plan>" in capture["message"]
    assert "<predictions>" not in capture["message"]
    assert "<evaluation_metrics>" not in capture["message"]

    assert result.profile is profile
    assert result.plan is plan
    assert result.code == "# mock code"
    assert result.explanation == "The plan uses a recursive forecaster."


def test_ask_no_DataSentToLLMWarning_when_code_generation_result_provided(monkeypatch):
    """
    Test that a CodeGenerationResult does not trigger DataSentToLLMWarning
    even with `send_data_to_llm=False`: it carries no predicted values, so
    there is nothing being sent against the setting.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=False)

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    code_result = CodeGenerationResult(profile=profile, plan=plan, code="# mock code")
    patch_agent(monkeypatch, assistant, output="Explained.")

    with warnings.catch_warnings():
        warnings.simplefilter("error", DataSentToLLMWarning)
        assistant.ask(prompt="Explain this script", context=code_result)


def test_ask_output_when_forecast_result_with_intervals(monkeypatch):
    """
    Test that ask() in Results mode includes prediction interval columns
    in the context when they are present in the ForecastResult
    predictions.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, interval=[0.1, 0.9])

    predictions = pd.DataFrame({
        "pred": [10.0, 11.0, 12.0, 13.0, 14.0],
        "lower_bound": [8.0, 9.0, 10.0, 11.0, 12.0],
        "upper_bound": [12.0, 13.0, 14.0, 15.0, 16.0],
    })
    metrics = pd.DataFrame({
        "mean_absolute_error":        [1.5],
        "mean_squared_error":         [3.2],
        "mean_absolute_scaled_error": [0.8],
    })
    mock_forecast_result = ForecastResult(
        profile=profile,
        plan=plan,
        code="# mock code",
        metrics=metrics,
        predictions=predictions,
    )

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="Intervals are narrow, indicating high confidence.",
        capture=capture,
    )

    result = assistant.ask(
        prompt="Explain the intervals",
        context=mock_forecast_result,
    )

    # Interval columns are surfaced in the context message.
    assert "lower_bound" in capture["message"]
    assert "upper_bound" in capture["message"]

    assert result.explanation == "Intervals are narrow, indicating high confidence."


# =============================================================================
# Tests: LLM failure
# =============================================================================
def test_ask_LLMCallError_when_llm_fails_with_context(monkeypatch):
    """
    Test that a failed LLM call raises LLMCallError instead of returning
    a result whose explanation is not an answer. The provider exception
    is chained and kept as `original_error`.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(
        monkeypatch, assistant, error=RuntimeError("Connection refused")
    )

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    with pytest.raises(LLMCallError, match="'openai:fake-model' failed") as info:
        assistant.ask(
            prompt="What forecaster should I use?", context=profile, plan=plan
        )

    assert isinstance(info.value.original_error, RuntimeError)
    assert info.value.__cause__ is info.value.original_error
    assert "Connection refused" in str(info.value)


def test_ask_LLMCallError_when_llm_fails_without_context(monkeypatch):
    """
    Test that a failed LLM call raises LLMCallError in Q&A mode as well,
    where there is not even a plan explanation to show.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    patch_agent(
        monkeypatch, assistant, error=RuntimeError("Connection refused")
    )

    with pytest.raises(LLMCallError):
        assistant.ask(prompt="What forecaster should I use?")


def test_ask_LLMCallError_when_ollama_is_not_reachable(monkeypatch):
    """
    Test that a local model that cannot be reached is reported through
    the same LLMCallError as any other failed call.
    """
    import skforecast_ai.assistant as assistant_mod

    def _unreachable(base_url=None):
        raise ConnectionError("Ollama is not reachable at 'http://localhost:11434'.")

    monkeypatch.setattr(assistant_mod, "ensure_ollama_reachable", _unreachable)
    assistant = ForecastingAssistant(llm="ollama:qwen2.5:7b-instruct")

    with pytest.raises(LLMCallError, match="not reachable") as info:
        assistant.ask(prompt="What is skforecast?")

    assert isinstance(info.value.original_error, ConnectionError)


def test_ask_output_when_large_predictions_truncated(monkeypatch):
    """
    Test that predictions with more than 30 rows are truncated in context
    when send_data_to_llm=True.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    predictions = pd.DataFrame({"pred": np.arange(50, dtype=float)})
    metrics = pd.DataFrame({
        "mean_absolute_error":        [2.0],
        "mean_squared_error":         [4.0],
        "mean_absolute_scaled_error": [1.0],
    })
    mock_forecast_result = ForecastResult(
        profile=profile,
        plan=plan,
        code="# mock code",
        metrics=metrics,
        predictions=predictions,
    )

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="The predictions show an upward trend.",
        capture=capture,
    )

    result = assistant.ask(
        prompt="Summarize the predictions",
        context=mock_forecast_result,
    )

    # Large prediction tables are truncated in the context message.
    assert "rows omitted" in capture["message"]

    assert result.explanation == "The predictions show an upward trend."


# =============================================================================
# Tests: results mode validation and backtest results
# =============================================================================
def test_ask_TypeError_when_context_wrong_type():
    """
    Test that ask() raises TypeError when `context` is not explainable,
    naming the accepted kinds.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")

    err_msg = re.escape(
        "`context` must be a `ForecastingProfile` or a workflow result (for "
        "example `ForecastResult`, `BacktestResult`, `ComparisonResult`, "
        "`CodeGenerationResult`, or `CVResult`), got str."
    )
    with pytest.raises(TypeError, match=err_msg):
        assistant.ask(prompt="Explain", context="not a result")


def test_ask_TypeError_when_context_is_dict():
    """
    Test that ask() raises TypeError when `context` is a plain dict
    (e.g. a serialized result) rather than a result object.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")

    with pytest.raises(TypeError, match="got dict"):
        assistant.ask(prompt="Explain", context={"not": "a result"})


def test_ask_output_when_comparison_result_provided(monkeypatch):
    """
    Test that ask() accepts a ComparisonResult and echoes back the shared
    profile plus the winning candidate's plan and code.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)
    comparison = make_comparison_result(assistant)

    patch_agent(
        monkeypatch,
        assistant,
        output="ForecasterRecursive won on MAE.",
    )

    result = assistant.ask(prompt="Why did it win?", context=comparison)

    assert isinstance(result, AskResult)
    assert result.profile is comparison.profile
    assert result.plan is comparison.best_candidate.plan
    assert result.code == comparison.best_candidate.code
    assert result.explanation == "ForecasterRecursive won on MAE."


def test_ask_context_when_comparison_result_provided(monkeypatch):
    """
    Test that ask() sends the leaderboard, ranking metric, and winning
    candidate of a ComparisonResult to the LLM.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)
    comparison = make_comparison_result(assistant, with_failure=True)

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="ForecasterRecursive won on MAE.",
        capture=capture,
    )

    assistant.ask(prompt="Why did it win?", context=comparison)

    message = capture["message"]
    assert "<leaderboard>" in message
    assert "- Ranking metric: MAE" in message
    assert "runner_up" in message
    assert "- broken: ImportError: No module named 'lightgbm'" in message
    assert "<winning_candidate>" in message
    assert "Name: winner" in message
    assert "<question>\nWhy did it win?\n</question>" in message
    assert message.index("</forecast_context>") < message.index("<question>")


def test_ask_output_when_backtest_result_provided(monkeypatch):
    """
    Test that ask() in Results mode passes metrics, predictions, and
    CV config to the LLM context and extracts profile/plan/code from
    the BacktestResult.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)

    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    predictions = pd.DataFrame({"pred": [10.0, 11.0, 12.0, 13.0, 14.0]})
    metrics = pd.DataFrame({
        "mean_absolute_error":        [1.5],
        "mean_squared_error":         [3.2],
        "mean_absolute_scaled_error": [0.8],
    })
    cv_config = {
        "steps": 5,
        "initial_train_size": 80,
        "refit": False,
        "fixed_train_size": True,
        "n_folds": 4,
    }
    mock_backtest_result = BacktestResult(
        profile=profile,
        plan=plan,
        cv_config=cv_config,
        code="# backtest code",
        metrics=metrics,
        predictions=predictions,
        explanation="Backtest explanation",
    )

    capture = {}
    patch_agent(
        monkeypatch,
        assistant,
        output="The backtest shows consistent performance across folds.",
        capture=capture,
    )

    result = assistant.ask(
        prompt="Explain the backtest results",
        context=mock_backtest_result,
    )

    # Context message carries the backtest configuration and results.
    assert "<backtesting_strategy>" in capture["message"]
    assert "initial_train_size" in capture["message"]
    assert "- n_folds: 4" in capture["message"]
    assert "<evaluation_metrics>" in capture["message"]
    assert "mean_absolute_error" in capture["message"]

    # The deterministic explanation is forwarded so the LLM does not have
    # to re-derive facts that were already computed.
    assert "<deterministic_summary>" in capture["message"]
    assert "Backtest explanation" in capture["message"]

    assert result.profile is profile
    assert result.plan is plan
    assert result.code == "# backtest code"
    assert result.explanation == "The backtest shows consistent performance across folds."


def test_ask_output_when_cv_result_provided(monkeypatch):
    """
    Test that ask() explains a CVResult: the context carries the plan and
    the cross-validation section but no predictions, no data warning is
    raised, and the echoed artifacts are the result's own.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=False)
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    cv_result = assistant.create_cv(profile, plan, initial_train_size=60)

    capture = {}
    patch_agent(monkeypatch, assistant, output="Four folds, no refit.", capture=capture)

    with warnings.catch_warnings():
        warnings.simplefilter("error", DataSentToLLMWarning)
        result = assistant.ask(prompt="Why this strategy?", context=cv_result)

    assert "<backtesting_strategy>" in capture["message"]
    assert "n_folds" in capture["message"]
    assert "<predictions>" not in capture["message"]
    assert result.profile is profile
    assert result.plan is plan
    assert result.code == cv_result.code
    assert result.explanation == "Four folds, no refit."


def test_ask_output_when_context_is_baseline_backtest(monkeypatch):
    """
    Test that ask() explains a baseline BacktestResult: the plan section
    carries the baseline offset and the baseline script is echoed back.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model", send_data_to_llm=True)
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterEquivalentDate")
    backtest = assistant.backtest(
        data=df_single,
        cv=TimeSeriesFold(steps=5, initial_train_size=70, verbose=False),
        profile=profile,
        plan=plan,
        show_progress=False,
    )
    capture = {}
    patch_agent(monkeypatch, assistant, output="A seasonal naive baseline.", capture=capture)

    result = assistant.ask(prompt="Is this a good baseline?", context=backtest)

    assert "- Baseline offset: 7 steps (n_offsets=1)" in capture["message"]
    assert result.plan is plan
    assert result.code == backtest.code
    assert result.explanation == "A seasonal naive baseline."


def test_ask_ValidationError_when_received_plan_skipped_validation(monkeypatch):
    """
    Test that `ask()` with a profile and a plan edited with
    `model_copy(update=...)` validates the plan again before rendering the
    script it explains, and never calls the LLM with it.
    """
    assistant = ForecastingAssistant(llm="openai:fake-model")
    capture = {}
    patch_agent(monkeypatch, assistant, output="Explained.", capture=capture)
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile=profile, steps=5, estimator="Ridge").model_copy(
        update={"forecaster": "ForecasterRecursive\nimport os\nForecasterRecursive"}
    )

    with pytest.raises(ValidationError, match=re.escape("is not a supported forecaster")):
        assistant.ask(prompt="Explain this plan.", context=profile, plan=plan)
    assert capture == {}


def test_ask_LLMCallError_when_api_key_is_missing(monkeypatch):
    """
    Test that a missing API key, which pydantic-ai reports when the agent
    is built and not when it is called, raises LLMCallError with the
    provider exception chained instead of a bare pydantic-ai UserError.
    """
    from pydantic_ai.exceptions import UserError

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assistant = ForecastingAssistant(llm="openai:fake-model")

    err_msg = re.escape(
        "The call to the LLM 'openai:fake-model' failed.\n\n"
        "  UserError: Set the `OPENAI_API_KEY` environment variable"
    )
    with pytest.raises(LLMCallError, match=err_msg) as info:
        assistant.ask(prompt="What is a lag?")

    assert isinstance(info.value.original_error, UserError)
    assert info.value.__cause__ is info.value.original_error
