################################################################################
#                               llm: skills                                    #
#                                                                              #
# Skill inventory, loading, selection, and token budgeting.                    #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import logging
import re
from functools import lru_cache
from pathlib import Path
from .._constants import (
    MAX_SKILL_TOKENS,
    RESERVED_RESPONSE_TOKENS,
)
from .prompts import _DOCUMENTATION_PREAMBLE, _STATIC_ROLE_PROMPT

# skforecast loads pandas and scikit-learn, so the functions that need it
# import it themselves: the MCP server imports this module before it answers
# its client, and `get_skill` reads the skills without it.

logger = logging.getLogger(__name__)

_PACKAGE_DIR = Path(__file__).resolve().parent.parent
_SKILLS_DIR = _PACKAGE_DIR / "skills"
_RESOURCES_DIR = _PACKAGE_DIR / "resources"

# Mirrors the canonical `SKILL_ORDER` published upstream by skforecast: the
# order is the routing priority, so budget trimming drops the least
# foundational skills first.
ALL_SKILLS = [
    "choosing-a-forecaster",
    "autocorrelation-and-lag-selection",
    "feature-engineering",
    "forecasting-single-series",
    "forecasting-multiple-series",
    "foundation-forecasting",
    "baseline-forecasting",
    "metric-selection",
    "backtesting-configuration",
    "hyperparameter-optimization",
    "feature-selection",
    "prediction-intervals",
    "statistical-models",
    "deep-learning-forecasting",
    "drift-detection",
    "troubleshooting-common-errors",
    "complete-api-reference",
]

_SKILL_PRIORITY: dict[str, int] = {
    name: position for position, name in enumerate(ALL_SKILLS)
}

_TASK_TYPE_SKILLS: dict[str | None, list[str]] = {
    "single_series": ["choosing-a-forecaster", "forecasting-single-series"],
    "multi_series": ["choosing-a-forecaster", "forecasting-multiple-series"],
    "multivariate": ["choosing-a-forecaster", "forecasting-multiple-series"],
    "statistical": ["statistical-models"],
    "foundation": ["foundation-forecasting"],
    "baseline": ["baseline-forecasting"],
    None: ["choosing-a-forecaster"],
}

_KEYWORD_SKILLS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"interval|confidence|quantile|conformal|bootstrap|uncertainty|predict_interval|predict_quantiles|prediction.band", re.I), "prediction-intervals"),
    (re.compile(r"backtest|cross.valid|TimeSeriesFold|initial_train_size|\bfold\b|refit|walk.forward|out.of.sample|\bgap\b|evaluat", re.I), "backtesting-configuration"),
    (re.compile(r"hyperparameter|search.space|bayesian|optuna|grid.search|random.search|\btuning\b|\btune\b|n_trials|optimiz", re.I), "hyperparameter-optimization"),
    (re.compile(r"\blags?\b|autocorrelation|partial.autocorr|\bacf\b|\bpacf\b|correlogram|lag.selection", re.I), "autocorrelation-and-lag-selection"),
    (re.compile(r"feature.*(engineer|roll|window)|rolling.feature|RollingFeatures|window.feature|datetime.feature|calendar.feature|holiday|differentiat", re.I), "feature-engineering"),
    (re.compile(r"feature.selection|rfecv|select.feature|select_features|selectfrommodel|feature.importance", re.I), "feature-selection"),
    (re.compile(r"metric|\bmae\b|\bmse\b|\bmape\b|\brmse\b|smape|\bmase\b|rmsse|pinball|\bcrps\b|coverage|scoring|loss.function", re.I), "metric-selection"),
    (re.compile(r"\brnn\b|lstm|\bgru\b|deep.learn|keras|tensorflow|neural|ForecasterRnn", re.I), "deep-learning-forecasting"),
    # Every foundation model of skforecast by name, so a question about one
    # loads the skill whatever the plan is. The short names are bounded:
    # `T0` only in capitals or with its provider (`t0` is also a time
    # index), `nori` and `ci-proto` as whole words, and TimeH2O never as
    # `h2o` alone, which is the name of a dataset.
    (re.compile(r"chronos|timesfm|moirai|foundation|zero.shot|cold.start|tabicl|tabpfn|pre.?trained|ForecasterFoundation|tirex|\bts.?icl\b|timestral|time.?h2o|chakra|\bci.?proto\b|\bnori\b|theforecastingcompany|tfc.?t0|\bt0.alpha|(?-i:\bT0\b)", re.I), "foundation-forecasting"),
    (re.compile(r"arima|sarimax|\bets\b|\barar\b|\bstatistical\b|exponential.smoothing|seasonal.order|ForecasterStats", re.I), "statistical-models"),
    (re.compile(r"drift|monitor|deploy|production|distribution.shift|out.of.range|RangeDrift|PopulationDrift", re.I), "drift-detection"),
    (re.compile(r"\bbaselines?\b|\bnaive\b|seasonal.naive|\bbenchmark|equivalent.date|ForecasterEquivalentDate|grid_search_equivalent_date", re.I), "baseline-forecasting"),
    # Signature-shaped questions only: the skill is the most expensive one and
    # the workflow skills already carry idiomatic usage.
    (re.compile(r"\bapi\b|\bsignatures?\b|\bkwargs\b|\bparameters?\s+(of|for|does|to)\b|\barguments?\s+(of|for|does|to)\b|\bdefault\s+value", re.I), "complete-api-reference"),
    (re.compile(r"traceback|\bdebug\b|troubleshoot|exception|\bfails?\b|not.working|TypeError|ValueError|KeyError|IndexError|InvalidInputError|DataNotFoundError", re.I), "troubleshooting-common-errors"),
]

