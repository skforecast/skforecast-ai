# Unit test _display

import io
import re
import pytest
import numpy as np
import pandas as pd
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.console import Group

from skforecast_ai._display import (
    _format_value,
    _format_metric,
    _format_cell,
    render_code,
    render_explanation,
    render_dataframe,
    render_llm_check,
    render_metrics,
    render_profile,
    render_plan,
    render_cv_config,
    DisplayMixin,
)
from skforecast_ai.schemas.profiles import ForecastingProfile, DataProfile
from skforecast_ai.schemas.plans import ForecastPlan, PreprocessingStep
from tests.fixtures_llm import (
    make_backtest_result,
    make_comparison_result,
    make_cv_result,
)
from skforecast_ai.schemas.results import (
    CodeGenerationResult,
    AskResult,
    ForecastResult,
    LLMCheckResult,
    BacktestResult,
)


@pytest.fixture
def sample_dataframe():
    return pd.DataFrame({"A": [1, 2, 3], "B": [4, 5, 6]})


@pytest.fixture
def sample_metrics():
    return pd.DataFrame({"MAE": [1.5], "MSE": [2.5]})


@pytest.fixture
def sample_profile():
    return ForecastingProfile(
        data_profile=DataProfile(
            target="target_col",
            date_column="date",
            frequency="D",
            rows=100,
            columns=2,
            missing_values=0,
            exog_columns=["exog1"],
            n_series=1,
            series_lengths={"target_col": 100},
            index_type="datetime",
        ),
        task_type="single_series",
        forecaster="ForecasterAutoreg",
        estimator="RandomForestRegressor",
        estimator_kwargs={"n_estimators": 100},
        lag_selection="lags=10",
        preprocessing=["StandardScaler()"],
        explanation="Sample explanation",
    )


@pytest.fixture
def sample_plan():
    return ForecastPlan(
        forecaster="ForecasterRecursive",
        estimator="RandomForestRegressor",
        estimator_kwargs={"n_estimators": 100},
        steps=10,
        interval=[0.1, 0.9],
        interval_method="bootstrapping",
        lag_selection="lags=10",
        preprocessing=["StandardScaler()"],
        explanation="Sample explanation",
        task_type="single_series",
    )


def _render_to_text(renderable):
    """
    Render a Rich renderable to plain text (no colour, wide terminal).

    Rendering to text lets the tests assert on the actual displayed content
    instead of only the renderable type.
    """
    console = Console(width=200, color_system=None)
    with console.capture() as capture:
        console.print(renderable)
    return capture.get()


@pytest.mark.parametrize(
    "value, expected",
    [
        (True, "[green]True[/]"),
        (False, "[red]False[/]"),
        (None, "[dim]None[/]"),
        (10, "10"),
    ],
    ids=["bool_true", "bool_false", "none", "int"],
)
def test_format_value_returns_expected_markup(value, expected):
    """
    Test that _format_value applies the colour markup for booleans and None
    and leaves other values as their escaped string.
    """
    assert _format_value(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (np.nan, "N/A"),
        (1.23456, "1.2346"),
        (2, "2.0000"),
        (True, "True"),
        ("abc", "abc"),
    ],
    ids=["nan", "float", "int", "bool", "str"],
)
def test_format_metric_returns_expected(value, expected):
    """
    Test that _format_metric renders NaN as 'N/A', numbers (including ints)
    with 4 decimals, and non-numeric values as their escaped string.
    """
    assert _format_metric(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (np.nan, "N/A"),
        (1.23456, "1.2346"),
        (2, "2"),
        (np.int64(5), "5"),
        (np.float64(1.5), "1.5000"),
    ],
    ids=["nan", "float", "int", "np_int", "np_float"],
)
def test_format_cell_formats_floats_and_preserves_integers(value, expected):
    """
    Test that _format_cell renders NaN as 'N/A' and floats with 4 decimals
    while leaving integers untouched.
    """
    assert _format_cell(value) == expected


