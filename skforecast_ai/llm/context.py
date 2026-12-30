################################################################################
#                               llm: Context                                   #
#                                                                              #
# Context message building and DataFrame serialization for LLM prompts.        #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
import ast
import re
import unicodedata
from typing import Any
import pandas as pd
from .._constants import (
    AUTOREG_FORECASTERS,
    CONTEXT_HEAD_TAIL_ROWS,
    MAX_CONTEXT_DATAFRAME_ROWS,
    MAX_DESCRIBE_ITEMS,
    MAX_LEADERBOARD_ROWS,
    N_EVALUATED_COLUMN,
    OBSERVED_COLUMN,
)
from ..profiling.data_profile import plan_data_warnings
from ..recommendation.missing_values import missing_values_advice
from ..rendering.backtesting import _get_quantiles_from_plan
from ..schemas import ComparisonResult, ForecastingProfile, ForecastPlan


# Per-series lines in the dataset and profile sections are capped so a
# wide multi-series dataset cannot crowd the prompt.
MAX_STATS_SERIES = 5
MAX_PACF_LAGS = 15

# Limits that only `describe()` applies (`for_describe=True`), so its text
# stays short with hundreds of series: at most `MAX_DESCRIBE_ITEMS` items
# of any list, and the first `MAX_STATS_SERIES` series of the metrics plus
# the aggregated rows. Each cut says how many items there were. The
# context of `ask()` keeps its own limits.
_AGGREGATED_METRIC_ROWS = ("average", "weighted_average", "pooling")
# Columns of the backtest predictions that identify a prediction rather than
# measure it, so they get no statistics.
_IDENTIFIER_COLUMNS = ("fold", "step")

# Sentences addressed to the LLM of `ask()`: they tell it how to use the
# context, they state nothing about the result. `describe()` leaves them
# out (`for_describe=True`); with `for_describe=False` every renderer
# writes them exactly where it always did.
PLAN_CODE_NOTE = (
    "Note: A validated Python script implementing this plan is "
    "generated separately. Do not generate code yourself."
)
SCRIPT_NOTE = (
    "The script is available to the user as `result.code`; describe it "
    "from this summary and the plan, do not reproduce it."
)
BACKTEST_SCRIPT_NOTE = (
    "It has not been run: for its metrics, the user runs it or calls "
    "`assistant.backtest()`."
)
FORECAST_SCRIPT_NOTE = (
    "It has not been run: for its predictions, the user runs it or calls "
    "`assistant.forecast()`."
)
RANKING_NOTE = (
    "Do not re-rank the candidates or recompute the table, and do not "
    "suggest reasons for the ranking beyond the metric values: the "
    "leaderboard reports what happened, not why."
)
LEADERBOARD_NOTE = (
    "Do not name, count, or score a candidate that does not appear below."
)


def _fmt(value: float) -> str:
    """Format a statistic with four significant digits."""
    return f"{value:.4g}"


def _limited(items, limit: int):
    """Yield at most `limit` items."""
    for position, item in enumerate(items):
        if position >= limit:
            return
        yield item


def _first_items(items: list, for_describe: bool) -> tuple[list, str]:
    """
    Keep the first `MAX_DESCRIBE_ITEMS` items of a list for `describe()`.

    Parameters
    ----------
    items : list
        Items to show.
    for_describe : bool
        Whether the list is rendered for `describe()`. When False, every
        item is kept.

    Returns
    -------
    shown : list
        Items to show.
    suffix : str
        `' (first N of M)'` when the list was cut, an empty string
        otherwise.
    """

    if not for_describe or len(items) <= MAX_DESCRIBE_ITEMS:
        return list(items), ""

    return (
        list(items[:MAX_DESCRIBE_ITEMS]),
        f" (first {MAX_DESCRIBE_ITEMS} of {len(items)})",
    )


# The start of text that reads as the opening or closing tag of a section
# ('<forecast_context>', '</forecast_plan', with or without its '>').
_TAG_START = re.compile(r"<(?=/?[A-Za-z])")

# Line breaks and other control characters, line and paragraph separators,
# as in the comments of the scripts (`_comment_text`), plus the invisible
# format characters (a zero-width space), which could split a tag the
# pattern above would otherwise find.
_FREE_TEXT_ESCAPED_CATEGORIES = frozenset({"Cc", "Zl", "Zp", "Cf"})

# UTC offset at the end of a date written by the profile (`+02:00`).
_UTC_OFFSET = re.compile(r"[+-]\d{2}:\d{2}$")

# What `str.splitlines` breaks a text at, written out so the two agree.
_LINE_BREAK = re.compile(r"\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85  ]")


def _without_tags(text: str) -> str:
    """
    Write the `<` that starts text read as a tag (`<forecast_context>`,
    `</forecast_plan`) as `&lt;`, so the text cannot open or close a section.
    Comparisons such as `n < 500` are left as they are.
    """

    return _TAG_START.sub("&lt;", text)


def _one_line(text: Any) -> str:
    """
    Write a name or a message of the data on one line of a section.

    Column names, series ids and the warnings that quote them come from the
    data (the header of a CSV file) or from a profile loaded from JSON.
    Characters of the Unicode categories Cc, Zl, Zp and Cf (line breaks and
    other control characters, line and paragraph separators, invisible
    format characters) are written as their escape sequence (`'\\n'`
    becomes the two characters `\\n`), so the text cannot start a line of
    its own. Tags are escaped by `_tag` when the section is closed.

    Parameters
    ----------
    text : object
        Name or message. Anything that is not a str is formatted with `str`.

    Returns
    -------
    text : str
        The same text on a single line.
    """

    return "".join(
        char.encode("unicode_escape").decode("ascii")
        if unicodedata.category(char) in _FREE_TEXT_ESCAPED_CATEGORIES
        else char
        for char in str(text)
    )


def _free_text(text: str, indent: str = "    ") -> str:
    """
    Make a free text safe to write as one item of a section.

    The explanations of a profile and of a plan and the reasons of the
    preprocessing steps are free text: an object loaded from JSON
    (`--from-plan`) can hold any, and `refine_plan()` appends the reasoning
    of the LLM, which has paragraphs, to the explanation of the plan. Each
    line after the first is written indented under the item, so it stays
    readable and cannot be read as an item of the section; empty lines are
    dropped. The other characters of the Unicode categories Cc and Cf
    (control and invisible format characters) are written as their escape
    sequence, and the `<` that starts text read as a tag is written as
    `&lt;`. A text without any of them, comparisons such as `n < 500`
    included, is returned unchanged, as are the texts `plan()` writes.

    Parameters
    ----------
    text : str
        Free text of a profile or a plan.
    indent : str, default `'    '`
        What the lines after the first start with: deeper than any item of
        the section the text is written in.

    Returns
    -------
    text : str
        The same text, without tags, with its lines after the first
        indented.
    """

    lines = [
        _without_tags(_one_line(line.strip()))
        for line in _LINE_BREAK.split(text)
    ]
    lines = [line for line in lines if line] or [""]

    return f"\n{indent}".join(lines)


def _tag(name: str, body: str, nested: str = "") -> str:
    """
    Wrap a rendered section body in an XML-style tag.

    Markdown headings are ambiguous inside the prompt: the loaded skills,
    the context block, and the answer the LLM is asked to produce all use
    `##`. Tagging each section instead makes the boundary between injected
    deterministic output and everything else unambiguous.

    The body carries text this module does not write: names of columns and
    series, warnings and explanations that quote them, tables of results.
    Any text in it that reads as a tag is escaped (`_without_tags`), so the
    only tags of the context are the ones written here.

    Parameters
    ----------
    name : str
        Tag name.
    body : str
        Already rendered section body.
    nested : str, default `''`
        Section already rendered by this function, written after the body
        with its tags as they are.

    Returns
    -------
    section : str
        Body wrapped in an opening and closing tag.
    """

    body = _without_tags(body)
    if nested:
        body = f"{body}\n{nested}"

    return f"<{name}>\n{body}\n</{name}>"


