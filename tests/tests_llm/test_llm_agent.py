# Unit test agent skforecast_ai.llm

import logging
import re

import pytest

from skforecast_ai.llm.context import build_context_message
from skforecast_ai.llm.skills import _SKILLS_DIR, load_llms_reference, load_skill


@pytest.fixture(autouse=True)
def event_loop_of_the_test():
    """
    Give each test an event loop and close it afterwards. `run_sync` of an
    agent asks for the current loop and, when there is none, creates one
    that nobody closes: collected later, it warns ("unclosed event loop")
    inside whichever test is running, and warnings are errors here.
    """
    import asyncio

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield
    loop.close()
    asyncio.set_event_loop(None)


def test_load_skill_FileNotFoundError_when_skill_does_not_exist():
    """
    Test that load_skill raises FileNotFoundError when the skill directory
    does not exist.
    """
    msg = re.escape("Skill 'nonexistent-skill' not found.")
    with pytest.raises(FileNotFoundError, match=msg):
        load_skill("nonexistent-skill")


def test_load_skill_output_when_valid_skill():
    """
    Test that load_skill returns a string containing the skill's SKILL.md
    content for a valid skill name.
    """
    result = load_skill("choosing-a-forecaster")
    assert isinstance(result, str)
    assert "Choosing a Forecaster" in result
    assert len(result) > 100


def test_load_skill_output_includes_references():
    """
    Test that load_skill appends reference files from the skill's
    references subdirectory when they exist.
    """
    result = load_skill("feature-engineering")
    assert "Reference:" in result


def test_load_skill_output_skill_md_alone():
    """
    Test that load_skill with the suffix '/SKILL.md' returns the SKILL.md
    of the skill without its references.
    """
    result = load_skill("feature-engineering/SKILL.md")

    assert "Reference:" not in result
    assert load_skill("feature-engineering").startswith(result)


def test_load_skill_output_whole_skill_has_every_reference():
    """
    Test that load_skill with the bare name of foundation-forecasting, as
    `ask(skills=[...])` passes it, returns the SKILL.md followed by every
    file of its references, in the order of their names.
    """
    references = sorted(
        (_SKILLS_DIR / "foundation-forecasting" / "references").iterdir()
    )

    result = load_skill("foundation-forecasting")

    assert len(references) > 2
    assert re.findall(r"^## Reference: (.+)$", result, flags=re.M) == [
        file.name for file in references
    ]
    for file in references:
        assert file.read_text(encoding="utf-8") in result


def test_load_skill_output_skill_md_with_named_references():
    """
    Test that load_skill with reference files named after the suffix
    '/SKILL.md' returns the SKILL.md followed by those files alone, in the
    order they are named.
    """
    references = _SKILLS_DIR / "foundation-forecasting" / "references"
    common = (references / "adapters-common.md").read_text(encoding="utf-8")
    chronos = (references / "adapter-chronos3.md").read_text(encoding="utf-8")

    result = load_skill(
        "foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos3.md"
    )

    assert result == (
        load_skill("foundation-forecasting/SKILL.md")
        + f"\n\n---\n\n## Reference: adapters-common.md\n\n{common}"
        + f"\n\n---\n\n## Reference: adapter-chronos3.md\n\n{chronos}"
    )
    assert "## Reference: adapter-moirai.md" not in result


@pytest.mark.parametrize(
    "skill_name, missing",
    [
        (
            "foundation-forecasting/SKILL.md+adapters-common.md+adapter-zzz.md",
            "['adapter-zzz.md']",
        ),
        ("foundation-forecasting/SKILL.md+../SKILL.md", "['../SKILL.md']"),
        ("foundation-forecasting/SKILL.md+", "['']"),
    ],
    ids=["file that does not exist", "file outside references", "empty name"],
)
def test_load_skill_output_every_reference_when_a_named_one_is_missing(
    skill_name, missing, caplog
):
    """
    Test that load_skill does not fail when a named reference is not a file
    of the `references/` directory of the skill (a file that does not
    exist, a path that leaves the directory or an empty name): it returns
    the whole skill and logs a warning that names the file.
    """
    load_skill.cache_clear()

    with caplog.at_level(logging.WARNING, logger="skforecast_ai.llm.skills"):
        result = load_skill(skill_name)

    assert result == load_skill("foundation-forecasting")
    assert len(caplog.records) == 1
    message = caplog.records[0].getMessage()
    assert message.startswith(
        f"Skill 'foundation-forecasting': reference file(s) {missing} not found in "
    )
    assert message.endswith("Loading every reference of the skill instead.")