def test_render_code_wraps_in_titled_panel():
    """
    Test that render_code returns a Group with a titled rule header and the
    highlighted source, with no border characters or left-padding on the
    code line (so a terminal copy/paste of the code stays valid Python, with
    no leading indentation and no stray box characters).
    """
    result = render_code("print('marker')", title="My code")
    assert isinstance(result, Group)
    text = _render_to_text(result)
    assert "My code" in text
    assert "marker" in text
    assert "│" not in text
    assert "┃" not in text
    code_line = next(line for line in text.splitlines() if "marker" in line)
    assert code_line.rstrip() == "print('marker')"


def test_render_code_returns_bare_syntax_when_title_none():
    """
    Test that render_code returns the bare Syntax renderable (no panel) when
    title is None.
    """
    result = render_code("print('hello')", title=None)
    assert isinstance(result, Syntax)
    assert result.code == "print('hello')"


def test_render_explanation_renders_markdown_in_titled_panel():
    """
    Test that render_explanation returns a Panel showing the title and the
    rendered Markdown text.
    """
    result = render_explanation("Hello **world**", title="Notes")
    assert isinstance(result, Panel)
    text = _render_to_text(result)
    assert "Notes" in text
    assert "Hello" in text
    assert "world" in text


def test_render_dataframe_formats_floats_nan_and_preserves_integers():
    """
    Test that render_dataframe rounds floats to 4 decimals, renders NaN as
    'N/A', and leaves integer columns unformatted.
    """
    df = pd.DataFrame({"f": [0.123456789, np.nan], "i": [10, 20], "s": ["x", "y"]})
    text = _render_to_text(render_dataframe(df))
    assert "0.1235" in text
    assert "N/A" in text
    assert "10" in text
    assert "10.0000" not in text
    assert "x" in text


def test_render_dataframe_escapes_markup_in_cells():
    """
    Test that render_dataframe escapes Rich markup in cell values so literal
    brackets are shown verbatim instead of being interpreted as styles.
    """
    df = pd.DataFrame({"c": ["[red]hack[/]"]})
    text = _render_to_text(render_dataframe(df))
    assert "[red]hack[/]" in text


@pytest.mark.parametrize(
    "n_rows, truncated",
    [(10, False), (11, True)],
    ids=["boundary_not_truncated", "above_boundary_truncated"],
)
def test_render_dataframe_truncation_and_row_count_share_boundary(n_rows, truncated):
    """
    Test that the head/tail truncation and the '(N rows)' title label are
    driven by the same boundary: both appear only when the frame is longer
    than the previewable head plus tail.
    """
    df = pd.DataFrame({"v": range(n_rows)})
    text = _render_to_text(render_dataframe(df))
    assert ("..." in text) is truncated
    assert (f"({n_rows} rows)" in text) is truncated


def test_render_metrics_with_series_column_and_nan():
    """
    Test that render_metrics renders the 'Series' header for the `levels`
    column, formats metric floats, and shows NaN metrics as 'N/A'.
    """
    metrics = pd.DataFrame({"levels": ["a", "b"], "mae": [1.23456, np.nan]})
    text = _render_to_text(render_metrics(metrics))
    assert "Series" in text
    assert "a" in text
    assert "b" in text
    assert "1.2346" in text
    assert "N/A" in text


def test_render_metrics_metric_only_layout():
    """
    Test that render_metrics omits the 'Series' column when no `levels`
    column is present (one series) and formats every metric value.
    """
    metrics = pd.DataFrame({"mae": [1.5], "rmse": [2.5]})
    text = _render_to_text(render_metrics(metrics))
    assert "Series" not in text
    assert "1.5000" in text
    assert "2.5000" in text