def join_sections(sections: list[str | None]) -> str:
    """
    Compose rendered sections into a single `<forecast_context>` block.

    This is the composition entry point for result types. A result builds
    the list of sections it wants and joins them, so adding a new result
    type never changes the signature of an existing renderer or forces
    unrelated callers to pass arguments they ignore.

    Parameters
    ----------
    sections : list of str or None
        Rendered sections in the order they should appear. Entries that
        are None or empty are dropped, so a renderer that had nothing to
        say can be listed unconditionally.

    Returns
    -------
    context : str
        Wrapped context block, or an empty string when every section is
        empty.

    Examples
    --------
    >>> join_sections([                                    # doctest: +SKIP
    ...     render_dataset_section(profile),
    ...     render_plan_section(plan),
    ... ])

    """

    rendered = [section for section in sections if section]
    if not rendered:
        return ""

    return (
        "<forecast_context>\n"
        + "\n".join(rendered)
        + "\n</forecast_context>"
    )


def _without_observed(
    df: Any, send_observed: bool, name_flag: bool = True
) -> tuple[Any, str]:
    """
    Leave the observed values out of a frame of predictions unless they
    may be sent.

    The `y_true` column of the backtest predictions of skforecast (0.27.0
    or later) holds values of the dataset, which reach the LLM only with
    `send_data_to_llm=True`. Without it, the column is dropped and a
    sentence says that it exists, so a question about it is not answered
    as if the predictions had none.

    Parameters
    ----------
    df : pandas DataFrame
        Frame of predictions.
    send_observed : bool
        Whether the values of `y_true` may be included.
    name_flag : bool, default True
        Whether the sentence names `send_data_to_llm`. The summary of
        `describe()`, which the MCP server returns, leaves it out: the
        server has no such argument, so naming it would send its agent
        after a setting it cannot change.

    Returns
    -------
    df : pandas DataFrame
        The frame, without `y_true` when its values may not be sent.
    notice : str
        Sentence saying that `y_true` is withheld, or an empty string.
    """

    if send_observed or OBSERVED_COLUMN not in df.columns:
        return df, ""
    how = ", sent only with `send_data_to_llm=True`" if name_flag else ""
    notice = (
        f"The predictions also have a `{OBSERVED_COLUMN}` column with the "
        f"observed value of each prediction; it is not shown: its values "
        f"are those of the dataset{how}."
    )

    return df.drop(columns=OBSERVED_COLUMN), notice


def _missing_predictions_note(df: Any) -> str:
    """
    Sentence counting the rows of a frame of predictions without a point
    prediction, or an empty string when there is none.

    The per-column statistics skip missing values, so without it the rows
    without a prediction go unnoticed. skforecast (0.27.0 or later) leaves
    every prediction column missing in a backtest of several series at the
    dates without an observed value, which its metrics do not evaluate; the
    sentence says so only when every row without a prediction is one of
    them. The point prediction is `pred`; only a result saved by a version
    before 0.6.0 (skforecast 0.27 or earlier), whose backtest of a
    foundation model with an interval has quantiles and no `pred`, falls
    back to its median `q_0.5`.
    """
    point_col = next((col for col in ("pred", "q_0.5") if col in df.columns), None)
    if point_col is None:
        return ""
    missing = df[point_col].isna()
    n_missing = int(missing.sum())
    if n_missing == 0:
        return ""
    rows = f"{n_missing} row{'s' if n_missing != 1 else ''}"
    if (
        OBSERVED_COLUMN in df.columns
        and df.loc[missing, OBSERVED_COLUMN].isna().all()
    ):
        return (
            f"{rows} {'have' if n_missing != 1 else 'has'} no prediction "
            f"(missing in every prediction column): the dates "
            f"without an observed value of the series, which the metrics do "
            f"not evaluate."
        )

    return (
        f"{rows} {'have' if n_missing != 1 else 'has'} no prediction "
        f"(missing value in `{point_col}`)."
    )


def _serialize_dataframe(
    df: Any,
    max_rows: int = MAX_CONTEXT_DATAFRAME_ROWS,
    send_observed: bool = False,
) -> str:
    """
    Serialize a DataFrame for LLM context, truncating if too large.

    Parameters
    ----------
    df : pandas DataFrame
        Frame to serialize.
    max_rows : int, default `MAX_CONTEXT_DATAFRAME_ROWS`
        Frames with at most this many rows are rendered in full. Larger
        frames are reduced to their head and tail plus a per-column
        summary.
    send_observed : bool, default False
        Whether the observed values of a backtest (`y_true`), which are
        values of the dataset, may be included. When False the column is
        left out of the rows and of the summary, and a sentence says so.

    Returns
    -------
    serialized : str
        Rendered frame.
    """

    missing_notice = _missing_predictions_note(df)
    df, observed_notice = _without_observed(df, send_observed)
    observed_notice = "".join(
        f"\n{line}" for line in (missing_notice, observed_notice) if line
    )
    n_rows = len(df)
    if n_rows <= max_rows:
        return (
            f"Total rows: {n_rows} (all shown below).{observed_notice}\n"
            f"{df.to_string()}"
        )

    head = df.head(CONTEXT_HEAD_TAIL_ROWS).to_string()
    tail = df.tail(CONTEXT_HEAD_TAIL_ROWS).to_string(header=False)
    omitted = n_rows - 2 * CONTEXT_HEAD_TAIL_ROWS

    # State the row count and the limits of the sample explicitly. Without
    # this, an early row and a late row get compared as if they were
    # adjacent, and the resulting sampling artifact is reported as a trend
    # across the horizon.
    notice = (
        f"Total rows: {n_rows}. Only the first {CONTEXT_HEAD_TAIL_ROWS} and "
        f"last {CONTEXT_HEAD_TAIL_ROWS} rows are shown; the {omitted} interior "
        f"rows were not provided. Do not describe trends, growth, or "
        f"progression across the horizon from these rows, and do not compare "
        f"an early row against a late row as if they were adjacent. Use the "
        f"per-column summary below for any statement about the full set of "
        f"rows."
    )

    # `fold` and `step` are identifiers, not measurements: the mean fold
    # index or step is noise that would be quoted back as if it described
    # the predictions.
    numeric_cols = df.select_dtypes(include="number").drop(
        columns=list(_IDENTIFIER_COLUMNS), errors="ignore"
    )
    stats = ""
    if not numeric_cols.empty:
        # Report per-column statistics rather than a single blended value.
        # Collapsing point predictions and interval bounds (e.g. `pred`,
        # `lower_bound`, `upper_bound`) into one min/max/mean would let the
        # reader mistake an interval edge for a forecast value.
        #
        # No format spec: these values are quoted back as facts, and a
        # rounded figure presented as `max` is exactly the fabricated number
        # the prompt forbids. Verbosity is the cheaper failure.
        lines = ["", "Per-column summary (all rows):"]
        for col in numeric_cols.columns:
            col_data = numeric_cols[col]
            lines.append(
                f"  {col}: min={col_data.min()}, "
                f"max={col_data.max()}, mean={col_data.mean()}"
            )
        lines.extend(_per_level_summary(df, numeric_cols))
        stats = "\n" + "\n".join(lines)

    return (
        f"{notice}{observed_notice}\n\n{head}\n... ({omitted} rows omitted) "
        f"...\n{tail}{stats}"
    )


