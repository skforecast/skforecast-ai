# Unit test select_skills skforecast_ai.llm.skills

import logging
import shutil

import pytest
from skforecast.foundation import list_adapters

from skforecast_ai._constants import (
    FOUNDATION_MODEL_ID_PREFIXES,
    MAX_SKILL_TOKENS,
    OLLAMA_MAX_CONTEXT_TOKENS,
    RESERVED_RESPONSE_TOKENS,
)
from skforecast_ai.llm import skills as skills_module
from skforecast_ai.llm.skills import (
    compute_skill_token_budget,
    estimate_prompt_tokens,
    load_skill,
    select_skills,
    _REFERENCE_TOKEN_ESTIMATE,
    _SKILL_TOKEN_ESTIMATES,
    _STATIC_PROMPT_TOKEN_ESTIMATE,
)

# The two forms `foundation-forecasting` is selected in when no adapter file
# is added: its SKILL.md with the reference common to every adapter, and
# with the file of Chronos-3, the default model, after it.
FOUNDATION_COMMON = "foundation-forecasting/SKILL.md+adapters-common.md"
FOUNDATION_CHRONOS = f"{FOUNDATION_COMMON}+adapter-chronos3.md"


def skill_names(skills):
    """Names of the selected skills, whatever the form each one is sent in."""
    return [skill.partition("/")[0] for skill in skills]


# ---------------------------------------------------------------------------
# select_skills: routing by task_type
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "task_type, expected",
    [
        ("single_series", ["choosing-a-forecaster", "forecasting-single-series"]),
        ("multi_series", ["choosing-a-forecaster", "forecasting-multiple-series"]),
        ("multivariate", ["choosing-a-forecaster", "forecasting-multiple-series"]),
        ("statistical", ["statistical-models"]),
        ("foundation", [FOUNDATION_COMMON]),
        ("baseline", ["baseline-forecasting"]),
        (None, ["choosing-a-forecaster"]),
        ([], ["choosing-a-forecaster"]),
        (
            ["single_series", "baseline"],
            [
                "choosing-a-forecaster",
                "forecasting-single-series",
                "baseline-forecasting",
            ],
        ),
        (
            ["single_series", "statistical"],
            ["choosing-a-forecaster", "statistical-models"],
        ),
    ],
    ids=lambda v: f"task_type={v}" if not isinstance(v, list) else str(v),
)
def test_select_skills_base_routing(task_type, expected):
    """
    Test that select_skills returns correct base skills for each task_type,
    and the combined ones for a list of task types (with the suppression
    rules applied), when the question has no matching keywords.
    """
    result = select_skills(task_type=task_type, question="general question")
    assert result == expected


# ---------------------------------------------------------------------------
# select_skills: keyword augmentation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "question, expected_skill",
    [
        ("How do I get prediction intervals?", "prediction-intervals"),
        ("What is the confidence level?", "prediction-intervals"),
        ("How to use bayesian search?", "hyperparameter-optimization"),
        ("What lags should I use?", "autocorrelation-and-lag-selection"),
        ("Show me rolling window features", "feature-engineering"),
        ("How does feature selection work?", "feature-selection"),
        ("Can I use LSTM for forecasting?", "deep-learning-forecasting"),
        ("How to use Chronos model?", "foundation-forecasting"),
        ("How do I forecast a cold-start product?", "foundation-forecasting"),
        ("Can I use TabPFN-TS here?", "foundation-forecasting"),
        ("Fit an ARIMA model", "statistical-models"),
        ("I need drift detection", "drift-detection"),
        ("Give me a naive baseline", "baseline-forecasting"),
        ("Does my model beat a seasonal naive?", "baseline-forecasting"),
        ("How do I use ForecasterEquivalentDate?", "baseline-forecasting"),
        ("I want to benchmark my forecaster", "baseline-forecasting"),
        ("What parameters does backtesting_forecaster take?", "complete-api-reference"),
        ("Show me the signature of TimeSeriesFold", "complete-api-reference"),
        ("I get a traceback error", "troubleshooting-common-errors"),
    ],
    ids=lambda v: v[:40] if isinstance(v, str) else v,
)
def test_select_skills_keyword_augmentation(question, expected_skill):
    """
    Test that keyword patterns in the question add the corresponding skill,
    whole or, when it does not fit the cap, as its SKILL.md alone.
    """
    result = select_skills(task_type=None, question=question)
    assert expected_skill in skill_names(result)


@pytest.mark.parametrize(
    "question",
    [
        "Is TiRex better than this model?",
        "Can I use T0 with my exogenous variables?",
        "How do I install TFC-T0?",
        "What does t0-alpha need to run?",
        "Would Nori work on a short series?",
        "Which quantiles does TS-ICL give?",
        "Can a company use Timestral?",
        "How do I download TimeH2O?",
        "Is ChakraTS free for commercial use?",
        "What context length does ci-proto read?",
    ],
    ids=[
        "TiRex", "T0", "TFC-T0", "t0-alpha", "Nori", "TS-ICL", "Timestral",
        "TimeH2O", "ChakraTS", "ci-proto",
    ],
)
def test_select_skills_foundation_when_question_names_a_foundation_model(question):
    """
    Test that a question naming a foundation model of skforecast other than
    Chronos, TimesFM, Moirai, TabICL and TabPFN selects
    foundation-forecasting, also when the data are those of a plan that is
    not a foundation one.
    """
    result = select_skills(task_type="single_series", question=question)
    assert "foundation-forecasting" in skill_names(result)


