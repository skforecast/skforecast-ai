#!/usr/bin/env python3
"""
Measure what `select_skills` sends under a ceiling of skill tokens.

Runs a fixed matrix of questions and combinations of task types, budgeted
as `ForecastingAssistant.ask()` budgets them, once per ceiling
(`MAX_SKILL_TOKENS`), and counts the selections that lose something against
the selection without a ceiling or a window: a skill dropped, a skill sent
as its SKILL.md alone, or `foundation-forecasting` without a reference file
of a model of the question. Nothing is written and no LLM is called.

It is the measure to repeat when a sync of the skforecast assets grows the
skills, or before changing `MAX_SKILL_TOKENS` (decision D45 of the roadmap).

Usage
-----
    python tools/ai/measure_skill_selection.py
    python tools/ai/measure_skill_selection.py --ceilings 20000 22000 25000
    python tools/ai/measure_skill_selection.py --plan-model ContinuousIntelligence/ci-proto
    python tools/ai/measure_skill_selection.py --context-tokens 2500 --details
"""

from __future__ import annotations

import argparse
import inspect

from skforecast_ai._constants import OLLAMA_MAX_CONTEXT_TOKENS
from skforecast_ai.llm import skills as skills_module
from skforecast_ai.llm.skills import (
    compute_skill_token_budget,
    estimate_prompt_tokens,
    select_skills,
)

# Weighted towards foundation models on purpose: they are the questions the
# ceiling has cut since the skill grew, so the means are not those of a
# typical use.
QUESTIONS = [
    "Why was this model chosen?",
    "How do I backtest this model?",
    "Which metric should I use to evaluate it?",
    "I get a ValueError when I predict, how do I debug it?",
    "How do I tune context_length with a bayesian search?",
    "How do I get prediction intervals?",
    "Which lags should I use?",
    "Should I use a foundation model for this data?",
    "Chronos or TimesFM: which one fits my data better?",
    "Can Chronos-2 use my exogenous variables?",
    "What is the license of TimesFM 3.0?",
    "How does TabPFN-TS handle missing values?",
    "Is Timestral better than ci-proto for long series?",
    "How do I backtest Moirai and which metric should I report?",
    "Is zero-shot forecasting good for a cold-start series?",
    "How does this compare with a seasonal naive baseline?",
    "Would ARIMA be better than this model?",
    "How do I tune the hyperparameters, select features, pick the metric and "
    "backtest with intervals?",
    "What are the parameters of TiRex and how do I deploy it in production?",
]

# Task types as `ask()` collects them: those of the profile, then those of
# the plan. A combination with `'foundation'` is a foundation plan, whose
# model ID goes to `select_skills` too.
TASK_TYPES: list[list[str]] = [
    [],
    ["single_series"],
    ["multi_series"],
    ["foundation"],
    ["single_series", "foundation"],
    ["multi_series", "foundation"],
    ["single_series", "statistical"],
]

FOUNDATION_SKILL = "foundation-forecasting"
NO_LIMIT = 10**9

# The script also runs against a checkout older than the form with one
# reference file per adapter, to measure the selections before it.
_HAS_FOUNDATION_MODEL = (
    "foundation_model" in inspect.signature(select_skills).parameters
)


def _select(
    task_types: list[str],
    question: str,
    token_budget: int,
    plan_model: str,
) -> list[str]:
    """Selection of one cell of the matrix, as `ask()` would ask for it."""
    kwargs = {}
    if _HAS_FOUNDATION_MODEL and "foundation" in task_types:
        kwargs["foundation_model"] = plan_model
    return select_skills(
        task_type    = task_types,
        question     = question,
        token_budget = token_budget,
        **kwargs,
    )


def _losses(ideal: list[str], selected: list[str]) -> dict[str, bool]:
    """What `selected` lacks of `ideal`, the selection with no limit."""
    by_name = {s.partition("/")[0]: s for s in selected}
    dropped = False
    skill_md_alone = False
    foundation_references = False
    for skill in ideal:
        name = skill.partition("/")[0]
        if name not in by_name:
            dropped = True
        elif by_name[name] != skill:
            if name == FOUNDATION_SKILL:
                foundation_references = True
            else:
                skill_md_alone = True
    return {
        "any": dropped or skill_md_alone or foundation_references,
        "dropped": dropped,
        "skill_md_alone": skill_md_alone,
        "foundation_references": foundation_references,
    }


def measure(
    ceiling: int,
    context_tokens: int,
    plan_model: str,
) -> list[dict]:
    """Rows of the matrix for one ceiling."""
    budget = compute_skill_token_budget(
        max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
        context_tokens     = context_tokens,
    )
    rows = []
    for task_types in TASK_TYPES:
        for question in QUESTIONS:
            skills_module.MAX_SKILL_TOKENS = NO_LIMIT
            ideal = _select(task_types, question, NO_LIMIT, plan_model)
            skills_module.MAX_SKILL_TOKENS = ceiling
            selected = _select(task_types, question, budget, plan_model)
            rows.append(
                {
                    "task_types": task_types,
                    "question": question,
                    "ideal": ideal,
                    "selected": selected,
                    "tokens": estimate_prompt_tokens(selected)
                    - estimate_prompt_tokens([]),
                    **_losses(ideal, selected),
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--ceilings",
        type=int,
        nargs="+",
        default=[20_000, 25_000],
        help="Values of MAX_SKILL_TOKENS to measure (default: 20000 25000).",
    )
    parser.add_argument(
        "--context-tokens",
        type=int,
        default=2_500,
        help="Tokens of the user message with its context (default: 2500).",
    )
    parser.add_argument(
        "--plan-model",
        default="autogluon/chronos-2-small",
        help="Model ID of the foundation plans (default: Chronos-2 small).",
    )
    parser.add_argument(
        "--details",
        action="store_true",
        help="List the selections that lose something under each ceiling.",
    )
    args = parser.parse_args()

    original = skills_module.MAX_SKILL_TOKENS
    try:
        results = {
            ceiling: measure(ceiling, args.context_tokens, args.plan_model)
            for ceiling in args.ceilings
        }
    finally:
        skills_module.MAX_SKILL_TOKENS = original

    total = len(QUESTIONS) * len(TASK_TYPES)
    print(
        f"{len(QUESTIONS)} questions x {len(TASK_TYPES)} combinations of task "
        f"types = {total} selections, context of {args.context_tokens} "
        f"tokens, foundation plans of {args.plan_model}.\n"
    )
    print(
        "| Ceiling | Lose something | Drop a skill | Foundation without a "
        "reference of the question | Other skill as its SKILL.md | "
        "Mean tokens of skills | Maximum |"
    )
    print("|:--|:-:|:-:|:-:|:-:|:-:|:-:|")
    for ceiling, rows in results.items():
        tokens = [row["tokens"] for row in rows]
        print(
            f"| {ceiling:,} "
            f"| {sum(row['any'] for row in rows)} "
            f"| {sum(row['dropped'] for row in rows)} "
            f"| {sum(row['foundation_references'] for row in rows)} "
            f"| {sum(row['skill_md_alone'] for row in rows)} "
            f"| {round(sum(tokens) / len(tokens)):,} "
            f"| {max(tokens):,} |"
        )

    if args.details:
        for ceiling, rows in results.items():
            print(f"\nCeiling {ceiling:,}: selections that lose something")
            for row in rows:
                if row["any"]:
                    print(f"- {row['task_types'] or '(no context)'}: {row['question']}")
                    print(f"    no limit: {row['ideal']}")
                    print(f"    sent:     {row['selected']} ({row['tokens']:,} tokens)")


if __name__ == "__main__":
    main()