def _per_level_summary(df: Any, numeric_cols: Any) -> list[str]:
    """
    Return the lines summarizing the point forecast of each level of a
    multi-series frame, or none for a single series.

    A multi-series frame pools every series into the per-column summary, so
    a question about one series ("what is the average forecast for item_2")
    has no answer, and series of different scales blur together. The point
    forecast is broken down by level, capped like the per-series target
    statistics of the dataset section. The point forecast is `pred`, also
    for a foundation model with an interval, whose quantiles are the
    bounds; only a result saved by a version before 0.6.0 (skforecast 0.27
    or earlier), which has quantiles and no `pred`, falls back to its
    median `q_0.5`.
    """
    point_col = next(
        (col for col in ("pred", "q_0.5") if col in numeric_cols.columns),
        None,
    )
    if "level" not in df.columns or point_col is None:
        return []
    levels = list(dict.fromkeys(df["level"]))
    if len(levels) <= 1:
        return []
    suffix = (
        "" if len(levels) <= MAX_STATS_SERIES
        else f" (first {MAX_STATS_SERIES} of {len(levels)} levels)"
    )
    lines = [f"Per-level summary of {point_col} (all rows){suffix}:"]
    for level in levels[:MAX_STATS_SERIES]:
        level_pred = df.loc[df["level"] == level, point_col]
        lines.append(
            f"  {level}: min={level_pred.min()}, "
            f"max={level_pred.max()}, mean={level_pred.mean()}"
        )

    return lines


def _summarize_dataframe(df: Any, send_observed: bool = False) -> str:
    """
    Produce a privacy-safe summary without row-level values.

    The observed values of a backtest (`y_true`), values of the dataset,
    are summarized only when `send_observed` is True; otherwise a sentence
    says that the column exists and is not shown.
    """
    parts = [f"Shape: {df.shape[0]} rows x {df.shape[1]} columns"]
    parts.append(f"Columns: {list(df.columns)}")
    # `fold` and `step` are identifiers, not measurements (as in
    # `_serialize_dataframe`): their statistics would be quoted back as if
    # they described the predictions, so only the number of folds and the
    # range of the steps are given.
    if "fold" in df.columns:
        parts.append(f"Folds: {df['fold'].nunique()}")
    # skforecast leaves the step missing in the predictions dated at times
    # that are not in the data, which turns the column into floats.
    steps = df["step"].dropna() if "step" in df.columns else []
    if len(steps) > 0:
        parts.append(
            f"Steps of the horizon: {int(steps.min())} to {int(steps.max())}"
        )
    missing_notice = _missing_predictions_note(df)
    if missing_notice:
        parts.append(missing_notice)
    df, observed_notice = _without_observed(df, send_observed, name_flag=False)
    if observed_notice:
        parts.append(observed_notice)
    numeric_cols = df.select_dtypes(include="number").drop(
        columns=list(_IDENTIFIER_COLUMNS), errors="ignore"
    )
    if not numeric_cols.empty:
        # No format spec, for the same reason as `_serialize_dataframe`:
        # when row-level values are withheld these statistics are all the
        # LLM has, so they must be exact rather than tidy.
        for col in numeric_cols.columns:
            parts.append(
                f"  {col}: min={numeric_cols[col].min()}, "
                f"max={numeric_cols[col].max()}, "
                f"mean={numeric_cols[col].mean()}, "
                f"std={numeric_cols[col].std()}"
            )
        parts.extend(_per_level_summary(df, numeric_cols))
    if hasattr(df.index, "min") and len(df) > 0:
        parts.append(f"Index range: {df.index.min()} to {df.index.max()}")
    return "\n".join(parts)


def render_dataset_section(
    profile: ForecastingProfile | None,
    for_describe: bool = False,
    plan: ForecastPlan | None = None,
    missing_values_plan: bool = False,
) -> str:
    """
    Render the `<dataset>` section describing the profiled data.

    Parameters
    ----------
    profile : ForecastingProfile, None
        Profile to describe. None renders nothing.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which keeps the
        first `MAX_DESCRIBE_ITEMS` items of each list (target columns,
        exogenous columns, series with missing values, warnings) and says
        how many there are.
    plan : ForecastPlan, default None
        Plan the context describes with the data. A plan without exogenous
        variables leaves out the warnings about the exogenous columns (see
        `plan_data_warnings`), which do not concern it.
    missing_values_plan : bool, default False
        Whether to say what a plan with the recommendation of the profile
        would do with the missing values of the data (see
        `_missing_values_plan_line`): True for a profile on its own, whose
        plan does not exist yet. With a plan, its preprocessing step says it.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `profile` is None.
    """

    if profile is None:
        return ""

    dp = profile.data_profile
    exog_columns, exog_suffix = _first_items(dp.exog_columns, for_describe)
    exog = (
        ", ".join(_one_line(column) for column in exog_columns) + exog_suffix
        if exog_columns else "none"
    )
    parts = [
        f"- Observations: {dp.n_observations_display}",
        f"- Series: {dp.n_series}",
        f"- Frequency: {dp.frequency or 'unknown'}",
    ]
    if dp.n_series > 1:
        # The profile explanation sizes the estimator on the pooled count;
        # state it here so the two numbers are not read as a contradiction.
        parts.insert(
            1, f"- Observations pooled across series: {dp.n_total_observations}"
        )

    # Date range of the union index, so questions about the period covered
    # (and metrics that depend on it) can be answered without the data.
    starts = [info.start for info in dp.series_lengths.values() if info.start]
    ends = [info.end for info in dp.series_lengths.values() if info.end]
    if starts and ends:
        start, end = min(starts), max(ends)
        if dp.time_zone is not None:
            # Local times without their UTC offset, as the dates of a
            # strategy are written: the offset of one date does not hold
            # across a daylight saving change, and a date at midnight shows
            # none, so a model took the offset of the first date for the
            # time zone of all the data.
            start, end = _UTC_OFFSET.sub("", start), _UTC_OFFSET.sub("", end)
        parts.append(f"- Date range: {start} to {end}")
        if dp.time_zone is not None:
            # Without it a model said that the dates had no time zone.
            parts.append(
                f"- Time zone of the dates: {_one_line(dp.time_zone)} (dates "
                f"are written as local times)"
            )

    target = dp.target
    if isinstance(target, list):
        shown, suffix = _first_items(target, for_describe)
        target = f"{shown}{suffix}" if suffix else target
    parts += [
        f"- Target: {_one_line(target)}",
        f"- Exogenous columns: {exog}",
    ]
    if dp.categorical_exog:
        categorical, suffix = _first_items(dp.categorical_exog, for_describe)
        parts.append(
            f"- Categorical exogenous columns: "
            f"{', '.join(_one_line(column) for column in categorical)}{suffix}"
        )

    # Scale of the target. Needed to judge MAPE (unreliable near zero) and
    # to put MAE and RMSE in perspective, both rules the role prompt sets.
    for series, stats in _limited(dp.target_stats.items(), MAX_STATS_SERIES):
        if not stats:
            continue
        label = (
            "Target statistics" if len(dp.target_stats) == 1
            else f"Target statistics ({_one_line(series)})"
        )
        parts.append(
            f"- {label}: min {_fmt(stats['min'])}, max {_fmt(stats['max'])}, "
            f"mean {_fmt(stats['mean'])}, std {_fmt(stats['std'])}"
        )
    if for_describe and len(dp.target_stats) > MAX_STATS_SERIES:
        parts.append(
            f"- Target statistics shown (first {MAX_STATS_SERIES} of "
            f"{len(dp.target_stats)} series)"
        )

    # Missing values are stated even when there are none: "not mentioned"
    # and "none" are different answers to the user.
    if dp.missing_target:
        parts.append(
            f"- Missing in target: "
            f"{_missing_counts(dp.missing_target, 'series', for_describe)}"
        )
    if dp.missing_exog:
        parts.append(
            f"- Missing in exog: "
            f"{_missing_counts(dp.missing_exog, 'columns', for_describe)}"
        )
    if not dp.missing_target and not dp.missing_exog:
        parts.append("- Missing values: none")

    irregularities = []
    if dp.index_type == "datetime" and dp.frequency is None:
        # Dates without a frequency are an irregularity: "none detected"
        # would contradict the warning of the profiler next to it.
        irregularities.append(
            "no regular frequency (irregular spacing or too few timestamps)"
        )
    if dp.has_gaps:
        irregularities.append("gaps in the index")
    if dp.has_duplicate_timestamps:
        irregularities.append("duplicate timestamps")
    if not dp.index_is_monotonic:
        # The profiler sorts rows out of date order, as the generated code
        # does, and says so in a note. The flag alone reads as something
        # still to fix: asked what to fix, a model told the user to sort.
        rows_sorted = any(
            warning.startswith("Rows not in date order") for warning in dp.warnings
        )
        irregularities.append(
            "index not sorted as given (the generated code sorts it)"
            if rows_sorted else "index not sorted"
        )
    parts.append(
        f"- Index irregularities: {', '.join(irregularities) if irregularities else 'none detected'}"
    )
    data_warnings = (
        dp.warnings if plan is None else plan_data_warnings(dp, plan.use_exog)
    )
    warnings_shown, suffix = _first_items(data_warnings, for_describe)
    for warning in warnings_shown:
        parts.append(f"- Data warning: {_free_text(warning)}")
    if suffix:
        parts.append(f"- Data warnings shown{suffix}")
    if missing_values_plan:
        line = _missing_values_plan_line(profile)
        if line is not None:
            parts.append(line)

    return _tag("dataset", "\n".join(parts))