@pytest.mark.parametrize(
    "model_id_prefix", FOUNDATION_MODEL_ID_PREFIXES, ids=lambda v: v
)
def test_select_skills_foundation_when_question_quotes_a_model_id(model_id_prefix):
    """
    Test that a question quoting the model ID of any foundation adapter of
    skforecast selects foundation-forecasting. `FOUNDATION_MODEL_ID_PREFIXES`
    is compared with skforecast in its own test, so an adapter added
    upstream fails here until the keywords know its name.
    """
    result = select_skills(
        task_type = "single_series",
        question  = f"Can I use {model_id_prefix} instead of this model?",
    )
    assert "foundation-forecasting" in skill_names(result)


@pytest.mark.parametrize(
    "question",
    [
        "What is the value of the series at t0?",
        "Why does the h2o dataset have a trend?",
        "Is this a prototype of the final model?",
    ],
    ids=["t0 as a time index", "h2o dataset", "prototype"],
)
def test_select_skills_no_foundation_on_words_close_to_a_model_name(question):
    """
    Test that words close to the short names of the foundation models (`t0`
    as a time index, the `h2o` dataset, `prototype`) do NOT select
    foundation-forecasting, which would also remove the lag, feature and
    interval skills from the answer.
    """
    result = select_skills(task_type="single_series", question=question)
    assert "foundation-forecasting" not in result
    assert "forecasting-single-series" in result


@pytest.mark.parametrize(
    "question",
    [
        "I get InvalidInputError: `lags` must be positive integers",
        "Why does forecast() raise InvalidInputTypeError?",
        "DataNotFoundError: CSV file not found: 'sales.csv'",
    ],
    ids=["InvalidInputError", "InvalidInputTypeError", "DataNotFoundError"],
)
def test_select_skills_troubleshooting_when_question_quotes_skforecast_ai_error(
    question,
):
    """
    Test that a question quoting an error class of skforecast-ai selects the
    troubleshooting skill, as a question quoting `ValueError` or `TypeError`
    (the classes raised for these errors before 0.4.0) does.
    """
    result = select_skills(task_type=None, question=question)
    assert "troubleshooting-common-errors" in result


def test_select_skills_no_duplicate_when_base_matches_keyword():
    """
    Test that a skill already in the base set is not duplicated when
    keywords also match it.
    """
    result = select_skills(
        task_type="statistical",
        question="How do I fit an ARIMA model?",
    )
    assert result.count("statistical-models") == 1


def test_select_skills_combines_base_and_augmented():
    """
    Test that base skills come first, followed by augmented skills.
    """
    result = select_skills(
        task_type="single_series",
        question="How to add prediction intervals with bootstrap?",
    )
    assert result[0] == "choosing-a-forecaster"
    assert result[1] == "forecasting-single-series"
    assert "prediction-intervals" in result
    assert result.index("prediction-intervals") > 1


# ---------------------------------------------------------------------------
# select_skills: token budget enforcement
# ---------------------------------------------------------------------------

def test_select_skills_trims_to_budget():
    """
    Test that skills are trimmed when token_budget is too small to fit all.
    """
    result = select_skills(
        task_type="single_series",
        question="How to add prediction intervals and hyperparameter tuning?",
        token_budget=7000,
    )
    # Budget of 7000 fits choosing-a-forecaster (4711) +
    # forecasting-single-series (1636) = 6347, but not the next skill by
    # priority, hyperparameter-optimization (6943), nor its SKILL.md alone.
    assert "choosing-a-forecaster" in result
    assert "forecasting-single-series" in result
    assert "prediction-intervals" not in result


def test_select_skills_returns_empty_when_budget_zero():
    """
    Test that an empty list is returned when token_budget is 0.
    """
    result = select_skills(
        task_type="single_series",
        question="anything",
        token_budget=0,
    )
    assert result == []


def test_select_skills_no_limit_when_budget_none():
    """
    Test that all matched skills are returned when token_budget is None.
    """
    result = select_skills(
        task_type="single_series",
        question="How to add prediction intervals and hyperparameter tuning?",
        token_budget=None,
    )
    assert "choosing-a-forecaster" in result
    assert "forecasting-single-series" in result
    assert "prediction-intervals" in result
    assert "hyperparameter-optimization" in result


# ---------------------------------------------------------------------------
# select_skills: false positive protection
# ---------------------------------------------------------------------------

def test_select_skills_no_troubleshooting_on_common_words():
    """
    Test that common words like 'error' or 'warning' do NOT trigger the
    troubleshooting skill (only specific patterns like 'traceback' do).
    """
    result = select_skills(
        task_type="single_series",
        question="Will I get a warning if my data has missing values?",
    )
    assert "troubleshooting-common-errors" not in result

    result2 = select_skills(
        task_type="single_series",
        question="What is the prediction error metric?",
    )
    assert "troubleshooting-common-errors" not in result2


@pytest.mark.parametrize(
    "question",
    [
        "What hyperparameters should I tune?",
        "Which parameters did you use for the model?",
    ],
    ids=lambda v: v[:40],
)
def test_select_skills_no_api_reference_on_parameter_talk(question):
    """
    Test that questions merely mentioning parameters do NOT pull in the
    API reference. It is the most expensive skill in the inventory, so it
    is reserved for questions asking for an actual signature.
    """
    result = select_skills(task_type="single_series", question=question)
    assert "complete-api-reference" not in result


# ---------------------------------------------------------------------------
# select_skills: conflict resolution (skill overrides)
# ---------------------------------------------------------------------------

def test_select_skills_foundation_overrides_multi_series():
    """
    Test that foundation-forecasting suppresses forecasting-multiple-series
    because ForecasterFoundation handles multi-series natively.
    """
    result = select_skills(
        task_type="multi_series",
        question="How do I forecast multiple series with Chronos?",
    )
    assert "foundation-forecasting" in skill_names(result)
    assert "forecasting-multiple-series" not in result