# When a skill in the key set is selected, the skills in the value set are
# removed. This prevents conflicting guidance (e.g., ForecasterFoundation
# handles multi-series natively, so loading the ForecasterRecursiveMultiSeries
# skill would be misleading).
_SKILL_OVERRIDES: dict[str, set[str]] = {
    "foundation-forecasting": {
        "autocorrelation-and-lag-selection",
        "forecasting-single-series",
        "forecasting-multiple-series",
        "feature-engineering",
        "feature-selection",
        "prediction-intervals",
    },
    "deep-learning-forecasting": {
        "forecasting-single-series",
        "forecasting-multiple-series",
        "feature-selection",
        "hyperparameter-optimization",
    },
    "statistical-models": {
        "forecasting-single-series",
        "forecasting-multiple-series",
        "feature-engineering",
        "feature-selection",
    },
    # ForecasterEquivalentDate fits a single series (`fit(y)` takes one
    # pandas Series) and `compare()` adds no baseline with several series,
    # so the baseline skill describes nothing the user can run on them. It
    # also kept the worst selection of several series (every keyword
    # pattern at once) above the smallest context window once the synced
    # skills and `llms-base.txt` grew (skforecast 0.27.0).
    "forecasting-multiple-series": {
        "baseline-forecasting",
    },
}

# Measured token estimates (chars / 4) for each skill (SKILL.md + references/).
_SKILL_TOKEN_ESTIMATES: dict[str, int] = {
    "autocorrelation-and-lag-selection": 2035,
    "backtesting-configuration": 3274,
    "baseline-forecasting": 2387,
    "choosing-a-forecaster": 4798,
    "complete-api-reference": 13319,
    "deep-learning-forecasting": 6301,
    "drift-detection": 1256,
    "feature-engineering": 11661,
    "feature-selection": 1768,
    "forecasting-multiple-series": 3670,
    "forecasting-single-series": 3314,
    "foundation-forecasting": 26089,
    "hyperparameter-optimization": 6942,
    "metric-selection": 6485,
    "prediction-intervals": 5187,
    "statistical-models": 4734,
    "troubleshooting-common-errors": 4275,
}

_REFERENCE_TOKEN_ESTIMATE = 15566  # llms-base.txt measured size

# A skill named with this suffix (`'hyperparameter-optimization/SKILL.md'`)
# is loaded without its `references/`. The budget trimming sends it this
# way when the whole skill does not fit: its instructions are worth more
# than dropping the skill the question asked for, which happened once the
# syncs of skforecast 0.27.0 grew the skills.
SKILL_MD_ONLY_SUFFIX = "/SKILL.md"