def _missing_values_plan_line(profile: ForecastingProfile) -> str | None:
    """
    Say what a plan with the forecaster and the estimator the profile
    recommends would do with the missing values and the missing timestamps
    of the data: the reason of its preprocessing step `handle_missing_values`
    (`missing_values_advice`, without the differentiation a default plan
    does not use). Worded as a condition: the plan does not exist yet, and
    another estimator handles them otherwise. Without it, an answer
    worked out from the skills that the gaps had to be filled before
    fitting, which `dropna_from_series` does not need.

    Parameters
    ----------
    profile : ForecastingProfile
        Profile on its own, without a plan.

    Returns
    -------
    line : str, None
        Line of the `<dataset>` section, or None when nothing is missing or
        the recommended forecaster gets no such step.
    """

    forecaster = profile.forecaster
    if forecaster not in AUTOREG_FORECASTERS and forecaster != "ForecasterStats":
        return None
    advice = missing_values_advice(
        profile    = profile.data_profile,
        forecaster = forecaster,
        estimator  = profile.estimator,
        task_type  = profile.task_type,
    )
    if advice is None:
        return None
    recommended = (
        f"{forecaster} with {profile.estimator}" if profile.estimator is not None
        else forecaster
    )

    return (
        f"- Missing values in a plan: if a plan of this profile keeps the "
        f"recommended {recommended}, its preprocessing step "
        f"handle_missing_values says: {_free_text(advice[0])} With another "
        f"forecaster or estimator the step differs."
    )


def _missing_counts(counts: dict, noun: str, for_describe: bool) -> str:
    """
    Render the missing values per series or per column.

    Parameters
    ----------
    counts : dict
        Number of missing values per series or column.
    noun : str
        What the keys are (`'series'` or `'columns'`), used in the note
        of a cut.
    for_describe : bool
        Whether the counts are rendered for `describe()`, which keeps the
        first `MAX_DESCRIBE_ITEMS` of them and states the totals. When
        False, the dict is rendered as it is.

    Returns
    -------
    text : str
        Rendered counts.
    """

    if not for_describe or len(counts) <= MAX_DESCRIBE_ITEMS:
        return f"{counts}"

    shown = dict(list(counts.items())[:MAX_DESCRIBE_ITEMS])

    return (
        f"{shown} (first {MAX_DESCRIBE_ITEMS} of {len(counts)} {noun}, "
        f"{sum(counts.values())} missing values in all)"
    )


def render_profile_decision_section(
    profile: ForecastingProfile | None,
    for_describe: bool = False,
) -> str:
    """
    Render the `<profile_decision>` section.

    Carries the deterministic rationale for the modeling decisions the
    profiler made, so the LLM restates it rather than inventing one.

    Parameters
    ----------
    profile : ForecastingProfile, None
        Profile whose explanation is rendered. None renders nothing.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which says for
        how many series the significant lags are shown when there are more
        than `MAX_STATS_SERIES`.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `profile` is None.
    """

    if profile is None:
        return ""

    parts = [_free_text(profile.explanation)]

    # The temporal structure the profiler found. It is what the plan's
    # lags and features are derived from, so a question about the profile
    # alone (before any plan exists) can still be answered.
    for pacf in _limited(profile.series_pacf, MAX_STATS_SERIES):
        if not pacf.lags:
            continue
        lags = ", ".join(str(lag) for lag in pacf.lags[:MAX_PACF_LAGS])
        suffix = "" if len(pacf.lags) <= MAX_PACF_LAGS else f" (first {MAX_PACF_LAGS} of {len(pacf.lags)})"
        label = (
            "Significant lags" if len(profile.series_pacf) == 1
            else f"Significant lags for {_one_line(pacf.series_id)}"
        )
        parts.append(f"- {label} (partial autocorrelation, strongest first): {lags}{suffix}")
    if for_describe and len(profile.series_pacf) > MAX_STATS_SERIES:
        parts.append(
            f"- Significant lags shown (first {MAX_STATS_SERIES} of "
            f"{len(profile.series_pacf)} series; a series without "
            f"significant lags has no line)"
        )
    if profile.window_features:
        rendered = ", ".join(
            f"{stat}(window={wf['window_size']})"
            for wf in profile.window_features
            for stat in wf["stats"]
        )
        parts.append(f"- Suggested window features: {rendered}")
    if profile.calendar_features:
        parts.append(
            f"- Suggested calendar features: {', '.join(profile.calendar_features)}"
        )

    return _tag("profile_decision", "\n".join(parts))


