# Unit test prompts skforecast_ai.llm

import re

import pytest

from skforecast_ai._constants import MAX_STATIC_PROMPT_TOKENS
from skforecast_ai.llm.prompts import (
    _CV_ROLE_PROMPT,
    _DOCUMENTATION_PREAMBLE,
    _PLAN_REFINEMENT_ROLE_PROMPT,
    _STATIC_ROLE_PROMPT,
)
from skforecast_ai.llm.skills import _STATIC_PROMPT_TOKEN_ESTIMATE

ALL_ROLE_PROMPTS = [
    ("static", _STATIC_ROLE_PROMPT),
    ("cv", _CV_ROLE_PROMPT),
    ("plan_refinement", _PLAN_REFINEMENT_ROLE_PROMPT),
]


# ---------------------------------------------------------------------------
# Structure shared by every role prompt
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name, prompt",
    ALL_ROLE_PROMPTS,
    ids=lambda dt: f"role prompt: {dt}"
)
def test_role_prompt_structure(name, prompt):
    """
    Test that every role prompt is a non-empty string carrying a numbered
    rules block, so the agents always receive an explicit contract.
    """
    assert isinstance(prompt, str)
    assert prompt.strip()
    assert "## Rules" in prompt

    numbers = [int(n) for n in re.findall(r"^(\d+)\. ", prompt, re.M)]
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.mark.parametrize(
    "directive",
    [
        # Grounding: values must come from the context, never from arithmetic.
        "use only values that appear verbatim inside `<forecast_context>`",
        "Never introduce a number from your own knowledge.",
        # Facts about the library come from the documentation and say so:
        # without this the model declines the defaults of a table it was sent.
        "may be quoted as written, saying that it comes from the documentation",
        "the values of its code snippets are not such facts",
        "Do NOT compute new numbers",
        "say it is not available",
        "Do not describe trends or progressions from a partial sample",
        # Attribution: no feature importances or ranking rationale are sent.
        "Feature importances are never provided",
        "ranking their contribution is not",
        "A leaderboard reports what, not why",
        "Never state a causal relationship",
        # Metric interpretation: one phrasing, no derived restatements.
        "Do not restate a metric in a second, derived form",
        # Scope of advice: report decisions, advise only when asked.
        "never second-guess or re-derive them",
        "must not contain invented numeric thresholds",
        "Never present a suggestion as a decision that has already been made",
        "`assistant.compare()` to choose between models",
        # Output contract.
        "Open with a direct answer to the question",
        "Cover only what was asked",
        "Do NOT use markdown tables or horizontal rules",
        "Do not use en dashes or em dashes",
    ],
    ids=lambda dt: f"directive: {dt[:45]}"
)
def test_static_role_prompt_contains_directive(directive):
    """
    Test that each grounding, attribution, metric, advice, and output
    directive is present in the static role prompt. These rules are the
    contract that keeps explanations tied to deterministic output.
    """
    assert directive in _STATIC_ROLE_PROMPT


def test_static_role_prompt_documents_context_tags():
    """
    Test that the static role prompt names the tags the context block
    emits, so the model knows which content is authoritative.
    """
    for tag in ["<forecast_context>", "<dataset>", "<forecast_plan>", "<script>",
                "<backtesting_strategy>", "<deterministic_summary>",
                "<evaluation_metrics>", "<predictions>", "<leaderboard>",
                "<question>"]:
        assert tag in _STATIC_ROLE_PROMPT


@pytest.mark.parametrize(
    "superseded",
    [
        "You NEVER make forecasting decisions",
        "interpret them relative to baselines",
        "Structure explanations with clear headings for distinct aspects",
        "Be concise and focus on practical guidance",
        "Never introduce a number from your own knowledge or from the "
        "reference material",
    ],
    ids=lambda dt: f"superseded: {dt[:45]}"
)
def test_static_role_prompt_omits_superseded_wording(superseded):
    """
    Test that the superseded rules are gone. The old wording either
    invited derived arithmetic or conflicted with the questions users
    actually ask, so a revert must fail loudly.
    """
    assert superseded not in _STATIC_ROLE_PROMPT


# ---------------------------------------------------------------------------
# Token budget
# ---------------------------------------------------------------------------

def test_static_prompt_token_estimate_is_derived_from_the_prompt():
    """
    Test that the estimate used to size the Ollama context window is
    computed from the prompts rather than hardcoded, so it cannot drift
    from the text it describes when that text is edited. Both the role
    prompt and the documentation preamble are paid on every call.
    """
    assert _STATIC_PROMPT_TOKEN_ESTIMATE == (
        len(_STATIC_ROLE_PROMPT) + len(_DOCUMENTATION_PREAMBLE)
    ) // 4


def test_static_role_prompt_within_ceiling():
    """
    Test that the static role prompt stays under its ceiling. It is paid
    on every call and cannot be trimmed at selection time, so growth here
    comes straight out of the budget available for skills.
    """
    assert _STATIC_PROMPT_TOKEN_ESTIMATE <= MAX_STATIC_PROMPT_TOKENS


@pytest.mark.parametrize(
    "prompt, fragment",
    [
        (_CV_ROLE_PROMPT, "When the user gives the end of the initial training as a date"),
        (_CV_ROLE_PROMPT, "not as a number of observations you count"),
        (_CV_ROLE_PROMPT, "the last date of the initial training, which is included"),
        (_CV_ROLE_PROMPT, "Otherwise give it as an integer number of observations"),
        (_CV_ROLE_PROMPT, "ISO format"),
        (_CV_ROLE_PROMPT, "strictly inside that range"),
        (_PLAN_REFINEMENT_ROLE_PROMPT, "`lags` are positive integers (>= 1) with no duplicates"),
        (_PLAN_REFINEMENT_ROLE_PROMPT, "non-empty list"),
        (_PLAN_REFINEMENT_ROLE_PROMPT, "Every `window_size` is an integer >= 1"),
    ],
    ids=lambda value: value if len(value) < 60 else "prompt",
)
def test_structured_output_prompts_state_input_constraints(prompt, fragment):
    """
    Test that the CV and plan refinement prompts state the constraints the
    output schemas and validators enforce (integer or ISO date inside the
    range for initial_train_size; positive, unique, non-empty lags and
    positive window sizes), so the model is told the rules before being
    corrected by a validation retry. A cutoff the user gives as a date is
    asked as that date, the last one of the training and included, since a
    miscounted integer would pass every check.
    """
    assert fragment in prompt