def test_load_skill_FileNotFoundError_when_text_follows_the_skill_md_suffix():
    """
    Test that load_skill raises FileNotFoundError when the suffix
    '/SKILL.md' is followed by something other than '+' and reference
    files: the name is not one of a skill.
    """
    msg = re.escape("Skill 'feature-engineering/SKILL.mdx' not found.")
    with pytest.raises(FileNotFoundError, match=msg):
        load_skill("feature-engineering/SKILL.mdx")


def test_load_llms_reference_output():
    """
    Test that load_llms_reference returns the content of llms-base.txt
    containing skforecast API information.
    """
    result = load_llms_reference()
    assert isinstance(result, str)
    assert "Skforecast" in result or "skforecast" in result
    # Reference ships a skforecast version string (e.g. "0.23.0"); assert the
    # series prefix without pinning an exact patch that changes on every bump.
    assert "0.2" in result


def test_build_context_message_empty_when_no_args():
    """
    Test that build_context_message returns empty string when both
    arguments are None.
    """
    assert build_context_message() == ""


def test_build_context_message_includes_profile_fields():
    """
    Test that build_context_message includes key profile fields when a
    ForecastingProfile is provided.
    """
    from skforecast_ai.schemas import (
        DataProfile,
        ForecastingProfile,
    )

    dp = DataProfile(
        n_series=1,
        series_lengths={"y": 200},
        target="y",
        index_type="datetime",
        frequency="D",
        exog_columns=["temp"],
        warnings=[],
    )
    profile = ForecastingProfile(
        data_profile=dp,
        task_type="single_series",
        forecaster="ForecasterRecursive",
        forecaster_candidates=["ForecasterRecursive"],
        estimator="LGBMRegressor",
        estimator_candidates=["LGBMRegressor"],
        series_pacf=[],
        window_features=None,
        explanation="A single-series ML forecaster (ForecasterRecursive) is recommended. Estimator: LGBMRegressor.",
    )

    result = build_context_message(profile=profile)
    assert "200" in result
    assert "ForecasterRecursive" in result
    assert "LGBMRegressor" in result
    assert "temp" in result


def test_create_forecasting_agent_returns_agent():
    """
    Test that create_forecasting_agent returns a Pydantic AI Agent
    instance configured with output_type=str and no tools.
    """
    pydantic_ai = pytest.importorskip("pydantic_ai")
    from pydantic_ai.models.test import TestModel

    from skforecast_ai.llm.agent import create_forecasting_agent

    agent = create_forecasting_agent(model=TestModel())
    assert isinstance(agent, pydantic_ai.Agent)


def test_agent_returns_str():
    """
    Test that the agent produces a plain string response (output_type=str)
    when run with TestModel.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.models.test import TestModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent

    agent = create_forecasting_agent(model=TestModel())

    deps = AskDeps(
        profile=None,
        plan=None,
        skills=["choosing-a-forecaster"],
        include_reference=False,
    )
    result = agent.run_sync("What is skforecast?", deps=deps)
    assert isinstance(result.output, str)


def test_AskDeps_TypeError_when_skills_not_provided():
    """
    Test that `AskDeps` cannot be built without a skill list. Selection
    lives in `ask()`, which needs the resolved list to budget the prompt;
    letting the agent fall back to its own selection would give two
    places where the answer can change.
    """
    pytest.importorskip("pydantic_ai")

    from skforecast_ai.llm.agent import AskDeps

    with pytest.raises(TypeError):
        AskDeps(profile=None, plan=None)


def test_agent_loads_the_skills_carried_by_deps():
    """
    Test that the dynamic instructions load exactly the skills listed on
    `AskDeps`, with no re-selection based on the question.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(parts=[TextPart(content="ok")])

    agent = create_forecasting_agent(FunctionModel(respond))
    deps = AskDeps(
        profile = None,
        plan    = None,
        skills  = ["drift-detection"],
    )
    # The question mentions intervals, which the keyword router would map
    # to `prediction-intervals`. It must not be loaded.
    agent.run_sync("How do I build prediction intervals?", deps=deps)

    instructions = captured["instructions"]
    assert '<skill name="drift-detection">' in instructions
    assert '<skill name="prediction-intervals">' not in instructions