def test_render_metrics_shows_n_evaluated_as_an_integer():
    """
    Test that the `n_evaluated` column of a backtest (skforecast 0.27), a
    count of points and not a metric, is shown as an integer with thousands
    separators, also when pandas reads the single row of one series as
    floats, while the metrics keep four decimals.
    """
    metrics = pd.DataFrame({"mae": [1.5], "n_evaluated": [1240]}).astype(float)

    text = _render_to_text(render_metrics(metrics))

    assert "1.5000" in text
    assert "1,240" in text
    assert "1240.0000" not in text


def test_render_cv_config_renders_key_value_pairs():
    """
    Test that render_cv_config renders each parameter name with its formatted
    value, including booleans.
    """
    text = _render_to_text(render_cv_config({"initial_train_size": 50, "refit": False}))
    assert "initial_train_size" in text
    assert "50" in text
    assert "False" in text


def test_render_llm_check_renders_status_credentials_and_error():
    """
    Test that the check table shows the status, names the credential
    variable with its state, marks a skipped call and lists the error.
    """
    result = LLMCheckResult(
        llm="openai:gpt-5.5",
        provider="openai",
        model_name="gpt-5.5",
        credential_source="env_var",
        env_var="OPENAI_API_KEY",
        env_var_set=False,
        base_url_note="Provider default (OPENAI_BASE_URL when set).",
        error="OPENAI_API_KEY is not set and no api_key was given.",
    )

    console = Console(file=io.StringIO(), width=120, color_system=None)
    console.print(render_llm_check(result))
    text = console.file.getvalue()

    assert "LLM Configuration Check" in text
    assert "not ok" in text
    assert "OPENAI_API_KEY (not set)" in text
    assert "skipped" in text
    assert "OPENAI_API_KEY is not set and no api_key was given." in text
    assert "Ollama reachable" not in text


def test_render_llm_check_shows_ollama_row_only_for_ollama():
    """
    Test that the reachability row appears when the check contacted an
    Ollama server, and that a passing check reads ok.
    """
    result = LLMCheckResult(
        llm="ollama:qwen3:8b",
        provider="ollama",
        model_name="qwen3:8b",
        credential_source="none",
        base_url="http://localhost:11434/v1",
        reachable=True,
        call_ok=True,
    )

    console = Console(file=io.StringIO(), width=120, color_system=None)
    console.print(render_llm_check(result))
    text = console.file.getvalue()

    assert "Ollama reachable" in text
    assert "none required" in text
    assert "Status" in text and "not ok" not in text


def test_render_profile_includes_profile_recommendation_and_explanation(sample_profile):
    """
    Test that render_profile returns a Group whose rendered output shows the
    dataset profile, the recommendation, and the explanation.
    """
    result = render_profile(sample_profile)
    assert isinstance(result, Group)
    text = _render_to_text(result)
    assert "Dataset Profile" in text
    assert "Recommendation" in text
    assert "target_col" in text
    assert "ForecasterAutoreg" in text
    assert "Sample explanation" in text


def test_render_profile_summarizes_missing_target_and_exog(sample_profile):
    """
    Test that render_profile condenses missing target and exogenous values
    into a single row instead of printing the raw mappings.
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={
                    "missing_target": {"target_col": 4},
                    "missing_exog": {"exog1": 2},
                }
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "Missing values" in text
    assert "target: 4 in 'target_col'" in text
    assert "exog: 2 in 'exog1'" in text
    assert "{'target_col': 4}" not in text


@pytest.mark.parametrize(
    "csv_sep, csv_decimal, csv_encoding, expected",
    [
        (";", ",", "utf-8", "separator ';', decimal ','"),
        (";", ".", "utf-8", "separator ';', decimal '.'"),
        ("\t", ",", "utf-8", "separator tabulator, decimal ','"),
        (";", ",", "cp1252", "separator ';', decimal ',', encoding 'cp1252'"),
        (",", ".", "cp1252", "separator ',', decimal '.', encoding 'cp1252'"),
    ],
    ids=[
        "semicolon and comma", "semicolon and point", "tabulator",
        "semicolon and cp1252", "comma and cp1252",
    ],
)
def test_render_profile_shows_csv_format_when_not_the_default(
    sample_profile, csv_sep, csv_decimal, csv_encoding, expected
):
    """
    Test that render_profile shows how the CSV file is written when its
    separator, its decimal mark or its encoding is not the default one.
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={
                    "data_path": "eu.csv",
                    "csv_sep": csv_sep,
                    "csv_decimal": csv_decimal,
                    "csv_encoding": csv_encoding,
                }
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "CSV format" in text
    assert expected in text