# The suffix can go on to name the reference files that are loaded after the
# SKILL.md, in that order
# (`'foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos3.md'`).
# The name is the list of files sent, so the logs and `AskResult.skills` say
# what the model read without a table at hand.
SKILL_REFERENCE_SEPARATOR = "+"

# `foundation-forecasting` is the only skill whose references follow a naming
# contract (skforecast, `tools/ai/README.md`, "Foundation adapter
# references"): one `adapter-<name>.md` per adapter, `<name>` being the name
# of the adapter class without `Adapter` and in lowercase, self-sufficient
# next to `adapters-common.md`. So a question gets the files of the adapters
# it is about instead of those of every adapter, which is what took the skill
# over the ceiling with the 15 of skforecast 0.28. The other skills have no
# such contract: they go whole or as their SKILL.md alone.
_FOUNDATION_SKILL = "foundation-forecasting"
_FOUNDATION_COMMON_REFERENCE = "adapters-common.md"

# What can follow the name of a model in a question: its version
# (`Chronos-2`, `TimesFM 2.5`, `timesfm-3.0`), which the names derived from
# the model ID prefixes leave out.
_MODEL_VERSION_PATTERN = r"(?:[\s._-]?v?\d+(?:\.\d+)*)?"

# Derived from the prompt rather than hardcoded. A hardcoded figure has to
# be re-measured by hand after every prompt edit, and silently understates
# the budget until someone does. `MAX_STATIC_PROMPT_TOKENS` is the ceiling
# that keeps the role prompt from crowding out the skills, and is asserted
# in the test suite.
_STATIC_PROMPT_TOKEN_ESTIMATE = (
    len(_STATIC_ROLE_PROMPT) + len(_DOCUMENTATION_PREAMBLE)
) // 4

_DOCS_VERSION_PATTERN = re.compile(r"^- Version:\s*(\S+)", re.M)


@lru_cache(maxsize=1)
def skforecast_docs_version() -> str:
    """
    Read the skforecast version the bundled documentation describes.

    Taken from `llms-base.txt` because the sync tool rewrites that file on
    every asset update, so the version cannot drift from the skills the
    way a hardcoded string does.

    Returns
    -------
    version : str
        Version string, for example `'0.24.0'`, or `'(bundled version)'`
        when the reference file is missing or carries no version line.
    """
    try:
        match = _DOCS_VERSION_PATTERN.search(load_llms_reference())
    except FileNotFoundError:
        return "(bundled version)"

    return match.group(1) if match else "(bundled version)"


# Bounded: the names with reference files depend on the question (which
# models it names, and in which order), so their number has no ceiling in
# a process that lives long. The 17 skills, whole and as their SKILL.md,
# take 34 entries.
@lru_cache(maxsize=128)
def load_skill(skill_name: str) -> str:
    """
    Load a skill's SKILL.md content and its references.

    Parameters
    ----------
    skill_name : str
        Name of the skill directory under `skforecast_ai/skills/`. With the
        suffix `'/SKILL.md'` (`'hyperparameter-optimization/SKILL.md'`),
        only its SKILL.md is loaded, without the references. With reference
        files named after that suffix and joined by `'+'`
        (`'foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos3.md'`),
        the SKILL.md is followed by those files of `references/`, in that
        order.

    Returns
    -------
    content : str
        Full text of the SKILL.md file concatenated with any reference
        files found in the skill's `references/` subdirectory, or with the
        ones `skill_name` names.

    Notes
    -----
    When a reference file named in `skill_name` is not in the skill (a
    file renamed upstream, or assets older than this code), every reference
    of the skill is loaded instead and a warning is logged: a skill with
    more than the question needs is better than one without the file it
    was selected for.
    """
    skill_name, references = _split_skill_name(skill_name)
    skill_dir = _SKILLS_DIR / skill_name

    if not skill_dir.exists():
        raise FileNotFoundError(
            f"Skill '{skill_name}' not found. "
            f"Expected directory: {skill_dir}"
        )

    skill_file = skill_dir / "SKILL.md"
    if not skill_file.exists():
        raise FileNotFoundError(
            f"SKILL.md not found for skill '{skill_name}'. "
            f"Expected file: {skill_file}"
        )

    content = skill_file.read_text(encoding="utf-8")
    if references == []:
        return content

    files = skill_references(skill_name)
    if references is not None:
        missing = _missing_references(skill_name, references)
        if missing:
            logger.warning(
                "Skill '%s': reference file(s) %s not found in %s. Loading "
                "every reference of the skill instead.",
                skill_name,
                missing,
                skill_dir / "references",
            )
            references = None

    for name in files if references is None else references:
        ref_content = files[name].read_text(encoding="utf-8")
        content += f"\n\n---\n\n## Reference: {name}\n\n{ref_content}"

    return content