def render_plan_section(
    plan: ForecastPlan | None,
    for_describe: bool = False,
) -> str:
    """
    Render the `<forecast_plan>` section.

    Parameters
    ----------
    plan : ForecastPlan, None
        Plan to describe. None renders nothing.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which leaves out
        `PLAN_CODE_NOTE`, addressed to the LLM of `ask()`, and keeps the
        first `MAX_DESCRIBE_ITEMS` lags, window features and plan
        warnings.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `plan` is None.
    """

    if plan is None:
        return ""

    # A name from a closed set when the plan is validated; a plan changed
    # with `model_copy()` is not. The horizon is always an input of the
    # user (`plan()` requires it), never a decision of the rules: without
    # saying so, it was counted among those of the rules.
    parts = [
        f"- Forecaster: {_one_line(plan.forecaster)}",
        f"- Steps: {plan.steps} (forecast horizon, given by the user)",
    ]
    if plan.estimator:
        parts.append(f"- Estimator: {plan.estimator}")
    if plan.forecaster_kwargs:
        if "lags" in plan.forecaster_kwargs:
            lags = plan.forecaster_kwargs["lags"]
            if isinstance(lags, list):
                shown, suffix = _first_items(lags, for_describe)
                lags = f"{shown}{suffix}" if suffix else lags
            parts.append(f"- Lags: {lags}")
        if "window_features" in plan.forecaster_kwargs:
            window_features = plan.forecaster_kwargs["window_features"]
            if isinstance(window_features, list):
                shown, suffix = _first_items(window_features, for_describe)
                window_features = f"{shown}{suffix}" if suffix else window_features
            parts.append(f"- Window features: {window_features}")
        if "offset" in plan.forecaster_kwargs:
            parts.append(
                f"- Baseline offset: {plan.forecaster_kwargs['offset']} steps "
                f"(n_offsets={plan.forecaster_kwargs.get('n_offsets', 1)})"
            )
    if plan.interval is not None:
        coverage = (plan.interval[1] - plan.interval[0]) * 100
        parts.append(
            f"- Prediction interval: {plan.interval} "
            f"({coverage:.4g}% nominal coverage)"
        )
        if plan.interval_method is not None:
            parts.append(f"- Interval method: {plan.interval_method}")
    if plan.metric:
        parts.append(f"- Primary metric: {plan.metric}")
    if plan.preprocessing_steps:
        # Under their own item, so a step is not read as a detail of the
        # line before it (the metric).
        parts.append("- Preprocessing steps:")
        for step in plan.preprocessing_steps:
            prefix = (
                "[in generated code]" if step.blocking else "[informational]"
            )
            parts.append(
                f"  - {prefix} {_free_text(step.reason, indent='      ')}"
            )
    if plan.overridden_fields:
        # Names from a closed set (`OverrideName`) when the plan is
        # validated; a plan changed with `model_copy()` is not.
        parts.append(
            f"- Chosen by the user instead of the rules: "
            f"{', '.join(_one_line(name) for name in plan.overridden_fields)}"
        )
    if plan.warnings:
        shown, suffix = _first_items(plan.warnings, for_describe)
        parts.append(f"- Plan warnings{suffix}:")
        for warning in shown:
            parts.append(f"  - {_free_text(warning, indent='      ')}")
    parts.append(f"- {_free_text(plan.explanation)}")
    if not for_describe:
        parts.append("")
        parts.append(PLAN_CODE_NOTE)

    return _tag("forecast_plan", "\n".join(parts))


def backtest_cv_from_code(code: str) -> Any:
    """
    Read the `TimeSeriesFold` that a backtesting script builds, without
    running the script.

    Only the literal arguments of the `cv = TimeSeriesFold(...)` call are
    read (numbers, booleans, strings, lists, None and the
    `pd.Timestamp('...')` that the renderer writes for a date), so the
    description of a script cannot drift from its code.

    Parameters
    ----------
    code : str
        Generated script.

    Returns
    -------
    cv : TimeSeriesFold, None
        The splitter the script builds, or None when the script builds none
        or its arguments are not literals.
    """

    from skforecast.model_selection import TimeSeriesFold

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None

    for node in tree.body:
        if not (
            isinstance(node, ast.Assign)
            and [getattr(t, "id", None) for t in node.targets] == ["cv"]
            and isinstance(node.value, ast.Call)
            and getattr(node.value.func, "id", None) == "TimeSeriesFold"
            and not node.value.args
        ):
            continue
        kwargs = {}
        for keyword in node.value.keywords:
            # A script written before skforecast 0.27 passes the
            # differentiation order of the forecaster, which does not change
            # the folds and is deprecated there (a `FutureWarning`).
            if keyword.arg == "differentiation":
                continue
            value = keyword.value
            if (
                isinstance(value, ast.Call)
                and ast.unparse(value.func) == "pd.Timestamp"
                and len(value.args) == 1
                and not value.keywords
                and isinstance(value.args[0], ast.Constant)
                and isinstance(value.args[0].value, str)
            ):
                # A date edited by hand may not parse; then the folds are
                # not counted, as for any other value that cannot be read.
                try:
                    kwargs[keyword.arg] = pd.Timestamp(value.args[0].value)
                except (ValueError, TypeError):
                    return None
                continue
            try:
                kwargs[keyword.arg] = ast.literal_eval(value)
            except (ValueError, TypeError, SyntaxError):
                return None
        try:
            return TimeSeriesFold(**kwargs)
        except Exception:
            return None

    return None


def render_script_section(
    plan: ForecastPlan | None,
    code: str | None,
    for_describe: bool = False,
    cv_config: dict | None = None,
) -> str:
    """
    Render the `<script>` section describing a generated script.

    The script itself is never sent (the user already holds it, and the
    role prompt forbids code in the answer). What the model needs to
    explain it is its contract: the mode it runs in, the files it reads,
    the variables it defines and the packages it imports, all read from
    the code string so they cannot drift from it.

    Parameters
    ----------
    plan : ForecastPlan, None
        Plan the script was rendered from. None renders nothing.
    code : str, None
        Generated script. None renders nothing.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which leaves out
        `SCRIPT_NOTE`, addressed to the LLM of `ask()`.
    cv_config : dict, default None
        Cross-validation strategy of a backtesting script (as returned by
        `resolve_cv_config`), read from the script with
        `backtest_cv_from_code`. With it, or with a script that calls a
        backtesting function, the mode is backtesting.

    Returns
    -------
    section : str
        Tagged section, or an empty string when there is no script.
    """

    if plan is None or code is None:
        return ""

    metric_names = ", ".join(plan.metrics_to_compute)
    is_backtest = re.search(
        r"^metrics, predictions = backtesting_\w+\(", code, re.M
    )
    if is_backtest or cv_config is not None:
        if cv_config is None:
            mode = (
                "backtesting: predicts every fold of a cross-validation "
                "strategy and scores it against the held-out observations "
                "(its folds could not be counted from the script)"
            )
        else:
            n_folds = cv_config["n_folds"]
            n_fits = cv_config["n_fits"]
            trained = (
                "without training the model (foundation model)"
                if plan.task_type == "foundation"
                else f"training the forecaster {n_fits} time"
                     f"{'s' if n_fits != 1 else ''}"
            )
            # Without it, "N folds of M steps" was read as N full folds
            # (0.5.0 check of the contexts).
            last = cv_config.get("last_fold_steps")
            incomplete = (
                f" (the last one has only {last} step{'s' if last != 1 else ''})"
                if last else ""
            )
            mode = (
                f"backtesting: predicts {n_folds} fold"
                f"{'s' if n_folds != 1 else ''} of {cv_config['steps']} step"
                f"{'s' if cv_config['steps'] != 1 else ''}{incomplete}, "
                f"{trained}, and scores the predictions of every fold against "
                f"the held-out observations"
            )
        # The metrics are named: without them, a question about one of them
        # was answered as if the script computed only the primary one.
        # skforecast 0.27 adds a count of points after the metrics and the
        # observed value next to each prediction; both are named so the
        # count is not read as one more metric. The columns of the forecast
        # are named too: with the identifiers alone, the point forecast and
        # the bounds of the interval of the plan were taken as absent (0.5.0
        # check after skforecast 0.27). `error_by_step` is named for the
        # same reason as the metrics.
        quantiles = (
            _get_quantiles_from_plan(plan) if plan.task_type == "foundation"
            else None
        )
        if quantiles is not None:
            columns = ", ".join(f"`q_{quantile}`" for quantile in quantiles)
            predicted = (
                f"the point forecast `pred` and the bounds of the interval "
                f"({columns})"
            )
        elif plan.interval is not None:
            predicted = (
                "the point forecast `pred` and the bounds of the interval "
                "(`lower_bound`, `upper_bound`)"
            )
        else:
            predicted = "the point forecast `pred`"
        outputs = (
            f"metrics (one column per metric: {metric_names}; one row per "
            f"series when there are several; then `n_evaluated`, the number "
            f"of points each row is measured on, which is not a metric), "
            f"predictions of every fold with the columns `fold`, `step` (the "
            f"step of the horizon), `y_true` (the observed value) and "
            f"{predicted}, and error_by_step (the mean absolute error of each "
            f"step of the horizon, per series and step when there are several)"
        )
    elif plan.end_train is not None:
        mode = (
            f"evaluation: trains up to {plan.end_train}, predicts the "
            f"following {plan.steps} steps and scores them against the "
            f"held-out observations"
        )
        outputs = (
            f"predictions, plus the evaluation metrics printed at the end "
            f"({metric_names})"
        )
    else:
        mode = (
            f"prediction: trains on all the data and forecasts the next "
            f"{plan.steps} steps"
        )
        outputs = "predictions (no metrics: there is no ground truth yet)"

    files = re.findall(r"read_csv\((['\"])(.*?)\1", code)
    packages = sorted({
        match.group(1)
        for match in re.finditer(r"^(?:import|from)\s+([A-Za-z_][\w]*)", code, re.M)
    })

    parts = [
        f"- Mode: {mode}",
        f"- Files read: {', '.join(path for _, path in files) if files else 'none'}",
        f"- Variables defined: {outputs}",
        f"- Packages imported: {', '.join(packages) if packages else 'none'}",
        f"- Length: {len(code.splitlines())} lines",
    ]
    if not for_describe:
        # Asked which metric a backtesting script will give, the model
        # declined without saying how to get it; asked about a forecasting
        # script, it said that the script had run and predicted. The
        # section only describes a script returned as code.
        in_backtest_mode = is_backtest or cv_config is not None
        run_note = BACKTEST_SCRIPT_NOTE if in_backtest_mode else FORECAST_SCRIPT_NOTE
        parts.append(f"{SCRIPT_NOTE} {run_note}")

    return _tag("script", "\n".join(parts))


