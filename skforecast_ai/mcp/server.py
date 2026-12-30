################################################################################
#                                 MCP server                                   #
#                                                                              #
# The deterministic workflow of ForecastingAssistant as tools for agents       #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import ast
import copy
import errno
import functools
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import threading
import warnings
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable, Iterable
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, get_args, get_origin
import anyio
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.mcpserver.tools import Tool
from mcp.server.mcpserver.utilities.func_metadata import FuncMetadata
from mcp.types import ToolAnnotations
from pydantic import ConfigDict, Field, ValidationError
from .. import __version__
from .._constants import (
    DEFAULT_FOUNDATION_MODEL_ID,
    FORECASTER_TASK_TYPES,
    LONG_INFERENCE_WINDOWS,
    LONG_TRAINING_FITS,
    ML_TASK_TYPES,
)
from .._validation import missing_estimator_package, missing_package_message
from ..exceptions import (
    CostNotConfirmedError,
    DataContentError,
    IntervalCoverageWarning,
    InvalidInputError,
    MissingBackendWarning,
    SkforecastAIError,
)
from ..llm.skills import (
    SKILL_MD_ONLY_SUFFIX,
    load_skill,
    skforecast_docs_version,
    skill_references,
)
from . import _inputs
from ._errors import (
    ServerError,
    add_details,
    argument_error_payload,
    attach_details,
    candidate_failure_text,
    failure_text,
    tool_error,
)
from . import _preload
from ._foundation import (
    ModelPolicy,
    check_allow_models,
    install_advice,
    missing_dependency_error,
)
from ._inputs import AllowedDir
from ._runtime import (
    MAX_NOTICE_CHARS,
    CallControl,
    build_notices,
    notice_text,
    run_call,
)
from ._store import Entry, Store, estimate_nbytes
from .models import (
    CALENDAR_FEATURES_DESCRIPTION,
    DIFFERENTIATION_DESCRIPTION,
    DROPNA_DESCRIPTION,
    ESTIMATOR_DESCRIPTION,
    ESTIMATOR_KWARGS_DESCRIPTION,
    FORECASTER_DESCRIPTION,
    INTERVAL_DESCRIPTION,
    LAGS_DESCRIPTION,
    METRIC_DESCRIPTION,
    STEPS_DESCRIPTION,
    TARGET_TRANSFORMER_DESCRIPTION,
    USE_EXOG_DESCRIPTION,
    WINDOW_FEATURES_DESCRIPTION,
    CalendarFeatureName,
    CandidateArg,
    CodeResult,
    FailureResult,
    ForecasterName,
    Interval,
    Metric,
    ObjectInfo,
    ObjectKind,
    ObjectList,
    RefinePlanArgs,
    SERVER_SKILL,
    SkillName,
    SkillResult,
    TargetTransformer,
    ToolNotice,
    ToolResult,
    WindowFeatures,
)

# The core (the assistant, the recommendation, the execution) loads pandas,
# scikit-learn, scipy and skforecast, most of the start of the server: every
# function imports what it needs from it, so the server answers `initialize`
# and `tools/list` without them, and `_preload` imports them in a background
# thread that `run_server` starts as it starts serving. Every tool but
# `get_skill`, which only reads files of the package, waits for it, and
# starts it when nothing did (`create_server`).
if TYPE_CHECKING:
    from ..assistant import ForecastingAssistant
    from ..schemas import ComparisonCost

logger = logging.getLogger("skforecast_ai.mcp")

# Holds the skill of the server, apart from those synced from skforecast.
_SERVER_SKILLS_DIR = Path(__file__).resolve().parent / "skills"

# Longest summary, code and failure a response carries; the full text goes
# to a file.
MAX_SUMMARY_CHARS = 20_000
MAX_CODE_CHARS = 20_000
MAX_FAILURE_CHARS = 20_000

# Keyword arguments of a foundation model the server accepts: the ones that
# only change how the model reads the history. The adapters of skforecast
# take others that leave the machine or the model repository (TabPFN
# `mode='client'` sends the data to a remote service, TSICL
# `checkpoint_version` names a file to download) or that take Python
# objects, which a tool cannot pass.
FOUNDATION_KWARGS = frozenset({
    "context_length",
    "cross_learning",
    "point_estimate",
    "max_horizon",
    "add_calendar_features",
    "n_fourier_terms",
})

DEFAULT_MAX_OBJECTS = 256
DEFAULT_MAX_MEMORY_MB = 1024
DEFAULT_MAX_FILE_MB = 256

# Descriptors looked at for duplicates of the pipe of a client that went
# away: the server opens a handful, far below this.
_MAX_DESCRIPTORS = 256

# Bounds that `TimeSeriesFold` checks, so a value out of them is reported as
# an invalid argument rather than as an error of skforecast.
Count = Annotated[int, Field(ge=1)]
NonNegative = Annotated[int, Field(ge=0)]

# Metrics scaled by the error of a naive forecast, as the columns of the
# metrics of a backtest, a forecast and a leaderboard name them.
SCALED_METRICS = frozenset({
    "mean_absolute_scaled_error",
    "root_mean_squared_scaled_error",
})

# Hint of an error of `profile` about the content of the file.
DATA_PROBLEM_HINT = (
    "This is a problem of the file of the user, and how to solve it is their "
    "decision. Tell them every problem the message names and ask before "
    "writing a corrected copy; never change their file."
)

# The only values of the future an agent may write, and how it keeps only
# those columns: `use_exog` takes all of them or none. A closed list, and no
# estimates: the server measures a plan with the actual values of its
# columns, so it cannot measure one that forecasts with estimated ones.
CALENDAR_EXOG_NOTE = (
    "The only values you may write are official holidays and what the date "
    "alone gives (weekend, day of month). To use only those columns, call "
    "`profile` again with them in `exog_columns`, then `plan` and `create_cv`, "
    "write their future values in a new file, and tell the user you wrote it."
)

# Hint of `forecast` when the plan uses exogenous variables and no file of
# future values was given. The message of the library offers `test_size`,
# right in Python and wrong here: an agent runs the evaluation and reports
# it as the forecast, or writes the file itself. The hint arrives after the
# backtest of the plan, so it also asks to measure the plan built without
# the exogenous variables: agents forecast with it and gave the accuracy of
# the other one.
FUTURE_EXOG_HINT = (
    "Only the user has the future values: never write, copy or estimate them "
    "yourself. Ask the user for a CSV file with them, or build the plan again "
    "with `use_exog: false` and tell the user the exogenous variables were "
    "left out, also when nobody can answer. Measure that new plan before "
    "forecasting, on the same folds with `backtest(cv_id, plan_id)`, and "
    "report its accuracy, not that of the plan with exogenous variables. Do "
    "not pass `test_size`: it evaluates dates already in the data, which is "
    "not the forecast the user asked for. "
    f"{CALENDAR_EXOG_NOTE}"
)

# What an agent says when it changes the estimator because of the missing
# values: the model switched it and did not tell, in the hint and in the
# notice of `create_cv`.
SWITCH_ESTIMATOR_NOTE = (
    "if you switch to it, say in your answer that you changed the estimator "
    "and why"
)

# Hint of `backtest`, `compare` and `forecast` for an error of the library
# about the values of the data (missing values a prediction reads, final
# rows without a target). The message says what would solve it, and an agent
# does it without asking: it fills the values in, or changes the estimator
# and does not tell.
# The estimator is the one the message names: the rules choose it for the
# data (`select_nan_tolerant_estimator`), and a message names one only when
# it avoids that error (a missing value inside a test fold is no error: the
# metrics leave it out). With the differentiation it avoids it only in a
# plan without it, which the message says too.
DATA_VALUES_HINT = (
    "The values the message names are data of the user: do not fill in, drop "
    "or write any of them yourself, and ask before a corrected copy is "
    "written. Say in your answer that this call failed and why. Only when the "
    "message names an estimator that accepts missing values does changing the "
    "plan as the message says avoid this error without touching the data: "
    f"{SWITCH_ESTIMATOR_NOTE}."
)

# Hint of `forecast` for an error of the library about the file of future
# exogenous values.
EXOG_FILE_HINT = (
    "The file of future values is the user's: tell them what the message "
    "says and let them correct it. Never write or change those values "
    "yourself, except in a file of yours with only official holidays and "
    "what the date alone gives."
)

# The instructions of a server, with the directory it reads in place of
# `{allowed_dir}`. Claude Code cuts them at 4096 characters (2048 before
# 2.1.296), with the path of the directory included, so what matters most
# goes first and the rest is left to the skill, the schemas and the notices.
INSTRUCTIONS = """\
Deterministic time series forecasting with skforecast: every decision comes \
from rules, never from a language model.

The server reads CSV files only inside '{allowed_dir}' (subdirectories \
included). Tools take absolute paths: build that of a file the user names by a \
relative path or by its name from that directory, without searching the file \
system. When the file is outside it, stop and answer the user: only they can \
copy it there or restart the server with another `--allow-dir`. Never copy, \
move or rewrite it into that directory yourself.

Workflow: `profile` -> `plan` with a horizon (`steps`) -> optionally \
`refine_plan` -> `create_cv` -> `backtest` -> optionally `compare` -> \
`forecast`. Each tool returns an `id`, which later tools take.

Rules (the skforecast-ai-forecasting skill has the rest):
1. Never modify the user's data, nor write data for them: future values of \
exogenous variables come from the user, or the plan leaves them out \
(`use_exog: false`) and you say so, also when nobody can answer. You may write \
only official holidays and what the date alone gives (weekend, day of month): \
say so. If the CSV has a problem, tell the user; only with their permission \
write a corrected copy in the allowed directory under a new name and profile \
it.
2. Cost: read `cost` of `create_cv` before running. Before a run above 50 \
estimator fits (a `compare`: all its candidates together), stop: tell the user \
the number of fits and the cheaper strategies its `CostNotice` names and run \
the expensive one only if they choose it, passing that number as \
`confirm_cost`. Asking to retrain is not that choice.
3. Report what was measured. Never invent a number, nor derive one: no \
percentage, ratio or difference that a response does not give. Never say why: \
give no cause, even hedged, for a ranking, a metric or the shape of a \
forecast.
4. Read `notices` before reporting and tell the user about data problems \
(missing dates, rows without target) and plan warnings.
5. Before answering a general question about forecasting or skforecast, or \
writing its code, read the skill on it (`get_skill`, or loaded by your \
client): not from memory. The server does not search hyperparameters (it \
compares the candidates you list) or select features. Asked for something it \
does not do, say so in one sentence and go on with skforecast code, from the \
script of `get_code`; if you cannot run it, give it to the user. No other \
library unless they ask. Rules 1 to 3 hold for your code (count every fit of a \
search), which prints no rows of data. Neither server nor skills detect \
anomalies: say so and stop unless they insist.
6. Trust: a `compare` whose winner beats the baseline > a `backtest` > a \
`forecast` with `test_size` (one window) > a `forecast` of the future (no \
error measure). Without a baseline (several series, a target with gaps, an \
asymmetric interval), judge each series by `mean_absolute_scaled_error` in the \
CSV of metrics (below 1 beats repeating the previous value, not a seasonal \
naive forecast) and name the worst one.
7. Foundation models other than the default (Chronos-3) have their own license \
and size: tell the user before choosing one. State a license only as a notice \
or an error gives it.

Data in a database or a warehouse: you can export it. Ask the user before \
writing the file, then run a command that writes the query straight into a new \
CSV file in that directory, one row per date (and series). Never print nor \
write the rows yourself: when your only access returns them to you, ask the \
user for the export. Check that no row was cut (`bq query` returns 100 unless \
`--max_rows` says more).

Responses hold no rows of data: those go to CSV files (`files`). Messages, \
tracebacks and scripts can still show you names of columns and series, a few \
values and the path of the file. Errors: act on `code` and `field`, follow \
`hint`.\
"""


def _instructions(allowed: AllowedDir) -> str:
    """
    Instructions of a server that reads a directory. They name it: an agent
    that does not know it searches the file system for the files the user
    names by a relative path.
    """

    return INSTRUCTIONS.format(allowed_dir=allowed.path)


def _leave_to_user(
    exc: SkforecastAIError,
    hints: dict[str, str],
    kind: type[SkforecastAIError] = DataContentError,
) -> None:
    """
    Give an error of the library that has no hint the one of the server for
    its field, when the error is of the kind the hints are for.

    The content of a file of the user is at fault, not an argument: the
    message says how to fix it, which an agent does on its own unless it is
    told whose decision that is. An argument the agent got wrong has the
    same field and is its own to correct, so it gets none of these hints.

    Parameters
    ----------
    exc : SkforecastAIError
        Error raised by the core, changed in place.
    hints : dict
        Hint by field of the Python API (`'data'`, `'exog'`).
    kind : type, default DataContentError
        Class of the errors that get a hint: by default those the core
        raises for the content of the data or of the future exogenous
        variables.

    Returns
    -------
    None
    """

    if exc.hint is None and exc.field in hints and isinstance(exc, kind):
        exc.hint = hints[exc.field]


def _shown_columns(columns: list[str], limit: int = 5) -> str:
    """
    The first names of a list of columns, quoted, and how many there are
    when some are not shown.
    """

    shown = ", ".join(repr(column) for column in columns[:limit])
    if len(columns) > limit:
        shown += f" (first {limit} of {len(columns)})"

    return shown


def _exog_notices(
    plan: Any,
    profile: Any,
    forecast: bool,
    subject: str = "This plan",
) -> list[ToolNotice]:
    """
    Notice about the exogenous columns of the data: on a plan that uses
    them, that `forecast` needs their future values from the user; on a
    forecast of a plan that does not, that they were left out. `compare`
    gives the notice of a plan for the plan of its winner.

    The hint of `forecast` arrives after an agent wrote the file of future
    values itself, which it does as soon as the summary of the plan names
    that file; and an agent that leaves the columns out seldom says so.
    The notice of a plan names the columns its script reads
    (`used_exog_columns`): not the categorical ones that ForecasterStats
    or a foundation model without categorical covariates leaves out, which
    `forecast` rejects in the file of a foundation model.

    Parameters
    ----------
    plan : ForecastPlan
        Plan built, or plan the forecast ran.
    profile : ForecastingProfile
        Profile the plan comes from.
    forecast : bool
        Whether the notice is for a forecast (True) or for a plan (False).
    subject : str, default 'This plan'
        Words that name the plan in the notice of a plan.

    Returns
    -------
    notices : list of ToolNotice
        One notice, or none: a plan without exogenous variables (or whose
        model reads none of the columns), a forecast that uses them, or
        data without exogenous columns.
    """

    from .._future_exog import used_exog_columns

    if plan.use_exog == forecast:
        return []
    columns = (
        list(profile.data_profile.exog_columns) if forecast
        else used_exog_columns(plan, profile.data_profile)
    )
    if not columns:
        return []
    if forecast:
        shown = _shown_columns(columns)
        return [
            ToolNotice(
                source   = "plan",
                category = "ExogLeftOutNotice",
                message  = (
                    f"Say in your answer that this forecast does not use the "
                    f"exogenous columns of the data ({shown}): its plan has "
                    f"`use_exog: false`."
                ),
                count    = 1,
            )
        ]

    # Long names are shown in part rather than cutting the end of the
    # notice, which says what the agent may write.
    for limit in (5, 3, 1):
        message = (
            f"{subject} uses the exogenous columns "
            f"{_shown_columns(columns, limit)}: `forecast` needs their future "
            f"values, which only the user has, in a CSV file (`exog_path`). "
            f"Never write that file yourself: ask the user for it, or use "
            f"`use_exog: false` and tell them those columns were left out, "
            f"also when nobody can answer. {CALENDAR_EXOG_NOTE}"
        )
        if len(message) <= MAX_NOTICE_CHARS:
            break

    return [
        ToolNotice(
            source   = "plan",
            category = "FutureExogNotice",
            message  = message,
            count    = 1,
        )
    ]


def _observed_exog_notices(
    plans: dict[str, Any],
    profile: Any,
    run: str,
) -> list[ToolNotice]:
    """
    Notice of `backtest`, `compare` and `forecast` with `test_size` that the
    error was measured with the actual values of the exogenous columns, so
    it stands for a forecast only when those values will be known.

    It is a condition and not a problem: they often are known (holidays,
    prices set in advance), or the user already gave them. So the notice
    does not say that the error of the forecast will be larger, and gives
    the way to measure the other case, never that of writing the values.

    Parameters
    ----------
    plans : dict
        Plans that ran, by the name of their row in a comparison. The key
        is not shown for a backtest or a forecast, which run one plan.
    profile : ForecastingProfile
        Profile the plans come from.
    run : str
        `'backtest'`, `'compare'` or `'forecast'`.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'runtime'`) with the columns the models read
        (`used_exog_columns`) and, in a comparison, the rows that read them;
        none when no model reads any.
    """

    from .._future_exog import used_exog_columns

    read = {
        name: used_exog_columns(plan, profile.data_profile)
        for name, plan in plans.items()
    }
    rows = [name for name, columns in read.items() if columns]
    if not rows:
        return []
    # Two rows can read different columns: those of any, as the data has them.
    columns = [
        column for column in profile.data_profile.exog_columns
        if any(column in read[name] for name in rows)
    ]

    def message_of(n_rows: int, n_columns: int) -> str:
        shown = _shown_columns(columns, n_columns)
        if run == "compare":
            measured = (
                f"The errors of the rows {_shown_columns(rows, n_rows)} were "
                f"measured with the actual values of the exogenous columns "
                f"they read ({shown}): they hold"
            )
            others = (
                " The other rows that ran read none."
                if len(rows) < len(plans) and n_rows >= len(rows) else ""
            )
            measure = (
                "those candidates without them: `compare` with this `cv_id` "
                "and `use_exog: false` in the `config` of each one"
            )
        else:
            # A forecast that gets here is the one of `HoldoutEvaluationNotice`.
            name = "backtest" if run == "backtest" else "evaluation"
            measured = (
                f"The error of this {name} was measured with the actual values "
                f"of the exogenous columns {shown}: it holds"
            )
            others = ""
            again = (
                "on the same folds: `backtest` with this `cv_id` and the new "
                "`plan_id`" if run == "backtest" else "with the same `test_size`"
            )
            measure = (
                f"the plan without them (`refine_plan` with `use_exog: "
                f"false`), {again}"
            )
        return (
            f"{measured} for a forecast of the future only if those values will "
            f"be known when it is made.{others} Give that condition with the error, "
            f"unless the user already gave you their future values. If they "
            f"will not be known, also measure {measure}."
        )

    # Long names are shown in part rather than cutting the end of the
    # notice, which says what to do.
    for n_rows, n_columns in ((len(rows), 5), (5, 5), (3, 3), (1, 1)):
        message = message_of(n_rows, n_columns)
        if len(message) <= MAX_NOTICE_CHARS:
            break

    return [
        ToolNotice(
            source   = "runtime",
            category = "ObservedExogNotice",
            message  = message,
            count    = 1,
        )
    ]