def test_agent_loads_the_skill_md_alone_of_a_trimmed_skill():
    """
    Test that a skill named with the suffix '/SKILL.md', as the budget
    trimming selects it, reaches the instructions without its references.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(parts=[TextPart(content="ok")])

    agent = create_forecasting_agent(FunctionModel(respond))
    deps = AskDeps(
        profile = None,
        plan    = None,
        skills  = ["hyperparameter-optimization/SKILL.md"],
    )
    agent.run_sync("How do I tune context_length?", deps=deps)

    instructions = captured["instructions"]
    assert '<skill name="hyperparameter-optimization/SKILL.md">' in instructions
    assert load_skill("hyperparameter-optimization/SKILL.md") in instructions
    assert "## Reference: search-parameters.md" not in instructions


def test_agent_loads_the_named_references_of_a_skill():
    """
    Test that a skill named with reference files after '/SKILL.md', as the
    selection sends foundation-forecasting, reaches the instructions with
    those references and without the others of the skill.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(parts=[TextPart(content="ok")])

    skill = "foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos3.md"
    agent = create_forecasting_agent(FunctionModel(respond))
    deps = AskDeps(profile=None, plan=None, skills=[skill])
    agent.run_sync("Can Chronos-3 use covariates?", deps=deps)

    instructions = captured["instructions"]
    assert f'<skill name="{skill}">' in instructions
    assert load_skill(skill) in instructions
    assert re.findall(r"^## Reference: (.+)$", instructions, flags=re.M) == [
        "adapters-common.md",
        "adapter-chronos3.md",
    ]


def test_agent_wraps_the_skills_in_a_tagged_documentation_block():
    """
    Test that skills are delimited and introduced by the provenance
    preamble.

    Skills are generic library documentation whose snippets carry example
    values such as `initial_train_size=365`. Injected untagged, they sit
    next to the user's validated context with nothing marking which is
    which, and the role prompt forbids reporting values it does not
    supply.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent
    from skforecast_ai.llm.skills import skforecast_docs_version

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(parts=[TextPart(content="ok")])

    agent = create_forecasting_agent(FunctionModel(respond))
    deps = AskDeps(
        profile           = None,
        plan              = None,
        skills            = ["drift-detection", "backtesting-configuration"],
        include_reference = True,
    )
    agent.run_sync("How do I detect drift?", deps=deps)

    # The role prompt mentions the tag inline, backtick-quoted, so match
    # the delimiter as it is actually emitted: alone on its own line.
    instructions = captured["instructions"]
    assert instructions.count("<skforecast_documentation>\n") == 1
    assert instructions.count("\n</skforecast_documentation>") == 1
    assert instructions.count("<skill name=") == 2
    assert instructions.count("</skill>") == 2
    assert "<api_reference>" in instructions
    assert f"skforecast {skforecast_docs_version()}" in instructions

    # The block must close before the role prompt's grounding rules stop
    # applying to whatever follows.
    assert instructions.index("</skill>") < instructions.index(
        "</skforecast_documentation>"
    )


def test_agent_omits_the_documentation_block_when_no_skills():
    """
    Test that no empty documentation block is emitted when the caller
    passes `skills=[]` to keep the prompt small.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import AskDeps, create_forecasting_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(parts=[TextPart(content="ok")])

    agent = create_forecasting_agent(FunctionModel(respond))
    deps = AskDeps(profile=None, plan=None, skills=[])
    agent.run_sync("What is skforecast?", deps=deps)

    assert "<skforecast_documentation>\n" not in captured["instructions"]


def test_agent_has_no_tools():
    """
    Test that the forecasting agent has no tools registered.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.models.test import TestModel

    from skforecast_ai.llm.agent import create_forecasting_agent

    agent = create_forecasting_agent(model=TestModel())

    tool_names = set(agent._function_toolset.tools.keys())
    assert len(tool_names) == 0


def test_plan_refinement_agent_injects_max_allowed_budget():
    """
    Test that the plan refinement agent's dynamic instructions surface the
    concrete data-budget hard limit derived from span_index_length, so the
    LLM does not have to compute it from the vague 0.33 rule.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai import ForecastingAssistant
    from skforecast_ai.llm.agent import PlanRefinementDeps, create_plan_refinement_agent

    from tests.fixtures_assistant import df_single

    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        tool_name = info.output_tools[0].name
        return ModelResponse(
            parts=[ToolCallPart(
                tool_name=tool_name,
                args={"lags": [1, 2], "window_features": None, "reasoning": "ok"},
            )]
        )

    agent = create_plan_refinement_agent(FunctionModel(respond))
    deps = PlanRefinementDeps(profile=profile, plan=plan, prompt="weekly seasonality")
    agent.run_sync("weekly seasonality", deps=deps)

    # 100 observations -> budget is int(100 * 0.33) = 33.
    assert "Max allowed lag / window size (hard limit): 33" in captured["instructions"]