# `TimeSeriesFold` parameters that only describe how a model is trained. A
# foundation model is not trained (`backtesting_foundation` overrides both),
# so they are left out of its context rather than quoted back as facts.
_TRAINING_CV_PARAMS = ("refit", "fixed_train_size")


def render_cv_section(
    cv_config: dict | None,
    note: str | None = None,
    trains: bool = True,
    overridden: list[str] | None = None,
    without_effect: list[str] | None = None,
    llm_configured: bool = False,
) -> str:
    """
    Render the `<backtesting_strategy>` section (time series cross-validation).

    Parameters
    ----------
    cv_config : dict, None
        Resolved `TimeSeriesFold` parameters plus the resulting
        `n_folds`. None renders nothing.
    note : str, default None
        Line prepended to the parameter list, used by a comparison to
        state that the same strategy was applied to every candidate.
    trains : bool, default True
        Whether the forecaster is trained. When False (a foundation
        model), `refit` and `fixed_train_size` are left out: they do not
        apply to it.
    overridden : list of str, default None
        Names of the parameters the user passed to `create_cv()` instead
        of its defaults (`CVResult.overridden_fields`). None when the
        origin of the strategy is not known (a `TimeSeriesFold` built by
        the user): nothing is said about who chose its values.
    without_effect : list of str, default None
        Names in `overridden` that have no effect on the forecaster that
        runs. They are listed apart, so a value the user passed is not
        presented as the one that ran.
    llm_configured : bool, default False
        Whether the LLM of `create_cv(prompt=...)` set the parameters the
        user did not pass.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `cv_config` is None.
    """

    if cv_config is None:
        return ""

    parts = [note] if note else []
    parts += [
        # `inference_windows` is a bound, one per series and fold: a series
        # is not forecast in a fold where it has no data. Without "up to"
        # a model read it as the number of forecasts that ran.
        f"- {key}: up to {value}" if key == "inference_windows"
        else f"- {key}: {value}"
        for key, value in cv_config.items()
        if trains or key not in _TRAINING_CV_PARAMS
    ]
    # Who chose each value, as the plan section says it for the plan. The
    # names come from a closed set (`CVOverrideName`) when the result is
    # validated; one changed with `model_copy()` is not.
    ineffective = [name for name in without_effect or [] if name in (overridden or [])]
    chosen = [name for name in overridden or [] if name not in ineffective]
    if chosen:
        parts.append(
            f"- Chosen by the user instead of the rules: "
            f"{', '.join(_one_line(name) for name in chosen)}"
        )
    if ineffective:
        parts.append(
            f"- Passed by the user without effect: "
            f"{', '.join(_one_line(name) for name in ineffective)}"
        )
    if llm_configured:
        parts.append(
            "- Parameters not chosen by the user were set by the LLM from "
            "the prompt."
        )

    return _tag("backtesting_strategy", "\n".join(parts))


def render_deterministic_summary_section(explanation: str | None) -> str:
    """
    Render the `<deterministic_summary>` section.

    The summary already states facts such as the fold count. Sending it
    keeps the LLM from re-deriving them from a truncated table.

    Parameters
    ----------
    explanation : str, None
        Deterministic human-readable summary produced alongside the run.
        None renders nothing.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `explanation` is None.
    """

    if explanation is None:
        return ""

    return _tag("deterministic_summary", explanation)


def render_metrics_section(
    metrics: Any,
    has_predictions: bool = False,
    for_describe: bool = False,
    plan: ForecastPlan | None = None,
) -> str:
    """
    Render the `<evaluation_metrics>` section.

    Parameters
    ----------
    metrics : pandas DataFrame, None
        Evaluation metrics produced by the run.
    has_predictions : bool, default False
        Whether the run produced predictions. When True and `metrics` is
        None, the section states that no metrics were computed. Without
        it, the absence of the section would leave the LLM free to frame
        the plan's metric choice as a completed evaluation.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which keeps the
        rows of the first `MAX_STATS_SERIES` series plus the aggregated
        rows (`average`, `weighted_average`, `pooling`) and says how many
        series there are.
    plan : ForecastPlan, default None
        Plan of a forecast run. When its `end_train` is set (`forecast()`
        with `test_size`), the section says above the metrics that they
        come from a hold-out evaluation on dates already in the data, not
        from a forecast of the future. None for a backtest, whose strategy
        has its own section.

    Returns
    -------
    section : str
        Tagged section, or an empty string when there is nothing to say.
    """

    if metrics is not None:
        if for_describe:
            body = _first_series_metrics(metrics)
        else:
            body = metrics.to_string(index=False)
        # A column of integers next to the errors was read as one more
        # error figure; the sentence says what it counts.
        if N_EVALUATED_COLUMN in metrics.columns:
            summed = (
                " (summed in the aggregated rows)"
                if "levels" in metrics.columns
                and metrics["levels"].isin(_AGGREGATED_METRIC_ROWS).any()
                else ""
            )
            body = (
                f"{body}\n`n_evaluated` is not a metric: it is the number of "
                f"predictions with an observed value each row is measured "
                f"on{summed}."
            )
        if plan is not None and plan.end_train is not None:
            # Agents presented the predictions of such a run as the next
            # periods (H4 of the 0.4.0 check): nothing in the context said
            # that their dates are already in the data.
            body = (
                f"Hold-out evaluation, not a forecast of the future: the "
                f"model was trained on the data up to {plan.end_train} and "
                f"predicted the next {plan.steps} step"
                f"{'s' if plan.steps != 1 else ''}, whose dates are already "
                f"in the data. These metrics score those predictions against "
                f"the observed values.\n{body}"
            )
            # Deferred import: `execution` imports the schemas, which
            # import this module.
            from ..execution.forecast_runner import describe_holdout_evaluation

            left_out = describe_holdout_evaluation(metrics, plan.steps)
            if left_out is not None:
                body = f"{body}\n{left_out}"
        return _tag("evaluation_metrics", body)

    if has_predictions:
        return _tag(
            "evaluation_metrics",
            "No evaluation metrics were computed (prediction mode, no "
            "ground truth to score against).",
        )

    return ""