def skill_references(skill_name: str) -> dict[str, Path]:
    """
    Find the reference files of a skill.

    Parameters
    ----------
    skill_name : str
        Name of the skill directory under `skforecast_ai/skills/`.

    Returns
    -------
    references : dict
        Path of each file of the `references/` directory of the skill by its
        name, sorted by name. Empty when the skill has none.
    """
    references_dir = _SKILLS_DIR / skill_name / "references"
    if not references_dir.is_dir():
        return {}

    return {
        file.name: file for file in sorted(references_dir.iterdir()) if file.is_file()
    }


def _split_skill_name(skill_name: str) -> tuple[str, list[str] | None]:
    """
    Split a skill name as `load_skill` takes it into the name of the skill
    and the reference files it asks for: None for all of them (a bare
    name), an empty list for none (`'<name>/SKILL.md'`), else the files
    named after the SKILL.md.
    """
    name, suffix, references = skill_name.partition(SKILL_MD_ONLY_SUFFIX)
    if not suffix:
        return skill_name, None
    if not references:
        return name, []
    # Anything else after the suffix is not a list of references: the whole
    # string is taken as a skill name, which `load_skill` does not find.
    if not references.startswith(SKILL_REFERENCE_SEPARATOR):
        return skill_name, None
    return name, references[1:].split(SKILL_REFERENCE_SEPARATOR)


def _missing_references(skill_name: str, references: list[str]) -> list[str]:
    """
    Return the names in `references` that are not files of the
    `references/` directory of the skill. A name with a directory in it is
    never one, so a skill name cannot reach a file outside the skill.
    """
    files = skill_references(skill_name)
    return [reference for reference in references if reference not in files]


@lru_cache(maxsize=1)
def load_llms_reference() -> str:
    """
    Load the skforecast API reference text.

    Returns
    -------
    content : str
        Full text of `skforecast_ai/resources/llms-base.txt`.
    """
    ref_file = _RESOURCES_DIR / "llms-base.txt"

    if not ref_file.exists():
        raise FileNotFoundError(
            f"LLM reference file not found. Expected: {ref_file}"
        )

    return ref_file.read_text(encoding="utf-8")