def _missing_values_notices(plan: Any, profile: Any) -> list[ToolNotice]:
    """
    Notice of `create_cv` for a plan whose backtest can fail on the missing
    values of the data (see `backtest_missing_values`). The warning of the
    library that comes with it says when the backtest fails and what avoids
    it (`impute the target to backtest every fold`), which is right for
    whoever owns the data and an order for an agent: it fills the values in
    without asking, switches the estimator before the backtest says it
    helps, or skips the backtest and forecasts without telling. This notice
    carries the rule of `DATA_VALUES_HINT`, one call before the error that
    has it, with the estimator of the warning and what it does not avoid.

    Parameters
    ----------
    plan : ForecastPlan
        Plan the strategy was built for.
    profile : ProfileResult
        Profile the plan was built from.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'data'`), or none when the backtest cannot fail
        for that reason.
    """

    from ..recommendation.missing_values import (
        TOLERANT_ESTIMATOR_SCOPE,
        backtest_missing_values,
        tolerant_estimator_phrase,
    )

    missing_values = backtest_missing_values(plan, profile.data_profile)
    if missing_values is None:
        return []
    owners = [
        name for name, missing in (
            ("the target", missing_values.target),
            ("the exogenous columns", missing_values.exog),
        )
        if missing
    ]
    message = (
        f"The missing values of {' and '.join(owners)} are data of the user: do "
        f"not fill in, drop or write any of them yourself, in their file or in "
        f"a copy of it, unless they asked for exactly that. Ask before you do."
    )
    # `backtest` checks the target and the exogenous columns of every fold.
    message += (
        " `backtest` checks every test fold before running anything and "
        "names the dates that make it fail: run it before changing the "
        "plan or asking the user about the values."
    )
    if missing_values.estimator is not None:
        does = []
        if missing_values.exog:
            does.append("lets the plan predict from the missing exogenous values")
        if missing_values.cannot_predict is not None:
            for_target = "for the target, " if does else ""
            does.append(f"{for_target}{TOLERANT_ESTIMATOR_SCOPE}")
        message += (
            f" Without touching the data, switching with `refine_plan` and a "
            f"new `create_cv` to "
            f"{tolerant_estimator_phrase(missing_values.estimator)} "
            f"{' and, '.join(does)}: {SWITCH_ESTIMATOR_NOTE}."
        )
    message += (
        " If you forecast without a backtest, say in your answer that the "
        "forecast has no measure of error and why."
    )

    return [
        ToolNotice(
            source   = "data",
            category = "MissingValuesNotice",
            message  = message,
            count    = 1,
        )
    ]


def _estimator_notices(plan: Any, profile: Any, run: str) -> list[ToolNotice]:
    """
    Notice of `backtest` and `forecast` for a plan whose estimator was chosen
    instead of the one the rules recommend for its forecaster (see
    `estimator_change`). An agent that switches the estimator, after a
    `MissingValuesNotice` for example, reports the result as that of the
    recommended plan: the user is not told. The library does not warn
    about it: there, the user who chose the estimator knows it.

    Parameters
    ----------
    plan : ForecastPlan
        Plan that ran.
    profile : ForecastingProfile
        Profile the plan comes from.
    run : str
        `'backtest'` or `'forecast'`.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'plan'`), or none when the estimator is the one
        of the rules, was not chosen (the winner of a `compare` without
        `candidates`) or the forecaster has none to choose.
    """

    from ..recommendation import estimator_change

    change = estimator_change(plan, profile.data_profile)
    if change is None:
        return []
    origin = (
        "It was passed to `plan`, `refine_plan` or the `candidates` of "
        "`compare`"
    )
    if change.missing_values:
        origin += (
            ", and it is the estimator that accepts missing values that the "
            "advice on the missing values of the data names"
        )
    message = (
        f"This {run} ran the estimator {change.estimator!r}, not the one the "
        f"rules recommend for {change.forecaster} on these data "
        f"({change.recommended!r}). {origin}. Say in your answer that the "
        f"estimator is not the recommended one, which one the rules recommend "
        f"and why it was changed."
    )

    return [
        ToolNotice(
            source   = "plan",
            category = "EstimatorNotRecommendedNotice",
            message  = message,
            count    = 1,
        )
    ]


def _refit_fits(
    cv: Any,
    data_profile: Any,
    count: Callable[[Any], tuple[int, Hashable]],
    n_fits: int,
) -> Any:
    """
    Estimator fits of the cheaper values of `refit` (`refit_fits()`), which
    the cheaper strategies state, so an agent does not count them itself.
    `count` gives the estimator fits of the run on a strategy and the runs
    they add up. None when the strategy trains once: `refit` lowers nothing
    then, and `cost_remedies` does not name it.
    """

    from .._utils import refit_fits
    from ..recommendation import count_cv_folds

    if n_fits <= 1:
        return None

    return refit_fits(
               cv      = cv,
               n_folds = count_cv_folds(
                             cv,
                             n_observations = data_profile.span_index_length,
                             start_date     = data_profile.span_start_date,
                             frequency      = data_profile.frequency,
                             time_zone      = data_profile.time_zone,
                         ),
               count   = count,
           )


def _cost_notices(
    cost: dict[str, int],
    forecaster: str,
    steps: int,
    compare_cost: ComparisonCost,
    compare_n_fits: int,
    backtest_fits: Any = None,
    compare_fits: Any = None,
) -> list[ToolNotice]:
    """
    Notice of `create_cv` for a strategy whose backtest, or whose `compare`
    without candidates, is above the thresholds of an expensive run. The
    warning of the library that comes with it states the cost
    (`... will be fit 220 times`), and rule 2 of the instructions says what
    to do with it: an agent that has only the instructions reads the number
    and runs anyway. This notice carries that rule with the number, in the
    response where the strategy can still change, names only the changes
    that lower that cost (`cost_remedies`): `refit` lowers nothing for
    ForecasterStats nor for a foundation model, nor once the strategy
    trains once. The cheaper values of `refit` come with their estimator
    fits (`refit_fits()`), counted as `create_cv` counts the cost, since
    agents otherwise count them themselves; without them when the notice
    would not fit in `MAX_NOTICE_CHARS`. It also says how to run it once
    the user chose it: `backtest`
    and `compare` refuse a run above the thresholds without `confirm_cost`
    set to the number of its cost (`expensive_run_figure`).

    Parameters
    ----------
    cost : dict
        Cost of the strategy as `create_cv` returns it: `n_fits`,
        `estimator_fits` and `inference_windows` of its backtest,
        `compare_estimator_fits` and `compare_inference_windows` of a
        `compare` without candidates.
    forecaster : str
        Forecaster of the plan of the strategy.
    steps : int
        Forecast horizon of the plan.
    compare_cost : ComparisonCost
        Cost of each candidate of a `compare` without candidates.
    compare_n_fits : int
        Number of folds in which the shared strategy of that `compare`
        trains a forecaster.
    backtest_fits : RefitFits, default None
        Estimator fits of the backtest with the cheaper values of `refit`
        (`refit_fits()`), which the notice states. None to name them
        without their cost.
    compare_fits : RefitFits, default None
        The same for a `compare` without candidates.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'runtime'`), or none when every run is at or
        below the thresholds.
    """

    from .._utils import (
        comparison_remedies,
        cost_remedies,
        expensive_run_figure,
        join_remedies,
    )

    backtest_parts = []
    if cost["estimator_fits"] > LONG_TRAINING_FITS:
        backtest_parts.append(f"fits {cost['estimator_fits']} estimators")
    if cost["inference_windows"] > LONG_INFERENCE_WINDOWS:
        backtest_parts.append(
            f"runs up to {cost['inference_windows']} inference windows"
        )
    compare_parts = []
    if cost["compare_estimator_fits"] > LONG_TRAINING_FITS:
        compare_parts.append(f"fits {cost['compare_estimator_fits']} estimators")
    if cost["compare_inference_windows"] > LONG_INFERENCE_WINDOWS:
        compare_parts.append(
            f"runs up to {cost['compare_inference_windows']} inference windows"
        )
    if not backtest_parts and not compare_parts:
        return []

    def message_of(figures: bool) -> str:
        runs = []
        cheaper = []
        # The number each run is confirmed with, which the agent repeats
        # once the user chose that run: the one the core asks for.
        confirm = []
        if backtest_parts:
            runs.append(f"`backtest` {' and '.join(backtest_parts)}")
            remedies = cost_remedies(
                           forecasters = [forecaster],
                           n_fits      = cost["n_fits"],
                           steps       = steps,
                           false       = "false",
                           fits        = backtest_fits if figures else None,
                       )
            cheaper.append(
                f"for `backtest`, {join_remedies(remedies)}" if compare_parts
                else join_remedies(remedies)
            )
            figure = expensive_run_figure(
                cost["estimator_fits"], cost["inference_windows"]
            )
            confirm.append(f"`confirm_cost: {figure}` to `backtest`")
        if compare_parts:
            runs.append(
                f"`compare` without `candidates` {' and '.join(compare_parts)}"
            )
            remedies = comparison_remedies(
                           cost   = compare_cost,
                           n_fits = compare_n_fits,
                           steps  = steps,
                           false  = "false",
                           fits   = compare_fits if figures else None,
                       )
            cheaper.append(
                f"for `compare`, "
                f"{join_remedies(['a list of `candidates`', *remedies])}"
            )
            figure = expensive_run_figure(
                cost["compare_estimator_fits"], cost["compare_inference_windows"]
            )
            confirm.append(
                f"`confirm_cost: {figure}` to `compare` without `candidates`"
            )
        message = (
            f"Expensive run: with this strategy, {'; '.join(runs)} (an "
            f"expensive run is one above {LONG_TRAINING_FITS} estimator fits or "
            f"{LONG_INFERENCE_WINDOWS} inference windows). Stop here and do not "
            f"run it: tell the user those numbers and the cheaper strategies "
            f"({'; '.join(cheaper)}), and run the expensive one only if they "
            f"choose it, passing {' or '.join(confirm)}: without that number "
            f"the run is refused. Asking to retrain the model, or to evaluate "
            f"it as in production, is not that choice."
        )
        if not backtest_parts:
            message += (
                " `backtest` of this plan is below the thresholds and can run."
            )
        return message

    # The figures of the cheaper strategies help, the rule is needed: when
    # both do not fit in a notice, which is cut after `MAX_NOTICE_CHARS`,
    # the rule is kept whole.
    message = message_of(figures=True)
    if len(message) > MAX_NOTICE_CHARS:
        message = message_of(figures=False)

    return [
        ToolNotice(
            source   = "runtime",
            category = "CostNotice",
            message  = message,
            count    = 1,
        )
    ]


def _holdout_notices(predictions: Any, test_size: Any) -> list[ToolNotice]:
    """
    Notice of a forecast run with `test_size`: its predictions are for
    dates already in the data, so it is an evaluation and not the forecast
    of the future, which agents present it as.

    Parameters
    ----------
    predictions : pandas DataFrame, None
        Predictions of the result, indexed by the dates (or positions) of
        the test set.
    test_size : int, float, str, None
        Argument of the tool. None for a forecast of the future.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'runtime'`) for an evaluation, else empty.
    """

    if test_size is None:
        return []
    where = "dates"
    if predictions is not None and len(predictions):
        index = predictions.index
        where = f"{index.min()} to {index.max()}, dates"

    return [
        ToolNotice(
            source   = "runtime",
            category = "HoldoutEvaluationNotice",
            message  = (
                f"Say in your answer that these predictions are for {where} "
                f"already in the data: with `test_size` this is an evaluation "
                f"of the model on its last observations, not a forecast of "
                f"the future. Never title or describe it as the next periods; "
                f"the future needs `forecast` without `test_size`."
            ),
            count    = 1,
        )
    ]


def _coverage_notices(
    records: list[warnings.WarningMessage],
) -> tuple[list[warnings.WarningMessage], list[ToolNotice]]:
    """
    Turn the `IntervalCoverageWarning` of a backtest or a comparison into a
    notice that tells the agent how to report the interval.

    The warning names the series (or the candidates) whose interval covers
    clearly less than its nominal level, with the coverage measured. Agents
    read an interval by its nominal level (an 80 % interval) unless told
    otherwise, so the notice carries the warning with what to say instead,
    and replaces it.

    Parameters
    ----------
    records : list of warnings.WarningMessage
        Warnings emitted by the call.

    Returns
    -------
    records : list of warnings.WarningMessage
        The warnings without the `IntervalCoverageWarning`.
    notices : list of ToolNotice
        One `IntervalCoverageNotice` (source `'runtime'`) per distinct
        warning, else empty.
    """

    kept, texts = [], []
    for record in records:
        if issubclass(record.category, IntervalCoverageWarning):
            text = notice_text(record)
            if text not in texts:
                texts.append(text)
        else:
            kept.append(record)
    notices = [
        ToolNotice(
            source   = "runtime",
            category = "IntervalCoverageNotice",
            message  = (
                f"{text} The same holds for a `forecast` of the same plan "
                f"with this interval: give the user the coverage measured "
                f"here (by series when there are several) and say that the "
                f"uncertainty is larger than its bounds show."
            ),
            count    = 1,
        )
        for text in texts
    ]

    return kept, notices


def _missing_package(plan: Any) -> str | None:
    """
    Package to install for the machine-learning estimator of a plan, or
    None when it is installed or the plan has none (a foundation model has
    its own check, `ModelPolicy.check_backend`).
    """

    if plan.task_type not in ML_TASK_TYPES:
        return None

    return missing_estimator_package(plan.estimator)


def _missing_dependency_notices(
    records: list[warnings.WarningMessage],
    plan: Any,
) -> tuple[list[warnings.WarningMessage], list[ToolNotice]]:
    """
    Turn the `MissingBackendWarning` of `plan` (its estimator is not
    installed) into a notice with the advice of the error that running the
    plan would give: how to install it with pip and with uvx, and the
    restart. The warning of the library only gives the `pip install`.

    Parameters
    ----------
    records : list of warnings.WarningMessage
        Warnings emitted by the call.
    plan : ForecastPlan
        Plan the call made.

    Returns
    -------
    records : list of warnings.WarningMessage
        The warnings without the `MissingBackendWarning`.
    notices : list of ToolNotice
        One `MissingDependencyNotice` (source `'plan'`) when the estimator
        of the plan is not installed, else empty.
    """

    kept = [
        record for record in records
        if not issubclass(record.category, MissingBackendWarning)
    ]
    package = _missing_package(plan)
    if package is None:
        return kept, []
    notice = ToolNotice(
        source   = "plan",
        category = "MissingDependencyNotice",
        message  = (
            f"{missing_package_message(plan.estimator, package)} where the "
            f"server runs: until it is, `backtest` and `forecast` with this "
            f"plan fail with `missing_dependency`, and its row of `compare` "
            f"fails and is ranked last. {install_advice(package)}"
        ),
        count    = 1,
    )

    return kept, [notice]


def _left_out_notices(
    records: list[warnings.WarningMessage],
    profile: Any,
    skip_folds: Any,
) -> tuple[list[warnings.WarningMessage], list[ToolNotice]]:
    """
    Turn the `MissingBackendWarning` of `compare` without `candidates` (the
    foundation model, and the estimators, left out because their package is
    not installed) into one notice with the advice of `install_advice` for
    all of them. The warning of the library only gives the `pip install`,
    which does nothing for a server started with uvx, and the summary of the
    comparison repeats it: the notice says which command to give.

    Parameters
    ----------
    records : list of warnings.WarningMessage
        Warnings emitted by the call.
    profile : ForecastingProfile
        Profile whose candidates were compared.
    skip_folds : int, list, None
        `skip_folds` of the strategy, which leaves ForecasterStats out.

    Returns
    -------
    records : list of warnings.WarningMessage
        The warnings without the `MissingBackendWarning`.
    notices : list of ToolNotice
        One `MissingDependencyNotice` (source `'runtime'`) when a candidate
        was left out for that reason, else empty.
    """

    from .._foundation import resolve_foundation_model
    from ..execution.comparison import (
        missing_foundation_backend,
        resolve_compare_candidates,
        stats_skip_folds_exclusion,
    )

    kept = [
        record for record in records
        if not issubclass(record.category, MissingBackendWarning)
    ]
    if len(kept) == len(records):
        return records, []
    # The candidates are resolved as `resolve_default_candidates` does.
    sentences, packages = [], []
    excluded, _ = missing_foundation_backend(profile)
    if excluded:
        info = resolve_foundation_model(DEFAULT_FOUNDATION_MODEL_ID)
        model = f"its default model '{info.model_id}'"
        sentences.append(
            f"ForecasterFoundation was left out: "
            f"{missing_package_message(model, info.backend_package)}."
        )
        packages.append(info.backend_package)
    skipped, _ = stats_skip_folds_exclusion(profile, skip_folds)
    for name, config in resolve_compare_candidates(
        None, profile, exclude=excluded | skipped
    ):
        package = missing_estimator_package(config.get("estimator"))
        if package is not None:
            sentences.append(
                f"{name} was left out: "
                f"{missing_package_message(config['estimator'], package)}."
            )
            packages.append(package)
    if not packages:
        return records, []
    notice = ToolNotice(
        source   = "runtime",
        category = "MissingDependencyNotice",
        message  = (
            f"{' '.join(sentences)} The rows that ran are valid without "
            f"{'it' if len(packages) == 1 else 'them'}. "
            f"{install_advice(*packages)} In your answer, do not only say "
            f"what is missing: quote the command (both if you do not know how "
            f"the server was started) and the restart. The `pip install` of "
            f"the `summary` does nothing for a server started with uvx."
        ),
        count    = 1,
    )

    return kept, [notice]