def _first_series_metrics(metrics: Any) -> str:
    """
    Render the metrics of the first series plus the aggregated rows.

    Parameters
    ----------
    metrics : pandas DataFrame
        Metrics with one row per series in a `levels` column, and the
        aggregated rows of skforecast (backtest).

    Returns
    -------
    text : str
        The table, cut to the rows of the first `MAX_STATS_SERIES` series
        plus the aggregated rows when there are more series, with a line
        that says so. Any other table is rendered whole.
    """

    if "levels" not in metrics.columns:
        return metrics.to_string(index=False)

    is_aggregated = metrics["levels"].isin(_AGGREGATED_METRIC_ROWS)
    series = list(dict.fromkeys(metrics.loc[~is_aggregated, "levels"]))
    if len(series) <= MAX_STATS_SERIES:
        return metrics.to_string(index=False)

    keep = is_aggregated | metrics["levels"].isin(series[:MAX_STATS_SERIES])
    aggregated = ", plus the aggregated rows" if is_aggregated.any() else ""

    return (
        f"Rows shown (first {MAX_STATS_SERIES} of {len(series)} series"
        f"{aggregated}).\n"
        f"{metrics.loc[keep].to_string(index=False)}"
    )


def render_predictions_section(
    predictions: Any,
    send_data: bool = False,
    send_observed: bool = False,
) -> str:
    """
    Render the `<predictions>` section.

    Parameters
    ----------
    predictions : pandas DataFrame, None
        Forecasted values. None renders nothing.
    send_data : bool, default False
        Whether row-level values may be included. When False, only
        aggregate statistics are rendered.
    send_observed : bool, default False
        Whether the observed values of a backtest (`y_true`), which are
        values of the dataset, may be included, row by row with
        `send_data` or in the statistics without it. When False, the
        section says that the column exists and is not shown.

    Returns
    -------
    section : str
        Tagged section, or an empty string when `predictions` is None.
    """

    if predictions is None:
        return ""

    body = (
        _serialize_dataframe(predictions, send_observed=send_observed)
        if send_data
        else _summarize_dataframe(predictions, send_observed=send_observed)
    )

    return _tag("predictions", body)


def render_comparison_overview_section(
    result: ComparisonResult,
    for_describe: bool = False,
) -> str:
    """
    Render the `<comparison_overview>` section.

    Parameters
    ----------
    result : ComparisonResult
        Completed comparison to describe.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which leaves out
        `RANKING_NOTE`, addressed to the LLM of `ask()`.

    Returns
    -------
    section : str
        Tagged section.
    """

    n_candidates = len(result.candidates) + len(result.failures)
    parts = [
        f"- Candidates evaluated: {n_candidates}",
        f"- Ranking metric: {result.ranking_metric}",
        f"- Winner: {_one_line(result.best_name)}",
    ]
    if result.baseline_name is not None:
        parts.append(
            f"- Baseline: {result.baseline_name} (ForecasterEquivalentDate, "
            f"repeats or averages past values). A candidate beats this "
            f"naive reference only when it ranks above it (strictly lower "
            f"{result.ranking_metric}; the baseline wins ties). This row is "
            f"not the reference of MASE or RMSSE: those scale every row, this "
            f"one included, against the one-step naive forecast over the "
            f"observations known when each prediction is made, so the "
            f"baseline row can also score below 1."
        )
    if result.strategy_plan_name is not None:
        parts.append(
            f"- Plan the strategy was created for: the row "
            f"'{_one_line(result.strategy_plan_name)}'. The rows named after a "
            f"forecaster run the configurations the profile recommends."
        )
    ranking = (
        f"The ranking is a deterministic ascending sort of the "
        f"{result.ranking_metric} column (lower is better)."
    )
    if not for_describe:
        ranking += f" {RANKING_NOTE}"
    parts.append(ranking)

    return _tag("comparison_overview", "\n".join(parts))


def _shared_cv_note(result: ComparisonResult) -> str:
    """
    State how the shared cross-validation strategy applies to the
    candidates of a comparison.

    skforecast refits `ForecasterStats` in every fold whatever `refit`
    says, so when one ran with a strategy that does not refit (or does so
    on another window), the strategy is not applied identically to it and
    the note says what ran for it, as the comparison explanation does.
    `ForecasterFoundation` is not trained, so only the folds of the
    strategy apply to it, and the note says so too.

    Parameters
    ----------
    result : ComparisonResult
        Completed comparison.

    Returns
    -------
    note : str
        Line prepended to the strategy.
    """

    shared = result.cv_config
    forecasters = [
        candidate.plan.forecaster for candidate in result.candidates.values()
    ]
    exceptions = []
    for candidate in result.candidates.values():
        if candidate.plan.forecaster != "ForecasterStats":
            continue
        stats = candidate.cv_config
        if all(
            stats.get(key) == shared.get(key)
            for key in ("refit", "fixed_train_size", "n_fits")
        ):
            break
        window = "fixed" if stats["fixed_train_size"] else "expanding"
        exceptions.append(
            f"ForecasterStats: skforecast refits it in every fold, on a "
            f"{window} window ({stats['n_fits']} trainings)"
        )
        break
    if "ForecasterFoundation" in forecasters:
        exceptions.append(
            "ForecasterFoundation: it is not trained, so only the folds apply "
            "to it"
        )
    if not exceptions:
        return "Applied identically to every candidate."

    return f"Applied to every candidate, except {'; and '.join(exceptions)}."


def render_leaderboard_section(
    results: Any,
    max_rows: int = MAX_LEADERBOARD_ROWS,
    for_describe: bool = False,
) -> str:
    """
    Render the `<leaderboard>` section of a comparison.

    Deliberately not routed through `_serialize_dataframe`. That helper
    keeps a head and a tail and appends a per-column min/max/mean, which
    is meaningless on a leaderboard: the table is already sorted by the
    ranking metric, so summarising the `rank` column reports the shape of
    a counter rather than of the results. The rows are kept from the top
    instead, and the omitted count is stated.

    Parameters
    ----------
    results : pandas DataFrame
        Ranked comparison table, sorted best first.
    max_rows : int, default `MAX_LEADERBOARD_ROWS`
        Top rows kept in full.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which leaves out
        `LEADERBOARD_NOTE`, addressed to the LLM of `ask()`.

    Returns
    -------
    section : str
        Tagged section.
    """

    # A nullable integer (`n_evaluated`) prints a failed candidate as
    # `<NA>`, which reads as a tag; it is written as NaN, as the metrics.
    results = results.assign(**{
        column: results[column].astype(object).where(
            results[column].notna(), float("nan")
        )
        for column in results.columns
        if isinstance(results[column].dtype, pd.Int64Dtype)
    })
    n_rows = len(results)
    if n_rows <= max_rows:
        body = f"Candidates listed: {n_rows} (all shown below).\n{results.to_string()}"
    else:
        omitted = n_rows - max_rows
        note = "" if for_describe else f" {LEADERBOARD_NOTE}"
        body = (
            f"Candidates listed: {n_rows}. Rows shown (first {max_rows} of "
            f"{n_rows}): the {omitted} lower-ranked "
            f"{'rows are' if omitted != 1 else 'row is'} omitted.{note}\n\n"
            f"{results.head(max_rows).to_string()}"
        )

    return _tag("leaderboard", body)