def select_skills(
    task_type: str | list[str] | None,
    question: str,
    token_budget: int | None = None,
    foundation_model: str | list[str] | None = None,
) -> list[str]:
    """
    Select relevant skills based on task_type and question keywords.

    Uses a two-step strategy:

    1. **Profile-based**: resolve base skills from the forecaster's
       `task_type` using a deterministic routing table. Several task types
       (for example the profile's and the plan's) add up their skills.
    2. **Keyword augmentation**: scan the user question for topic
       keywords and append matching skills.

    The result is ordered by `ALL_SKILLS`, so a trimmed selection keeps
    the most foundational skills.

    `foundation-forecasting` has one reference file per foundation model
    (adapter) and one common to all of them. When it is selected, it goes
    as its SKILL.md, the common file and the files of the models the
    request is about: those of `foundation_model` and those `question`
    names. With none of them it goes as its SKILL.md and the common file:
    the table to choose a model is in the SKILL.md.

    Parameters
    ----------
    task_type : str, list of str, None
        The forecasting task category from `ForecastingProfile.task_type`
        or `ForecastPlan.task_type` (e.g., `'single_series'`,
        `'statistical'`, `'baseline'`), or a list of them whose base
        skills are combined in order. If None or an empty list, falls
        back to a minimal general-purpose skill set.
    question : str
        The user's natural-language question.
    token_budget : int, None, default None
        Maximum tokens available for skill content, the room the window
        leaves next to what else the request sends (see
        `compute_skill_token_budget`). It is never above `MAX_SKILL_TOKENS`,
        which alone applies if None. Skills are included in order until it
        is exhausted; a skill that does not fit whole is included as its
        SKILL.md alone when that fits. `foundation-forecasting` gives up
        the files of its models first, from the last one, then the common
        file.
    foundation_model : str, list of str, None, default None
        Hugging Face model ID of the foundation model of the plan the
        question is about (`ForecastPlan.estimator` of a plan whose
        `task_type` is `'foundation'`), or a list of them. Each one adds the
        reference file of its adapter to `foundation-forecasting`, before
        those of the models the question names. It does not select the
        skill by itself, and an ID that no adapter of skforecast serves is
        ignored.

    Returns
    -------
    skills : list of str
        Ordered list of skill names to load, as `load_skill` takes them. A
        skill sent without its references carries the suffix `'/SKILL.md'`
        (`'hyperparameter-optimization/SKILL.md'`), and one sent with some
        of them names them after it
        (`'foundation-forecasting/SKILL.md+adapters-common.md+adapter-chronos3.md'`).
    """
    task_types = task_type if isinstance(task_type, list) else [task_type]
    base: list[str] = []
    for key in task_types or [None]:
        for skill_name in _TASK_TYPE_SKILLS.get(key, _TASK_TYPE_SKILLS[None]):
            if skill_name not in base:
                base.append(skill_name)

    augmented: list[str] = []
    for pattern, skill_name in _KEYWORD_SKILLS:
        if pattern.search(question) and skill_name not in base:
            augmented.append(skill_name)

    selected = base + [s for s in augmented if s not in base]

    # Conflict resolution: remove skills suppressed by higher-priority ones.
    suppressed: set[str] = set()
    for skill in selected:
        if skill in _SKILL_OVERRIDES:
            suppressed.update(_SKILL_OVERRIDES[skill])
    if suppressed:
        selected = [s for s in selected if s not in suppressed]

    selected.sort(key=lambda s: _SKILL_PRIORITY.get(s, len(_SKILL_PRIORITY)))

    budget = (
        MAX_SKILL_TOKENS
        if token_budget is None
        else min(token_budget, MAX_SKILL_TOKENS)
    )
    forms: dict[str, list[str]] = {}
    if _FOUNDATION_SKILL in selected:
        forms[_FOUNDATION_SKILL] = _foundation_skill_forms(
            foundation_model = foundation_model,
            question         = question,
        )

    before_trim = list(selected)
    preferred = [forms.get(s, [s])[0] for s in selected]
    selected = _trim_to_budget(selected, budget, forms)
    if selected != preferred:
        kept = {_split_skill_name(s)[0] for s in selected}
        dropped = [s for s in before_trim if s not in kept]
        logger.info(
            "Skills trimmed to budget (%d tokens): kept %s, dropped %s",
            budget,
            selected,
            dropped,
        )

    logger.debug(
        "select_skills(task_type=%r) -> base=%s, augmented=%s, final=%s",
        task_type,
        base,
        augmented,
        selected,
    )

    return selected