# Fields of a plan left out when telling whether a plan was measured: the
# interval and the metrics, which do not change the point predictions, and
# the text that describes them (`explanation`), plus where the decisions came
# from (who chose them, what `plan()` warned about, what the LLM refined),
# which a candidate of `compare` records differently for the same decisions.
_UNMEASURED_FIELDS = frozenset({
    "interval",
    "interval_method",
    "metric",
    "metrics_to_compute",
    "explanation",
    "warnings",
    "llm_refined_fields",
    "overridden_fields",
})


def _measured_key(profile_id: str, plan: Any) -> str:
    """
    Key of a plan of a profile in the plans measured in the session: equal
    for the same plan built again with another interval or other metrics,
    and for a candidate of `compare` with the same decisions.

    Parameters
    ----------
    profile_id : str
        Id of the profile the plan was built from: the same decisions on
        another profile (other data, another target) are another plan.
    plan : ForecastPlan
        Plan to key.

    Returns
    -------
    key : str
        SHA-256 of the profile id and the decisions of the plan.
    """

    decisions = plan.model_dump(mode="json", exclude=set(_UNMEASURED_FIELDS))
    text = json.dumps([profile_id, decisions], sort_keys=True, default=str)

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _unmeasured_notices(
    measured: set[str],
    profile_id: str,
    plan: Any,
    test_size: Any,
) -> list[ToolNotice]:
    """
    Notice of a forecast of the future whose plan no `backtest`, `compare`
    or `forecast` with `test_size` of the session measured, so it has no
    measure of accuracy.

    Agents presented such a forecast as reliable, or gave it the accuracy
    of another plan they had measured (H11 of the check with agents of
    0.4.0).

    Parameters
    ----------
    measured : set of str
        Keys (`_measured_key`) of the plans that a backtest, a candidate of
        a comparison or a forecast with `test_size` ran in the session.
    profile_id : str
        Id of the profile of the plan.
    plan : ForecastPlan
        Plan of the forecast.
    test_size : int, float, str, None
        Argument of the tool. An evaluation (not None) is its own measure
        and gets no notice.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'runtime'`) when the plan was not measured,
        else empty.
    """

    if test_size is not None or _measured_key(profile_id, plan) in measured:
        return []

    return [
        ToolNotice(
            source   = "runtime",
            category = "UnmeasuredPlanNotice",
            message  = (
                "No `backtest`, `compare` or `forecast` with `test_size` in "
                "this session measured this plan (the same decisions, with "
                "any interval or metric), so this forecast has no measure of "
                "accuracy. Say so, and "
                "before presenting it as reliable measure it: `create_cv` "
                "with this `plan_id`, then `backtest` or `compare`. Never "
                "give the accuracy of another plan as that of this forecast."
            ),
            count    = 1,
        )
    ]


def _metric_notices(
    metrics: Any,
    data_profile: Any = None,
) -> list[ToolNotice]:
    """
    Notice with the reference of the scaled metrics (MASE, RMSSE) among the
    metrics of a backtest or a forecast.

    The summary of a comparison states it; the one of a backtest or a
    forecast gives the value alone, which agents read as the error against
    a seasonal naive forecast.

    Parameters
    ----------
    metrics : pandas DataFrame, None
        Metrics of the result, one column per metric.
    data_profile : DataProfile, default None
        Profile of the data the metrics were computed on, passed to
        `_unit_notices`.

    Returns
    -------
    notices : list of ToolNotice
        One notice (source `'runtime'`) when a scaled metric was computed,
        and those of `_unit_notices` when MAPE, sMAPE or RMSE was.
    """

    if metrics is None:
        return []
    names = [column for column in metrics.columns if column in SCALED_METRICS]
    if not names:
        return _unit_notices(metrics, data_profile)
    shown = " and ".join(f"`{name}`" for name in names)

    return [
        ToolNotice(
            source   = "runtime",
            category = "MetricReferenceNotice",
            message  = (
                f"{shown} divide{'s' if len(names) == 1 else ''} the error "
                f"by that of the one-step naive forecast (repeat the previous "
                f"value) over the observations known when each prediction "
                f"is made: below 1 the error is smaller "
                f"than that reference. The reference is not a seasonal naive "
                f"forecast nor the baseline of `compare`, so do not report a "
                f"value below 1 as beating either."
            ),
            count    = 1,
        ),
        *_unit_notices(metrics, data_profile),
    ]


def _unit_notices(
    metrics: Any,
    data_profile: Any = None,
) -> list[ToolNotice]:
    """
    Notices with the unit of MAPE, sMAPE, MSE and RMSE among the metrics of
    a result or the columns of a leaderboard, or saying that MAPE means
    nothing on the data.

    MAPE is a fraction, which agents report as a percentage as it is (1.245
    as "1.25 %", 100 times too small), and sMAPE a percentage, which they
    would multiply by 100 next to it. On a target at or around zero, MAPE
    divides by values near zero: telling the agent to multiply its 3e13 by
    100 invited a 3e15 %. MSE is in squared units, which agents reported as
    an RMSE, or turned into one by taking its square root; RMSE is in the
    units of the target.

    Parameters
    ----------
    metrics : pandas DataFrame, None
        Metrics of the result, one column per metric.
    data_profile : DataProfile, default None
        Profile of the data the metrics were computed on. When the target
        of any of its series takes values at or around zero, MAPE gets a
        `MetricUndefinedNotice` instead of its unit.

    Returns
    -------
    notices : list of ToolNotice
        A `MetricUnitNotice` (source `'runtime'`) with the unit of each of
        MAPE, sMAPE, MSE and RMSE that was computed, and a
        `MetricUndefinedNotice` (source `'runtime'`) for MAPE on such a
        target; empty when none was computed.
    """

    from ..recommendation import describe_series_near_zero

    if metrics is None:
        return []
    has_mape = "mean_absolute_percentage_error" in metrics.columns
    has_smape = "symmetric_mean_absolute_percentage_error" in metrics.columns
    near_zero = (
        describe_series_near_zero(data_profile)
        if has_mape and data_profile is not None else None
    )

    units = []
    if has_mape and near_zero is None:
        units.append(
            "`mean_absolute_percentage_error` is a fraction, not a "
            "percentage: 0.05 is 5 %, and 1.245 is 124.5 %. Multiply it "
            "by 100 before you write it with a % sign."
        )
    if has_smape:
        units.append(
            "`symmetric_mean_absolute_percentage_error` is already a "
            "percentage, from 0 to 200: 1.245 is 1.245 %. Write it with a % "
            "sign as it is, without multiplying it by 100."
        )
    if "mean_squared_error" in metrics.columns:
        units.append(
            "`mean_squared_error` is in the squared units of the target: do "
            "not write it with the unit of the target."
        )
    if "root_mean_squared_error" in metrics.columns:
        units.append(
            "`root_mean_squared_error` is in the units of the target: report "
            "it as it is."
        )
    notices = []
    if units:
        notices.append(
            ToolNotice(
                source   = "runtime",
                category = "MetricUnitNotice",
                message  = " ".join(units),
                count    = 1,
            )
        )
    if near_zero is not None:
        notices.append(
            ToolNotice(
                source   = "runtime",
                category = "MetricUndefinedNotice",
                message  = (
                    f"`mean_absolute_percentage_error` has no meaning on "
                    f"this data: it divides each error by the actual value, "
                    f"and {near_zero}. Do not report its value, neither as a "
                    f"fraction nor as a percentage, and do not convert it: "
                    f"say that MAPE is not defined for this target, and use "
                    f"a metric that does not divide by the actual value, "
                    f"such as `mean_absolute_error`."
                ),
                count    = 1,
            )
        )

    return notices


def _accepts_text(annotation: Any) -> bool:
    """
    Whether a type annotation accepts a string (`str`, a union with `str`,
    a `Literal` of strings).
    """

    if annotation is str:
        return True
    if get_origin(annotation) is Literal:
        return any(isinstance(value, str) for value in get_args(annotation))
    if get_origin(annotation) is Annotated:
        return _accepts_text(get_args(annotation)[0])

    return any(_accepts_text(arg) for arg in get_args(annotation))


def _drop_titles(node: Any) -> Any:
    """
    Copy of a JSON schema without the `title` texts Pydantic generates from
    the names of the fields (`"title": "Metric"` next to `metric`), which
    tell an agent nothing its key does not. A property named `title` is
    kept: its value is a schema, not a text.
    """

    if isinstance(node, dict):
        return {
            key: _drop_titles(value)
            for key, value in node.items()
            if not (key == "title" and isinstance(value, str))
        }
    if isinstance(node, list):
        return [_drop_titles(item) for item in node]

    return node


def _share_enums(schema: dict[str, Any]) -> dict[str, Any]:
    """
    Copy of a JSON schema in which a list of allowed values written more
    than once (the metrics, as one value and as the items of a list) is
    written once in `$defs` and referenced, named after the first property
    that uses it.
    """

    found: dict[str, dict[str, Any]] = {}

    def is_enum(node: Any) -> bool:
        return isinstance(node, dict) and set(node) == {"enum", "type"}

    def count(node: Any, name: str) -> None:
        if is_enum(node):
            entry = found.setdefault(
                json.dumps(node, sort_keys=True), {"name": name, "uses": 0}
            )
            entry["uses"] += 1
        elif isinstance(node, dict):
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    for prop, prop_schema in value.items():
                        count(prop_schema, prop)
                else:
                    count(value, name)
        elif isinstance(node, list):
            for item in node:
                count(item, name)

    count(schema, "")
    definitions = dict(schema.get("$defs", {}))
    references = {}
    for text, entry in found.items():
        if entry["uses"] < 2 or not entry["name"]:
            continue
        name = "".join(part.capitalize() for part in entry["name"].split("_"))
        while name in definitions:
            name += "Value"
        definitions[name] = json.loads(text)
        references[text] = {"$ref": f"#/$defs/{name}"}
    if not references:
        return schema

    def replace(node: Any) -> Any:
        if is_enum(node):
            reference = references.get(json.dumps(node, sort_keys=True))
            return dict(reference) if reference else node
        if isinstance(node, dict):
            return {key: replace(value) for key, value in node.items()}
        if isinstance(node, list):
            return [replace(item) for item in node]
        return node

    shared = replace({k: v for k, v in schema.items() if k != "$defs"})
    shared["$defs"] = {
        name: definition if name not in schema.get("$defs", {})
        else replace(definition)
        for name, definition in definitions.items()
    }

    return shared