def render_failures_section(
    failures: dict | None,
    for_describe: bool = False,
) -> str:
    """
    Render the `<failed_candidates>` section of a comparison.

    One line per failure. Full tracebacks are omitted: they are verbose
    and can expose local filesystem paths.

    Parameters
    ----------
    failures : dict, None
        Mapping of candidate name to `CandidateFailure`. Empty or None
        renders nothing.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, which keeps the
        first `MAX_DESCRIBE_ITEMS` failures and says how many there are.

    Returns
    -------
    section : str
        Tagged section, or an empty string when there are no failures.
    """

    if not failures:
        return ""

    shown, suffix = _first_items(list(failures.items()), for_describe)
    parts = [
        f"- {_one_line(name)}: {_free_text(failure.summary())}"
        for name, failure in shown
    ]
    if suffix:
        parts.append(f"- Failures shown{suffix}")

    return _tag("failed_candidates", "\n".join(parts))


def render_winning_candidate_section(
    best_name: str,
    plan: ForecastPlan | None,
    for_describe: bool = False,
) -> str:
    """
    Render the `<winning_candidate>` section of a comparison.

    The winner's plan is nested inside this tag so the LLM cannot mistake
    it for the configuration shared by every candidate.

    Parameters
    ----------
    best_name : str
        Name of the top-ranked candidate.
    plan : ForecastPlan, None
        The winner's plan.
    for_describe : bool, default False
        Whether the section is rendered for `describe()`, passed on to
        `render_plan_section`.

    Returns
    -------
    section : str
        Tagged section.
    """

    parts = [
        f"Name: {_one_line(best_name)}",
        (
            "Only the winning configuration is detailed below. The other "
            "candidates are represented by their leaderboard rows."
        ),
    ]

    return _tag(
        "winning_candidate",
        "\n".join(parts),
        nested = render_plan_section(plan, for_describe=for_describe),
    )


def build_context_message(
    profile: ForecastingProfile | None = None,
    plan: ForecastPlan | None = None,
    predictions: Any = None,
    metrics: Any = None,
    cv_config: dict | None = None,
    explanation: str | None = None,
    send_data: bool = False,
    for_describe: bool = False,
    cv_overridden: list[str] | None = None,
    cv_without_effect: list[str] | None = None,
    cv_llm_configured: bool = False,
    send_observed: bool = False,
) -> str:
    """
    Serialize a single forecasting run into a context block for the LLM.

    Convenience composition of the section renderers in this module,
    covering everything a single run produces. A result type that needs a
    different set of sections should call the renderers it wants and pass
    them to `join_sections` rather than extend this signature.

    The block is delimited with XML-style tags rather than markdown
    headings. The loaded skills, this context, and the answer the LLM is
    asked to produce would otherwise all use `##`, leaving the model to
    guess which content is authoritative.

    Parameters
    ----------
    profile : ForecastingProfile, default None
        High-level profile of the forecasting problem.
    plan : ForecastPlan, default None
        Detailed forecasting plan.
    predictions : pandas DataFrame, default None
        Forecasted values from a completed forecast run. When prediction
        intervals are requested, the interval columns are included here.
    metrics : pandas DataFrame, default None
        Evaluation metrics from a completed forecast run.
    cv_config : dict, default None
        Cross-validation configuration from a backtest run. When
        provided, a `<backtesting_strategy>` section is rendered.
    explanation : str, default None
        Deterministic human-readable summary produced alongside the run.
        When provided, a `<deterministic_summary>` section is rendered.
        Passing it keeps the LLM from re-deriving facts (such as the fold
        count) that were already computed correctly.
    send_data : bool, default False
        Whether raw data values may be included. When False, only
        aggregate statistics are shown for predictions. Metrics
        (already aggregated) are always included.
    for_describe : bool, default False
        Whether the block is rendered for `describe()`, which leaves out
        the sentences addressed to the LLM of `ask()`.
    cv_overridden : list of str, default None
        Names of the strategy parameters the user passed to `create_cv()`,
        see `render_cv_section`. None when their origin is not known.
    cv_without_effect : list of str, default None
        Names in `cv_overridden` without effect on the forecaster.
    cv_llm_configured : bool, default False
        Whether the LLM of `create_cv(prompt=...)` set the other
        parameters.
    send_observed : bool, default False
        Whether the observed values of a backtest (`y_true` of the
        predictions), values of the dataset, may be included, see
        `render_predictions_section`.

    Returns
    -------
    context : str
        Tagged context block. Empty string if all arguments are None.
    """

    return join_sections([
        # Without a plan (a profile on its own), the dataset says what the
        # plan of the profile would do with the missing values.
        render_dataset_section(
            profile,
            for_describe        = for_describe,
            plan                = plan,
            missing_values_plan = plan is None,
        ),
        render_profile_decision_section(profile, for_describe=for_describe),
        render_plan_section(plan, for_describe=for_describe),
        render_cv_section(
            cv_config,
            trains         = plan is None or plan.task_type != "foundation",
            overridden     = cv_overridden,
            without_effect = cv_without_effect,
            llm_configured = cv_llm_configured,
        ),
        render_deterministic_summary_section(explanation),
        render_metrics_section(
            metrics,
            has_predictions = predictions is not None,
            for_describe    = for_describe,
            plan            = plan if cv_config is None else None,
        ),
        render_predictions_section(
            predictions, send_data=send_data, send_observed=send_observed
        ),
    ])


def build_comparison_context(
    result: ComparisonResult,
    for_describe: bool = False,
) -> str:
    """
    Serialize a forecaster comparison into a context block for the LLM.

    Emits the shared dataset profile, the ranked leaderboard, the shared
    cross-validation strategy, one line per failed candidate, and the
    winning candidate's plan, each in its own tagged section.

    The payload is deliberately compact. Each of the shared sections is
    stated once rather than repeated per candidate, and the non-winning
    candidates' plans, code, metrics, and predictions are omitted: the
    leaderboard already carries the per-candidate numbers a ranking
    question needs. The context therefore stays roughly constant as the
    number of candidates grows. Full tracebacks are omitted too, since
    they are verbose and can expose local filesystem paths.

    The leaderboard itself is capped at `MAX_LEADERBOARD_ROWS`, keeping
    the top rows, so a comparison of many candidates cannot crowd out the
    rest of the prompt.

    There is no `send_data` toggle here, unlike `build_context_message`.
    That flag gates row-level predictions, and a comparison renders none:
    the leaderboard holds aggregated metrics only.

    Parameters
    ----------
    result : ComparisonResult
        Completed comparison to describe.
    for_describe : bool, default False
        Whether the block is rendered for `describe()`, which leaves out
        the sentences addressed to the LLM of `ask()`.

    Returns
    -------
    context : str
        Plain-text context block.
    """

    return join_sections([
        # The profile is shared by construction, so it is stated once here
        # instead of being repeated inside every candidate's own block.
        render_dataset_section(result.profile, for_describe=for_describe),
        render_profile_decision_section(result.profile, for_describe=for_describe),
        render_comparison_overview_section(result, for_describe=for_describe),
        render_leaderboard_section(result.results, for_describe=for_describe),
        render_failures_section(result.failures, for_describe=for_describe),
        render_cv_section(
            result.cv_config,
            note           = _shared_cv_note(result),
            overridden     = result.cv_overridden_fields,
            without_effect = result.cv_fields_without_effect,
            llm_configured = result.cv_llm_configured,
        ),
        render_deterministic_summary_section(
            f"{result.explanation} {result.cv_defaults_explanation}"
            if result.cv_defaults_explanation else result.explanation
        ),
        render_winning_candidate_section(
            result.best_name,
            result.best_candidate.plan,
            for_describe = for_describe,
        ),
    ])