def _foundation_skill_forms(
    foundation_model: str | list[str] | None,
    question: str,
) -> list[str]:
    """
    Forms in which `foundation-forecasting` can be sent, from the one that
    says the most to its SKILL.md alone: the SKILL.md with the common
    reference and the files of the adapters the request is about (those of
    the model IDs of `foundation_model` first, then those `question` names),
    then the same with one adapter less each time, from the last one.

    When one of those files is not in the bundled skill, the first form is
    the whole skill, with a warning: the skill does not follow the naming
    the selection relies on (assets older than this code, or a file renamed
    in skforecast), so which file holds the adapter is not known.
    """
    model_ids = (
        [foundation_model]
        if isinstance(foundation_model, str)
        else list(foundation_model or [])
    )
    references = [_FOUNDATION_COMMON_REFERENCE]
    for reference in (
        _foundation_references_of_models(model_ids)
        + _foundation_references_in_question(question)
    ):
        if reference not in references:
            references.append(reference)

    skill_md = f"{_FOUNDATION_SKILL}{SKILL_MD_ONLY_SUFFIX}"
    missing = _missing_references(_FOUNDATION_SKILL, references)
    if missing:
        logger.warning(
            "Skill '%s': reference file(s) %s not found, so the files of "
            "the models of the question cannot be told apart. Sending "
            "every reference of the skill instead.",
            _FOUNDATION_SKILL,
            missing,
        )
        forms = [_FOUNDATION_SKILL]
        if _FOUNDATION_COMMON_REFERENCE not in missing:
            forms.append(
                f"{skill_md}{SKILL_REFERENCE_SEPARATOR}"
                f"{_FOUNDATION_COMMON_REFERENCE}"
            )
    else:
        forms = [
            SKILL_REFERENCE_SEPARATOR.join([skill_md, *references[:n]])
            for n in range(len(references), 0, -1)
        ]

    return [*forms, skill_md]


def _adapter_reference(adapter: str) -> str:
    """
    Reference file of `foundation-forecasting` for an adapter class of
    skforecast (`'ChronosAdapter'`: `'adapter-chronos.md'`), by the naming
    contract of the skill.
    """
    return f"adapter-{adapter.removesuffix('Adapter').lower()}.md"


def _foundation_references_of_models(model_ids: list[str]) -> list[str]:
    """
    Reference files of the adapters that serve `model_ids`, in that order.
    An ID that skforecast does not resolve gives none.
    """
    from .._foundation import resolve_foundation_model

    references: list[str] = []
    for model_id in model_ids:
        try:
            adapter = resolve_foundation_model(model_id).adapter
        except (TypeError, ValueError):
            logger.debug(
                "select_skills: %r is not a foundation model of skforecast; "
                "no adapter reference for it.",
                model_id,
            )
            continue
        references.append(_adapter_reference(adapter))
    return references


@lru_cache(maxsize=1)
def _foundation_adapter_patterns() -> dict[str, re.Pattern[str]]:
    """
    Pattern of the names a question can give each foundation adapter of
    skforecast, by reference file.

    The names come from `list_adapters()`, so an adapter added to skforecast
    is recognized without a list kept by hand here: the adapter class
    without `Adapter` (`chakrats`, `timesfm25`) and the model name of each
    model ID prefix without its version (`autogluon/chronos-2`: `chronos`;
    `taharnbl/TS-ICL`: `ts-icl`). A separator inside a name is optional
    (`TSICL`, `ci proto`), and a version can follow it (`Chronos-2`). A name
    shared by two adapters (`timesfm`) matches both.

    The match is looser than the keywords that select the skill (`t0` here
    also matches a time index). It only runs once the skill is selected, so
    a false match costs the few hundred tokens of one more adapter file,
    while a false keyword would also remove the lag, feature and interval
    skills.
    """
    from skforecast.foundation import list_adapters

    patterns: dict[str, re.Pattern[str]] = {}
    for info in list_adapters():
        names = {info.adapter.removesuffix("Adapter").lower()}
        for prefix in info.model_id_prefixes:
            model = prefix.rpartition("/")[2].lower()
            names.add(re.sub(r"-\d+(?:\.\d+)*$", "", model))
        alternatives = "|".join(
            r"[\s._-]?".join(re.findall(r"[a-z0-9]+", name))
            for name in sorted(names)
        )
        patterns[_adapter_reference(info.adapter)] = re.compile(
            rf"(?<![a-z0-9])(?:{alternatives}){_MODEL_VERSION_PATTERN}(?![a-z0-9])",
            re.I,
        )
    return patterns


def _foundation_references_in_question(question: str) -> list[str]:
    """
    Reference files of the foundation adapters `question` names, in the
    order it names them (that of skforecast for two at the same place).
    """
    found: list[tuple[int, str]] = []
    for reference, pattern in _foundation_adapter_patterns().items():
        match = pattern.search(question)
        if match:
            found.append((match.start(), reference))
    return [reference for _, reference in sorted(found, key=lambda f: f[0])]