def test_select_skills_foundation_overrides_single_series():
    """
    Test that foundation-forecasting suppresses forecasting-single-series
    because ForecasterFoundation has its own single-series workflow.
    """
    result = select_skills(
        task_type="single_series",
        question="Use TimesFM for my single series",
    )
    assert "foundation-forecasting" in skill_names(result)
    assert "forecasting-single-series" not in result


def test_select_skills_statistical_overrides_multi_series():
    """
    Test that statistical-models suppresses forecasting-multiple-series
    because ForecasterStats does not support multi-series.
    """
    result = select_skills(
        task_type="multi_series",
        question="Fit an ARIMA model",
    )
    assert "statistical-models" in result
    assert "forecasting-multiple-series" not in result


def test_select_skills_deep_learning_overrides_multi_series():
    """
    Test that deep-learning-forecasting suppresses forecasting-multiple-series
    because ForecasterRnn has its own workflow.
    """
    result = select_skills(
        task_type="multi_series",
        question="Use LSTM for my series",
    )
    assert "deep-learning-forecasting" in result
    assert "forecasting-multiple-series" not in result


@pytest.mark.parametrize(
    "task_type", ["multi_series", "multivariate"], ids=lambda v: f"task_type={v}"
)
def test_select_skills_multiple_series_overrides_baseline(task_type):
    """
    Test that forecasting-multiple-series suppresses baseline-forecasting,
    because ForecasterEquivalentDate fits a single series and `compare()`
    adds no baseline with several series, while a single series keeps it.
    """
    question = "Does my model beat a seasonal naive baseline?"

    result = select_skills(task_type=task_type, question=question)
    single = select_skills(task_type="single_series", question=question)

    assert result == ["choosing-a-forecaster", "forecasting-multiple-series"]
    assert single == [
        "choosing-a-forecaster", "forecasting-single-series", "baseline-forecasting"
    ]


def test_select_skills_foundation_task_type_unchanged():
    """
    Test that task_type='foundation' still works correctly (no regression).
    """
    result = select_skills(
        task_type="foundation",
        question="How do I forecast multiple series?",
    )
    assert "foundation-forecasting" in skill_names(result)
    assert "forecasting-multiple-series" not in result


def test_select_skills_foundation_keeps_hyperparameter_optimization():
    """
    Test that foundation-forecasting does NOT suppress
    hyperparameter-optimization: that skill documents
    `bayesian_search_foundation`, the only way to tune a zero-shot
    forecaster. It is sent whole or, when it does not fit, as its SKILL.md
    alone.
    """
    result = select_skills(
        task_type="foundation",
        question="How do I tune context_length with a bayesian search?",
    )
    assert skill_names(result) == [
        "foundation-forecasting", "hyperparameter-optimization"
    ]


@pytest.mark.parametrize(
    "question, expected",
    [
        (
            "Why was this model chosen?",
            ["choosing-a-forecaster", FOUNDATION_CHRONOS],
        ),
        (
            "How do I backtest this model?",
            [
                "choosing-a-forecaster",
                FOUNDATION_CHRONOS,
                "backtesting-configuration",
            ],
        ),
    ],
    ids=["no other topic", "backtesting"],
)
def test_select_skills_foundation_adapter_of_the_plan_model(question, expected):
    """
    Test that the task types of a foundation plan on a single series,
    budgeted as `ask()` budgets them, get foundation-forecasting as its
    SKILL.md, the reference common to every adapter and the file of the
    adapter of the model of the plan (not those of the other adapters),
    next to choosing-a-forecaster and the skill of the question.
    """
    budget = compute_skill_token_budget(
        max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
        context_tokens     = 1_500,
    )

    result = select_skills(
        task_type        = ["single_series", "foundation"],
        question         = question,
        token_budget     = budget,
        foundation_model = "amazon/chronos-3-small",
    )

    assert result == expected


@pytest.mark.parametrize(
    "model_id, reference",
    [
        ("amazon/chronos-2", "adapter-chronos.md"),
        ("amazon/chronos-3-small", "adapter-chronos3.md"),
        ("google/timesfm-2.5-200m-pytorch", "adapter-timesfm25.md"),
        ("google/timesfm-3.0-pytorch", "adapter-timesfm3.md"),
        ("ContinuousIntelligence/ci-proto", "adapter-ciproto.md"),
        ("taharnbl/TS-ICL", "adapter-tsicl.md"),
    ],
    ids=lambda v: v,
)
def test_select_skills_foundation_adapter_file_follows_the_model_id(
    model_id, reference
):
    """
    Test that the adapter file is the one of the adapter class skforecast
    resolves for the model ID of the plan: the name of the class without
    `Adapter` and in lowercase.
    """
    result = select_skills(
        task_type        = "foundation",
        question         = "Why was this model chosen?",
        foundation_model = model_id,
    )

    assert result == [f"{FOUNDATION_COMMON}+{reference}"]


def test_select_skills_foundation_adapters_of_several_plan_models():
    """
    Test that a list of model IDs (the foundation candidates of a
    comparison) adds the file of each adapter once, in the order of the
    list.
    """
    result = select_skills(
        task_type        = "foundation",
        question         = "Which candidate is cheaper to run?",
        foundation_model = [
            "google/timesfm-3.0-pytorch",
            "amazon/chronos-3-small",
            "amazon/chronos-3-base",
        ],
    )

    assert result == [
        f"{FOUNDATION_COMMON}+adapter-timesfm3.md+adapter-chronos3.md"
    ]


@pytest.mark.parametrize(
    "foundation_model",
    [None, [], "LGBMRegressor", "not-a-model/of-skforecast"],
    ids=lambda v: repr(v),
)
def test_select_skills_foundation_common_alone_when_no_model_identified(
    foundation_model,
):
    """
    Test that foundation-forecasting goes as its SKILL.md, which holds the
    table to choose a model, and the reference common to every adapter when
    neither the plan nor the question identifies a model: no model ID, or
    one that no adapter of skforecast serves, which is ignored.
    """
    result = select_skills(
        task_type        = ["single_series", "foundation"],
        question         = "Is zero-shot forecasting good for a short series?",
        foundation_model = foundation_model,
    )

    assert result == ["choosing-a-forecaster", FOUNDATION_COMMON]