def test_cv_agent_injects_dataset_context():
    """
    Test that the CV agent's dynamic instructions reach the model. The
    builder used to assemble the context and never return it, so the agent
    ran with no observation count, no frequency, no minimum training size,
    and no backtesting skill, leaving its own rules unenforceable.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import CVDeps, create_cv_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        tool_name = info.output_tools[0].name
        return ModelResponse(
            parts=[ToolCallPart(
                tool_name=tool_name,
                args={
                    "initial_train_size": 60,
                    "reasoning": "Leaves room for several folds.",
                },
            )]
        )

    agent = create_cv_agent(FunctionModel(respond))
    deps = CVDeps(
        n_observations = 100,
        frequency      = "D",
        steps          = 10,
        task_type      = "single_series",
        lags           = [1, 2, 3, 24],
        start_date     = "2023-01-01",
        end_date       = "2023-04-10",
    )
    agent.run_sync("Retrain weekly.", deps=deps)

    instructions = captured["instructions"]
    assert "- Total observations: 100" in instructions
    assert "- Frequency: D" in instructions
    # The date range grounds a date-based initial_train_size.
    assert (
        "- Date range: 2023-01-01 to 2023-04-10 (a date initial_train_size "
        "must fall strictly inside it)"
    ) in instructions
    assert "- Forecast horizon (steps): 10" in instructions
    assert "- Task type: single_series" in instructions
    # max_lag is 24, so the minimum viable training size is 2 * 24.
    assert "- Minimum viable initial_train_size: 48" in instructions
    # 100 - 2 * 10 observations still leave room for two folds.
    assert "Maximum initial_train_size for" in instructions
    assert "80" in instructions
    # The backtesting-configuration skill is appended as a reference.
    assert "## Reference" in instructions


def test_cv_agent_context_states_the_minimum_computed_for_the_plan():
    """
    Test that the CV agent's instructions state the minimum initial
    training size computed for the plan when it is given, instead of the
    estimate from the lags: the window of a plan also counts its window
    features and its differentiation order, which the lags do not show.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import CVDeps, create_cv_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        return ModelResponse(
            parts=[ToolCallPart(
                tool_name=info.output_tools[0].name,
                args={"initial_train_size": 60, "reasoning": "Enough history."},
            )]
        )

    agent = create_cv_agent(FunctionModel(respond))
    deps = CVDeps(
        n_observations = 100,
        frequency      = "D",
        steps          = 10,
        task_type      = "single_series",
        lags           = [1, 2, 3, 7],
        min_train_size = 31,
    )
    agent.run_sync("Retrain weekly.", deps=deps)

    instructions = captured["instructions"]
    assert "- Lags: [1, 2, 3, 7] (max_lag=7)" in instructions
    assert "- Minimum viable initial_train_size: 31" in instructions
    assert "- Minimum viable initial_train_size: 14" not in instructions
    assert 'at least the "Minimum viable initial_train_size"' in instructions
    assert "takes precedence over" in instructions


