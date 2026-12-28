"""LLM provider abstraction for skforecast-ai."""

import importlib
from typing import TYPE_CHECKING

from .provider import (
    PROVIDER_ENV_VARS,
    build_ollama_settings,
    create_model,
    ensure_ollama_reachable,
    parse_model_string,
)
from .skills import (
    ALL_SKILLS,
    compute_skill_token_budget,
    estimate_context_tokens,
    estimate_prompt_tokens,
    load_llms_reference,
    load_skill,
    select_skills,
)

# These two modules load pandas and skforecast, so their names are imported on
# first access (PEP 562): the MCP server imports `skills` before it answers its
# client, which must not wait for them. The imports below are only read by type
# checkers and editors.
if TYPE_CHECKING:
    from .context import (
        build_comparison_context,
        build_context_message,
        join_sections,
        render_comparison_overview_section,
        render_cv_section,
        render_dataset_section,
        render_deterministic_summary_section,
        render_failures_section,
        render_leaderboard_section,
        render_metrics_section,
        render_plan_section,
        render_predictions_section,
        render_profile_decision_section,
        render_script_section,
        render_winning_candidate_section,
    )
    from .diagnostics import check_llm_config

_LAZY_SUBMODULES = frozenset({"context", "diagnostics"})
_LAZY_NAMES = {
    "check_llm_config": ".diagnostics",
    "build_comparison_context": ".context",
    "build_context_message": ".context",
    "join_sections": ".context",
    "render_comparison_overview_section": ".context",
    "render_cv_section": ".context",
    "render_dataset_section": ".context",
    "render_deterministic_summary_section": ".context",
    "render_failures_section": ".context",
    "render_leaderboard_section": ".context",
    "render_metrics_section": ".context",
    "render_plan_section": ".context",
    "render_predictions_section": ".context",
    "render_profile_decision_section": ".context",
    "render_script_section": ".context",
    "render_winning_candidate_section": ".context",
}

__all__ = [
    "ALL_SKILLS",
    "PROVIDER_ENV_VARS",
    "build_comparison_context",
    "build_context_message",
    "build_ollama_settings",
    "check_llm_config",
    "compute_skill_token_budget",
    "create_model",
    "ensure_ollama_reachable",
    "estimate_context_tokens",
    "estimate_prompt_tokens",
    "join_sections",
    "load_llms_reference",
    "load_skill",
    "parse_model_string",
    "render_comparison_overview_section",
    "render_cv_section",
    "render_dataset_section",
    "render_deterministic_summary_section",
    "render_failures_section",
    "render_leaderboard_section",
    "render_metrics_section",
    "render_plan_section",
    "render_predictions_section",
    "render_profile_decision_section",
    "render_script_section",
    "render_winning_candidate_section",
    "select_skills",
]


def _lazy_import_agent():
    """Lazy import to avoid requiring pydantic-ai for Tier 0 mode."""
    from .agent import AskDeps, create_forecasting_agent

    return create_forecasting_agent, AskDeps


def _lazy_import_plan_refinement_agent():
    """Lazy import for plan refinement agent."""
    from .agent import PlanRefinementDeps, create_plan_refinement_agent

    return create_plan_refinement_agent, PlanRefinementDeps


def __getattr__(name):
    if name in _LAZY_SUBMODULES:
        # Importing a submodule also sets it as an attribute of the package.
        return importlib.import_module(f".{name}", __name__)
    if name in _LAZY_NAMES:
        value = getattr(importlib.import_module(_LAZY_NAMES[name], __name__), name)
        globals()[name] = value
        return value
    if name in ("create_forecasting_agent", "AskDeps"):
        create_forecasting_agent, AskDeps = _lazy_import_agent()
        if name == "create_forecasting_agent":
            return create_forecasting_agent
        return AskDeps
    if name in ("create_plan_refinement_agent", "PlanRefinementDeps"):
        create_plan_refinement_agent, PlanRefinementDeps = _lazy_import_plan_refinement_agent()
        if name == "create_plan_refinement_agent":
            return create_plan_refinement_agent
        return PlanRefinementDeps
    raise AttributeError(f"module 'skforecast_ai.llm' has no attribute {name!r}")
