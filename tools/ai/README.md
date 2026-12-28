# AI tools

Scripts that maintain what skforecast-ai sends to the LLM. Run them from the
repository root.

## Assets synced from skforecast

The skills (`skforecast_ai/skills/`) and the base reference
(`skforecast_ai/resources/llms-base.txt`) are copied from the skforecast
repository and never edited here. The Claude Code plugin has a copy of the
skills in `plugin/skills/`, next to its own, that
`tests/test_plugin_distribution.py` compares with the original.

| Path | Purpose |
|:-----|:--------|
| `sync_skforecast_assets.py` | Downloads the skills and `llms-base.txt` from a skforecast branch or tag, then rewrites the copy of the skills in `plugin/skills/` and the token estimates in `skforecast_ai/llm/skills.py`. `--check` compares them without writing, the copy included; `--plugin-copy` rewrites only that copy, without network; `--inventory` prints the local skill table; `--archive FILE` reads a tar archive of skforecast instead of downloading it, where `github.com` cannot be reached (a cloud session): `git archive --format=tar.gz --prefix=skforecast/ <branch> -o FILE` in a clone of skforecast makes one. |
| `measure_skill_tokens.py` | Estimates the tokens of each skill and of `llms-base.txt`. `--update` rewrites the constants in `skforecast_ai/llm/skills.py` (the sync already does it); `--check` and `--report` are used by CI. |

The workflow `.github/workflows/ai-context-check.yml` runs both in `--check`
mode.

## Context built by the `llm` module

| Path | Purpose |
|:-----|:--------|
| `update_golden_contexts.py` | Regenerates the golden LLM contexts in `tests/tests_llm/golden/`. Run it only after an intentional change, and review the diff. |
| `check_ask_context.py` | Sends what `ForecastingAssistant.ask()` builds to a real model and writes a Markdown report. `--dry-run` prints the contexts without calling the LLM. |
| `measure_skill_selection.py` | Counts, for each ceiling of skill tokens (`--ceilings`, by default 25,000 and 28,000), how many selections of a fixed matrix of questions and task types lose a skill or part of one against the selection without a ceiling, budgeted as `ask()` does. It is the measure to repeat before changing `MAX_SKILL_TOKENS` or after a sync that grows the skills; `--details` lists the selections. Nothing is written and no LLM is called. |
| [`ask_context_reports/`](ask_context_reports/) | One reviewed `check_ask_context.py` report per dataset, of the last release and of the one in development. See its README. |