@pytest.mark.parametrize(
    "update",
    [
        {"data_path": "us.csv"},
        {"data_path": "data.csv", "csv_sep": ";", "csv_decimal": ","},
    ],
    ids=["comma file", "data passed in memory"],
)
def test_render_profile_hides_csv_format_when_default_or_in_memory(
    sample_profile, update
):
    """
    Test that render_profile does not show the CSV format of a file written
    with ',' and '.', nor of data passed in memory.
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(update=update)
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "CSV format" not in text


@pytest.mark.parametrize(
    "date_format",
    ["%d/%m/%Y", "%m/%d/%Y", "%Y%m%d"],
    ids=lambda date_format: f"date_format: {date_format}",
)
def test_render_profile_shows_date_format_when_set(sample_profile, date_format):
    """
    Test that render_profile shows the format the script reads the dates
    with, quoted, in a 'Date format' row when the profile records one (day
    first, the order given, or whole numbers).
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={"date_format": date_format}
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "Date format" in text
    assert f"'{date_format}'" in text


def test_render_profile_hides_date_format_when_none(sample_profile):
    """
    Test that render_profile has no 'Date format' row when the script reads
    the dates without a format.
    """
    assert sample_profile.data_profile.date_format is None

    text = _render_to_text(render_profile(sample_profile))

    assert "Date format" not in text