def test_cv_agent_context_states_integer_only_when_no_date_range():
    """
    Test that, without a date range, the CV agent's instructions rule out
    a date-based initial_train_size explicitly, matching the check
    `count_cv_folds` applies to datasets without a datetime frequency.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import ModelResponse, ToolCallPart
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai.llm.agent import CVDeps, create_cv_agent

    captured = {}

    def respond(messages, info):
        captured["instructions"] = info.instructions
        tool_name = info.output_tools[0].name
        return ModelResponse(
            parts=[ToolCallPart(
                tool_name=tool_name,
                args={"initial_train_size": 60, "reasoning": "Integer size."},
            )]
        )

    agent = create_cv_agent(FunctionModel(respond))
    deps = CVDeps(
        n_observations = 100,
        frequency      = None,
        steps          = 10,
        task_type      = "single_series",
    )
    agent.run_sync("Retrain weekly.", deps=deps)

    instructions = captured["instructions"]
    assert "- Frequency: unknown" in instructions
    assert (
        "- Index: no datetime frequency; initial_train_size must be an integer"
    ) in instructions
    assert "- Date range:" not in instructions


def test_plan_refinement_agent_reasks_model_when_lags_invalid():
    """
    Test that an invalid lags suggestion fails PlanOverrides validation and
    pydantic-ai re-asks the model with the concrete error, so the retry
    happens before the refinement loop sees the output. Pins the contract
    the schema constraints rely on.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import (
        ModelResponse,
        RetryPromptPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai import ForecastingAssistant
    from skforecast_ai.llm.agent import PlanRefinementDeps, create_plan_refinement_agent

    from tests.fixtures_assistant import df_single

    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    calls = []

    def respond(messages, info):
        calls.append(messages)
        tool_name = info.output_tools[0].name
        if len(calls) == 1:
            args = {"lags": [0, 7], "window_features": None, "reasoning": "bad"}
        else:
            args = {"lags": [1, 7], "window_features": None, "reasoning": "ok"}
        return ModelResponse(parts=[ToolCallPart(tool_name=tool_name, args=args)])

    agent = create_plan_refinement_agent(FunctionModel(respond))
    deps = PlanRefinementDeps(profile=profile, plan=plan, prompt="weekly seasonality")
    result = agent.run_sync("weekly seasonality", deps=deps)

    assert result.output.lags == [1, 7]
    assert len(calls) == 2
    # The error goes back in the last request: as a `RetryPromptPart` in
    # pydantic-ai 2.20, as a `ToolReturnPart` of the output tool with `loc`
    # as a list in 2.62. `pydantic-ai>=2,<3` installs either.
    feedback = calls[1][-1].parts
    assert len(feedback) == 1
    assert isinstance(feedback[0], (RetryPromptPart, ToolReturnPart))
    errors = [{**error, "loc": tuple(error["loc"])} for error in feedback[0].content]
    assert errors == [
        {
            "type": "value_error",
            "loc": ("lags",),
            "msg": "Value error, `lags` must be positive integers (>= 1), got [0, 7].",
            "input": [0, 7],
        }
    ]


def test_plan_refinement_agent_reasks_model_when_window_feature_has_unknown_key():
    """
    Test that a window feature with a key the schema does not define (a
    `min_periods` the model makes up) fails PlanOverrides validation instead
    of being dropped without saying so, and pydantic-ai re-asks the model
    with the error, as for invalid lags.
    """
    pytest.importorskip("pydantic_ai")
    from pydantic_ai.messages import (
        ModelResponse,
        RetryPromptPart,
        ToolCallPart,
        ToolReturnPart,
    )
    from pydantic_ai.models.function import FunctionModel

    from skforecast_ai import ForecastingAssistant
    from skforecast_ai.llm.agent import PlanRefinementDeps, create_plan_refinement_agent

    from tests.fixtures_assistant import df_single

    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    calls = []

    def respond(messages, info):
        calls.append(messages)
        tool_name = info.output_tools[0].name
        window_feature = {"stats": ["mean"], "window_size": 7}
        if len(calls) == 1:
            window_feature["min_periods"] = 3
        args = {"lags": [1, 7], "window_features": [window_feature], "reasoning": "ok"}
        return ModelResponse(parts=[ToolCallPart(tool_name=tool_name, args=args)])

    agent = create_plan_refinement_agent(FunctionModel(respond))
    deps = PlanRefinementDeps(profile=profile, plan=plan, prompt="weekly seasonality")
    result = agent.run_sync("weekly seasonality", deps=deps)

    assert [
        window_feature.model_dump() for window_feature in result.output.window_features
    ] == [{"stats": ["mean"], "window_size": 7}]
    assert len(calls) == 2
    # As a `RetryPromptPart` in pydantic-ai 2.20, as a `ToolReturnPart` of the
    # output tool with `loc` as a list in 2.62.
    feedback = calls[1][-1].parts
    assert len(feedback) == 1
    assert isinstance(feedback[0], (RetryPromptPart, ToolReturnPart))
    errors = [{**error, "loc": tuple(error["loc"])} for error in feedback[0].content]
    assert errors == [
        {
            "type": "extra_forbidden",
            "loc": ("window_features", 0, "min_periods"),
            "msg": "Extra inputs are not permitted",
            "input": 3,
        }
    ]