def test_select_skills_foundation_model_does_not_select_the_skill():
    """
    Test that `foundation_model` only says which adapter files go with
    foundation-forecasting: it does not select the skill when neither the
    task types nor the question do.
    """
    result = select_skills(
        task_type        = "single_series",
        question         = "Which lags should I use?",
        foundation_model = "amazon/chronos-3-small",
    )

    assert result == [
        "choosing-a-forecaster",
        "autocorrelation-and-lag-selection",
        "forecasting-single-series",
    ]


@pytest.mark.parametrize(
    "question, references",
    [
        ("What does Moirai need to run?", ["adapter-moirai.md"]),
        ("Does TabICL read past covariates?", ["adapter-tabicl.md"]),
        ("How does TabPFN-TS handle missing values?", ["adapter-tabpfn.md"]),
        ("Is TiRex better than this model?", ["adapter-tirex2.md"]),
        ("Can I use T0 with my exogenous variables?", ["adapter-t0.md"]),
        ("Would Nori work on a short series?", ["adapter-nori.md"]),
        ("Which quantiles does TS-ICL give?", ["adapter-tsicl.md"]),
        ("Which quantiles does TSICL give?", ["adapter-tsicl.md"]),
        ("Can a company use Timestral-28M?", ["adapter-timestral.md"]),
        ("How do I download TimeH2O?", ["adapter-timeh2o.md"]),
        ("Is ChakraTS free for commercial use?", ["adapter-chakrats.md"]),
        ("What context length does ci-proto read?", ["adapter-ciproto.md"]),
        ("What context length does CIproto read?", ["adapter-ciproto.md"]),
        # The name of a family whose versions have an adapter each gives the
        # files of both, also when the question says which version.
        (
            "Can Chronos-2 use my exogenous variables?",
            ["adapter-chronos.md", "adapter-chronos3.md"],
        ),
        (
            "Is chronos3 free for commercial use?",
            ["adapter-chronos.md", "adapter-chronos3.md"],
        ),
        (
            "What is the license of TimesFM?",
            ["adapter-timesfm25.md", "adapter-timesfm3.md"],
        ),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_select_skills_foundation_adapter_when_question_names_a_model(
    question, references
):
    """
    Test that a question naming a foundation model, with no plan, gets
    foundation-forecasting with the file of the adapter of that model, as
    people write the name: with or without its version, and with or without
    the separator inside it.
    """
    result = select_skills(task_type="single_series", question=question)

    assert result == [
        "choosing-a-forecaster",
        "+".join([FOUNDATION_COMMON, *references]),
    ]


def test_select_skills_foundation_adapters_when_question_names_two_models():
    """
    Test that a question naming two models gets the files of both, in the
    order the question names them, with the two adapters that share each
    name.
    """
    result = select_skills(task_type=None, question="Chronos frente a TimesFM")

    assert result == [
        "choosing-a-forecaster",
        f"{FOUNDATION_COMMON}+adapter-chronos.md+adapter-chronos3.md"
        "+adapter-timesfm25.md+adapter-timesfm3.md",
    ]


def test_select_skills_foundation_adapters_of_the_plan_before_the_question():
    """
    Test that the adapter of the plan goes before the ones the question
    names, and is not repeated when the question names it too.
    """
    result = select_skills(
        task_type        = "foundation",
        question         = "Would Moirai or Chronos-3 handle my covariates?",
        foundation_model = "amazon/chronos-3-small",
    )

    assert result == [
        f"{FOUNDATION_CHRONOS}+adapter-moirai.md+adapter-chronos.md"
    ]


def test_select_skills_foundation_gives_up_adapters_then_common_to_fit():
    """
    Test that foundation-forecasting gives up the files of its adapters
    from the last one, then the common reference, as the budget shrinks,
    down to its SKILL.md alone, and is dropped when that does not fit.
    """
    question = "Would Moirai be better than this model?"
    with_both = f"{FOUNDATION_CHRONOS}+adapter-moirai.md"
    skill_md = "foundation-forecasting/SKILL.md"
    tokens = {
        form: len(load_skill(form)) // 4
        for form in [with_both, FOUNDATION_CHRONOS, FOUNDATION_COMMON, skill_md]
    }

    results = {
        budget: select_skills(
            task_type        = "foundation",
            question         = question,
            token_budget     = budget,
            foundation_model = "amazon/chronos-3-small",
        )
        for budget in [
            tokens[with_both],
            tokens[with_both] - 1,
            tokens[FOUNDATION_CHRONOS] - 1,
            tokens[FOUNDATION_COMMON] - 1,
            tokens[skill_md] - 1,
        ]
    }

    assert tokens[skill_md] < tokens[FOUNDATION_COMMON] < tokens[FOUNDATION_CHRONOS]
    assert list(results.values()) == [
        [with_both],
        [FOUNDATION_CHRONOS],
        [FOUNDATION_COMMON],
        [skill_md],
        [],
    ]


def test_select_skills_foundation_is_never_whole_with_room_for_it(monkeypatch):
    """
    Test that foundation-forecasting is not sent with the files of every
    adapter when the budget has room for them: the ceiling is one of cost,
    and a question is about the adapters it names.
    """
    monkeypatch.setattr(
        skills_module,
        "MAX_SKILL_TOKENS",
        _SKILL_TOKEN_ESTIMATES["foundation-forecasting"] + 1,
    )

    result = select_skills(task_type="foundation", question="general question")

    assert result == [FOUNDATION_COMMON]
    assert (
        estimate_prompt_tokens(result) - _STATIC_PROMPT_TOKEN_ESTIMATE
        < _SKILL_TOKEN_ESTIMATES["foundation-forecasting"] // 2
    )


# ---------------------------------------------------------------------------
# select_skills: bundled skill that does not follow the adapter file naming
# ---------------------------------------------------------------------------

@pytest.fixture
def skills_dir_copy(tmp_path, monkeypatch):
    """
    Copy of the bundled foundation-forecasting and choosing-a-forecaster
    skills that `select_skills` and `load_skill` read instead of the
    package ones, so a test can remove or rename a reference file. The
    caches of what was read are cleared before and after.
    """
    for name in ["foundation-forecasting", "choosing-a-forecaster"]:
        shutil.copytree(skills_module._SKILLS_DIR / name, tmp_path / name)
    monkeypatch.setattr(skills_module, "_SKILLS_DIR", tmp_path)
    load_skill.cache_clear()
    skills_module._skill_md_tokens.cache_clear()
    yield tmp_path
    load_skill.cache_clear()
    skills_module._skill_md_tokens.cache_clear()


def test_select_skills_foundation_whole_when_the_adapter_file_is_missing(
    skills_dir_copy, caplog, monkeypatch
):
    """
    Test that a missing adapter file (renamed in skforecast after this
    code) does not fail the selection: foundation-forecasting goes whole,
    with every reference, when the budget holds it, and a warning names the
    file.
    """
    monkeypatch.setattr(skills_module, "MAX_SKILL_TOKENS", 30_000)
    references = skills_dir_copy / "foundation-forecasting" / "references"
    (references / "adapter-chronos3.md").rename(references / "adapter-renamed.md")

    with caplog.at_level(logging.WARNING, logger="skforecast_ai.llm.skills"):
        result = select_skills(
            task_type        = "foundation",
            question         = "Why was this model chosen?",
            foundation_model = "amazon/chronos-3-small",
        )

    assert result == ["foundation-forecasting"]
    assert "## Reference: adapter-renamed.md" in load_skill(result[0])
    assert [record.getMessage() for record in caplog.records] == [
        "Skill 'foundation-forecasting': reference file(s) "
        "['adapter-chronos3.md'] not found, so the files of the models of the "
        "question cannot be told apart. Sending every reference of the skill "
        "instead."
    ]


def test_select_skills_foundation_whole_when_the_skill_is_an_older_sync(
    skills_dir_copy, caplog, monkeypatch
):
    """
    Test that a skill synced before skforecast split the references by
    adapter (a single file, no `adapters-common.md`) goes whole with a
    warning, with or without a model identified.
    """
    monkeypatch.setattr(skills_module, "MAX_SKILL_TOKENS", 30_000)
    references = skills_dir_copy / "foundation-forecasting" / "references"
    parameters = "".join(
        file.read_text(encoding="utf-8") for file in sorted(references.iterdir())
    )
    shutil.rmtree(references)
    references.mkdir()
    (references / "adapter-parameters.md").write_text(parameters, encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="skforecast_ai.llm.skills"):
        result = select_skills(task_type="foundation", question="general question")

    assert result == ["foundation-forecasting"]
    assert load_skill(result[0]).endswith(parameters)
    assert len(caplog.records) == 1
    assert "['adapters-common.md'] not found" in caplog.records[0].getMessage()


def test_select_skills_foundation_missing_adapter_file_within_a_small_budget(
    skills_dir_copy, caplog
):
    """
    Test that, with a missing adapter file and a budget that does not hold
    the whole skill, foundation-forecasting falls back to its SKILL.md with
    the common reference, which is there, instead of being dropped.
    """
    references = skills_dir_copy / "foundation-forecasting" / "references"
    (references / "adapter-chronos3.md").unlink()

    with caplog.at_level(logging.WARNING, logger="skforecast_ai.llm.skills"):
        result = select_skills(
            task_type        = ["single_series", "foundation"],
            question         = "Why was this model chosen?",
            token_budget     = 17_000,
            foundation_model = "amazon/chronos-3-small",
        )

    # choosing-a-forecaster (4712) and the SKILL.md with the common
    # reference (about 11500) fit; the whole skill (about 25000) does not.
    assert result == ["choosing-a-forecaster", FOUNDATION_COMMON]
    assert len(caplog.records) == 1


# ---------------------------------------------------------------------------
# select_skills: the adapters of skforecast and the bundled skill
# ---------------------------------------------------------------------------

# How a person names each adapter in a question. Every adapter skforecast
# registers must be here: the test below fails until a new one is.
ADAPTER_QUESTIONS = {
    "ChronosAdapter": "Is Chronos a good choice?",
    "Chronos3Adapter": "Is Chronos-3 a good choice?",
    "TimesFM25Adapter": "Is TimesFM 2.5 a good choice?",
    "TimesFM3Adapter": "Is TimesFM 3.0 a good choice?",
    "TiRex2Adapter": "Is TiRex a good choice?",
    "MoiraiAdapter": "Is Moirai a good choice?",
    "TabICLAdapter": "Is TabICL a good choice?",
    "TabPFNAdapter": "Is TabPFN-TS a good choice?",
    "T0Adapter": "Is T0 a good choice?",
    "NoriAdapter": "Is Nori a good choice?",
    "TSICLAdapter": "Is TS-ICL a good choice?",
    "TimestralAdapter": "Is Timestral a good choice?",
    "TimeH2OAdapter": "Is TimeH2O a good choice?",
    "ChakraTSAdapter": "Is ChakraTS a good choice?",
    "CIprotoAdapter": "Is ci-proto a good choice?",
}


def test_select_skills_every_adapter_of_skforecast_has_its_reference_file():
    """
    Test that every adapter skforecast registers has its reference file in
    the bundled foundation-forecasting skill, named after the adapter class
    as `select_skills` expects, with the model ID prefixes of the adapter
    in its first 10 lines, and that the common reference is there. It fails
    when skforecast adds an adapter and the skills are not synced, or
    renames the files.
    """
    references = (
        skills_module._SKILLS_DIR / "foundation-forecasting" / "references"
    )
    adapters = list_adapters()

    assert (references / "adapters-common.md").is_file()
    for info in adapters:
        file = references / f"adapter-{info.adapter.removesuffix('Adapter').lower()}.md"
        assert file.is_file(), f"No reference file for {info.adapter}: {file.name}"
        head = "\n".join(file.read_text(encoding="utf-8").splitlines()[:10])
        for prefix in info.model_id_prefixes:
            assert prefix in head, f"{file.name} does not name {prefix}"
    # No file of an adapter that skforecast does not register: a question
    # could never get it.
    assert sorted(file.name for file in references.glob("adapter-*.md")) == sorted(
        f"adapter-{info.adapter.removesuffix('Adapter').lower()}.md"
        for info in adapters
    )


def test_select_skills_every_adapter_of_skforecast_is_recognized_in_a_question():
    """
    Test that every adapter skforecast registers is recognized in a question
    that names its model as a person writes it (`ADAPTER_QUESTIONS`, which
    must list every adapter), in one that quotes each of its model ID
    prefixes, and as the model of a plan, and that each one gets the file
    of that adapter. It fails when skforecast adds an adapter whose name
    the questions do not recognize.
    """
    adapters = list_adapters()
    assert sorted(ADAPTER_QUESTIONS) == sorted(info.adapter for info in adapters)

    for info in adapters:
        reference = f"adapter-{info.adapter.removesuffix('Adapter').lower()}.md"
        questions = [
            ADAPTER_QUESTIONS[info.adapter],
            f"Is {info.default_model_id} a good choice?",
            *[f"Can I use {prefix} instead?" for prefix in info.model_id_prefixes],
        ]
        for question in questions:
            result = select_skills(task_type="foundation", question=question)
            assert len(result) == 1
            assert reference in result[0].split("+"), (
                f"{info.adapter} not recognized in {question!r}: {result}"
            )
        of_plan = select_skills(
            task_type        = "foundation",
            question         = "general question",
            foundation_model = info.default_model_id,
        )
        assert of_plan == [f"{FOUNDATION_COMMON}+{reference}"]


@pytest.mark.parametrize(
    "question",
    [
        "Is this a prototype of the final model?",
        "Why does the h2o dataset have a trend?",
        "Is the minority class of the series a problem?",
        "What is a chronological split?",
    ],
    ids=["prototype", "h2o dataset", "minority", "chronological"],
)
def test_select_skills_foundation_no_adapter_on_words_close_to_a_model_name(
    question,
):
    """
    Test that words close to the name of a foundation model do not add the
    file of an adapter to foundation-forecasting.
    """
    result = select_skills(task_type="foundation", question=question)

    assert result == [FOUNDATION_COMMON]


def test_select_skills_skill_md_alone_when_the_whole_skill_does_not_fit():
    """
    Test that a skill that does not fit the budget whole is selected as its
    SKILL.md alone when that fits, and is dropped when neither fits.
    """
    question = "How do I tune context_length with a bayesian search?"
    foundation = len(load_skill(FOUNDATION_COMMON)) // 4
    skill_md = len(
        load_skill("hyperparameter-optimization/SKILL.md")
    ) // 4

    result = select_skills(
        task_type    = "foundation",
        question     = question,
        token_budget = foundation + skill_md,
    )
    assert result == [
        FOUNDATION_COMMON,
        "hyperparameter-optimization/SKILL.md",
    ]

    result = select_skills(
        task_type    = "foundation",
        question     = question,
        token_budget = foundation + skill_md - 1,
    )
    assert result == [FOUNDATION_COMMON]


def test_select_skills_first_skill_that_does_not_fit_ends_the_selection():
    """
    Test that a less foundational skill that would fit is not selected
    after a more foundational one that fits in neither form, so the
    trimming never favours the end of the priority order.
    """
    budget = _SKILL_TOKEN_ESTIMATES["choosing-a-forecaster"] + 10

    result = select_skills(
        task_type    = "single_series",
        question     = "Is there drift in production?",
        token_budget = budget,
    )

    assert result == ["choosing-a-forecaster"]


# ---------------------------------------------------------------------------
# estimate_prompt_tokens
# ---------------------------------------------------------------------------

def test_estimate_prompt_tokens_basic():
    """
    Test that estimate_prompt_tokens returns the sum of static prompt
    plus skill estimates.
    """
    result = estimate_prompt_tokens(
        skills=["choosing-a-forecaster"],
        include_reference=False,
    )
    assert result == (
        _STATIC_PROMPT_TOKEN_ESTIMATE
        + _SKILL_TOKEN_ESTIMATES["choosing-a-forecaster"]
    )


def test_estimate_prompt_tokens_with_reference():
    """
    Test that estimate_prompt_tokens adds exactly the reference estimate
    when include_reference=True.
    """
    base = estimate_prompt_tokens(
        skills=["choosing-a-forecaster"],
        include_reference=False,
    )
    result = estimate_prompt_tokens(
        skills=["choosing-a-forecaster"],
        include_reference=True,
    )
    assert result == base + _REFERENCE_TOKEN_ESTIMATE


def test_estimate_prompt_tokens_multiple_skills():
    """
    Test that estimate_prompt_tokens sums all skill estimates.
    """
    skills = ["choosing-a-forecaster", "forecasting-single-series"]
    result = estimate_prompt_tokens(skills=skills, include_reference=False)
    assert result == (
        _STATIC_PROMPT_TOKEN_ESTIMATE
        + sum(_SKILL_TOKEN_ESTIMATES[s] for s in skills)
    )


def test_estimate_prompt_tokens_skill_md_alone():
    """
    Test that a skill named with the suffix '/SKILL.md' counts the
    characters of its SKILL.md divided by 4, not the whole skill.
    """
    skill_md = load_skill("hyperparameter-optimization/SKILL.md")

    result = estimate_prompt_tokens(
        skills=["hyperparameter-optimization/SKILL.md"],
        include_reference=False,
    )

    assert result == _STATIC_PROMPT_TOKEN_ESTIMATE + len(skill_md) // 4
    assert len(skill_md) // 4 < _SKILL_TOKEN_ESTIMATES["hyperparameter-optimization"]


def test_estimate_prompt_tokens_skill_md_with_references():
    """
    Test that a skill named with reference files after its SKILL.md is
    estimated from the files `load_skill` loads for it, not from the table
    of whole skills, so a sync cannot leave the figure out of date.
    """
    references_dir = (
        skills_module._SKILLS_DIR / "foundation-forecasting" / "references"
    )
    skill_md = len(load_skill("foundation-forecasting/SKILL.md"))
    common = len((references_dir / "adapters-common.md").read_text(encoding="utf-8"))
    chronos = len((references_dir / "adapter-chronos3.md").read_text(encoding="utf-8"))
    separators = len(
        "\n\n---\n\n## Reference: adapters-common.md\n\n"
        "\n\n---\n\n## Reference: adapter-chronos3.md\n\n"
    )

    result = estimate_prompt_tokens([FOUNDATION_CHRONOS])

    assert result == (
        _STATIC_PROMPT_TOKEN_ESTIMATE
        + (skill_md + common + chronos + separators) // 4
    )
    assert result < estimate_prompt_tokens(["foundation-forecasting"])


def test_estimate_prompt_tokens_unknown_skill_uses_default():
    """
    Test that estimate_prompt_tokens falls back to the 5000-token default
    for an unknown skill name (not present in _SKILL_TOKEN_ESTIMATES).
    """
    result = estimate_prompt_tokens(
        skills=["this-skill-does-not-exist"],
        include_reference=False,
    )
    assert result == _STATIC_PROMPT_TOKEN_ESTIMATE + 5000


def test_estimate_prompt_tokens_empty_skills():
    """
    Test that estimate_prompt_tokens with empty skills returns only the
    static prompt estimate.
    """
    result = estimate_prompt_tokens(skills=[], include_reference=False)
    assert result == _STATIC_PROMPT_TOKEN_ESTIMATE


# ---------------------------------------------------------------------------
# Integration: the budgeted selection fits the Ollama window
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "task_type",
    ["single_series", "multi_series", "multivariate", "statistical",
     "foundation", None],
    ids=lambda v: f"task_type={v}",
)
@pytest.mark.parametrize("include_reference", [False, True], ids=["no_ref", "ref"])
def test_budgeted_selection_fits_the_ollama_window(task_type, include_reference):
    """
    Test that the budgeted selection never overflows the local context
    window, which is the guarantee the assistant relies on: skills grow
    with every upstream sync, so only the budgeted path can be trusted to
    keep the prompt inside the window.
    """
    context_tokens = 4_000
    budget = compute_skill_token_budget(
        max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
        context_tokens     = context_tokens,
        include_reference  = include_reference,
    )
    skills = select_skills(
        task_type    = task_type,
        question     = "Explain this plan and how to tune and backtest it",
        token_budget = budget,
    )

    total = (
        estimate_prompt_tokens(skills=skills, include_reference=include_reference)
        + context_tokens
        + RESERVED_RESPONSE_TOKENS
    )
    assert total <= OLLAMA_MAX_CONTEXT_TOKENS, (
        f"task_type={task_type!r} uses {total} tokens "
        f"(window: {OLLAMA_MAX_CONTEXT_TOKENS}). Skills: {skills}"
    )
    assert skills, "A modest context must still leave room for one skill"


# A question that trips every keyword pattern at once, which is the largest
# selection the routing table can produce.
ALL_TOPICS_QUESTION = (
    "lags acf backtest refit hyperparameter optuna prediction interval quantile "
    "metric mase rolling window features select_features rfecv drift monitor "
    "naive baseline traceback debug what parameters does it take signature api"
)


@pytest.mark.parametrize(
    "task_type",
    ["single_series", "multi_series", "multivariate", "statistical",
     "foundation", None],
    ids=lambda v: f"task_type={v}",
)
@pytest.mark.parametrize("include_reference", [False, True], ids=["no_ref", "ref"])
def test_worst_reachable_selection_fits_the_smallest_window(
    task_type, include_reference
):
    """
    Test that the largest selection the routing table can produce, budgeted
    as `ask()` budgets it, never goes above `MAX_SKILL_TOKENS` and still
    leaves room for the answer in the smallest supported window, with and
    without the API reference.

    Asserting a ceiling on the whole inventory would test a combination
    `select_skills` never returns, and would go red on any upstream sync
    that merely writes more documentation. This asserts what the caller
    can actually be served.
    """
    context_tokens = 1_500
    budget = compute_skill_token_budget(
        max_context_tokens = OLLAMA_MAX_CONTEXT_TOKENS,
        context_tokens     = context_tokens,
        include_reference  = include_reference,
    )
    skills = select_skills(
        task_type    = task_type,
        question     = ALL_TOPICS_QUESTION,
        token_budget = budget,
    )

    skill_tokens = estimate_prompt_tokens(skills) - _STATIC_PROMPT_TOKEN_ESTIMATE
    assert skill_tokens <= MAX_SKILL_TOKENS, (
        f"task_type={task_type!r} selects {skill_tokens} tokens of skills "
        f"(cap: {MAX_SKILL_TOKENS}). Skills: {skills}"
    )

    total = (
        estimate_prompt_tokens(skills=skills, include_reference=include_reference)
        + context_tokens
        + RESERVED_RESPONSE_TOKENS
    )
    assert total <= OLLAMA_MAX_CONTEXT_TOKENS, (
        f"task_type={task_type!r} needs {total} tokens "
        f"(window: {OLLAMA_MAX_CONTEXT_TOKENS}). Skills: {skills}"
    )


def test_select_skills_applies_the_cap_without_an_explicit_budget():
    """
    Test that `MAX_SKILL_TOKENS` is enforced even when no budget is passed,
    so a direct call with a question that matches many topics is never
    sent unbounded.
    """
    uncapped = select_skills(
        task_type="single_series", question=ALL_TOPICS_QUESTION
    )

    skill_tokens = estimate_prompt_tokens(uncapped) - _STATIC_PROMPT_TOKEN_ESTIMATE
    assert skill_tokens <= MAX_SKILL_TOKENS
    assert uncapped[0] == "choosing-a-forecaster"
    # The question matches every pattern, so the cap must have dropped the
    # lowest-priority matches.
    assert "complete-api-reference" not in uncapped


def test_skill_inventory_matches_the_skills_directory():
    """
    Test that `ALL_SKILLS` and `_SKILL_TOKEN_ESTIMATES` describe exactly
    the skills present on disk.

    `tools/ai/sync_skforecast_assets.py` refreshes `skills/` by deleting the
    directory and rewriting it from the pinned skforecast release, so a
    renamed or newly added skill upstream leaves both constants stale. A
    removed skill then raises `FileNotFoundError` at request time, and an
    added one is simply never selectable. The sync rewrites
    `_SKILL_TOKEN_ESTIMATES` itself; `ALL_SKILLS` is updated by hand.
    """
    from skforecast_ai.llm.skills import ALL_SKILLS, _SKILLS_DIR

    on_disk = {
        path.name for path in _SKILLS_DIR.iterdir()
        if path.is_dir() and (path / "SKILL.md").exists()
    }

    assert set(ALL_SKILLS) == on_disk
    assert set(_SKILL_TOKEN_ESTIMATES) == on_disk


def test_skill_inventory_follows_the_upstream_order():
    """
    Test that `ALL_SKILLS` holds each skill exactly once, in the canonical
    order published upstream as `SKILL_ORDER`.

    The order is the routing priority used to trim a selection to budget,
    so an upstream reordering that set comparison would not catch must
    still be reviewed deliberately.
    """
    from skforecast_ai.llm.skills import ALL_SKILLS

    assert ALL_SKILLS == [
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
    assert len(set(ALL_SKILLS)) == len(ALL_SKILLS)


def test_select_skills_output_follows_the_inventory_order():
    """
    Test that a selection is returned in `ALL_SKILLS` order regardless of
    the order the keyword patterns matched in.
    """
    from skforecast_ai.llm.skills import ALL_SKILLS

    result = select_skills(
        task_type="single_series",
        question=(
            "Which metric should I use to check the model beats a naive "
            "baseline, and how do I tune it and get prediction intervals?"
        ),
    )

    names = [s.removesuffix("/SKILL.md") for s in result]
    assert names == sorted(names, key=ALL_SKILLS.index)
    assert "baseline-forecasting" in names


# ---------------------------------------------------------------------------
# Logging: skill selection logs at debug level
# ---------------------------------------------------------------------------

def test_select_skills_logs_debug(caplog):
    """
    Test that select_skills emits a DEBUG log with the final skill list.
    """
    import logging

    with caplog.at_level(logging.DEBUG, logger="skforecast_ai.llm.skills"):
        select_skills(task_type="single_series", question="general question")

    assert any("select_skills" in record.message for record in caplog.records)
    assert any("choosing-a-forecaster" in record.message for record in caplog.records)


def test_select_skills_no_trimmed_log_for_the_foundation_adapter_form(caplog):
    """
    Test that foundation-forecasting sent with the files of the adapters of
    the question is not logged as trimmed: it is the form the selection
    asks for, not one the budget imposed.
    """
    with caplog.at_level(logging.INFO, logger="skforecast_ai.llm.skills"):
        select_skills(
            task_type        = "foundation",
            question         = "How do I backtest this model?",
            foundation_model = "amazon/chronos-3-small",
        )

    assert not any("trimmed" in record.message.lower() for record in caplog.records)


def test_select_skills_logs_info_when_foundation_gives_up_references(caplog):
    """
    Test that select_skills emits an INFO log when the budget makes
    foundation-forecasting give up a reference file, with the form it is
    sent in.
    """
    with caplog.at_level(logging.INFO, logger="skforecast_ai.llm.skills"):
        result = select_skills(
            task_type        = "foundation",
            question         = "Why was this model chosen?",
            token_budget     = 7_000,
            foundation_model = "amazon/chronos-3-small",
        )

    # The SKILL.md alone (6196) fits; with the common reference it does not.
    assert result == ["foundation-forecasting/SKILL.md"]
    assert [record.getMessage() for record in caplog.records] == [
        "Skills trimmed to budget (7000 tokens): kept "
        "['foundation-forecasting/SKILL.md'], dropped []"
    ]


def test_select_skills_logs_info_when_trimmed(caplog):
    """
    Test that select_skills emits an INFO log when skills are trimmed
    due to token budget.
    """
    import logging

    with caplog.at_level(logging.INFO, logger="skforecast_ai.llm.skills"):
        select_skills(
            task_type="single_series",
            question="prediction intervals and hyperparameter tuning",
            token_budget=5000,
        )

    assert any("trimmed" in record.message.lower() for record in caplog.records)