def test_render_profile_marks_categorical_exog(sample_profile):
    """
    Test that render_profile flags which exogenous columns are categorical.
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={
                    "exog_columns": ["exog1", "exog2"],
                    "categorical_exog": ["exog2"],
                }
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "categorical: exog2" in text


def test_render_profile_shows_warnings_panel_only_when_present(sample_profile):
    """
    Test that render_profile renders the data warnings panel when the profile
    raised warnings and omits it entirely otherwise.
    """
    assert "Data Warnings" not in _render_to_text(render_profile(sample_profile))

    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={"warnings": ["Short series: only 30 observations."]}
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "Data Warnings" in text
    assert "Short series" in text


def test_render_plan_includes_fields_and_explanation(sample_plan):
    """
    Test that render_plan returns a Group whose rendered output shows the plan
    fields and the explanation.
    """
    result = render_plan(sample_plan)
    assert isinstance(result, Group)
    text = _render_to_text(result)
    assert "Forecast Plan" in text
    assert "ForecasterRecursive" in text
    assert "Sample explanation" in text


def test_render_plan_shows_none_when_estimator_missing(sample_plan):
    """
    Test that render_plan renders 'None' for the estimator when it is None.
    """
    plan = sample_plan.model_copy(update={"estimator": None})
    text = _render_to_text(render_plan(plan))
    assert "None" in text


def test_render_plan_shows_calendar_features_row(sample_plan):
    """
    Test that render_plan surfaces calendar features from forecaster_kwargs as
    a dedicated table row, including the feature names and encoding.
    """
    plan = sample_plan.model_copy(
        update={
            "forecaster_kwargs": {
                "calendar_features": {
                    "features": ["hour", "day_of_week"],
                    "encoding": "cyclical",
                }
            }
        }
    )
    text = _render_to_text(render_plan(plan))
    assert "Calendar features" in text
    assert "hour" in text
    assert "day_of_week" in text
    assert "cyclical" in text


def test_render_plan_shows_none_when_no_calendar_features(sample_plan):
    """
    Test that render_plan renders 'none' for calendar features when none are
    present in forecaster_kwargs.
    """
    text = _render_to_text(render_plan(sample_plan))
    assert "Calendar features" in text


def test_render_plan_marks_llm_refined_fields(sample_plan):
    """
    Test that render_plan flags lags and window features as LLM-suggested when
    they are listed in llm_refined_fields.
    """
    plan = sample_plan.model_copy(
        update={
            "forecaster_kwargs": {
                "lags": [1, 2, 7],
                "window_features": [{"stats": ["mean"], "window_size": 7}],
            },
            "llm_refined_fields": ["lags", "window_features"],
        }
    )
    text = _render_to_text(render_plan(plan))
    assert "LLM-suggested" in text


def test_render_plan_no_llm_marker_without_refined_fields(sample_plan):
    """
    Test that render_plan does not flag any field as LLM-suggested when
    llm_refined_fields is empty (deterministic plan).
    """
    plan = sample_plan.model_copy(
        update={"forecaster_kwargs": {"lags": [1, 2, 7]}}
    )
    text = _render_to_text(render_plan(plan))
    assert "LLM-suggested" not in text


@pytest.mark.parametrize(
    "task_type",
    ["statistical", "foundation", "baseline"],
    ids=lambda task_type: f"task_type: {task_type}",
)
def test_render_plan_omits_autoreg_rows_for_non_ml_task_types(sample_plan, task_type):
    """
    Test that render_plan omits the lags, window features and calendar
    features rows for task types whose forecasters do not use them.
    """
    plan = sample_plan.model_copy(update={"task_type": task_type})
    text = _render_to_text(render_plan(plan))
    assert "Task type" in text
    assert task_type in text
    assert "Lags" not in text
    assert "Window features" not in text
    assert "Calendar features" not in text


def test_render_plan_shows_offset_rows_for_baseline(sample_plan):
    """
    Test that render_plan shows the offset and number of offsets of a
    baseline plan, and only for that task type.
    """
    plan = sample_plan.model_copy(
        update={
            "task_type": "baseline",
            "forecaster": "ForecasterEquivalentDate",
            "forecaster_kwargs": {"offset": 7, "n_offsets": 1},
        }
    )
    text = _render_to_text(render_plan(plan))
    assert "Offset" in text
    assert "Number of offsets" in text
    assert "Offset" not in _render_to_text(render_plan(sample_plan))


def test_render_plan_omits_interval_method_when_no_interval(sample_plan):
    """
    Test that render_plan hides the interval method row when no prediction
    interval is requested, and shows it otherwise.
    """
    plan = sample_plan.model_copy(
        update={"interval": None, "interval_method": None}
    )
    assert "Interval method" not in _render_to_text(render_plan(plan))

    plan = sample_plan.model_copy(update={"interval_method": "bootstrapping"})
    assert "Interval method" in _render_to_text(render_plan(plan))


def test_render_plan_renders_preprocessing_steps_table(sample_plan):
    """
    Test that render_plan renders a dedicated preprocessing table listing each
    step and its reason.
    """
    plan = sample_plan.model_copy(
        update={
            "preprocessing_steps": [
                PreprocessingStep(
                    action="asfreq",
                    reason="Index has no frequency",
                    code_snippet="data.asfreq('D')",
                ),
                PreprocessingStep(
                    action="handle_categorical_exog",
                    reason="Categorical exog detected",
                    code_snippet="",
                    blocking=False,
                ),
            ]
        }
    )
    text = _render_to_text(render_plan(plan))
    assert "Preprocessing Steps" in text
    assert "2 steps" in text
    assert "asfreq" in text
    assert "Index has no frequency" in text
    assert "handle_categorical_exog" in text
    assert "Categorical exog detected" in text


def test_render_plan_no_preprocessing_table_when_no_steps(sample_plan):
    """
    Test that render_plan reports 'none' and renders no preprocessing table
    when the plan has no preprocessing steps.
    """
    text = _render_to_text(render_plan(sample_plan))
    assert "Preprocessing Steps" not in text
    assert "Preprocessing" in text

def test_render_plan_shows_plan_warnings_panel(sample_plan):
    """
    Test that render_plan shows a "Plan Warnings" panel with one bullet per
    warning, keeping text in square brackets that rich would read as markup.
    """
    plan = sample_plan.model_copy(
        update={"warnings": ["First warning.", "Second [lower, upper] warning."]}
    )

    text = _render_to_text(render_plan(plan))

    assert "Plan Warnings" in text
    assert "• First warning." in text
    assert "• Second [lower, upper] warning." in text


def test_render_plan_omits_plan_warnings_panel_without_warnings(sample_plan):
    """
    Test that render_plan shows no "Plan Warnings" panel when the plan has
    no warnings.
    """
    plan = sample_plan.model_copy(update={"warnings": []})

    text = _render_to_text(render_plan(plan))

    assert "Plan Warnings" not in text


def test_render_plan_omits_plan_warnings_panel_when_show_warnings_false(
    sample_plan,
):
    """
    Test that render_plan leaves the "Plan Warnings" panel out with
    `show_warnings=False`, as the CLI does.
    """
    plan = sample_plan.model_copy(update={"warnings": ["First warning."]})

    text = _render_to_text(render_plan(plan, show_warnings=False))

    assert "Plan Warnings" not in text
    assert "First warning." not in text


class TestDisplayMixin:
    """
    Tests for the shared DisplayMixin rich-display protocol.
    """

    @staticmethod
    def _build_result(key, profile, plan, metrics, df):
        """
        Build a result object of the requested kind using the shared fixtures.
        """
        results = {
            "plan": plan,
            "profile": profile,
            "code_generation": CodeGenerationResult(
                code="print('x')", profile=profile, plan=plan
            ),
            "ask": AskResult(
                explanation="answer", code="print('x')", profile=profile, plan=plan
            ),
            "forecast": ForecastResult(
                code="print('x')",
                profile=profile,
                plan=plan,
                metrics=metrics,
                predictions=df,
            ),
            "backtest": BacktestResult(
                explanation="backtest",
                cv_config={"initial_train_size": 50, "steps": 10, "refit": False},
                metrics=metrics,
                predictions=df,
                code="print('x')",
                profile=profile,
                plan=plan,
            ),
            "llm_check": LLMCheckResult(
                llm="openai:gpt-5.5",
                provider="openai",
                model_name="gpt-5.5",
                credential_source="env_var",
                env_var="OPENAI_API_KEY",
                env_var_set=True,
            ),
        }
        return results[key]

    @pytest.mark.parametrize(
        "key",
        ["plan", "profile", "code_generation", "ask", "forecast", "backtest",
         "llm_check"],
    )
    def test_display_renders_to_console_and_jupyter(
        self, key, sample_profile, sample_plan, sample_metrics, sample_dataframe
    ):
        """
        Test that every result kind renders non-empty output to a console via
        show() and returns an HTML Jupyter mimebundle.
        """
        result = self._build_result(
            key, sample_profile, sample_plan, sample_metrics, sample_dataframe
        )

        console = Console(file=io.StringIO(), width=200, color_system=None)
        result.show(console=console)
        assert console.file.getvalue().strip() != ""

        mimebundle = result._repr_mimebundle_(include=[], exclude=[])
        assert "text/html" in mimebundle
        assert "<pre" in mimebundle["text/html"]

    def test_show_code_prints_highlighted_code(self, sample_profile, sample_plan):
        """
        Test that show_code prints the generated source to the console.
        """
        result = CodeGenerationResult(
            code="print('marker_code')", profile=sample_profile, plan=sample_plan
        )
        console = Console(file=io.StringIO(), width=200, color_system=None)
        result.show_code(console=console)
        assert "marker_code" in console.file.getvalue()

    def test_show_code_fallback_when_no_code(self):
        """
        Test that show_code prints a fallback message when the result has no
        code (e.g. an AskResult without generated code).
        """
        console = Console(file=io.StringIO(), width=200, color_system=None)
        AskResult(explanation="no code here").show_code(console=console)
        assert "No code available" in console.file.getvalue()

    def test_repr_mimebundle_uses_copy_button_html_for_code(
        self, sample_profile, sample_plan
    ):
        """
        Test that auto-displaying a result with code (e.g. via bare `result`
        in a notebook) renders the code block with the same copy-button HTML
        `show_code` uses, instead of a plain Rich-exported panel.
        """
        result = CodeGenerationResult(
            code="print('marker_code')", profile=sample_profile, plan=sample_plan
        )
        mimebundle = result._repr_mimebundle_(include=[], exclude=[])
        assert "skfCopyCode" in mimebundle["text/html"]
        assert "marker_code" in mimebundle["text/html"]

    def test_repr_mimebundle_omits_copy_button_when_no_code(self):
        """
        Test that auto-displaying a result without code (e.g. an AskResult
        with no generated script) falls back to the plain Rich mimebundle,
        with no copy-button markup.
        """
        result = AskResult(explanation="answer")
        mimebundle = result._repr_mimebundle_(include=[], exclude=[])
        assert "skfCopyCode" not in mimebundle["text/html"]

    def test_show_explanation_prints_rendered_explanation(self):
        """
        Test that show_explanation prints the explanation text to the console.
        """
        console = Console(file=io.StringIO(), width=200, color_system=None)
        AskResult(explanation="marker_explanation").show_explanation(console=console)
        assert "marker_explanation" in console.file.getvalue()

    def test_show_explanation_fallback_when_no_explanation(
        self, sample_profile, sample_plan
    ):
        """
        Test that show_explanation prints a fallback message when the result
        has no explanation (e.g. a CodeGenerationResult).
        """
        result = CodeGenerationResult(
            code="print('x')", profile=sample_profile, plan=sample_plan
        )
        console = Console(file=io.StringIO(), width=200, color_system=None)
        result.show_explanation(console=console)
        assert "No explanation available" in console.file.getvalue()

    def test_rich_console_not_implemented_in_base_mixin(self):
        """
        Test that a subclass which does not override __rich_console__ raises
        NotImplementedError when rendered.
        """
        class Dummy(DisplayMixin):
            pass

        err_msg = re.escape("Dummy must implement _rich_body")
        with pytest.raises(NotImplementedError, match=err_msg):
            Console(file=io.StringIO()).print(Dummy())


# =============================================================================
# Tests: explanation of the defaults of a cross-validation strategy
# =============================================================================
@pytest.mark.parametrize(
    "result, explanation, defaults",
    [
        (
            make_cv_result().model_copy(
                update={"defaults_explanation": "Marker defaults of the CV."}
            ),
            "Using 60 observations for initial training, 8 folds.",
            "Marker defaults of the CV.",
        ),
        (
            make_backtest_result().model_copy(
                update={"cv_defaults_explanation": "Marker defaults of backtest."}
            ),
            "Backtested with 6 folds of 5 steps each, starting from an initial "
            "training window of 70 observations, without refitting.",
            "Marker defaults of backtest.",
        ),
        (
            make_comparison_result(with_baseline=True).model_copy(
                update={"cv_defaults_explanation": "Marker defaults of compare."}
            ),
            "Compared 3 configurations, ranked ascending by MAE.",
            "Marker defaults of compare.",
        ),
    ],
    ids=["CVResult", "BacktestResult", "ComparisonResult"],
)
def test_result_display_shows_explanation_followed_by_defaults_explanation(
    result, explanation, defaults
):
    """
    Test that the rich display and `show_explanation()` of a strategy, a
    backtest and a comparison show the explanation followed by the
    explanation of the defaults, which the result keeps in another field.
    """
    console = Console(file=io.StringIO(), width=200, color_system=None)

    result.show_explanation(console=console)

    shown = " ".join(console.file.getvalue().replace("│", " ").split())
    assert f"{explanation} " in shown
    assert shown.index(explanation) < shown.index(defaults)
    assert defaults in " ".join(str(result).replace("│", " ").split())


@pytest.mark.parametrize(
    "result",
    [make_cv_result(), make_backtest_result(), make_comparison_result()],
    ids=["CVResult", "BacktestResult", "ComparisonResult"],
)
def test_result_display_shows_explanation_alone_without_defaults_explanation(
    result,
):
    """
    Test that without an explanation of the defaults the explanation is
    shown as it is, with no trailing text.
    """
    console = Console(file=io.StringIO(), width=200, color_system=None)

    result.show_explanation(console=console)

    lines = [
        line.strip("│ ") for line in console.file.getvalue().splitlines()
        if result.explanation in line
    ]
    assert lines == [result.explanation]


def test_render_cv_config_writes_inference_windows_as_a_bound():
    """
    Test that the table of a strategy writes the inference windows of a
    foundation model as "up to N", as describe() and the context of ask()
    do, and the other values as they are.
    """
    from rich.console import Console

    from skforecast_ai._display import render_cv_config

    console = Console(width=80, record=True, color_system=None)
    console.print(render_cv_config({"n_folds": 6, "inference_windows": 114}))
    text = console.export_text()

    assert "up to 114" in text
    assert "up to 6" not in text


def test_render_profile_shows_the_thousands_separator_of_the_csv_file(sample_profile):
    """
    Test that render_profile shows the thousands separator with the separator
    and the decimal mark when the CSV file has one.
    """
    profile = sample_profile.model_copy(
        update={
            "data_profile": sample_profile.data_profile.model_copy(
                update={
                    "data_path": "eu.csv",
                    "csv_sep": ";",
                    "csv_decimal": ",",
                    "csv_thousands": ".",
                }
            )
        }
    )
    text = _render_to_text(render_profile(profile))

    assert "separator ';', decimal ',', thousands '.'" in text


@pytest.mark.parametrize(
    "metrics, expected",
    [
        (
            pd.DataFrame({
                "levels": ["a", "b", "c"],
                "mean_absolute_error": [1.0, 2.0, np.nan],
                "n_evaluated": [10, 8, 0],
            }),
            "Hold-out Evaluation The metrics leave out the test dates without "
            "an observed value of the target, and n_evaluated counts the dates "
            "measured. Test dates left out: 'b' (2 of 10). Series without an "
            "observed value on any test date, so without metrics (n_evaluated "
            "0): 'c'.",
        ),
        (pd.DataFrame({"mean_absolute_error": [1.0]}), None),
    ],
    ids=["n_evaluated", "complete_data"],
)
def test_forecast_result_display_says_which_test_dates_it_leaves_out(
    sample_profile, sample_plan, sample_dataframe, metrics, expected
):
    """
    Test that the rich display of a forecast whose metrics count the dates
    evaluated says, after the metrics, which test dates and series they
    leave out, and shows no such panel for metrics of complete data.
    """
    result = ForecastResult(
        code="print('x')",
        profile=sample_profile,
        plan=sample_plan,
        metrics=metrics,
        predictions=sample_dataframe,
    )

    # Every box drawing character: rich draws the panel with square
    # corners on a legacy Windows console, and with round ones elsewhere.
    shown = " ".join(re.sub("[\u2500-\u257f]", " ", str(result)).split())

    if expected is None:
        assert "Hold-out Evaluation" not in shown
    else:
        assert expected in shown
        assert shown.index("n_evaluated") < shown.index("Hold-out Evaluation")