class _StrictFuncMetadata(FuncMetadata):
    """
    Argument metadata of the SDK that decodes JSON text only into a list or
    an object, and only for an argument that cannot be text.

    The SDK decodes any JSON text given to an argument that is not exactly
    `str` (some clients send lists and objects as JSON text), so `'null'`
    became None and `'["a", "b"]'` a list where text was valid, and the
    default or another layout was used without notice.
    """

    def pre_parse_json(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        Decode the JSON text of the arguments that take a list or an object.
        """

        parsed = dict(data)
        fields = self.arg_model.model_fields
        for key, value in data.items():
            if (
                key not in fields
                or not isinstance(value, str)
                or _accepts_text(fields[key].annotation)
            ):
                continue
            try:
                decoded = json.loads(value)
            except (ValueError, RecursionError):
                continue
            if isinstance(decoded, (list, dict)):
                parsed[key] = decoded

        return parsed


class _StrictTool(Tool):
    """
    Tool whose arguments are checked strictly, and whose argument errors
    reach the agent as the JSON of the other errors.

    The SDK ignores unknown arguments and coerces types (`'12'` to `12`). A
    misspelled argument would then be dropped without notice, so the
    argument model rejects unknown arguments and converts no type.

    Attributes
    ----------
    needs_core : bool
        Whether a call waits for the core, imported in the background.
    """

    needs_core: bool = True

    @classmethod
    def build(
        cls,
        fn: Callable[..., Awaitable[Any]],
        name: str,
        description: str,
        read_only: bool = False,
        needs_core: bool = True,
    ) -> _StrictTool:
        """
        Build the tool of a function.

        Parameters
        ----------
        fn : Callable
            Async function of the tool.
        name : str
            Name of the tool.
        description : str
            Description shown to the agent.
        read_only : bool, default False
            Whether the tool only reads the objects of the server.
        needs_core : bool, default True
            Whether a call waits for the core, imported in the background.
            False for a tool that uses nothing of it.

        Returns
        -------
        tool : _StrictTool
            The tool.
        """

        annotations = ToolAnnotations(
            read_only_hint   = read_only,
            destructive_hint = False,
            open_world_hint  = False,
        )
        tool = cls.from_function(
            fn,
            name              = name,
            description       = description,
            annotations       = annotations,
            structured_output = True,
        )
        tool.needs_core = needs_core
        loose = tool.fn_metadata

        class StrictArguments(loose.arg_model):
            model_config = ConfigDict(
                extra  = "forbid",
                strict = True,
                title  = loose.arg_model.__name__,
            )

        tool.fn_metadata = _StrictFuncMetadata(
            arg_model     = StrictArguments,
            output_schema = loose.output_schema,
            output_model  = loose.output_model,
            wrap_output   = loose.wrap_output,
        )
        # Every client that loads the tools up front pays for this schema in
        # each session, so it carries nothing the agent does not need.
        tool.parameters = _share_enums(
            _drop_titles(StrictArguments.model_json_schema(by_alias=True))
        )

        return tool

    async def run(
        self,
        arguments: dict[str, Any],
        context: Any,
        convert_result: bool = False,
    ) -> Any:
        """
        Run the tool as the SDK does, reporting arguments that do not match
        its schema with the JSON of the other errors.

        It first waits for the core, imported in the background since the
        server started (`_preload.PRELOAD`), so no part of a call runs during
        that import and an import that failed is the error of the call. A
        tool that does not need the core only waits for it to describe
        arguments that do not match its schema: the schemas of the core do it.
        """

        if self.needs_core:
            await self._wait_for_core()
        try:
            return await super().run(arguments, context, convert_result=convert_result)
        except ToolError as exc:
            # The SDK raises a ToolError caused by the ValidationError of the
            # arguments; the errors of the tool itself are caused by another
            # ToolError.
            cause = exc.__cause__
            if isinstance(exc, UnexpectedToolError) or not isinstance(
                cause, ValidationError
            ):
                raise
            if not self.needs_core:
                await self._wait_for_core()
            payload = json.dumps(argument_error_payload(cause), ensure_ascii=True)
            raise ToolError(f"Error executing tool {self.name}: {payload}") from cause

    async def _wait_for_core(self) -> None:
        """
        Wait for the background import of the core, and report one that failed
        as the error of the call.
        """

        preload = _preload.PRELOAD
        try:
            if preload.done:
                preload.wait()
            else:
                await anyio.to_thread.run_sync(preload.wait, abandon_on_cancel=True)
        except _preload.PreloadError as exc:
            # Reported as any unexpected error (its type and an id; the
            # message and the traceback go to the log), with the prefix the
            # SDK gives to the errors of the tools.
            raise ToolError(
                f"Error executing tool {self.name}: {tool_error(exc.__cause__)}"
            ) from exc


def _report(ctx: Context | None) -> Callable[..., Awaitable[None]] | None:
    """
    The function that sends progress notifications for the request of a
    context (a no-op when the client asked for none); None without a
    context.
    """

    return None if ctx is None else ctx.report_progress


def _reported(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """
    Report every exception of a tool as a `ToolError` with the JSON of the
    error, since the SDK hides the text of any other exception.
    """

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except Exception as exc:
            raise tool_error(exc) from exc

    return wrapper


@dataclass
class _ServerState:
    """
    What the tools of one server share.

    Attributes
    ----------
    allowed : AllowedDir
        Directory the data must be in.
    output_dir : Path
        Directory of the files the server writes.
    store : Store
        Registered objects.
    assistant : ForecastingAssistant
        Assistant without LLM that runs every call, built by the first call
        that needs it: importing it loads pandas, scikit-learn, scipy and
        skforecast, which the server does in the background while it
        answers the handshake.
    failures : OrderedDict
        Failures of runs by id: their text cut to `MAX_FAILURE_CHARS` and the
        file with the full text, if any. `get_failure` returns them.
    failures_lock : threading.Lock
        Guards `failures`.
    models : ModelPolicy
        Foundation models the server runs, and those whose download was
        announced.
    max_file_bytes : int
        Largest CSV file the server reads, in bytes; 0 for no limit.
    measured_plans : set of str
        Keys (`_measured_key`) of the plans a backtest, a candidate of a
        comparison or a forecast with `test_size` ran, kept for the life of the server (also when their
        objects are removed from the store), so `forecast` can tell a plan
        that was never measured.
    """

    allowed: AllowedDir
    output_dir: Path
    store: Store
    models: ModelPolicy = field(default_factory=ModelPolicy)
    max_file_bytes: int = DEFAULT_MAX_FILE_MB * 1024 * 1024
    measured_plans: set[str] = field(default_factory=set)
    failures: OrderedDict[str, tuple[str, str | None]] = field(
        default_factory=OrderedDict
    )
    failures_lock: threading.Lock = field(default_factory=threading.Lock)
    _assistant: ForecastingAssistant | None = field(
        default = None, init = False, repr = False
    )

    @property
    def assistant(self) -> ForecastingAssistant:
        """
        The assistant of the server, built on first use. The calls run one at
        a time, so it is built once.
        """

        if self._assistant is None:
            from ..assistant import ForecastingAssistant

            self._assistant = ForecastingAssistant()

        return self._assistant

    def add_failure(self, text: str) -> str:
        """
        Keep a failure and return its id: its text cut to
        `MAX_FAILURE_CHARS`, with the full text in a file when it is longer.
        Only the most recent ones are kept, as many as the objects of the
        store.

        Parameters
        ----------
        text : str
            Full description of the failure.

        Returns
        -------
        failure_id : str
            `'failure-<sequence>-<token>'`.
        """

        failure_id = self.store.new_id("failure")
        kept = self.long_text(f"{failure_id}-failure.txt", text, MAX_FAILURE_CHARS)
        with self.failures_lock:
            self.failures[failure_id] = kept
            while len(self.failures) > self.store.max_objects:
                self.failures.popitem(last=False)

        return failure_id

    def long_text(self, name: str, text: str, max_chars: int) -> tuple[str, str | None]:
        """
        Cut a text to `max_chars` characters, writing the full text to a
        file of the output directory when it is longer.

        Parameters
        ----------
        name : str
            File name, built from an id.
        text : str
            Full text.
        max_chars : int
            Most characters kept.

        Returns
        -------
        text : str
            The text, cut.
        path : str, None
            Path of the file with the full text, or None when it was not cut.
        """

        if len(text) <= max_chars:
            return text, None

        return text[:max_chars], self.write_text(name, text)

    def write_frame(self, object_id: str, role: str, frame: Any) -> dict[str, str]:
        """
        Write a DataFrame to a CSV file of the output directory, with its
        index.

        Parameters
        ----------
        object_id : str
            Id of the object it belongs to.
        role : str
            What it holds (`'predictions'`, `'metrics'`, `'leaderboard'`),
            the key of the path in `files`.
        frame : pandas DataFrame, None
            Data to write. None writes nothing.

        Returns
        -------
        files : dict
            `{role: path}`, or empty when `frame` is None.
        """

        if frame is None:
            return {}
        path = self.output_dir / f"{object_id}-{role.replace('_', '-')}.csv"
        frame.to_csv(path)

        return {role: str(path)}

    def write_text(self, name: str, text: str) -> str:
        """
        Write a file in the output directory and return its absolute path.

        Parameters
        ----------
        name : str
            File name, built from an id (letters, digits and hyphens).
        text : str
            Content.

        Returns
        -------
        path : str
            Absolute path of the file.
        """

        path = self.output_dir / name
        path.write_text(text, encoding="utf-8")

        return str(path)

    def code_file(self, object_id: str, code: str) -> str | None:
        """
        Write the code of an object to a file when it is longer than
        `MAX_CODE_CHARS`, once, when the object is created.

        Parameters
        ----------
        object_id : str
            Id of the object.
        code : str
            Its code.

        Returns
        -------
        path : str, None
            Absolute path of the file, or None when the code fits in a
            response.
        """

        if len(code) <= MAX_CODE_CHARS:
            return None

        return self.write_text(f"{object_id}-code.py", code)

    def summary(self, object_id: str, text: str) -> tuple[str, bool, dict[str, str]]:
        """
        Cut a summary to `MAX_SUMMARY_CHARS`, writing the full text to a file
        when it is longer.

        Parameters
        ----------
        object_id : str
            Id of the object described.
        text : str
            Full summary.

        Returns
        -------
        summary : str
            Summary for the response.
        truncated : bool
            Whether it was cut.
        files : dict
            `{'summary': path}` when it was cut, else empty.
        """

        if len(text) <= MAX_SUMMARY_CHARS:
            return text, False, {}
        path = self.write_text(f"{object_id}-summary.txt", text)

        return text[:MAX_SUMMARY_CHARS], True, {"summary": path}


@dataclass(frozen=True)
class _Described:
    """
    A result with the code that `_finish_run` writes: a comparison has no
    code of its own, its script is the one of the winner.
    """

    result: Any
    code: str

    def describe(self) -> str:
        """
        Describe the wrapped result.
        """

        return self.result.describe()


def _copy(obj: Any) -> Any:
    """
    Deep copy of a registered object, so no call of the core can change it.
    """

    return obj.model_copy(deep=True)


def _check_foundation_kwargs(
    forecaster: str | None,
    estimator_kwargs: dict | None,
    argument: str,
) -> None:
    """
    Reject keyword arguments of a foundation model outside `FOUNDATION_KWARGS`.

    Checked where a plan or a candidate is built and again before any script
    runs, so no tool runs a foundation model with other arguments.

    Parameters
    ----------
    forecaster : str, None
        Forecaster of the plan or the candidate.
    estimator_kwargs : dict, None
        Its keyword arguments of the estimator.
    argument : str
        Argument of the tool that holds them.

    Returns
    -------
    None
    """

    if FORECASTER_TASK_TYPES.get(forecaster) != "foundation" or not estimator_kwargs:
        return
    rejected = sorted(set(estimator_kwargs) - FOUNDATION_KWARGS)
    if rejected:
        raise ServerError(
            f"The server does not pass {rejected} to a foundation model: it "
            f"accepts {sorted(FOUNDATION_KWARGS)}. Other arguments of the "
            f"adapters of skforecast can send the data to a remote service, "
            f"download files or take Python objects.",
            code  = "invalid_argument",
            field = argument,
            hint  = "Use the Python API of skforecast-ai to pass them.",
        )


def _check_window_without_refit(
    fixed_train_size: bool | None,
    refit: Any,
    forecaster: str,
) -> None:
    """
    Reject a `fixed_train_size` for a strategy that trains the forecaster
    once.

    The core accepts it with an `IgnoredArgumentWarning`, as skforecast,
    whose default is `fixed_train_size=True` with `refit=False`, accepts
    it. An agent that passes it means a window that rolls between refits,
    which never happens: the server rejects it, so the strategy is fixed
    before a backtest is described as one with a fixed window.

    Parameters
    ----------
    fixed_train_size : bool, None
        Value given by the agent.
    refit : bool, int, None
        `refit` given by the agent; null trains once.
    forecaster : str
        Forecaster of the plan.

    Returns
    -------
    None
    """

    from .._utils import window_without_refit

    if window_without_refit(fixed_train_size, refit, forecaster):
        shown = "null" if refit is None else json.dumps(refit)
        raise ServerError(
            f"`fixed_train_size` has no effect with `refit` {shown}: "
            f"{forecaster} is not refitted between folds, so there is no "
            f"training window to keep or grow.",
            code  = "invalid_argument",
            field = "fixed_train_size",
            hint  = (
                "Pass `refit: true` (or an integer) to refit it, with a fixed "
                "(true) or growing (false) window, or leave "
                "`fixed_train_size` out."
            ),
        )


def _check_steps(steps: Any, profile: Any, argument: str) -> None:
    """
    Reject a horizon longer than the longest series of the profile.

    The core accepts such a plan: a backtest of it fails late, since no
    fold fits the data, and a huge `steps` would exhaust the memory of a
    forecast. The server rejects it when the plan is built.

    Parameters
    ----------
    steps : int
        Horizon given by the agent.
    profile : ForecastingProfile
        Profile the plan is built from.
    argument : str
        Argument of the tool that holds it.

    Returns
    -------
    None
    """

    if not isinstance(steps, int) or isinstance(steps, bool):
        return
    longest = max(
        info.length for info in profile.data_profile.series_lengths.values()
    )
    if steps > longest:
        raise ServerError(
            f"`steps` is {steps}, more than the {longest} observations of the "
            f"longest series of the data. The horizon must not exceed the "
            f"history.",
            code    = "invalid_argument",
            field   = argument,
            hint    = (
                f"Stop and ask the user which horizon they want, of at most "
                f"{longest} and usually far fewer: do not choose one for them, "
                f"run a shorter one meanwhile nor pass this limit with code of "
                f"your own."
            ),
            details = {"steps": steps, "longest_series": longest},
        )


def _data_texts(data_profile: Any, use_exog: bool = True) -> list[str]:
    """
    Problems of the data to give as notices: the warnings the profile
    records, and the missing values of the target. For a plan without
    exogenous variables (`use_exog` False), not the warnings about the
    exogenous columns (see `plan_data_warnings`).

    The profile only warns about missing values above a rate of 20 %, and
    says how many there are in its summary. Fewer already matter to the
    agent: rows at the end without a target make `forecast` fail, and a
    missing value that a lag reads fails with an estimator that does not
    accept them, both when the script runs, three calls later.
    """

    from ..profiling.data_profile import plan_data_warnings

    texts = plan_data_warnings(data_profile, use_exog)
    missing = {name: n for name, n in data_profile.missing_target.items() if n > 0}
    if missing:
        shown = ", ".join(f"{name!r}: {n}" for name, n in list(missing.items())[:5])
        if len(missing) > 5:
            shown += f" (first 5 of {len(missing)})"
        texts.append(
            f"Missing values in the target: {shown}. `forecast` needs the data "
            f"to end with a value of the target, and an estimator that does "
            f"not accept missing values fails when its lags read one. Fill "
            f"them in, or remove the rows at the end without a target, in a "
            f"copy of the file."
        )

    return texts


def _text_notices(
    texts: Iterable[str],
    records: Iterable[Any],
    source: Literal["data", "plan"],
) -> list[ToolNotice]:
    """
    Notices for the warnings an object records as text
    (`data_profile.warnings`, `plan.warnings`) that the call did not emit
    as Python warnings, which reach the agent anyway.

    Parameters
    ----------
    texts : iterable of str
        Warnings the object records.
    records : iterable of warnings.WarningMessage
        Warnings the call emitted, which already become notices.
    source : str
        `'data'` or `'plan'`.

    Returns
    -------
    notices : list of ToolNotice
        One per text not emitted, with the category `'DataProfileWarning'`
        or `'PlanWarning'`.
    """

    emitted = {notice_text(record) for record in records}
    category = "DataProfileWarning" if source == "data" else "PlanWarning"

    return [
        ToolNotice(source=source, category=category, message=text, count=1)
        for text in dict.fromkeys(texts)
        if text not in emitted
    ]


@functools.lru_cache(maxsize=1)
def _distributions() -> dict[str, list[str]]:
    """
    Installed distributions by the module they provide (`sklearn` comes
    from `scikit-learn`), read once: it scans every installed package.
    """

    return dict(metadata.packages_distributions())


# Distribution name and extras at the start of a requirement, before a
# version specifier: `tfc-t0[torch]>=0.6`, the backend of T0.
_REQUIREMENT_NAME = re.compile(
    r"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?P<extras>\[[^\]]*\])?"
)


def _pinned(package: str) -> str:
    """
    A package with the version installed where the server runs
    (`'pandas==2.3.1'`, `'tfc-t0[torch]==0.6.1'` for `'tfc-t0[torch]>=0.6'`:
    the extras are kept and the specifier gives way to that version), or
    the requirement as given when it is not installed. A direct reference
    (`'timestral @ git+https://...'`, the backend of Timestral) is kept as
    it is: it names its source, and a version after the URL would make the
    requirement invalid.
    """

    if "@" in package:
        return package
    match = _REQUIREMENT_NAME.match(package.strip())
    try:
        installed = metadata.version(match["name"])
    except metadata.PackageNotFoundError:
        return package

    return f"{match['name']}{match['extras'] or ''}=={installed}"


def _requirements(code: str, model_id: str | None) -> list[str]:
    """
    Packages a script needs to run outside the server.

    Parameters
    ----------
    code : str
        Script, whole.
    model_id : str, None
        Foundation model of the plan, whose backend skforecast imports when
        the script loads the model (`FoundationModel`): the script does not
        import it.

    Returns
    -------
    requirements : list of str
        The packages of the modules the script imports, sorted, then the
        backend of the foundation model when the script loads it (not the
        script of a cross-validation strategy), each with the version
        installed where the server runs.

    Notes
    -----
    The first call reads the installed distributions (`_distributions`),
    which takes seconds: the server calls it in a worker thread, so it never
    holds the event loop.
    """

    from .._foundation import resolve_foundation_model

    modules = set()
    loads_model = False
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module.split(".")[0])
            loads_model = loads_model or (
                node.module == "skforecast.foundation"
                and any(alias.name == "FoundationModel" for alias in node.names)
            )
    distributions = _distributions()
    packages = sorted(
        sorted(distributions.get(module, [module]))[0]
        for module in modules - sys.stdlib_module_names
    )
    if model_id is not None and loads_model:
        try:
            packages.append(resolve_foundation_model(model_id).backend_package)
        except InvalidInputError:
            pass

    return [_pinned(package) for package in dict.fromkeys(packages)]


def _check_test_size_date(test_size: object) -> None:
    """
    Reject a `test_size` given as text that is not a date before anything
    is read. The core rejects it too (`resolve_end_train`), after reading
    the data; here the text quoted back is also cut at 80 characters.
    """

    if not isinstance(test_size, str):
        return
    import pandas as pd

    try:
        pd.Timestamp(test_size)
    except (ValueError, TypeError):
        raise ServerError(
            f"`test_size` is text that is not a date: {test_size[:80]!r}.",
            code  = "invalid_argument",
            field = "test_size",
            hint  = (
                "Pass an integer, a fraction or an ISO 8601 date such as "
                "'2024-01-31'."
            ),
        ) from None


def _cost(cv_config: dict, forecaster: str, steps: int) -> dict[str, int]:
    """
    Cost of a backtest with a cross-validation strategy and a forecaster:
    estimator fits, and the inference windows of a foundation model, which
    its `cv_config` carries (0 for the other forecasters).
    """

    from ..recommendation import count_estimator_fits

    n_folds = int(cv_config["n_folds"])
    n_fits = int(cv_config["n_fits"])

    return {
        "n_folds": n_folds,
        "n_fits": n_fits,
        "estimator_fits": int(
            count_estimator_fits(
                n_fits     = n_fits,
                forecaster = forecaster,
                steps      = steps,
                n_folds    = n_folds,
            )
        ),
        "inference_windows": int(cv_config.get("inference_windows", 0)),
    }


def _default_compare_cost(
    assistant: ForecastingAssistant,
    profile: Any,
    cv_result: Any,
    plans: dict[str, Any] | None = None,
) -> tuple[ComparisonCost, int]:
    """
    Cost of the `compare` tool without candidates on a strategy, counted as
    `compare()` counts it (`count_comparison_cost`), from the candidates
    `resolve_default_candidates()` resolves: the candidates of the profile
    (without a foundation model whose backend is not installed, nor
    ForecasterStats when the strategy skips folds), the plan
    the strategy was created for when it is none of them, and without the
    alternatives above the budget of `compare()` (the recommended
    forecaster and the plan of the strategy always run), plus the baseline
    the tool adds by default, and without those whose plan cannot be built
    (`compare()` builds every plan first, and such a candidate runs
    nothing), so its total is the number that `confirm_cost` of that
    `compare` repeats. The interval and the metric are those the `compare`
    tool takes from that plan. The fits are those of the strategy as
    `compare()` shares it, not as the forecaster of the plan runs it
    (ForecasterStats is refitted in every fold).

    Parameters
    ----------
    assistant : ForecastingAssistant
        Assistant of the server.
    profile : ProfileResult
        Profile the strategy was created from.
    cv_result : CVResult
        The strategy.
    plans : dict, default None
        Plans already built (or the errors of building them), by their
        configuration, filled in as they are built. A cost counted again
        with another `refit` builds the same plans (`_default_compare_count`).

    Returns
    -------
    cost : ComparisonCost
        Cost of each candidate, by the name of its row, and the totals.
    n_fits : int
        Number of folds in which the shared strategy trains a forecaster.
    """

    from .._utils import plan_override_value
    from ..execution.comparison import (
        add_baseline_candidate,
        buildable_candidates,
        count_comparison_cost,
        resolve_default_candidates,
    )
    from ..recommendation import resolve_cv_config

    plan = cv_result.plan
    interval = list(plan.interval) if plan.interval is not None else None
    metric = (
        plan_override_value(plan, "metric")
        if "metric" in plan.overridden_fields
        else None
    )

    plans = {} if plans is None else plans

    def build_plan(config: dict) -> Any:
        key = json.dumps(config, sort_keys=True, default=repr)
        if key not in plans:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    plans[key] = assistant.plan(
                        profile  = profile,
                        steps    = plan.steps,
                        interval = interval,
                        metric   = metric,
                        **config,
                    )
            except Exception as exc:
                plans[key] = exc
        if isinstance(plans[key], Exception):
            raise plans[key]
        return plans[key]

    shared, _ = resolve_cv_config(cv_result.cv, profile.data_profile)
    n_fits, n_folds = int(shared["n_fits"]), int(shared["n_folds"])
    candidates = resolve_default_candidates(
                     profile       = profile,
                     strategy_plan = plan,
                     build_plan    = build_plan,
                     n_fits        = n_fits,
                     steps         = plan.steps,
                     n_folds       = n_folds,
                     skip_folds    = cv_result.cv.skip_folds,
                 ).candidates
    candidates, _, _, _ = add_baseline_candidate(
        candidates, profile, interval, cv_result.cv
    )
    candidates = buildable_candidates(candidates, build_plan)

    cost = count_comparison_cost(
               candidate_configs = candidates,
               preferred         = profile.forecaster,
               steps             = plan.steps,
               n_fits            = n_fits,
               n_folds           = n_folds,
               n_series          = profile.data_profile.n_series,
           )

    return cost, n_fits


def _default_compare_count(
    assistant: ForecastingAssistant,
    profile: Any,
    cv_result: Any,
    plans: dict[str, Any] | None = None,
) -> Callable[[Any], tuple[int, Hashable]]:
    """
    Function of a strategy that returns the estimator fits of a `compare`
    without candidates on it (`_default_compare_cost` with that strategy in
    place of the one of `cv_result`) and the names of the candidates they
    add up, for `refit_fits()`. Its candidates are counted again for each
    strategy: a cheaper one can run an alternative that the fit budget of
    `compare()` leaves out. The plans are built once, in `plans` (see
    `_default_compare_cost`), which the caller shares when it counts the
    strategy as it is.
    """

    plans = {} if plans is None else plans

    def count(cv: Any) -> tuple[int, Hashable]:
        cost, _ = _default_compare_cost(
                      assistant,
                      profile,
                      cv_result.model_copy(update={"cv": cv}),
                      plans,
                  )
        return cost.estimator_fits, tuple(cost.candidates)

    return count


def _cost_not_confirmed(
    exc: CostNotConfirmedError,
    tool: str,
    confirm_cost: int | None,
    remedies: list[str],
) -> ServerError:
    """
    Error of `backtest` or `compare` for a run above the thresholds of an
    expensive run that `confirm_cost` does not confirm, raised before
    anything runs.

    The core accepts True, which an agent would pass without reading the
    cost (the weaker model ran with the `CostNotice` read, 12 of 12): the
    tool takes only the number of the cost, so the agent has to read it,
    and a strategy or candidates with another cost refuse the old number.
    The error states the cost, what makes it and the cheaper strategies,
    and tells the agent not to call again until the user answers. Its
    code is the server's own, `cost_not_confirmed`: `invalid_argument`
    asks an agent to correct the argument and call again, which it would
    do at once with the number the error gives, without asking.

    Parameters
    ----------
    exc : CostNotConfirmedError
        Error of the core.
    tool : str
        Name of the tool, `'backtest'` or `'compare'`.
    confirm_cost : int, None
        Argument of the tool.
    remedies : list of str
        Changes that lower the cost, written for the arguments of the tools
        (`refit=false`).

    Returns
    -------
    error : ServerError
        Error with the code `'cost_not_confirmed'` and the field
        `'confirm_cost'`.
    """

    from .._utils import changed_since, join_remedies

    run = "comparison" if tool == "compare" else "backtest"
    message = (
        f"Expensive run not confirmed, so nothing ran. This {run} is above "
        f"the threshold of an expensive run ({LONG_TRAINING_FITS} estimator "
        f"fits or {LONG_INFERENCE_WINDOWS} inference windows). "
        f"{exc.description}"
    )
    if confirm_cost is not None:
        message += (
            f" `confirm_cost` is {confirm_cost}, not {exc.figure}: "
            f"{changed_since(run)} changed since that number was given."
        )
    cheaper = (
        f" and the cheaper strategies ({join_remedies(remedies)})" if remedies else ""
    )
    hint = (
        f"Do not call `{tool}` again until the user answers: tell them these "
        f"numbers{cheaper}, and ask whether to run it. Only if they choose to "
        f"run it as it is, call `{tool}` again with the same arguments and "
        f"`confirm_cost: {exc.figure}`. Asking to retrain the model, or to "
        f"evaluate it as in production, is not that choice."
    )
    details: dict[str, Any] = {"confirm_cost": exc.figure, "cost": dict(exc.cost)}
    if exc.comparison_cost is not None:
        details["candidates"] = {
            name: candidate.model_dump()
            for name, candidate in exc.comparison_cost.candidates.items()
        }

    return ServerError(
        message,
        code    = "cost_not_confirmed",
        field   = "confirm_cost",
        hint    = hint,
        details = details,
    )


def _register(
    state: _ServerState,
    *,
    object_id: str,
    kind: ObjectKind,
    obj: Any,
    links: dict[str, str],
    summary: tuple[str, bool, dict[str, str]],
    notices: tuple[list, int],
    source: Entry | None,
    code: str | None = None,
    code_file: str | None = None,
    candidate_code_files: dict[str, str] | None = None,
    candidate_failures: dict[str, tuple[str, str | None]] | None = None,
    files: dict[str, str] | None = None,
    nbytes: int | None = None,
    cost: dict[str, int] | None = None,
    changeable: list[str] | None = None,
    data_path: str | None = None,
    data_sha256: str | None = None,
    data_warnings: tuple[str, ...] = (),
) -> ToolResult:
    """
    Register an object and return the envelope of the tool that created it.

    `source` is the entry the object was built from, whose profile and data
    the new entry records; None for a profile, which records its own.
    `files` are the files written for the object, besides the full summary.
    `nbytes` is the memory of the object when the worker thread measured it
    (large results), so the event loop does not.
    """

    text, truncated, summary_files = summary
    files = {**(files or {}), **summary_files}
    envelope = ToolResult(
        id                = object_id,
        kind              = kind,
        links             = links,
        summary           = text,
        summary_truncated = truncated,
        notices           = notices[0],
        notices_omitted   = notices[1],
        files             = files,
        cost              = cost,
        changeable        = changeable or [],
    )
    if source is not None:
        # Every entry records the profile it comes from and its data.
        profile, profile_id = source.profile, source.profile_id
        data_path = source.data_path
        data_sha256 = source.data_sha256
        data_warnings = source.data_warnings
    else:
        profile, profile_id = obj, object_id
    if nbytes is None:
        nbytes = estimate_nbytes(obj)
    state.store.add(
        Entry(
            id                   = object_id,
            kind                 = kind,
            obj                  = obj,
            envelope             = envelope,
            profile              = profile,
            profile_id           = profile_id,
            data_path            = data_path,
            data_sha256          = data_sha256,
            data_warnings        = data_warnings,
            code                 = code,
            code_file            = code_file,
            candidate_code_files = candidate_code_files or {},
            candidate_failures   = candidate_failures or {},
            nbytes               = nbytes + len(text) + len(code or ""),
        )
    )

    return envelope


def _build_tools(state: _ServerState) -> list[Tool]:
    """
    Build the tools of a server.
    """

    store = state.store

    @_reported
    async def profile(
        data_path: Annotated[str, Field(description=(
            "Absolute path of a CSV file ('.csv', '.tsv', '.csv.gz' or "
            "'.tsv.gz') inside the directory the server may read. URLs are "
            "not accepted."
        ))],
        target: Annotated[str | list[str] | None, Field(description=(
            "Column to forecast, as the user named it, also when you are not "
            "sure it exists (an error then lists the columns of the file), or "
            "a list of columns (one series each) for wide multi-series data. "
            "Null only when the user named no column: the error lists the "
            "columns of the file."
        ))] = None,
        date_column: Annotated[str | None, Field(description=(
            "Column with the dates. When null, the first column holding dates "
            "is used."
        ))] = None,
        series_id_column: Annotated[str | None, Field(description=(
            "Column with the series ids of long multi-series data."
        ))] = None,
        exog_columns: Annotated[list[str] | None, Field(description=(
            "Columns to use as exogenous variables, an empty list for none. "
            "When null, every column that is not the target, the date or the "
            "series ids. The other columns are not used."
        ))] = None,
        sep: Annotated[Literal[",", ";", "\t"] | None, Field(description=(
            "Separator of the fields of the file: ',', ';' or a tabulator. "
            "When null, it is detected from the file; pass it only when an "
            "error says it cannot be told."
        ))] = None,
        decimal: Annotated[Literal[".", ","] | None, Field(description=(
            "Decimal mark of the file: '.' or ',' (only when the separator "
            "is not ','). When null, it is detected from the file."
        ))] = None,
        thousands: Annotated[Literal["."] | None, Field(description=(
            "Thousands separator of the file: '.', with ',' as decimal mark "
            "(as in '1.705,11'). When null, it is detected from the file; "
            "pass it only when an error says it cannot be told."
        ))] = None,
        dayfirst: Annotated[bool | None, Field(description=(
            "Order of the day and the month of the dates of the file: true "
            "for day first ('31/01/2024'), false for month first "
            "('01/31/2024'). When null, it is told from the dates, or from "
            "their regularity with a notice when they read both ways; pass it "
            "only when an error says they read both ways, or the user gives "
            "another order than a notice, with the order the user confirms."
        ))] = None,
        ctx: Context = None,
    ) -> ToolResult:
        _inputs.check_text_argument(target, "target")
        _inputs.check_text_argument(date_column, "date_column")
        _inputs.check_text_argument(series_id_column, "series_id_column")
        _inputs.check_text_argument(exog_columns, "exog_columns")

        def work(control: CallControl):
            from ..profiling.data_profile import _listed_columns, read_csv_file

            path = _inputs.resolve_csv_path(data_path, state.allowed, "data_path")
            _inputs.check_file_size(path, state.max_file_bytes, "data_path")
            if target is None:
                # Agents called `profile` with a made up target to read the
                # columns in its error: the same answer, without guessing.
                frame = read_csv_file(
                            path      = path,
                            sep       = sep,
                            decimal   = decimal,
                            thousands = thousands,
                        )
                columns = [str(column) for column in frame.columns]
                raise ServerError(
                    f"`target` was not given. Columns of the file: "
                    f"{_listed_columns(columns)}.",
                    code  = "invalid_argument",
                    field = "target",
                    # Seen with a small model: the user named a column that
                    # is not in the file, the agent called without `target`
                    # and profiled another column without telling.
                    hint  = (
                        "If the user named a column that is not in this list, "
                        "tell them and ask which one to forecast before using "
                        "another. Otherwise pass the column to forecast as "
                        "`target`; if more than one could be it, ask the user."
                    ),
                )
            digest = _inputs.file_sha256(path)
            try:
                result = state.assistant.profile(
                    data             = path,
                    target           = target,
                    date_column      = date_column,
                    series_id_column = series_id_column,
                    exog_columns     = exog_columns,
                    sep              = sep,
                    decimal          = decimal,
                    thousands        = thousands,
                    dayfirst         = dayfirst,
                )
            except SkforecastAIError as exc:
                # Every error of a profile on `data` is about the file:
                # the call has no other argument with that field.
                _leave_to_user(
                    exc, {"data": DATA_PROBLEM_HINT}, kind=SkforecastAIError
                )
                raise
            _inputs.check_profile_names(result)
            _inputs.check_unchanged(path, digest, "data_path")
            object_id = store.new_id("profile")
            summary = state.summary(object_id, result.describe())
            control.wrote(summary[2])
            return object_id, result, path, digest, summary

        outcome = await run_call(work, report=_report(ctx), label="profile")
        object_id, result, path, digest, summary = outcome.value

        return _register(
            state,
            object_id     = object_id,
            kind          = "profile",
            obj           = result,
            links         = {},
            summary       = summary,
            notices       = build_notices(
                                outcome.warnings,
                                default_source = "data",
                                server_notices = _text_notices(
                                    _data_texts(result.data_profile),
                                    outcome.warnings,
                                    "data",
                                ),
                            ),
            source        = None,
            data_path     = path,
            data_sha256   = digest,
            data_warnings = tuple(notice_text(r) for r in outcome.warnings),
        )

    def _plan_envelope(
        object_id: str,
        new_plan: Any,
        source: Entry,
        outcome_warnings: list,
        links: dict[str, str],
        summary: tuple[str, bool, dict[str, str]],
        code: tuple[str, str | None],
        notices: tuple[list, int] | None = None,
        uncached: Iterable[str] = (),
    ) -> ToolResult:
        from ..schemas.plans import REFINE_PLAN_OVERRIDE_KEYS

        if notices is None:
            # An estimator that is not installed, with the advice of the
            # error that running the plan gives.
            outcome_warnings, server_notices = _missing_dependency_notices(
                outcome_warnings, new_plan
            )
            # The license of its foundation model, in the announcement of
            # the download when one is due.
            server_notices += state.models.notices(
                [state.models.model_of(new_plan.forecaster, new_plan.estimator)],
                uncached,
            )
            server_notices += _exog_notices(new_plan, source.profile, forecast=False)
            # The plan carries its own warnings and the problems of the data
            # it was built from, also when they were not emitted this call.
            texts = [
                *_text_notices(new_plan.warnings, outcome_warnings, "plan"),
                *_text_notices(
                    _data_texts(source.profile.data_profile, new_plan.use_exog),
                    outcome_warnings,
                    "data",
                ),
            ]
            notices = build_notices(
                outcome_warnings,
                plan_warnings  = new_plan.warnings,
                data_warnings  = source.data_warnings,
                server_notices = [*server_notices, *texts],
            )
        return _register(
            state,
            object_id  = object_id,
            kind       = "plan",
            obj        = new_plan,
            links      = links,
            summary    = summary,
            notices    = notices,
            source     = source,
            code       = code[0],
            code_file  = code[1],
            changeable = sorted(REFINE_PLAN_OVERRIDE_KEYS),
        )

    def _check_plan_model(plan_obj: Any, argument: str) -> list[str]:
        # The foundation model of a plan must be allowed; returns it when
        # its weights are not in the local cache yet, to announce once the
        # plan is registered.
        model_id = state.models.model_of(plan_obj.forecaster, plan_obj.estimator)
        state.models.check(model_id, argument)
        return state.models.uncached([model_id])

    def _describe_plan(control: CallControl, profile_obj: Any, new_plan: Any):
        script = state.assistant.forecast_code(
            profile = _copy(profile_obj),
            plan    = _copy(new_plan),
        )
        object_id = store.new_id("plan")
        summary = state.summary(object_id, script.describe())
        code_file = state.code_file(object_id, script.code)
        control.wrote(summary[2], code_file)
        return object_id, summary, (script.code, code_file)

    @_reported
    async def plan(
        profile_id: Annotated[str, Field(description="Id returned by `profile`.")],
        steps: Annotated[int, Field(ge=1, description=STEPS_DESCRIPTION)],
        interval: Annotated[Interval | None, Field(description=(
            f"{INTERVAL_DESCRIPTION} Null for no interval."
        ))] = None,
        forecaster: Annotated[ForecasterName | None, Field(description=(
            f"{FORECASTER_DESCRIPTION} Null for the recommendation of the "
            f"profile."
        ))] = None,
        estimator: Annotated[str | None, Field(description=(
            f"{ESTIMATOR_DESCRIPTION} Null for the recommendation."
        ))] = None,
        estimator_kwargs: Annotated[dict[str, Any] | None, Field(description=(
            f"{ESTIMATOR_KWARGS_DESCRIPTION} Null for the defaults."
        ))] = None,
        lags: Annotated[int | list[int] | None, Field(description=(
            f"{LAGS_DESCRIPTION} Null for the selection from the partial "
            f"autocorrelation."
        ))] = None,
        window_features: Annotated[WindowFeatures, Field(description=(
            f"{WINDOW_FEATURES_DESCRIPTION} Null for the deterministic "
            f"selection."
        ))] = None,
        metric: Annotated[Metric | None, Field(description=(
            f"{METRIC_DESCRIPTION} Null for the metric selected from the data "
            f"(MAE for one series, MASE for several) and its default panel."
        ))] = None,
        use_exog: Annotated[bool | None, Field(description=(
            f"{USE_EXOG_DESCRIPTION} Null uses them whenever the forecaster "
            f"can."
        ))] = None,
        differentiation: Annotated[int | None, Field(ge=1, description=(
            f"{DIFFERENTIATION_DESCRIPTION} Null for none."
        ))] = None,
        calendar_features: Annotated[list[CalendarFeatureName] | None, Field(
            description=(
                f"{CALENDAR_FEATURES_DESCRIPTION} Null for those selected "
                f"from the frequency."
            ),
        )] = None,
        target_transformer: Annotated[TargetTransformer | None, Field(
            description=f"{TARGET_TRANSFORMER_DESCRIPTION} Null for the rule.",
        )] = None,
        dropna_from_series: Annotated[bool | None, Field(
            description=f"{DROPNA_DESCRIPTION} Null for the rule.",
        )] = None,
        ctx: Context = None,
    ) -> ToolResult:
        profile_entry = store.get(profile_id, "profile_id", ("profile",))
        _check_steps(steps, profile_entry.obj, "steps")

        def work(control: CallControl):
            new_plan = state.assistant.plan(
                profile            = _copy(profile_entry.obj),
                steps              = steps,
                interval           = interval,
                forecaster         = forecaster,
                estimator          = estimator,
                estimator_kwargs   = estimator_kwargs,
                lags               = lags,
                window_features    = window_features,
                metric             = metric,
                use_exog           = use_exog,
                differentiation    = differentiation,
                calendar_features  = calendar_features,
                target_transformer = target_transformer,
                dropna_from_series = dropna_from_series,
            )
            _check_foundation_kwargs(
                new_plan.forecaster, new_plan.estimator_kwargs, "estimator_kwargs"
            )
            uncached = _check_plan_model(new_plan, "estimator")
            return (
                new_plan, *_describe_plan(control, profile_entry.obj, new_plan),
                uncached,
            )

        outcome = await run_call(work, report=_report(ctx), label="plan")
        new_plan, object_id, summary, code, uncached = outcome.value

        return _plan_envelope(
            object_id, new_plan, profile_entry, outcome.warnings,
            {"profile_id": profile_entry.id}, summary, code,
            uncached = uncached,
        )

    @_reported
    async def refine_plan(
        plan_id: Annotated[str, Field(description="Id of the plan to refine.")],
        overrides: Annotated[RefinePlanArgs, Field(description=(
            "Values to change, e.g. {'estimator': 'Ridge', 'lags': 12}. An "
            "omitted key keeps the value of the plan, unless the new "
            "forecaster or estimator cannot take it: it is left out and a "
            "notice names it. {'lags': null} selects the lags again and "
            "{'interval': null} removes the interval."
        ))],
        ctx: Context = None,
    ) -> ToolResult:
        plan_entry = store.get(plan_id, "plan_id", ("plan",))
        if "steps" in overrides:
            _check_steps(overrides["steps"], plan_entry.profile, "overrides.steps")

        def work(control: CallControl):
            from ..schemas.plans import REFINE_PLAN_OVERRIDE_KEYS

            try:
                new_plan = state.assistant.refine_plan(
                    profile = _copy(plan_entry.profile),
                    plan    = _copy(plan_entry.obj),
                    **dict(overrides),
                )
            except SkforecastAIError as exc:
                # The core names the keyword argument; the tool takes it as
                # a key of `overrides`.
                if exc.field in REFINE_PLAN_OVERRIDE_KEYS:
                    exc.field = f"overrides.{exc.field}"
                raise
            _check_foundation_kwargs(
                new_plan.forecaster,
                new_plan.estimator_kwargs,
                "overrides.estimator_kwargs",
            )
            uncached = _check_plan_model(new_plan, "overrides.estimator")
            return (
                new_plan, *_describe_plan(control, plan_entry.profile, new_plan),
                uncached,
            )

        outcome = await run_call(work, report=_report(ctx), label="refine_plan")
        new_plan, object_id, summary, code, uncached = outcome.value

        return _plan_envelope(
            object_id, new_plan, plan_entry, outcome.warnings,
            {"profile_id": plan_entry.profile_id, "parent_plan_id": plan_entry.id},
            summary, code,
            uncached = uncached,
        )

    @_reported
    async def create_cv(
        plan_id: Annotated[str, Field(description=(
            "Id of the plan to backtest (from `plan` or `refine_plan`)."
        ))],
        initial_train_size: Annotated[Count | str | None, Field(description=(
            "Observations of the first training set (a number), or the ISO "
            "8601 date that ends it ('2005-06-01'). Null for the default: "
            "70 % of the series, at least what the lags need and leaving room "
            "for two folds, written as a date when the data has dates."
        ))] = None,
        fold_stride: Annotated[int | None, Field(ge=1, description=(
            "Observations the test set advances between folds. Null for "
            "`steps` (back-to-back folds); a larger value means fewer folds."
        ))] = None,
        refit: Annotated[bool | NonNegative | None, Field(description=(
            "Whether to train again in every fold (true), never (false) or "
            "every n folds (an integer). Null for false: train once. "
            "Refitting multiplies the cost; ForecasterStats is refitted in "
            "every fold whatever it says."
        ))] = None,
        fixed_train_size: Annotated[bool | None, Field(description=(
            "Whether the training window keeps its size when refitting "
            "(true) or grows (false). Null for false. Only with `refit` true "
            "or an integer: with `refit` false or null nothing is refitted, "
            "so it has no effect and is rejected (`invalid_argument`); "
            "ForecasterStats aside, which is refitted in every fold."
        ))] = None,
        gap: Annotated[int | None, Field(ge=0, description=(
            "Observations between the end of training and the test set. Null "
            "for 0. A direct forecaster (ForecasterDirect, "
            "ForecasterDirectMultiVariate) cannot be backtested with a gap."
        ))] = None,
        skip_folds: Annotated[Count | list[Count] | None, Field(description=(
            "Folds are numbered from 0, and fold 0 always runs. An integer n "
            "keeps folds 0, n, 2n, ...; a list skips the folds at those "
            "numbers (each at least 1 and below the number of folds). Null "
            "for every fold. Rejected for a ForecasterStats plan, which "
            "skforecast refits in every fold."
        ))] = None,
        allow_incomplete_fold: Annotated[bool | None, Field(description=(
            "Whether the last fold may have fewer than `steps` observations. "
            "Null for true."
        ))] = None,
        ctx: Context = None,
    ) -> ToolResult:
        from .._utils import cost_remedies, join_remedies
        from ..schemas.results import CV_OVERRIDE_NAMES

        _inputs.check_not_numeric_text(initial_train_size, "initial_train_size")
        plan_entry = store.get(plan_id, "plan_id", ("plan",))
        _check_window_without_refit(
            fixed_train_size, refit, plan_entry.obj.forecaster
        )

        def work(control: CallControl):
            from .._utils import (
                run_estimator_fits,
                warn_long_inference,
                warn_long_training,
            )

            # The core turns what skforecast rejects in the strategy (an
            # `initial_train_size` beyond the data, a `gap` too large) into
            # `invalid_argument` with its reason and the argument at fault.
            result = state.assistant.create_cv(
                profile               = _copy(plan_entry.profile),
                plan                  = _copy(plan_entry.obj),
                initial_train_size    = initial_train_size,
                fold_stride           = fold_stride,
                refit                 = refit,
                fixed_train_size      = fixed_train_size,
                gap                   = gap,
                skip_folds            = skip_folds,
                allow_incomplete_fold = allow_incomplete_fold,
            )
            cost = _cost(result.cv_config, result.plan.forecaster, result.plan.steps)
            # The cost of a backtest of this strategy above the thresholds,
            # given now, when the strategy can still change: `backtest` then
            # refuses to run it until it is confirmed.
            warn_long_training(
                estimator_fits = cost["estimator_fits"],
                n_fits         = cost["n_fits"],
                forecaster     = result.plan.forecaster,
                steps          = result.plan.steps,
            )
            warn_long_inference(
                inference_windows = cost["inference_windows"],
                n_series          = plan_entry.profile.data_profile.n_series,
                n_folds           = cost["n_folds"],
            )
            # The plans of the candidates, built once here: the cheaper
            # strategies of the notices count the same candidates again.
            plans: dict[str, Any] = {}
            compare_count = _default_compare_count(
                state.assistant, plan_entry.profile, result, plans
            )
            compare_cost, compare_n_fits = _default_compare_cost(
                state.assistant, plan_entry.profile, result, plans
            )
            cost["compare_estimator_fits"] = compare_cost.estimator_fits
            cost["compare_inference_windows"] = compare_cost.inference_windows
            # The fits of the cheaper values of `refit` of each expensive
            # run, counted once here, off the event loop, for the notices.
            data_profile = plan_entry.profile.data_profile
            backtest_fits = compare_fits = None
            if cost["estimator_fits"] > LONG_TRAINING_FITS:
                backtest_fits = _refit_fits(
                                    result.cv,
                                    data_profile,
                                    run_estimator_fits(
                                        data_profile,
                                        [result.plan.forecaster],
                                        result.plan.steps,
                                    ),
                                    cost["n_fits"],
                                )
            if cost["compare_estimator_fits"] > LONG_TRAINING_FITS:
                compare_fits = _refit_fits(
                                   result.cv, data_profile, compare_count,
                                   compare_n_fits,
                               )
            object_id = store.new_id("cv")
            summary = state.summary(object_id, result.describe())
            code_file = state.code_file(object_id, result.code)
            control.wrote(summary[2], code_file)
            return (
                object_id, result, summary, code_file, cost, compare_cost,
                compare_n_fits, backtest_fits, compare_fits,
            )

        outcome = await run_call(work, report=_report(ctx), label="create_cv")
        (
            object_id, result, summary, code_file, cost, compare_cost,
            compare_n_fits, backtest_fits, compare_fits,
        ) = outcome.value
        compare_candidates = compare_cost.candidates.values()
        compare_skip_folds = all(
            candidate.forecaster != "ForecasterStats"
            for candidate in compare_candidates
        )
        links = {"profile_id": plan_entry.profile_id, "plan_id": plan_entry.id}
        # A `compare` without candidates runs other forecasters with this
        # strategy, which can cost far more than the plan it was built for
        # (a direct forecaster fits one estimator per step and fold).
        compare_notice = []
        if cost["compare_estimator_fits"] > max(
            LONG_TRAINING_FITS, cost["estimator_fits"]
        ):
            shown = ", ".join(
                f"{name}: {candidate.estimator_fits}"
                for name, candidate in compare_cost.candidates.items()
            )
            remedies = cost_remedies(
                           forecasters = [
                                             candidate.forecaster
                                             for candidate in compare_candidates
                                             if candidate.estimator_fits
                                         ],
                           n_fits      = compare_n_fits,
                           steps       = result.plan.steps,
                           skip_folds  = compare_skip_folds,
                           false       = "false",
                           fits        = compare_fits,
                       )
            compare_notice.append(
                ToolNotice(
                    source   = "runtime",
                    category = "CompareCostNotice",
                    message  = (
                        f"`compare` without `candidates` on this strategy fits "
                        f"{cost['compare_estimator_fits']} estimators "
                        f"({shown}), more than the {cost['estimator_fits']} of "
                        f"this plan. Pass `candidates` to choose what runs"
                        + (f", or use {join_remedies(remedies)}." if remedies else ".")
                    ),
                    count    = 1,
                )
            )
        # The foundation candidate fits nothing, so its cost is not in the
        # estimator fits: it is said apart, unless the plan is the foundation
        # model, whose own LongTrainingWarning already says it.
        if (
            cost["compare_inference_windows"] > LONG_INFERENCE_WINDOWS
            and cost["inference_windows"] == 0
        ):
            n_series = plan_entry.profile.data_profile.n_series
            remedies = cost_remedies(
                           forecasters = ["ForecasterFoundation"],
                           n_fits      = compare_n_fits,
                           steps       = result.plan.steps,
                           skip_folds  = compare_skip_folds,
                           false       = "false",
                       )
            compare_notice.append(
                ToolNotice(
                    source   = "runtime",
                    category = "CompareCostNotice",
                    message  = (
                        f"`compare` without `candidates` on this strategy runs "
                        f"ForecasterFoundation on up to "
                        f"{cost['compare_inference_windows']} inference windows "
                        f"({n_series} series x {cost['n_folds']} folds), which "
                        f"can take minutes on a CPU. Pass `candidates` to "
                        f"choose what runs, or use "
                        f"{join_remedies(remedies)}."
                    ),
                    count    = 1,
                )
            )

        return _register(
            state,
            object_id     = object_id,
            kind          = "cv",
            obj           = result,
            links         = links,
            summary       = summary,
            notices       = build_notices(
                                outcome.warnings,
                                plan_warnings  = result.plan.warnings,
                                data_warnings  = plan_entry.data_warnings,
                                server_notices = [
                                    *_cost_notices(
                                        cost,
                                        forecaster     = result.plan.forecaster,
                                        steps          = result.plan.steps,
                                        compare_cost   = compare_cost,
                                        compare_n_fits = compare_n_fits,
                                        backtest_fits  = backtest_fits,
                                        compare_fits   = compare_fits,
                                    ),
                                    *_missing_values_notices(
                                        plan_entry.obj, plan_entry.profile
                                    ),
                                    *compare_notice,
                                ],
                            ),
            source        = plan_entry,
            code          = result.code,
            code_file     = code_file,
            cost          = cost,
            # The arguments that can be changed: the same names, in the same
            # order, a strategy records when the user passes them.
            changeable    = list(CV_OVERRIDE_NAMES),
        )

    def _data_of(entry: Entry) -> str:
        # The file the profile was read from, checked again before it is
        # read: inside the allowed directory after resolving links, and as it
        # was when it was profiled.
        # A file now larger than the limit changed since it was profiled, and
        # is reported as such without reading it.
        path = _inputs.resolve_csv_path(entry.data_path, state.allowed, "data_path")
        _inputs.check_unchanged(
            path,
            entry.data_sha256,
            "data_path",
            profiled  = True,
            max_bytes = state.max_file_bytes,
        )
        return path

    def _run_plan_locally(plan_obj: Any, argument: str) -> None:
        # Every tool that runs a plan checks it here, besides the check made
        # when the plan was built.
        _check_foundation_kwargs(
            plan_obj.forecaster, plan_obj.estimator_kwargs, argument
        )
        model_id = state.models.model_of(plan_obj.forecaster, plan_obj.estimator)
        state.models.check(model_id, argument)
        state.models.check_backend(model_id, argument)
        package = _missing_package(plan_obj)
        if package is not None:
            raise missing_dependency_error(
                name    = plan_obj.estimator,
                package = package,
                field   = argument,
                details = {"estimator": plan_obj.estimator, "package": package},
            )

    def _keep_failure(exc: Exception) -> None:
        # The traceback and the code of a failed script never go in the
        # response: they are kept for `get_failure`, named in the details.
        text = failure_text(exc)
        if text is not None:
            attach_details(exc, {"failure_id": state.add_failure(text)})

    def _finish_run(
        control: CallControl,
        kind: ObjectKind,
        result: Any,
        frames: dict[str, Any],
    ) -> tuple[str, dict[str, str], tuple[str, bool, dict[str, str]], str | None, int]:
        # What every run writes once it ended: its CSV files, its summary and
        # its script when they are long, and the memory it takes, measured
        # here rather than in the event loop.
        control.check()
        object_id = store.new_id(kind)
        files: dict[str, str] = {}
        for role, frame in frames.items():
            files.update(state.write_frame(object_id, role, frame))
            control.wrote(files)
        summary = state.summary(object_id, result.describe())
        code_file = state.code_file(object_id, result.code)
        control.wrote(summary[2], code_file)
        return object_id, files, summary, code_file, estimate_nbytes(result)

    @_reported
    async def backtest(
        cv_id: Annotated[str, Field(description="Id returned by `create_cv`.")],
        plan_id: Annotated[str | None, Field(description=(
            "Plan to backtest, built from the same profile. Null for the plan "
            "the cross-validation strategy was built for."
        ))] = None,
        confirm_cost: Annotated[NonNegative | None, Field(description=(
            "Confirms an expensive run (above 50 estimator fits, or 500 "
            "inference windows of a foundation model), only once the user "
            "chose it: the number of its cost that `create_cv` or the error "
            "of a call without it gives (its estimator fits; its inference "
            "windows when only those are above). Without it, or with another "
            "number, such a run is an error and nothing runs. Ignored below "
            "the thresholds."
        ))] = None,
        ctx: Context = None,
    ) -> ToolResult:
        cv_entry = store.get(cv_id, "cv_id", ("cv",))
        cv_result = cv_entry.obj
        if plan_id is None:
            backtested, plan_link = cv_result.plan, cv_entry.envelope.links["plan_id"]
        else:
            plan_entry = store.get(plan_id, "plan_id", ("plan",))
            if plan_entry.profile_id != cv_entry.profile_id:
                raise ServerError(
                    f"The plan {plan_id!r} and the cross-validation strategy "
                    f"{cv_id!r} come from different profiles "
                    f"({plan_entry.profile_id!r} and {cv_entry.profile_id!r}).",
                    code    = "inconsistent_ids",
                    field   = "plan_id",
                    hint    = "Call `create_cv` with this plan.",
                    details = {"plan_id": plan_id, "cv_id": cv_id},
                )
            backtested, plan_link = plan_entry.obj, plan_entry.id
        # The argument that named the plan: the strategy names its own.
        _run_plan_locally(backtested, "plan_id" if plan_id is not None else "cv_id")

        def work(control: CallControl):
            from .._utils import cost_remedies, run_estimator_fits

            path = _data_of(cv_entry)
            try:
                result = state.assistant.backtest(
                    data          = path,
                    # The whole result, not its splitter: it says which
                    # parameters the user chose, which the summary states.
                    cv            = _copy(cv_result),
                    profile       = _copy(cv_entry.profile),
                    plan          = _copy(backtested),
                    show_progress = False,
                    confirm_cost  = False if confirm_cost is None else confirm_cost,
                )
            except CostNotConfirmedError as exc:
                remedies = cost_remedies(
                               forecasters = [backtested.forecaster],
                               n_fits      = exc.cost["n_fits"],
                               steps       = backtested.steps,
                               false       = "false",
                               fits        = _refit_fits(
                                                 cv_result.cv,
                                                 cv_entry.profile.data_profile,
                                                 run_estimator_fits(
                                                     cv_entry.profile.data_profile,
                                                     [backtested.forecaster],
                                                     backtested.steps,
                                                 ),
                                                 exc.cost["n_fits"],
                                             ),
                           )
                raise _cost_not_confirmed(
                    exc, "backtest", confirm_cost, remedies
                ) from None
            except SkforecastAIError as exc:
                _leave_to_user(exc, {"data": DATA_VALUES_HINT})
                _keep_failure(exc)
                raise
            _inputs.check_unchanged(path, cv_entry.data_sha256, "data_path")
            frames = {
                "predictions": result.predictions,
                "metrics": result.metrics,
                "error_by_step": result.error_by_step,
            }
            return result, *_finish_run(control, "backtest", result, frames)

        outcome = await run_call(
            work,
            report = _report(ctx),
            label  = backtested.forecaster,
        )
        result, object_id, files, summary, code_file, nbytes = outcome.value
        links = {
            "profile_id": cv_entry.profile_id, "plan_id": plan_link, "cv_id": cv_id,
        }
        cost = _cost(result.cv_config, result.plan.forecaster, result.plan.steps)
        state.measured_plans.add(_measured_key(cv_entry.profile_id, result.plan))
        records, coverage_notices = _coverage_notices(outcome.warnings)

        return _register(
            state,
            object_id = object_id,
            kind      = "backtest",
            obj       = result,
            links     = links,
            summary   = summary,
            notices   = build_notices(
                            records,
                            plan_warnings  = result.plan.warnings,
                            data_warnings  = cv_entry.data_warnings,
                            server_notices = [
                                *_estimator_notices(
                                    result.plan, cv_entry.profile, "backtest"
                                ),
                                *coverage_notices,
                                *_metric_notices(
                                    result.metrics, cv_entry.profile.data_profile
                                ),
                                *_observed_exog_notices(
                                    {"backtest": result.plan},
                                    cv_entry.profile,
                                    "backtest",
                                ),
                            ],
                        ),
            source    = cv_entry,
            code      = result.code,
            code_file = code_file,
            files     = files,
            nbytes    = nbytes,
            cost      = cost,
        )

    @_reported
    async def compare(
        cv_id: Annotated[str, Field(description=(
            "Id returned by `create_cv`: every candidate is backtested on its "
            "folds."
        ))],
        candidates: Annotated[list[CandidateArg] | None, Field(
            min_length  = 1,
            description = (
                "Null unless the user names models or settings to compare, "
                "or finds the full comparison too expensive: a list runs only "
                "its own candidates, so tell the user which recommended "
                "models it leaves out. "
                "Each one is {'name': ..., 'config': "
                "{...}}, e.g. [{'name': 'ridge', 'config': {'estimator': "
                "'Ridge'}}]. Null runs the candidates recommended by the "
                "profile: the forecasters of its family (with several series, "
                "ForecasterRecursiveMultiSeries and ForecasterFoundation), or "
                "the estimators of the recommended forecaster when that leaves "
                "one, without those above 500 estimator fits; plus the plan "
                "the strategy was built for, in the row 'Strategy plan', when "
                "it is none of them. The "
                "summary names the row of that plan, if any. A candidate that "
                "fails is ranked last with its error."
            ),
        )] = None,
        interval: Annotated[Interval | None, Field(description=(
            f"Prediction interval computed for every candidate. "
            f"{INTERVAL_DESCRIPTION} Null for the interval of the plan the "
            f"strategy was built for."
        ))] = None,
        metric: Annotated[Metric | None, Field(description=(
            f"Metric of every candidate. {METRIC_DESCRIPTION} Null for the "
            f"metric chosen for the plan the strategy was built for, if one "
            f"was chosen, else the one selected from the data."
        ))] = None,
        baseline: Annotated[bool, Field(description=(
            "Whether to add a baseline that repeats past values "
            "(ForecasterEquivalentDate) to the ranking: the best of up to four "
            "tried on the same folds (last value, last day, last week, mean of "
            "last 4 weeks for hourly data)."
        ))] = True,
        confirm_cost: Annotated[NonNegative | None, Field(description=(
            "Confirms an expensive run (all the candidates together above 50 "
            "estimator fits, or 500 inference windows of foundation models), "
            "only once the user chose it: the number of its cost that "
            "`create_cv` (without `candidates`) or the error of a call without "
            "it gives (the estimator fits; the inference windows when only "
            "those are above). Without it, or with another number, such a run "
            "is an error and nothing runs. Ignored below the thresholds."
        ))] = None,
        ctx: Context = None,
    ) -> ToolResult:
        from .._utils import plan_override_value
        from ..execution.comparison import STRATEGY_PLAN_NAME

        cv_entry = store.get(cv_id, "cv_id", ("cv",))
        profile_obj = cv_entry.profile
        # Without `interval`, the one of the plan of the strategy, so the
        # plan of the winner keeps the interval the agent asked for.
        shared_interval = interval
        if shared_interval is None and cv_entry.obj.plan.interval is not None:
            shared_interval = list(cv_entry.obj.plan.interval)
        # Likewise the metric, when one was chosen for that plan.
        shared_metric = metric
        if shared_metric is None and "metric" in cv_entry.obj.plan.overridden_fields:
            shared_metric = plan_override_value(cv_entry.obj.plan, "metric")
        configs = None
        if candidates is None:
            # The default candidates are named by their forecaster and run
            # the default foundation model, if any; the plan of the strategy
            # runs as one more row when it is none of them.
            models = {
                name: state.models.model_of(name, None)
                for name in profile_obj.forecaster_candidates
            }
            models[STRATEGY_PLAN_NAME] = state.models.model_of(
                cv_entry.obj.plan.forecaster, cv_entry.obj.plan.estimator
            )
        else:
            configs, models = [], {}
            for position, candidate in enumerate(candidates):
                prefix = f"candidates[{position}]"
                _inputs.check_text_argument(candidate.name, f"{prefix}.name")
                config = dict(candidate.config)
                forecaster_name = config.get("forecaster") or profile_obj.forecaster
                _check_foundation_kwargs(
                    forecaster_name,
                    config.get("estimator_kwargs"),
                    f"{prefix}.config.estimator_kwargs",
                )
                model_id = state.models.model_of(
                    forecaster_name, config.get("estimator")
                )
                state.models.check(model_id, f"{prefix}.config.estimator")
                models[candidate.name] = model_id
                configs.append((candidate.name, config))

        def work(control: CallControl):
            path = _data_of(cv_entry)
            uncached = state.models.uncached(models.values())

            def on_progress(event):
                # The start of a candidate repeats the count of the end of the
                # previous one, so it counts as a half step: the progress then
                # grows with every notification.
                started = event.status == "started"
                control.progress(
                    2 * event.completed + started,
                    2 * event.total,
                    f"{event.candidate}: {event.status}",
                    running = event.candidate if started else None,
                )

            try:
                result = state.assistant.compare(
                    data              = path,
                    cv                = _copy(cv_entry.obj),
                    profile           = _copy(profile_obj),
                    candidates        = copy.deepcopy(configs),
                    interval          = shared_interval,
                    metric            = shared_metric,
                    show_progress     = False,
                    baseline          = baseline,
                    progress_callback = on_progress,
                    confirm_cost      = False if confirm_cost is None else confirm_cost,
                )
            except CostNotConfirmedError as exc:
                from .._utils import comparison_remedies, run_estimator_fits
                from ..recommendation import resolve_cv_config

                shared, _ = resolve_cv_config(cv_entry.obj.cv, profile_obj.data_profile)
                remedies = comparison_remedies(
                               cost   = exc.comparison_cost,
                               n_fits = int(shared["n_fits"]),
                               steps  = cv_entry.obj.cv.steps,
                               false  = "false",
                               fits   = _refit_fits(
                                            cv_entry.obj.cv,
                                            profile_obj.data_profile,
                                            # Without candidates, those of
                                            # each strategy; with them, the
                                            # same ones.
                                            _default_compare_count(
                                                state.assistant,
                                                profile_obj,
                                                cv_entry.obj,
                                            ) if candidates is None
                                            else run_estimator_fits(
                                                profile_obj.data_profile,
                                                [
                                                    c.forecaster for c in
                                                    exc.comparison_cost.candidates.values()
                                                ],
                                                cv_entry.obj.cv.steps,
                                            ),
                                            int(shared["n_fits"]),
                                        ),
                           )
                fewer = (
                    "a list of `candidates`" if candidates is None
                    else "fewer `candidates`"
                )
                raise _cost_not_confirmed(
                    exc, "compare", confirm_cost, [fewer, *remedies]
                ) from None
            except SkforecastAIError as exc:
                _leave_to_user(exc, {"data": DATA_VALUES_HINT})
                _keep_failure(exc)
                # Every candidate failed, so no result carries the notice of
                # the weights the candidates that ran may have downloaded:
                # it goes in the details of the error.
                failures = getattr(exc, "failures", {})
                downloaded = state.models.announce(
                    (
                        model for model in uncached
                        if any(
                            models.get(name) == model
                            and failure.generated_code is not None
                            for name, failure in failures.items()
                        )
                    ),
                    ran = True,
                )
                if downloaded:
                    add_details(exc, {"notices": [n.model_dump() for n in downloaded]})
                raise
            _inputs.check_unchanged(path, cv_entry.data_sha256, "data_path")
            best = result.best_candidate
            frames = {
                "leaderboard": result.results,
                "best_predictions": best.predictions,
                "best_metrics": best.metrics,
            }
            object_id, files, summary, code_file, nbytes = _finish_run(
                control, "comparison", _Described(result, best.code), frames
            )
            # Long scripts and failures of the candidates, written once; file
            # names hold the position of a candidate, never its name.
            code_files = {}
            for position, (name, candidate) in enumerate(result.candidates.items()):
                name_code = state.code_file(
                    f"{object_id}-candidate-{position}", candidate.code
                )
                if name_code is not None:
                    code_files[name] = name_code
            failures = {}
            for position, (name, failure) in enumerate(result.failures.items()):
                failures[name] = state.long_text(
                    f"{object_id}-failure-{position}.txt",
                    candidate_failure_text(name, failure),
                    MAX_FAILURE_CHARS,
                )
            control.wrote(code_files, *(path for _, path in failures.values()))
            # The plan of the winner, registered so `forecast` can use it.
            best_plan = _describe_plan(control, profile_obj, best.plan)
            return (
                result, object_id, files, summary, code_file, code_files, failures,
                nbytes, best_plan, uncached,
            )

        outcome = await run_call(work, report=_report(ctx), label="compare")
        (
            result, object_id, files, summary, code_file, code_files, failures,
            nbytes, best_plan, uncached,
        ) = outcome.value
        best = result.best_candidate
        best_plan_id, best_summary, best_code = best_plan
        # Every candidate that ran is measured, not only the winner: a plan
        # built again with its decisions forecasts what the leaderboard
        # scored.
        state.measured_plans.update(
            _measured_key(cv_entry.profile_id, candidate.plan)
            for candidate in result.candidates.values()
        )
        plan_warnings = [
            text for candidate in result.candidates.values()
            for text in candidate.plan.warnings
        ]
        best_texts = set(best.plan.warnings)
        _plan_envelope(
            best_plan_id,
            best.plan,
            cv_entry,
            [r for r in outcome.warnings if notice_text(r) in best_texts],
            {"profile_id": cv_entry.profile_id, "comparison_id": object_id},
            best_summary,
            best_code,
        )
        # Only the candidates whose script ran (also those that failed while
        # running) can have downloaded weights. Their license is given too,
        # in the announcement of the download or alone.
        ran_models = [
            *(
                state.models.model_of(
                    candidate.plan.forecaster, candidate.plan.estimator
                )
                for candidate in result.candidates.values()
            ),
            *(
                models.get(name) for name, failure in result.failures.items()
                if failure.generated_code is not None
            ),
        ]
        # The one count of the comparison, made before any candidate ran
        # (the one its thresholds apply to): the totals of every candidate,
        # the baseline and those that failed included.
        cost = {
            "n_folds": result.cost.n_folds,
            "n_fits": result.cost.n_fits,
            "estimator_fits": result.cost.estimator_fits,
            "inference_windows": result.cost.inference_windows,
        }
        records, coverage_notices = _coverage_notices(outcome.warnings)
        records, left_out_notices = _left_out_notices(
            records, profile_obj, cv_entry.obj.cv.skip_folds
        )

        return _register(
            state,
            object_id            = object_id,
            kind                 = "comparison",
            obj                  = result,
            links                = {
                "profile_id": cv_entry.profile_id,
                "cv_id": cv_id,
                "best_plan_id": best_plan_id,
            },
            summary              = summary,
            notices              = build_notices(
                                       records,
                                       plan_warnings  = plan_warnings,
                                       data_warnings  = cv_entry.data_warnings,
                                       server_notices = [
                                           *state.models.notices(
                                               ran_models, uncached, ran=True
                                           ),
                                           *coverage_notices,
                                           *_unit_notices(
                                               result.results,
                                               cv_entry.profile.data_profile,
                                           ),
                                           *left_out_notices,
                                           # A failed candidate has no error.
                                           *_observed_exog_notices(
                                               {
                                                   name: candidate.plan
                                                   for name, candidate
                                                   in result.candidates.items()
                                               },
                                               cv_entry.profile,
                                               "compare",
                                           ),
                                           # The winner can need the future
                                           # values that the plan of the
                                           # strategy left out.
                                           *_exog_notices(
                                               best.plan,
                                               cv_entry.profile,
                                               forecast = False,
                                               subject  = (
                                                   "The plan of the winner "
                                                   "(`links.best_plan_id`)"
                                               ),
                                           ),
                                       ],
                                   ),
            source               = cv_entry,
            code                 = best.code,
            code_file            = code_file,
            candidate_code_files = code_files,
            candidate_failures   = failures,
            files                = files,
            nbytes               = nbytes,
            cost                 = cost,
        )

    @_reported
    async def forecast(
        plan_id: Annotated[str, Field(description=(
            "Id of the plan to run (from `plan`, `refine_plan` or "
            "`links.best_plan_id` of `compare`)."
        ))],
        test_size: Annotated[int | float | str | None, Field(description=(
            "Null to forecast the future. To evaluate instead, the test set: "
            "the last n observations (an integer, which must equal `steps`) "
            "or the ISO 8601 date it starts at. A fraction in (0, 1) only "
            "works when it gives exactly `steps` observations."
        ))] = None,
        exog_path: Annotated[str | None, Field(description=(
            "Absolute path of a CSV file with the future values of the "
            "exogenous variables, one row per date (and series) of the "
            "horizon, or for data without dates one row per step, in order. "
            "Required to forecast the future when the plan uses exogenous "
            "variables. The script of `get_code` reads them from this file, "
            "by its path, as it reads the data."
        ))] = None,
        ctx: Context = None,
    ) -> ToolResult:
        _inputs.check_not_numeric_text(test_size, "test_size")
        _check_test_size_date(test_size)
        plan_entry = store.get(plan_id, "plan_id", ("plan",))
        _run_plan_locally(plan_entry.obj, "plan_id")

        def work(control: CallControl):
            path = _data_of(plan_entry)
            exog_file, exog_digest = None, None
            if exog_path is not None:
                exog_file = _inputs.resolve_csv_path(
                    exog_path, state.allowed, "exog_path"
                )
                _inputs.check_file_size(exog_file, state.max_file_bytes, "exog_path")
                exog_digest = _inputs.file_sha256(exog_file)
            try:
                # The library reads the file with the profile of the data
                # (its date column, its series ids, the order of its dates),
                # and the script reads it by its path.
                result = state.assistant.forecast(
                    data      = path,
                    exog      = exog_file,
                    test_size = test_size,
                    profile   = _copy(plan_entry.profile),
                    plan      = _copy(plan_entry.obj),
                )
            except SkforecastAIError as exc:
                if exog_path is None:
                    # Without a file, the only error on `exog` is that the
                    # plan needs one: an argument left out, not content.
                    _leave_to_user(
                        exc, {"exog": FUTURE_EXOG_HINT}, kind=SkforecastAIError
                    )
                # A file that cannot be read as future values is as much
                # the user's as one with a wrong value in it.
                _leave_to_user(
                    exc, {"data": DATA_VALUES_HINT, "exog": EXOG_FILE_HINT}
                )
                _keep_failure(exc)
                raise
            _inputs.check_unchanged(path, plan_entry.data_sha256, "data_path")
            if exog_file is not None:
                _inputs.check_unchanged(exog_file, exog_digest, "exog_path")
            frames = {"predictions": result.predictions, "metrics": result.metrics}
            return result, *_finish_run(control, "forecast", result, frames)

        outcome = await run_call(
            work,
            report = _report(ctx),
            label  = plan_entry.obj.forecaster,
        )
        result, object_id, files, summary, code_file, nbytes = outcome.value
        # The notice is built first: an evaluation measures its plan for the
        # forecasts of the future that follow, not for itself.
        unmeasured = _unmeasured_notices(
            state.measured_plans, plan_entry.profile_id, plan_entry.obj, test_size
        )
        if test_size is not None:
            # Keyed by the plan it was given, without the `end_train` of the
            # split, so the forecast of the future of that plan finds it.
            state.measured_plans.add(
                _measured_key(plan_entry.profile_id, plan_entry.obj)
            )

        # The plan of an evaluation (with `end_train`) is never registered as
        # a plan: the forecast links the plan it was given.
        return _register(
            state,
            object_id = object_id,
            kind      = "forecast",
            obj       = result,
            links     = {"profile_id": plan_entry.profile_id, "plan_id": plan_id},
            summary   = summary,
            notices   = build_notices(
                            outcome.warnings,
                            plan_warnings  = result.plan.warnings,
                            data_warnings  = plan_entry.data_warnings,
                            server_notices = [
                                *_estimator_notices(
                                    result.plan, plan_entry.profile, "forecast"
                                ),
                                *_holdout_notices(result.predictions, test_size),
                                *(
                                    [] if test_size is None
                                    else _observed_exog_notices(
                                        {"forecast": result.plan},
                                        plan_entry.profile,
                                        "forecast",
                                    )
                                ),
                                *unmeasured,
                                *_metric_notices(
                                    result.metrics, plan_entry.profile.data_profile
                                ),
                                *_exog_notices(
                                    result.plan, plan_entry.profile, forecast=True
                                ),
                            ],
                        ),
            source    = plan_entry,
            code      = result.code,
            code_file = code_file,
            files     = files,
            nbytes    = nbytes,
        )

    @_reported
    async def get_failure(
        object_id: Annotated[str, Field(description=(
            "`details.failure_id` of an error, or the id of a comparison "
            "whose candidate failed."
        ))],
        candidate: Annotated[str | None, Field(description=(
            "Name of the failed candidate, required with the id of a "
            "comparison; null with a `failure_id`."
        ))] = None,
    ) -> FailureResult:
        with state.failures_lock:
            kept = state.failures.get(object_id)
        if kept is None and object_id.startswith("failure-"):
            raise ServerError(
                f"No failure is kept with the id {object_id!r}: the server keeps "
                f"the last {store.max_objects}, and none from a previous run.",
                code    = "unknown_id",
                field   = "object_id",
                details = {"id": object_id},
            )
        if kept is not None and candidate is not None:
            raise ServerError(
                f"{object_id!r} is the failure of one call: `candidate` only "
                f"applies to the id of a comparison.",
                code  = "invalid_argument",
                field = "candidate",
            )
        if kept is None:
            entry = store.get(object_id, "object_id", ("comparison",))
            failed = sorted(entry.candidate_failures)
            if not failed:
                raise ServerError(
                    f"Every candidate of the comparison {object_id!r} ran: it "
                    f"has no failure to return.",
                    code  = "invalid_argument",
                    field = "object_id",
                )
            if candidate is None:
                raise ServerError(
                    f"{object_id!r} is a comparison: name in `candidate` the "
                    f"failed candidate whose failure to return. Failed "
                    f"candidates: {failed}.",
                    code  = "invalid_argument",
                    field = "candidate",
                )
            if candidate not in entry.candidate_failures:
                raise ServerError(
                    f"The comparison {object_id!r} has no failed candidate named "
                    f"{candidate!r}. Failed candidates: {failed}.",
                    code  = "invalid_argument",
                    field = "candidate",
                )
            kept = entry.candidate_failures[candidate]
        text, path = kept

        return FailureResult(
            id             = object_id,
            candidate      = candidate,
            text           = text,
            text_truncated = path is not None,
            files          = {} if path is None else {"failure": path},
        )

    @_reported
    async def get_code(
        object_id: Annotated[str, Field(description=(
            "Id of a plan (its forecasting script), a cross-validation strategy "
            "(the code that builds it), a backtest, a forecast or a comparison "
            "(the script that ran)."
        ))],
        candidate: Annotated[str | None, Field(description=(
            "For a comparison, the candidate whose script to return. Null for "
            "the best one."
        ))] = None,
    ) -> CodeResult:
        entry = store.get(object_id, "object_id")
        if entry.code is None:
            raise ServerError(
                f"{object_id!r} is a {entry.kind}, which has no code: pass the id "
                f"of a plan, a cross-validation strategy, a backtest, a forecast "
                f"or a comparison.",
                code  = "invalid_argument",
                field = "object_id",
            )
        code, code_file = entry.code, entry.code_file
        if candidate is not None:
            if entry.kind != "comparison" or candidate not in entry.obj.candidates:
                names = []
                if entry.kind == "comparison":
                    names = sorted(entry.obj.candidates)
                raise ServerError(
                    f"{object_id!r} has no candidate {candidate!r} that ran. "
                    f"Candidates that ran: {names}.",
                    code  = "invalid_argument",
                    field = "candidate",
                )
            code = entry.obj.candidates[candidate].code
            code_file = entry.candidate_code_files.get(candidate)
        # The plan the script runs: of the object, or of a candidate of a
        # comparison (the best one unless another is named).
        obj = entry.obj
        if entry.kind == "comparison":
            ran = obj.best_candidate if candidate is None else obj.candidates[candidate]
            plan_obj = ran.plan
        else:
            plan_obj = obj if entry.kind == "plan" else obj.plan
        # In a worker thread: the first call reads the installed
        # distributions, which takes seconds (tens of them while a run holds
        # the GIL) and would hold every other call.
        requirements = await anyio.to_thread.run_sync(
            _requirements,
            code,
            state.models.model_of(plan_obj.forecaster, plan_obj.estimator),
        )
        if code_file is None:
            return CodeResult(
                id           = entry.id,
                kind         = entry.kind,
                candidate    = candidate,
                code         = code,
                requirements = requirements,
            )

        return CodeResult(
            id             = entry.id,
            kind           = entry.kind,
            candidate      = candidate,
            code           = code[:MAX_CODE_CHARS],
            code_truncated = True,
            requirements   = requirements,
            files          = {"code": code_file},
        )

    @_reported
    async def list_objects(
        kind: Annotated[ObjectKind | None, Field(description=(
            "Only the objects of this kind. Null for every kind."
        ))] = None,
    ) -> ObjectList:
        objects = [
            ObjectInfo(id=entry.id, kind=entry.kind, links=entry.envelope.links)
            for entry in store.entries()
            if kind is None or entry.kind == kind
        ]

        return ObjectList(
            objects       = objects,
            max_objects   = store.max_objects,
            max_memory_mb = store.max_bytes // (1024 * 1024),
            removed       = store.removed,
        )

    @_reported
    async def describe_object(
        object_id: Annotated[str, Field(description="Id of a registered object.")],
    ) -> ToolResult:
        return store.get(object_id, "object_id").envelope

    @_reported
    async def get_skill(
        name: Annotated[SkillName, Field(description=(
            f"Name of the skill: `{SERVER_SKILL}` is that of this server, the "
            "others are of skforecast."
        ))],
        reference: Annotated[str | None, Field(description=(
            "Name of one of the files that `references` of the response "
            "lists, to read it. Null for the SKILL.md, which says what each "
            "one holds: read it first."
        ))] = None,
    ) -> SkillResult:
        # The skill of the server is not one of those of `load_skill`, which
        # `ask()` chooses from, and it has no reference files.
        files = {} if name == SERVER_SKILL else skill_references(name)
        if reference is not None:
            # As the SKILL.md files write their links. What is left is still
            # only compared with the names of the files.
            reference = reference.removeprefix("references/")
        if reference is None and name == SERVER_SKILL:
            text = (_SERVER_SKILLS_DIR / name / "SKILL.md").read_text(
                encoding="utf-8"
            )
        elif reference is None:
            text = load_skill(f"{name}{SKILL_MD_ONLY_SUFFIX}")
        elif reference in files:
            text = files[reference].read_text(encoding="utf-8")
        else:
            available = (
                f"Its reference files: {list(files)}." if files
                else "It has none: leave `reference` null."
            )
            raise ServerError(
                f"The skill {name!r} has no reference file {reference!r}. "
                f"{available}",
                code  = "invalid_argument",
                field = "reference",
            )

        return SkillResult(
            name               = name,
            reference          = reference,
            text               = text,
            references         = list(files),
            skforecast_version = skforecast_docs_version(),
        )

    return [
        _StrictTool.build(profile, "profile", (
            "Profile a CSV file: frequency, series, exogenous columns and the "
            "recommended forecaster and estimator. The first step: returns a "
            "profile id, which `plan` takes."
        )),
        _StrictTool.build(plan, "plan", (
            "Build a forecasting plan (lags, window features, metric, "
            "preprocessing, interval) from a profile id and a horizon. Returns "
            "a plan id, which `create_cv` and `forecast` take. Every call creates "
            "a new plan, even with the same arguments. To change a "
            "decision of an existing plan, use `refine_plan`."
        )),
        _StrictTool.build(refine_plan, "refine_plan", (
            "Build a new plan from an existing one, changing some of its "
            "decisions and keeping the others: use it instead of `plan` to "
            "change a plan. Returns a new plan id; the original plan is kept."
        )),
        _StrictTool.build(create_cv, "create_cv", (
            "Build a time series cross-validation strategy (TimeSeriesFold) for "
            "a plan id. Returns a cv id, which `backtest` and `compare` take, "
            "and its cost in `cost`: read it before running them."
        )),
        _StrictTool.build(backtest, "backtest", (
            "Backtest one plan with a cv id of `create_cv`: metrics over the "
            "folds, with the predictions and metrics in CSV files named by the "
            "new id, so no run overwrites another. To rank several "
            "configurations, use `compare`. Returns a backtest id."
        )),
        _StrictTool.build(compare, "compare", (
            "Backtest several configurations on the folds of a cv id of "
            "`create_cv` and rank them by `metric`; for one plan, use "
            "`backtest`. A request for a hyperparameter or grid search is no "
            "reason to call it: say that the server does not search and do it "
            "with skforecast code, after reading its skill (`get_skill`). "
            "Reports progress per "
            "candidate and can be cancelled between candidates. Returns a "
            "comparison id and the plan of the winner in "
            "`links.best_plan_id`, which `forecast` takes."
        )),
        _StrictTool.build(forecast, "forecast", (
            "Run a plan: forecast the future, or evaluate on a test set with "
            "`test_size`. Predictions and metrics go to CSV files. A forecast "
            "of the future has no error measure: backtest or compare the plan "
            "first. Returns a forecast id."
        )),
        _StrictTool.build(get_code, "get_code", (
            "Return the Python script of an object and the packages it needs: "
            "the one that ran, or that would run for a plan (a profile has "
            "none). For a run that failed, use `get_failure`."
        ), read_only=True),
        _StrictTool.build(get_failure, "get_failure", (
            "Return the traceback and the code of a failed run (the "
            "`details.failure_id` of an error) or of a failed candidate of a "
            "comparison. The id of an object that did not fail is "
            "`invalid_argument`; for the script of a run that worked, use "
            "`get_code`."
        ), read_only=True),
        _StrictTool.build(list_objects, "list_objects", (
            "List the ids of the profiles, plans, strategies and runs the "
            "server keeps, most recently used first; beyond its limits the "
            "least recently used are removed, and none survives a restart. "
            "Use `describe_object` to read one."
        ), read_only=True),
        _StrictTool.build(describe_object, "describe_object", (
            "Return again the response that created an object (summary, links, "
            "notices, files), from an id of any response or of `list_objects`: "
            "use it when that response is no longer at hand. For the script "
            "use `get_code`; for a failure, `get_failure`. An id the server "
            "no longer keeps is `unknown_id`: create the object again."
        ), read_only=True),
        _StrictTool.build(get_skill, "get_skill", (
            f"Read a skill. `{SERVER_SKILL}` has the workflow and the rules of "
            "this server: read it before the first call to its other tools. "
            "The others are the guides of skforecast, each on one topic with "
            "code examples: use them for questions about forecasting with "
            "skforecast and to write the code of what this server does not do. "
            "Not needed for a skill that your client already has and loads. "
            "Returns one file per call: the SKILL.md, or one of its "
            "`references`."
        ), read_only=True, needs_core=False),
    ]


def _check_writable(output: Path) -> None:
    """
    Check that the server can write files in its output directory, so a
    directory it cannot write stops the server when it starts rather than
    every run when it ends.
    """

    try:
        with tempfile.NamedTemporaryFile(dir=output, prefix=".skforecast-ai-check-"):
            pass
    except OSError as exc:
        raise InvalidInputError(
            f"The output directory {str(output)!r} cannot be written: "
            f"{exc.strerror or exc}.",
            field = "output_dir",
        ) from exc


# Errors of a stream whose other end is gone: the client closed its pipes.
_DISCONNECTED = (
    BrokenPipeError,
    ConnectionResetError,
    anyio.BrokenResourceError,
    anyio.ClosedResourceError,
)
# ERROR_BROKEN_PIPE and ERROR_NO_DATA of Windows.
_WINDOWS_BROKEN_PIPE = (109, 232)


def _client_disconnected(exc: BaseException) -> bool:
    """
    Whether an exception, or every exception of a group, says that the
    client closed its end of the connection.
    """

    if isinstance(exc, BaseExceptionGroup):
        return all(_client_disconnected(item) for item in exc.exceptions)

    if isinstance(exc, _DISCONNECTED):
        return True
    # Windows reports a write to a pipe whose reader is gone as a plain
    # OSError: "Invalid argument", or its own error of a pipe that is
    # broken (109) or being closed (232).
    return isinstance(exc, OSError) and (
        getattr(exc, "winerror", None) in _WINDOWS_BROKEN_PIPE
        or (sys.platform == "win32" and exc.errno == errno.EINVAL)
    )


class _OneLineFormatter(logging.Formatter):
    """
    Format of the log of the server: one line per record (the traceback of
    an unexpected error follows it), never wrapped to the terminal width.
    """

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")


def _build_state(
    allow_dir: str | Path,
    output_dir: str | Path | None,
    max_objects: int,
    max_memory_mb: int,
    allow_models: Iterable[str] = (),
    max_file_mb: int = DEFAULT_MAX_FILE_MB,
) -> _ServerState:
    """
    Check the settings of a server and build what its tools share.
    """

    for name, value in (("max_objects", max_objects), ("max_memory_mb", max_memory_mb)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise InvalidInputError(
                f"`{name}` must be an integer of at least 1, got {value!r}.",
                field = name,
            )
    if isinstance(max_file_mb, bool) or not isinstance(max_file_mb, int) or (
        max_file_mb < 0
    ):
        raise InvalidInputError(
            f"`max_file_mb` must be an integer of at least 0 (0 for no "
            f"limit), got {max_file_mb!r}.",
            field = "max_file_mb",
        )
    allowed = AllowedDir.from_path(allow_dir)
    if isinstance(allow_models, str):
        allow_models = [allow_models]
    models = ModelPolicy(allowed_prefixes=check_allow_models(allow_models))
    if output_dir is None:
        output = Path(tempfile.mkdtemp(prefix="skforecast-ai-mcp-"))
    else:
        output = Path(os.path.abspath(os.fspath(output_dir)))
        try:
            output.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise InvalidInputError(
                f"The output directory {str(output)!r} cannot be created: "
                f"{exc.strerror or exc}.",
                field = "output_dir",
            ) from exc

    _check_writable(output)
    store = Store(
        max_objects = max_objects,
        max_bytes   = max_memory_mb * 1024 * 1024,
    )

    return _ServerState(
        allowed        = allowed,
        output_dir     = output,
        store          = store,
        models         = models,
        max_file_bytes = max_file_mb * 1024 * 1024,
    )


def _build_server(state: _ServerState, serve_skills: bool = True) -> MCPServer:
    """
    Build the MCP server of a state, with the skills of the package as an
    extension of MCP unless `serve_skills` is False.
    """

    arguments: dict[str, Any] = {
        "name": "skforecast-ai",
        "title": "skforecast-ai",
        "instructions": _instructions(state.allowed),
        "version": __version__,
        "tools": _build_tools(state),
    }
    if serve_skills:
        # The extension is in beta: a later 2.x release of `mcp` may change
        # it, and uvx installs the newest one. The skills also come from
        # `get_skill`, so a server without the extension is still complete,
        # and one that does not start is of no use to anyone.
        try:
            from mcp.extensions.skills.server import Skills

            package = Path(__file__).resolve().parent.parent
            skills = Skills(package / "skills", _SERVER_SKILLS_DIR)
            return MCPServer(**arguments, extensions=[skills])
        except Exception as exc:
            logger.warning(
                "The server starts without the Skills extension of MCP "
                "(%s: %s). The tools work as usual, and `get_skill` gives "
                "the skills.",
                type(exc).__name__,
                exc,
            )

    return MCPServer(**arguments)


def create_server(
    allow_dir: str | Path,
    output_dir: str | Path | None = None,
    max_objects: int = DEFAULT_MAX_OBJECTS,
    max_memory_mb: int = DEFAULT_MAX_MEMORY_MB,
    allow_models: Iterable[str] = (),
    max_file_mb: int = DEFAULT_MAX_FILE_MB,
    serve_skills: bool = True,
) -> MCPServer:
    """
    Create the MCP server of skforecast-ai, without running it.

    Useful to test the server in memory (`mcp.Client(server)`) or to run it
    with another transport. `run_server()` creates it and serves it over
    stdio, as the `skforecast-ai mcp` command does.

    Parameters
    ----------
    allow_dir : str, Path
        Directory the server may read data from. Only absolute paths of CSV
        files inside it are accepted, also after resolving symbolic links.
    output_dir : str, Path, default None
        Directory of the files the server writes: predictions, metrics and
        leaderboards as CSV, and summaries, scripts and failures too long for
        a response. It is created if it does not exist. When None, a new
        temporary directory, kept when the server stops.
    max_objects : int, default 256
        Most objects the server keeps; the least recently used ones are
        removed beyond it.
    max_memory_mb : int, default 1024
        Memory, in MB, the objects may take (an estimate); the least
        recently used ones are removed beyond it.
    allow_models : iterable of str, default ()
        Model ID prefixes of foundation models that the server may run
        although their license restricts commercial use, their weights are
        gated, their provider requires an account or skforecast gives no
        license information (`'google/timesfm-3.0'`).
        Each must start with the prefix of an adapter of skforecast. Other
        models run without it.
    max_file_mb : int, default 256
        Largest CSV file (data or future exogenous values) the server reads,
        in MB, checked on the size of the file before reading it. 0 for no
        limit.
    serve_skills : bool, default True
        Whether the server offers the skills of the package with the Skills
        extension of MCP, so a client that supports it lists them as its own.
        If the installed version of `mcp` cannot serve them, the server is
        created without the extension and says so in its log. The tool
        `get_skill` does not depend on it.

    Returns
    -------
    server : MCPServer
        Server of the `mcp` package with the tools of skforecast-ai.
    """

    state = _build_state(
        allow_dir, output_dir, max_objects, max_memory_mb, allow_models, max_file_mb
    )

    return _build_server(state, serve_skills)


def run_server(
    allow_dir: str | Path,
    output_dir: str | Path | None = None,
    max_objects: int = DEFAULT_MAX_OBJECTS,
    max_memory_mb: int = DEFAULT_MAX_MEMORY_MB,
    allow_models: Iterable[str] = (),
    max_file_mb: int = DEFAULT_MAX_FILE_MB,
    serve_skills: bool = True,
) -> None:
    """
    Run the MCP server of skforecast-ai over stdio until the client closes.

    The working directory of the process becomes `output_dir`, so a library
    that writes files next to it (CatBoost writes `catboost_info/`) does not
    write them into the project of the user. As it starts serving, it starts
    importing pandas, scikit-learn, scipy and skforecast in a background
    thread, which the handshake does not need and every tool waits for.
    While it serves, the logger
    `skforecast_ai.mcp` writes one plain line per record to the standard
    error and does not pass its records to the root logger; both are
    restored when it returns. When the client disconnects, also during a
    call, it logs one line and returns instead of raising, and the standard
    output (the closed pipe of the client) is pointed to the null device so
    flushing it at exit does not fail again.

    Parameters
    ----------
    allow_dir : str, Path
        Directory the server may read data from. Only absolute paths of CSV
        files inside it are accepted, also after resolving symbolic links.
    output_dir : str, Path, default None
        Directory of the files the server writes: predictions, metrics and
        leaderboards as CSV, and summaries, scripts and failures too long for
        a response. It is created if it does not exist. When None, a new
        temporary directory, kept when the server stops.
    max_objects : int, default 256
        Most objects the server keeps.
    max_memory_mb : int, default 1024
        Memory, in MB, the objects may take (an estimate).
    allow_models : iterable of str, default ()
        Model ID prefixes of foundation models that the server may run
        although their license restricts commercial use, their weights are
        gated, their provider requires an account or skforecast gives no
        license information.
    max_file_mb : int, default 256
        Largest CSV file the server reads, in MB; 0 for no limit.
    serve_skills : bool, default True
        Whether the server offers the skills of the package with the Skills
        extension of MCP (see `create_server()`).

    Returns
    -------
    None
    """

    state = _build_state(
        allow_dir, output_dir, max_objects, max_memory_mb, allow_models, max_file_mb
    )
    os.chdir(state.output_dir)
    # The log of the server goes to stderr in plain lines; the SDK of MCP
    # configures a handler that wraps them to the width of a terminal.
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_OneLineFormatter())
    previous = (logger.level, logger.propagate)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    wire = _stdout_stat()
    wire_fd = _stdout_duplicate() if sys.platform == "win32" else None
    try:
        logger.info(
            "skforecast-ai MCP server: reads CSV files in %s, writes files to %s.",
            state.allowed.path,
            state.output_dir,
        )
        # Here, and not before, so its warning goes through the handler.
        server = _build_server(state, serve_skills)
        # The core is imported in the background while the server answers
        # its client: the handshake and `tools/list` do not need it, and
        # starting it here instead of after the first answer costs the
        # handshake nothing measurable.
        _preload.PRELOAD.start()
        try:
            server.run("stdio")
        except BaseException as exc:
            if not _client_disconnected(exc):
                raise
            # The client went away while a call ran: nothing is left to
            # answer, so the server stops as if the client had closed it.
            logger.info("The client disconnected; the server stops.")
            _discard_stdout(wire, wire_fd)
    finally:
        if wire_fd is not None:
            try:
                os.close(wire_fd)
            except OSError:
                pass
        logger.removeHandler(handler)
        logger.setLevel(previous[0])
        logger.propagate = previous[1]


def _stdout_stat() -> os.stat_result | None:
    """
    Return the status of the file behind the standard output (the pipe of
    the client), or None when it has no file descriptor.
    """

    try:
        return os.fstat(sys.stdout.fileno())
    except (OSError, ValueError):
        return None


def _stdout_duplicate() -> int | None:
    """
    Return a duplicate of the descriptor of the standard output, kept open
    to tell later which descriptors are open on the pipe of the client, or
    None when it has no file descriptor.
    """

    try:
        return os.dup(sys.stdout.fileno())
    except (OSError, ValueError):
        return None


def _same_windows_object(fd: int, other: int) -> bool:
    """
    Whether two descriptors are open on the same object of Windows (two
    duplicates of a pipe), which their status does not tell there.
    """

    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        compare = ctypes.WinDLL("kernelbase").CompareObjectHandles
        compare.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        compare.restype = wintypes.BOOL

        return bool(compare(msvcrt.get_osfhandle(fd), msvcrt.get_osfhandle(other)))
    except (ImportError, AttributeError, OSError, ValueError):
        return False


def _discard_stdout(
    wire: os.stat_result | None = None,
    wire_fd: int | None = None,
) -> None:
    """
    Point the standard output to the null device, so flushing it when the
    process ends does not fail again on the closed pipe.

    The SDK of MCP writes the responses through a private duplicate of the
    standard output, whose buffer is flushed when the process ends: every
    other descriptor open on the same pipe (`wire`, its status when the
    server started) is pointed to the null device too. Without it the
    process ended with "Exception ignored ... BrokenPipeError" on the
    standard error. The duplicates are told by the device and inode of the
    pipe. Windows gives none to a pipe (both are 0, so every pipe of the
    process would pass for the one of the client): there they are told by
    comparing each descriptor with `wire_fd`, a duplicate of the standard
    output kept since the server started.
    """

    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return
    try:
        descriptors = {1}
        try:
            descriptors.add(sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        if sys.platform == "win32":
            if wire_fd is not None:
                for fd in range(3, _MAX_DESCRIPTORS):
                    if fd != devnull and _same_windows_object(fd, wire_fd):
                        descriptors.add(fd)
        elif wire is not None:
            for fd in range(3, _MAX_DESCRIPTORS):
                if fd == devnull:
                    continue
                try:
                    if os.path.samestat(os.fstat(fd), wire):
                        descriptors.add(fd)
                except OSError:
                    continue
        for fd in descriptors:
            try:
                os.dup2(devnull, fd)
            except OSError:
                pass
    finally:
        os.close(devnull)