def _trim_to_budget(
    skills: list[str],
    budget: int,
    forms: dict[str, list[str]] | None = None,
) -> list[str]:
    """
    Keep skills, already ordered by priority, until the budget is exhausted.

    A skill that does not fit whole is kept as its SKILL.md alone
    (`'<name>/SKILL.md'`) when that fits; the first skill that fits in
    neither form ends the selection, so a less foundational skill never
    takes the room of a more foundational one. A skill in `forms` is tried
    in the forms listed there, in order, instead of those two.
    """
    forms = forms or {}
    result: list[str] = []
    used = 0
    for skill in skills:
        candidates = forms.get(skill, [skill, f"{skill}{SKILL_MD_ONLY_SUFFIX}"])
        for candidate in candidates:
            cost = _skill_tokens(candidate)
            if used + cost <= budget:
                result.append(candidate)
                used += cost
                break
        else:
            break
    return result


def _skill_tokens(skill: str) -> int:
    """
    Estimated tokens of a skill as `load_skill` loads it. The SKILL.md
    alone, and the SKILL.md with the references the name lists, are measured
    from the files, as the role prompt is, so a sync cannot leave the figure
    out of date.
    """
    name, references = _split_skill_name(skill)
    if references is None:
        return _SKILL_TOKEN_ESTIMATES.get(skill, 5000)
    if not references:
        return _skill_md_tokens(name)
    # What `load_skill` returns, separators included, and it is cached. With
    # a reference that is missing it is the whole skill, as it is loaded.
    try:
        return len(load_skill(skill)) // 4
    except FileNotFoundError:
        return 5000


@lru_cache(maxsize=None)
def _skill_md_tokens(skill_name: str) -> int:
    """Estimated tokens (characters / 4) of the SKILL.md of a skill."""
    skill_file = _SKILLS_DIR / skill_name / "SKILL.md"
    if not skill_file.is_file():
        return 5000
    return len(skill_file.read_text(encoding="utf-8")) // 4


def estimate_prompt_tokens(
    skills: list[str],
    include_reference: bool = False,
) -> int:
    """
    Estimate total prompt tokens for a given skill + reference config.

    Parameters
    ----------
    skills : list of str
        Skill names to include.
    include_reference : bool, default False
        Whether the API reference will be included.

    Returns
    -------
    tokens : int
        Estimated token count.
    """
    total = _STATIC_PROMPT_TOKEN_ESTIMATE
    for skill in skills:
        total += _skill_tokens(skill)
    if include_reference:
        total += _REFERENCE_TOKEN_ESTIMATE
    return total


def estimate_context_tokens(text: str) -> int:
    """
    Estimate the token cost of a rendered context block or user message.

    Uses the same four-characters-per-token approximation as the measured
    skill estimates, so the two are comparable when budgeting.

    Parameters
    ----------
    text : str
        Rendered text.

    Returns
    -------
    tokens : int
        Estimated token count.
    """

    return len(text) // 4


def compute_skill_token_budget(
    max_context_tokens: int,
    context_tokens: int,
    include_reference: bool = False,
) -> int:
    """
    Compute how many tokens are left for skill content.

    The static role prompt, the rendered context, the optional API
    reference, and the space reserved for the model's answer are all
    fixed costs: none of them can be trimmed at selection time. Whatever
    remains of the context window is what `select_skills` may spend.

    Without this, the cheap static half of the prompt is budgeted while
    the dynamic half is not, and a large context silently pushes the
    total past the window.

    Parameters
    ----------
    max_context_tokens : int
        Size of the model's context window.
    context_tokens : int
        Estimated tokens already spent on the user message, including the
        rendered context block. See `estimate_context_tokens`.
    include_reference : bool, default False
        Whether the API reference will be included.

    Returns
    -------
    budget : int
        Tokens available for skills. Zero when the fixed costs already
        exceed the window.
    """

    spent = (
        _STATIC_PROMPT_TOKEN_ESTIMATE
        + context_tokens
        + RESERVED_RESPONSE_TOKENS
    )
    if include_reference:
        spent += _REFERENCE_TOKEN_ESTIMATE

    return max(0, max_context_tokens - spent)
