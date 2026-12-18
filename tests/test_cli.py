# Unit test cli skforecast_ai

import ast
import io
import json
import re
import subprocess
import sys
import warnings

import numpy as np
import pandas as pd
import pytest
import typer
from typer.testing import CliRunner
from skforecast.exceptions import MissingValuesWarning
from skforecast.exceptions.exceptions import rich_warning_handler

from skforecast_ai.cli import (
    app,
    _parse_decisions,
    _parse_exog_columns,
    _parse_initial_train_size,
    _parse_lags,
    _parse_sep,
    _report_error,
    _showwarning_to_stderr,
)
from skforecast_ai.exceptions import ForecastExecutionError, IntervalCoverageWarning
from skforecast_ai.assistant import ForecastingAssistant

from .fixtures_csv_dialect import (
    df_dialect,
    df_dialect_excel,
    df_dialect_excel_exog,
    df_dialect_monthly,
    df_dialect_thousands,
    write_dialect,
    write_excel_es,
    write_thousands,
)
from .fixtures_datasets import df_h2o
from .fixtures_assistant import (
    df_categorical_exog,
    df_day_first,
    df_day_first_exog,
    df_multi_long,
    df_multi_wide,
    df_single,
)

runner = CliRunner()


# ---------------------------------------------------------------------------
# _parse_lags helper
# ---------------------------------------------------------------------------


class TestParseLags:
    """Tests for the `_parse_lags` CLI helper."""

    def test_parse_lags_output_when_none(self):
        assert _parse_lags(None) is None

    def test_parse_lags_output_when_single_int(self):
        assert _parse_lags("7") == 7

    def test_parse_lags_output_when_list(self):
        assert _parse_lags("1,2,3") == [1, 2, 3]

    def test_parse_lags_BadParameter_when_not_int(self):
        with pytest.raises(typer.BadParameter):
            _parse_lags("1,x,3")

    def test_parse_lags_BadParameter_when_non_positive(self):
        with pytest.raises(typer.BadParameter, match="positive integers"):
            _parse_lags("0,1,2")

    def test_parse_lags_BadParameter_when_duplicates(self):
        with pytest.raises(typer.BadParameter, match="must not contain duplicates"):
            _parse_lags("1,2,2")

    def test_parse_lags_output_when_auto(self):
        assert _parse_lags("auto") is None
        assert _parse_lags(" AUTO ") is None


class TestParseInitialTrainSize:
    """Tests for the `_parse_initial_train_size` CLI helper."""

    def test_parse_initial_train_size_output_when_none(self):
        assert _parse_initial_train_size(None) is None

    def test_parse_initial_train_size_output_when_int(self):
        assert _parse_initial_train_size("70") == 70
        assert _parse_initial_train_size(" 70 ") == 70

    def test_parse_initial_train_size_output_when_date(self):
        assert _parse_initial_train_size("2023-03-01") == "2023-03-01"


def _write_csv(tmp_path, df, name="data.csv"):
    """Write a DataFrame to a CSV file in tmp_path and return the path."""
    path = tmp_path / name
    df.to_csv(path, index=False)
    return str(path)


# ---------------------------------------------------------------------------
# profile command
# ---------------------------------------------------------------------------


class TestProfile:
    """Tests for the `profile` CLI command."""

    def test_profile_basic(self, tmp_path):
        """
        Profile command prints table output with forecaster recommendation.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "sales", "--date-column", "date", "--quiet"],
        )
        assert result.exit_code == 0
        assert "ForecasterRecursive" in result.output

    def test_profile_json_format(self, tmp_path):
        """
        Profile --format json outputs valid JSON with expected keys.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "sales", "--date-column", "date",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "forecaster" in data
        assert "data_profile" in data
        assert "estimator" in data

    def test_profile_missing_file(self):
        """
        Profile with non-existent file shows helpful error.
        """
        result = runner.invoke(
            app,
            ["profile", "nonexistent.csv", "--target", "y"],
        )
        assert result.exit_code == 1
        assert "not found" in result.output.lower() or "error" in result.output.lower()

    def test_profile_invalid_target(self, tmp_path):
        """
        Profile with a column that does not exist raises an error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "nonexistent_col", "--date-column", "date"],
        )
        assert result.exit_code == 1

    def test_profile_multi_series_wide(self, tmp_path):
        """
        Profile with comma-separated targets for wide-format multi-series.
        """
        csv_path = _write_csv(tmp_path, df_multi_wide)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "series_a,series_b",
             "--date-column", "date", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["data_profile"]["n_series"] == 2

    def test_profile_multi_series_long(self, tmp_path):
        """
        Profile with series-id for long-format multi-series.
        """
        csv_path = _write_csv(tmp_path, df_multi_long)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "value",
             "--date-column", "date", "--series-id-column", "series_id",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["data_profile"]["n_series"] == 2

    def test_profile_output_to_file(self, tmp_path):
        """
        Profile --output writes JSON to file.
        """
        csv_path = _write_csv(tmp_path, df_single)
        out_path = tmp_path / "profile.json"
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "sales", "--date-column", "date",
             "--format", "json", "--output", str(out_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert out_path.exists()
        data = json.loads(out_path.read_text())
        assert "forecaster" in data


# ---------------------------------------------------------------------------
# plan command
# ---------------------------------------------------------------------------


class TestPlan:
    """Tests for the `plan` CLI command."""

    def test_plan_basic(self, tmp_path):
        """
        Plan command prints table output with plan details.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--quiet"],
        )
        assert result.exit_code == 0
        assert "Forecast Plan" in result.output

    def test_plan_json_format(self, tmp_path):
        """
        Plan --format json outputs valid JSON parseable as ForecastPlan.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "profile" in data
        assert "plan" in data
        assert "forecaster" in data["plan"]
        assert data["plan"]["steps"] == 10

    def test_plan_with_interval(self, tmp_path):
        """
        Plan with --interval includes interval in the output.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--interval", "0.1,0.9", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["plan"]["interval"] == [0.1, 0.9]
        assert data["plan"]["interval_method"] is not None

    def test_plan_invalid_interval(self, tmp_path):
        """
        Plan with a non-numeric --interval reports the expected format
        instead of a raw conversion error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--interval", "low,high"],
        )
        assert result.exit_code != 0
        assert "Interval must be two comma-separated quantiles" in result.output

    def test_plan_missing_steps(self, tmp_path):
        """
        Plan without --steps shows error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date"],
        )
        assert result.exit_code != 0

    def test_plan_output_to_file(self, tmp_path):
        """
        Plan --output writes JSON to file.
        """
        csv_path = _write_csv(tmp_path, df_single)
        out_path = tmp_path / "plan.json"
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--format", "json", "--output", str(out_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert out_path.exists()
        data = json.loads(out_path.read_text())
        assert data["plan"]["steps"] == 10

    def test_plan_with_estimator_kwargs(self, tmp_path):
        """
        Plan with --estimator-kwargs includes hyperparameters in plan output.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--estimator-kwargs", '{"alpha": 2.0}',
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["plan"]["estimator_kwargs"]["alpha"] == 2.0

    def test_plan_json_includes_plan_warnings(self, tmp_path):
        """
        Plan --format json carries the warnings of plan() in
        `plan.warnings`, with the text of the warning emitted.
        """
        csv_path = _write_csv(tmp_path, df_single)
        with pytest.warns(UserWarning, match="not a named parameter"):
            result = runner.invoke(
                app,
                ["plan", csv_path, "--target", "sales", "--date-column", "date",
                 "--steps", "10", "--estimator", "LGBMRegressor",
                 "--estimator-kwargs", '{"n_estimatorz": 10}',
                 "--format", "json", "--quiet"],
            )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["plan"]["warnings"] == [
            "'n_estimatorz' is not a named parameter of LGBMRegressor. It is "
            "passed to the library as an extra parameter, which ignores it "
            "without an error if it does not exist. Did you mean "
            "'n_estimators'?"
        ]

    def test_plan_table_without_plan_warnings_panel(self, tmp_path):
        """
        Plan table output leaves out the "Plan Warnings" panel of the
        display, since the CLI already prints each warning.
        """
        csv_path = _write_csv(tmp_path, df_single)
        with pytest.warns(UserWarning, match="not a named parameter"):
            result = runner.invoke(
                app,
                ["plan", csv_path, "--target", "sales", "--date-column", "date",
                 "--steps", "10", "--estimator", "LGBMRegressor",
                 "--estimator-kwargs", '{"n_estimatorz": 10}', "--quiet"],
            )
        assert result.exit_code == 0
        assert "Forecast Plan" in result.output
        assert "Plan Warnings" not in result.output

    def test_plan_estimator_kwargs_invalid_json(self, tmp_path):
        """
        Plan with invalid JSON in --estimator-kwargs shows error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--estimator-kwargs", "not-json", "--quiet"],
        )
        assert result.exit_code != 0
        assert "Invalid JSON" in result.output

    def test_plan_estimator_kwargs_arima_order_as_json_list(self, tmp_path):
        """
        Plan with a JSON list for the ARIMA `order` (JSON has no tuples)
        keeps it as given in the plan and says in the explanation that the
        model is not selected automatically.
        """
        csv_path = _write_csv(tmp_path, df_h2o.reset_index())
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "x", "--date-column", "fecha",
             "--steps", "6", "--forecaster", "ForecasterStats",
             "--estimator-kwargs", '{"order": [1, 0, 0]}',
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        plan = json.loads(result.output)["plan"]
        assert plan["estimator_kwargs"] == {"order": [1, 0, 0]}
        assert "the model is not selected automatically" in plan["explanation"]

    def test_plan_estimator_kwargs_arima_orders_rejected(self, tmp_path):
        """
        Plan with ARIMA orders that skforecast cannot fit exits with an
        error that says what to pass, before any script runs.
        """
        csv_path = _write_csv(tmp_path, df_h2o.reset_index())
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "x", "--date-column", "fecha",
             "--steps", "6", "--forecaster", "ForecasterStats",
             "--estimator-kwargs", '{"seasonal_order": [1, 0, 0]}', "--quiet"],
        )
        assert result.exit_code != 0
        output = " ".join(result.output.split())
        assert (
            "`estimator_kwargs` gives `seasonal_order`=(1, 0, 0) without "
            "`order`: ForecasterStats selects the ARIMA orders automatically"
        ) in output

    def test_plan_estimator_kwargs_not_dict(self, tmp_path):
        """
        Plan with non-dict JSON in --estimator-kwargs shows error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--estimator-kwargs", "[1, 2, 3]", "--quiet"],
        )
        assert result.exit_code != 0
        assert "JSON object" in result.output


# ---------------------------------------------------------------------------
# forecast-code command
# ---------------------------------------------------------------------------


class TestGenerateCode:
    """Tests for the `forecast-code` CLI command."""

    def test_forecast_code_basic(self, tmp_path):
        """
        forecast-code command prints Python code to stdout.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--quiet"],
        )
        assert result.exit_code == 0
        assert "import" in result.output
        assert "skforecast" in result.output

    def test_forecast_code_json_format(self, tmp_path):
        """
        forecast-code --format json outputs valid JSON with code key.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "code" in data
        assert "profile" in data
        assert "plan" in data

    def test_forecast_code_output_to_file(self, tmp_path):
        """
        forecast-code --output writes a valid Python file.
        """
        csv_path = _write_csv(tmp_path, df_single)
        out_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--output", str(out_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert out_path.exists()
        code = out_path.read_text()
        ast.parse(code)

    def test_forecast_code_output_to_file_when_target_not_ascii(self, tmp_path):
        """
        Test that forecast-code --output writes the script in UTF-8, the
        encoding Python reads a source file in, whatever the encoding of the
        system: a target named with a letter outside ASCII ('año') reads back
        from the bytes of the file. Before, Windows wrote it in cp1252 and the
        script failed with a SyntaxError.
        """
        csv_path = _write_csv(tmp_path, df_single.rename(columns={"sales": "año"}))
        out_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "año", "--date-column", "date",
             "--steps", "10", "--output", str(out_path), "--quiet"],
        )

        assert result.exit_code == 0
        code = out_path.read_bytes().decode("utf-8")
        ast.parse(code)
        assert "data['año']" in code

    def test_forecast_code_syntax_valid(self, tmp_path):
        """
        Generated code is syntactically valid Python.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        ast.parse(data["code"])

    def test_forecast_code_with_interval(self, tmp_path):
        """
        forecast-code with --interval produces code with prediction intervals.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--interval", "0.1,0.9", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "predict_interval" in data["code"] or "interval" in data["code"]

    def test_forecast_code_missing_file(self):
        """
        forecast-code with non-existent file shows helpful error.
        """
        result = runner.invoke(
            app,
            ["forecast-code", "nonexistent.csv", "--target", "y", "--steps", "10"],
        )
        assert result.exit_code == 1

    def test_forecast_code_with_estimator_kwargs(self, tmp_path):
        """
        forecast-code with --estimator-kwargs passes hyperparameters through.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--estimator-kwargs", '{"alpha": 3.0}',
             "--quiet"],
        )
        assert result.exit_code == 0
        assert "alpha=3.0" in result.output

    @pytest.mark.parametrize("command", ["forecast-code", "backtest-code"])
    def test_code_from_plan_loads_data_argument(self, tmp_path, command):
        """
        forecast-code and backtest-code with --from-plan write into the script
        the DATA argument, the file to run it on, not the file of the bundle:
        forecast-code ignored DATA and wrote the bundle's path, unlike
        backtest-code and the Python API.
        """
        first = _write_csv(tmp_path, df_single, name="first.csv")
        second = _write_csv(tmp_path, df_single, name="second.csv")
        plan_result = runner.invoke(
            app,
            ["plan", first, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        assert plan_result.exit_code == 0, plan_result.output
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(plan_result.output)
        output = tmp_path / "script.py"

        result = runner.invoke(
            app,
            [command, second, "--from-plan", str(plan_file),
             "--output", str(output), "--quiet"],
        )

        assert result.exit_code == 0, result.output
        code = output.read_text()
        assert f"pd.read_csv({second!r}" in code
        assert "first.csv" not in code


    def test_forecast_code_exog_reads_the_file_with_its_dialect(self, tmp_path):
        """
        forecast-code --exog renders the script that forecast --exog runs:
        the file given is read by its path with its whole dialect (the Excel
        in Spanish: cp1252, ';', ',' as decimal mark, '.' between thousands,
        dates day first), not `exog_future.csv`.
        """
        csv_path = write_excel_es(tmp_path, df_dialect_excel, "ventas.csv")
        exog_path = write_excel_es(tmp_path, df_dialect_excel_exog, "futuro.csv")
        arguments = [csv_path, "--target", "año", "--steps", "10",
                     "--estimator", "Ridge", "--exog", exog_path,
                     "--format", "json", "--quiet"]
        # The note on cp1252 of the future values (see load_exog).
        with pytest.warns(UserWarning, match="it was read as cp1252"):
            code = runner.invoke(app, ["forecast-code", *arguments])
        with pytest.warns(UserWarning, match="it was read as cp1252"):
            forecast = runner.invoke(app, ["forecast", *arguments])
        assert code.exit_code == 0, code.output
        assert forecast.exit_code == 0, forecast.output
        script = json.loads(code.stdout)["code"]
        assert script == json.loads(forecast.stdout)["code"]
        assert (
            f"exog_future = pd.read_csv({exog_path!r}, sep=';', decimal=',', "
            f"thousands='.', encoding='cp1252', dtype={{'fecha': str}})\n"
            in script
        )
        assert "exog_future.csv" not in script

    def test_forecast_code_exog_from_plan(self, tmp_path):
        """
        forecast-code --from-plan --exog, without DATA, reads the file given
        by its path with its dialect, in the order of the dates of the data
        of the plan bundle; without --exog the script reads
        `exog_future.csv`, as before.
        """
        csv_path = _write_csv(tmp_path, df_single)
        exog_path = str(tmp_path / "futuro.csv")
        pd.DataFrame(
            {"date": pd.date_range("2023-04-11", periods=5, freq="D"),
             "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
        ).to_csv(exog_path, index=False, sep=";")
        plan_result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        assert plan_result.exit_code == 0, plan_result.output
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(plan_result.stdout)
        with_exog = runner.invoke(
            app,
            ["forecast-code", "--from-plan", str(plan_file), "--exog", exog_path,
             "--output", str(tmp_path / "with_exog.py"), "--quiet"],
        )
        without_exog = runner.invoke(
            app,
            ["forecast-code", "--from-plan", str(plan_file),
             "--output", str(tmp_path / "without_exog.py"), "--quiet"],
        )
        assert with_exog.exit_code == 0, with_exog.output
        assert without_exog.exit_code == 0, without_exog.output
        assert (
            f"exog_future = pd.read_csv({exog_path!r}, sep=';', decimal='.')\n"
            in (tmp_path / "with_exog.py").read_text()
        )
        assert (
            "exog_future = pd.read_csv('exog_future.csv')\n"
            in (tmp_path / "without_exog.py").read_text()
        )


# ---------------------------------------------------------------------------
# forecast command
# ---------------------------------------------------------------------------


class TestForecast:
    """Tests for the `forecast` CLI command."""

    def test_forecast_basic(self, tmp_path):
        """
        Forecast command prints the metrics table, with the columns named
        as the metrics, as in a backtest.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--quiet"],
        )
        assert result.exit_code == 0
        assert "mean_absolute_error" in result.output
        assert "mean_squared_error" in result.output

    def test_forecast_json_format(self, tmp_path):
        """
        Forecast --format json outputs valid JSON with metrics and predictions.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "metrics" in data
        assert "predictions" in data
        assert "code" in data
        assert len(data["predictions"]) == 5

    def test_forecast_output_predictions(self, tmp_path):
        """
        Forecast --output-predictions writes a CSV file with predictions.
        """
        csv_path = _write_csv(tmp_path, df_single)
        preds_path = tmp_path / "preds.csv"
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--output-predictions", str(preds_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert preds_path.exists()
        import pandas as pd
        preds_df = pd.read_csv(preds_path)
        assert len(preds_df) == 5

    def test_forecast_output_code(self, tmp_path):
        """
        Forecast --output-code writes a valid Python file.
        """
        csv_path = _write_csv(tmp_path, df_single)
        code_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--output-code", str(code_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert code_path.exists()
        ast.parse(code_path.read_text())

    def test_forecast_with_interval(self, tmp_path):
        """
        Forecast with --interval includes interval columns in the
        predictions of the JSON output.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--interval", "0.1,0.9", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data["predictions"]) == 5
        assert "lower_bound" in data["predictions"][0]
        assert "upper_bound" in data["predictions"][0]

    def test_forecast_missing_file(self):
        """
        Forecast with non-existent file shows helpful error.
        """
        result = runner.invoke(
            app,
            ["forecast", "nonexistent.csv", "--target", "y", "--steps", "5"],
        )
        assert result.exit_code == 1

    def test_forecast_missing_steps(self, tmp_path):
        """
        Forecast without --steps shows error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date"],
        )
        assert result.exit_code != 0

    def test_forecast_with_estimator_kwargs(self, tmp_path):
        """
        Forecast with --estimator-kwargs passes hyperparameters through.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--estimator", "RandomForestRegressor",
             "--estimator-kwargs", '{"n_estimators": 150, "random_state": 123}',
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["plan"]["estimator_kwargs"]["n_estimators"] == 150

    def test_forecast_with_test_size(self, tmp_path):
        """
        Forecast --test-size runs in evaluation mode: the data is split and
        metrics (MAE, MSE, MASE) are reported over the test set.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--test-size", "5", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["plan"]["end_train"] is not None
        assert len(data["metrics"]) == 1
        assert "mean_absolute_error" in data["metrics"][0]
        assert len(data["predictions"]) == 5

    def test_forecast_with_test_size_says_which_test_dates_it_leaves_out(
        self, tmp_path
    ):
        """
        Forecast --test-size with two test dates without a value measures the
        other three, prints n_evaluated, and says which dates the metrics
        leave out in a panel after them.
        """
        data = df_single.copy()
        data.loc[data.index[[-4, -2]], "sales"] = np.nan
        csv_path = _write_csv(tmp_path, data)
        with pytest.warns(MissingValuesWarning, match="Interleaved NaN/inf"):
            result = runner.invoke(
                app,
                ["forecast", csv_path, "--target", "sales", "--date-column",
                 "date", "--steps", "5", "--test-size", "5", "--quiet"],
            )
        assert result.exit_code == 0, result.output
        assert "n_evaluated" in result.output
        # Every box drawing character: rich draws the panel with square
        # corners on a legacy Windows console, and with round ones elsewhere.
        output = " ".join(re.sub("[\u2500-\u257f]", " ", result.output).split())
        assert (
            "Hold-out Evaluation The metrics leave out 2 of the 5 test dates, "
            "without an observed value of the target, and are measured on the "
            "other 3 (n_evaluated)." in output
        )
        assert output.index("n_evaluated") < output.index("Hold-out Evaluation")

    def test_forecast_with_exog(self, tmp_path):
        """
        Forecast --exog forecasts the future (prediction mode): the model is
        trained on all data and predicts the horizon using the supplied
        future exogenous values.
        """
        csv_path = _write_csv(tmp_path, df_single)
        future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
        exog_future = pd.DataFrame(
            {"date": future_dates, "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
        )
        exog_path = _write_csv(tmp_path, exog_future, name="future_exog.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--exog", exog_path,
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["plan"]["end_train"] is None
        assert len(data["predictions"]) == 5

    def test_forecast_exog_consistent_direct_and_from_plan(self, tmp_path):
        """
        --exog produces identical predictions on the direct path and the
        --from-plan path. Frequency enforcement now happens in the execution
        layer, so both invocations sit the future exog on the same regular
        grid regardless of how the workflow was started.
        """
        csv_path = _write_csv(tmp_path, df_single)
        future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
        exog_future = pd.DataFrame(
            {"date": future_dates, "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
        )
        exog_path = _write_csv(tmp_path, exog_future, name="future_exog.csv")

        # Direct path.
        direct = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--exog", exog_path,
             "--format", "json", "--quiet"],
        )
        assert direct.exit_code == 0, direct.output

        # Build a real plan bundle, then run the --from-plan path.
        plan_result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        assert plan_result.exit_code == 0, plan_result.output
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(json.dumps(json.loads(plan_result.output)))

        from_plan = runner.invoke(
            app,
            ["forecast", csv_path, "--from-plan", str(plan_file),
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        assert from_plan.exit_code == 0, from_plan.output

        direct_preds = json.loads(direct.output)["predictions"]
        from_plan_preds = json.loads(from_plan.output)["predictions"]
        assert [p["pred"] for p in direct_preds] == [
            p["pred"] for p in from_plan_preds
        ]

    def test_forecast_exog_dates_not_in_first_column(self, tmp_path):
        """
        --exog reads the dates of a CSV whose first column holds a horizon
        counter: the dates are found as the data loader finds them, and the
        first column is left out, as `index_col=0` took it as the index in
        0.3.1.
        """
        csv_path = _write_csv(tmp_path, df_single)
        future_dates = pd.date_range("2023-04-11", periods=5, freq="D")
        exog_future = pd.DataFrame(
            {"h": range(1, 6), "date": future_dates,
             "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
        )
        exog_path = _write_csv(tmp_path, exog_future, name="future_exog.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--steps", "5",
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        assert len(json.loads(result.output)["predictions"]) == 5

    def test_forecast_exog_error_when_date_column_missing_from_exog(self, tmp_path):
        """
        --date-column names a column the exog CSV does not have: the error
        names it and lists the columns of the file (it printed only the raw
        KeyError before).
        """
        csv_path = _write_csv(tmp_path, df_single)
        exog_future = pd.DataFrame(
            {"day": pd.date_range("2023-04-11", periods=5), "promo": 0.0}
        )
        exog_path = _write_csv(tmp_path, exog_future, name="future_exog.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--exog", exog_path, "--quiet"],
        )
        assert result.exit_code == 1
        assert (
            "has no column 'date'; its columns are ['day', 'promo']."
            in " ".join(result.output.split())
        )

    def test_forecast_exog_error_when_future_dates_have_gap(self, tmp_path):
        """
        --exog with a date missing from the horizon raises before running,
        with the missing date, instead of forecasting with a missing value.
        """
        csv_path = _write_csv(tmp_path, df_single)
        future_dates = pd.date_range("2023-04-11", periods=6, freq="D").delete(2)
        exog_future = pd.DataFrame(
            {"date": future_dates, "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
        )
        exog_path = _write_csv(tmp_path, exog_future, name="future_exog.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--exog", exog_path, "--quiet"],
        )
        assert result.exit_code == 1
        assert "`exog` has no row for 1 of the 5 dates to forecast, such as " \
            "2023-04-13." in " ".join(result.output.split())

    def test_forecast_error_when_data_has_final_rows_without_target(self, tmp_path):
        """
        A CSV with future rows appended to carry the exogenous variables (an
        empty target) raises, naming those rows, before --exog is checked: it
        said that the exog started before the first date to forecast.
        """
        future = pd.DataFrame({
            "date": pd.date_range("2023-04-11", periods=5, freq="D"),
            "sales": np.nan,
            "promo": [0.0, 1.0, 0.0, 1.0, 0.0],
        })
        csv_path = _write_csv(tmp_path, pd.concat([df_single, future]))
        exog_path = _write_csv(
            tmp_path, future[["date", "promo"]], name="future_exog.csv"
        )
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--exog", exog_path, "--quiet"],
        )
        assert result.exit_code == 1
        assert (
            "The data has no target value after 2023-04-10: drop its last 5 "
            "row(s) (2023-04-11 to 2023-04-15)" in " ".join(result.output.split())
        )


    def test_forecast_exog_error_when_file_names_the_dates_otherwise(
        self, tmp_path
    ):
        """
        forecast --exog without --date-column reads the file of future
        values with the date column of the profile, as `forecast(exog=path)`
        and the MCP server do: a file whose dates are in a column named
        otherwise than in the data ('fecha') fails with an error that names
        the columns of the file (before, the script renamed it).
        """
        csv_path = _write_csv(tmp_path, df_single)
        exog_path = _write_csv(
            tmp_path,
            pd.DataFrame(
                {"fecha": pd.date_range("2023-04-11", periods=5, freq="D"),
                 "promo": [0.0, 1.0, 0.0, 1.0, 0.0]}
            ),
            name="futuro.csv",
        )
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "sales", "--steps", "5",
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        error = json.loads(result.stderr)["error"]
        assert error["field"] == "exog"
        assert error["message"] == (
            f"The exog CSV '{exog_path}' has no column 'date'; its columns are "
            f"['fecha', 'promo']."
        )


# ---------------------------------------------------------------------------
# ask command
# ---------------------------------------------------------------------------


def _mock_ask_agent(monkeypatch, response_text="This is a test response."):
    """Patch the LLM agent to return a fixed response without API calls."""
    import skforecast_ai.llm.agent as agent_mod

    class _FakeResult:
        output = response_text

    def _mock_create_agent(*args, **kwargs):
        class _FakeAgent:
            async def run(self, msg, **kw):
                return _FakeResult()
        return _FakeAgent()

    monkeypatch.setattr(agent_mod, "create_forecasting_agent", _mock_create_agent)


class TestAsk:
    """Tests for the `ask` CLI command."""

    def test_ask_no_llm_configured_error(self, monkeypatch):
        """
        Ask without LLM configured shows helpful error message.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        monkeypatch.delenv("SKFORECAST_AI_BASE_URL", raising=False)
        result = runner.invoke(
            app,
            ["ask", "What is skforecast?"],
        )
        assert result.exit_code == 1
        assert "no llm configured" in result.output.lower()

    def test_ask_qa_mode_basic(self, monkeypatch):
        """
        Ask in Q&A mode (no data) prints the LLM explanation.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch, "Skforecast is a Python library.")
        result = runner.invoke(
            app,
            ["ask", "What is skforecast?", "--llm", "openai:fake-model", "--quiet"],
        )
        assert result.exit_code == 0
        assert "Skforecast" in result.output

    def test_ask_with_data(self, tmp_path, monkeypatch):
        """
        Ask with --data triggers profiling and returns explanation.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch, "The data shows a daily trend.")
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["ask", "What is the best approach?", "--llm", "openai:fake-model",
             "--data", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "10", "--quiet"],
        )
        assert result.exit_code == 0
        assert "daily trend" in result.output.lower()

    def test_ask_json_format(self, monkeypatch):
        """
        Ask --format json outputs valid JSON with explanation key.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch, "Use ForecasterRecursive for this task.")
        result = runner.invoke(
            app,
            ["ask", "How to forecast?", "--llm", "openai:fake-model",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "explanation" in data
        assert "ForecasterRecursive" in data["explanation"]

    def test_ask_with_data_without_steps(self, tmp_path, monkeypatch):
        """
        Ask with --data and no --steps explains the profile alone.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch, "A recursive forecaster fits this data.")
        csv_path = _write_csv(tmp_path, df_single)

        result = runner.invoke(
            app,
            ["ask", "Why this forecaster?", "--llm", "openai:fake-model",
             "--data", csv_path, "--target", "sales", "--date-column", "date",
             "--format", "json", "--quiet"],
        )

        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["profile"]["forecaster"]
        assert data["plan"] is None

    def test_ask_from_profile(self, tmp_path, monkeypatch):
        """
        Ask --from-profile explains a saved profile without any data.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch, "Explained from the saved profile.")
        profile = ForecastingAssistant().profile(
            data=df_single, target="sales", date_column="date"
        )
        profile_file = tmp_path / "profile.json"
        profile_file.write_text(json.dumps(profile.model_dump(mode="json")))

        result = runner.invoke(
            app,
            ["ask", "Why this forecaster?", "--llm", "openai:fake-model",
             "--from-profile", str(profile_file), "--format", "json", "--quiet"],
        )

        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["profile"]["forecaster"] == profile.forecaster
        assert "saved profile" in data["explanation"]

    def test_ask_llm_failure_exits_with_error(self, monkeypatch):
        """
        A failed LLM call prints an LLM error and exits with code 1
        instead of printing the failure as if it were an answer.
        """
        import skforecast_ai.llm.agent as agent_mod

        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)

        def _mock_create_agent(*args, **kwargs):
            class _FailingAgent:
                async def run(self, msg, **kw):
                    raise RuntimeError("Error code: 401 - invalid api key")
            return _FailingAgent()

        monkeypatch.setattr(agent_mod, "create_forecasting_agent", _mock_create_agent)

        result = runner.invoke(
            app,
            ["ask", "What is skforecast?", "--llm", "openai:fake-model", "--quiet"],
        )

        assert result.exit_code == 1
        assert "LLM Error" in result.output
        assert "401" in result.output

    def test_ask_missing_target_with_data(self, tmp_path, monkeypatch):
        """
        Ask with --data but without --target shows error.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        _mock_ask_agent(monkeypatch)
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["ask", "Explain this data", "--llm", "openai:fake-model",
             "--data", csv_path, "--steps", "10", "--quiet"],
        )
        assert result.exit_code == 1

    def test_ask_send_data_from_env_var(self, monkeypatch):
        """
        SKFORECAST_AI_SEND_DATA_TO_LLM env var enables send_data when flag
        is not provided.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        monkeypatch.setenv("SKFORECAST_AI_SEND_DATA_TO_LLM", "true")
        _mock_ask_agent(monkeypatch, "Response with data.")

        captured = {}
        original_init = ForecastingAssistant.__init__

        def _capture_init(self, **kwargs):
            captured.update(kwargs)
            original_init(self, **kwargs)

        monkeypatch.setattr(ForecastingAssistant, "__init__", _capture_init)

        result = runner.invoke(
            app,
            ["ask", "test", "--llm", "openai:fake-model", "--quiet"],
        )
        assert result.exit_code == 0
        assert captured["send_data_to_llm"] is True

    def test_ask_no_send_data_flag_overrides_env_var(self, monkeypatch):
        """
        --no-send-data-to-llm flag overrides env var set to true.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        monkeypatch.setenv("SKFORECAST_AI_SEND_DATA_TO_LLM", "true")
        _mock_ask_agent(monkeypatch, "Response.")

        captured = {}
        original_init = ForecastingAssistant.__init__

        def _capture_init(self, **kwargs):
            captured.update(kwargs)
            original_init(self, **kwargs)

        monkeypatch.setattr(ForecastingAssistant, "__init__", _capture_init)

        result = runner.invoke(
            app,
            ["ask", "test", "--llm", "openai:fake-model",
             "--no-send-data-to-llm", "--quiet"],
        )
        assert result.exit_code == 0


# ---------------------------------------------------------------------------
# backtest command
# ---------------------------------------------------------------------------


class TestBacktestCodeCVOptions:
    """Tests for the CV options forwarded by `backtest-code`."""

    def _generate(self, tmp_path, *extra):
        csv_path = _write_csv(tmp_path, df_single)
        out = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["backtest-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--output", str(out), "--quiet", *extra],
        )
        assert result.exit_code == 0, result.output
        return out.read_text()

    def test_backtest_code_exit_code_1_when_direct_forecaster_with_gap(
        self, tmp_path
    ):
        """
        A direct forecaster with --gap exits with code 1 and the message of
        backtest_code(): the script would fail. The warning of create_cv()
        about the same problem is not shown (warnings are errors here).
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest-code", csv_path, "--target", "sales", "--date-column",
             "date", "--steps", "5", "--forecaster", "ForecasterDirect",
             "--gap", "2", "--quiet"],
        )

        assert result.exit_code == 1
        assert (
            "ForecasterDirect is trained to predict 5 steps, and with `gap=2` "
            "each fold needs steps + gap = 7 steps ahead"
        ) in " ".join(result.output.split())

    def test_backtest_exit_code_1_when_direct_forecaster_with_gap(self, tmp_path):
        """
        `backtest` with a direct forecaster and --gap exits with code 1 and
        the message of backtest(), without the warning of create_cv().
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--forecaster", "ForecasterDirect", "--gap", "2",
             "--quiet"],
        )

        assert result.exit_code == 1
        assert (
            "ForecasterDirect is trained to predict 5 steps, and with `gap=2` "
            "each fold needs steps + gap = 7 steps ahead"
        ) in " ".join(result.output.split())

    def test_backtest_exit_code_1_when_first_window_shorter_than_forecaster(
        self, tmp_path
    ):
        """
        `backtest` with a horizon that leaves the first training window
        shorter than the window of the forecaster exits with code 1 and the
        message of backtest(), without the warning of create_cv().
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--lags", "30", "--initial-train-size", "30",
             "--quiet"],
        )

        assert result.exit_code == 1
        assert (
            "The first training window of the strategy has 30 observations, "
            "and ForecasterRecursive needs at least 31 (more than its window "
            "size, 30)"
        ) in " ".join(result.output.split())

    def test_backtest_code_fails_when_first_window_shorter_than_forecaster(
        self, tmp_path
    ):
        """
        `backtest-code` exits with code 1, as `backtest` does, for a strategy
        whose first training window is shorter than the forecaster needs:
        the script would fail.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest-code", csv_path, "--target", "sales", "--date-column",
             "date", "--steps", "5", "--lags", "30",
             "--initial-train-size", "30", "--quiet"],
        )

        assert result.exit_code == 1
        assert "The first training window of the strategy has 30" in result.stderr

    def test_backtest_code_forwards_no_refit(self, tmp_path):
        """
        --no-refit reaches create_cv() and the generated script disables
        refitting; it used to be dropped for matching the CLI default.
        """
        code = self._generate(tmp_path, "--no-refit")
        assert re.search(r"refit\s+= False,", code)

    def test_backtest_code_forwards_fixed_train_size(self, tmp_path):
        """
        --fixed-train-size reaches create_cv() and the generated script uses
        a rolling training window; it used to be dropped for matching the
        CLI default. It is passed with --refit because the training window
        only matters, and is only written, when the model is refitted.
        """
        code = self._generate(tmp_path, "--refit", "--fixed-train-size")
        assert re.search(r"fixed_train_size\s+= True,", code)

    def test_backtest_code_defaults_leave_cv_to_assistant(self, tmp_path):
        """
        Without CV flags the deterministic defaults apply: the model is
        trained once, so the training window is not written.
        """
        code = self._generate(tmp_path)
        assert re.search(r"refit\s+= False,", code)
        assert "fixed_train_size" not in code

    def test_backtest_code_accepts_date_initial_train_size(self, tmp_path):
        """
        --initial-train-size accepts an ISO date, rendered as a quoted
        string in the generated TimeSeriesFold.
        """
        code = self._generate(tmp_path, "--initial-train-size", "2023-03-01")
        assert re.search(r"initial_train_size\s+= '2023-03-01',", code)

    def test_backtest_code_error_when_initial_train_size_date_unparseable(
        self, tmp_path
    ):
        """
        An unparseable --initial-train-size date exits with the create_cv()
        error message instead of a traceback.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest-code", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "not-a-date", "--quiet"],
        )
        assert result.exit_code == 1
        assert "could not be parsed" in result.output


class TestRefinePlanAuto:
    """Tests for `--lags auto` / `--window-features auto` in `refine-plan`."""

    def test_refine_plan_lags_auto_resets_to_deterministic_selection(self, tmp_path):
        """
        A plan saved with explicit lags is refined with --lags auto and gets
        the deterministic PACF-based lags back, the same ones a plan without
        --lags produces.
        """
        csv_path = _write_csv(tmp_path, df_single)
        base = ["plan", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--format", "json", "--quiet"]

        deterministic = runner.invoke(app, base)
        assert deterministic.exit_code == 0, deterministic.output
        deterministic_lags = json.loads(deterministic.output)["plan"]["forecaster_kwargs"]["lags"]

        explicit = runner.invoke(app, [*base, "--lags", "1,2,3"])
        assert explicit.exit_code == 0, explicit.output
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(explicit.output)
        assert json.loads(explicit.output)["plan"]["forecaster_kwargs"]["lags"] == [1, 2, 3]

        refined = runner.invoke(
            app,
            ["refine-plan", "--from-plan", str(plan_file), "--lags", "auto",
             "--format", "json", "--quiet"],
        )
        assert refined.exit_code == 0, refined.output
        refined_lags = json.loads(refined.output)["plan"]["forecaster_kwargs"]["lags"]
        assert refined_lags == deterministic_lags
        assert refined_lags != [1, 2, 3]

    def test_refine_plan_lags_duplicates_rejected(self, tmp_path):
        """
        refine-plan --lags with duplicated values fails at option parsing
        with the shared validation message.
        """
        csv_path = _write_csv(tmp_path, df_single)
        plan_result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(plan_result.output)

        result = runner.invoke(
            app,
            ["refine-plan", "--from-plan", str(plan_file), "--lags", "1,2,2",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code != 0
        assert "must not contain duplicates" in result.output


class TestBacktest:
    """Tests for the `backtest` CLI command."""

    # A ForecasterDirect refitted in each of 6 folds: 60 estimator fits.
    _expensive = ["--steps", "10", "--forecaster", "ForecasterDirect",
                  "--initial-train-size", "40", "--refit"]

    def test_backtest_stops_with_the_cost_without_confirm_cost(self, tmp_path):
        """
        An expensive backtest exits with code 1 before running: the error
        states its cost and the tip names `--confirm-cost`, not the argument
        of the Python API.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             *self._expensive, "--quiet"],
        )
        stderr = " ".join(result.stderr.split())
        assert result.exit_code == 1
        assert result.stdout == ""
        assert (
            "Error: This backtest is above the threshold of an expensive run (50 "
            "estimator fits or 500 inference windows), so it needs a "
            "confirmation and nothing ran. ForecasterDirect will be fit 60 times "
            "(6 trainings x 10 estimators)."
        ) in stderr
        assert stderr.endswith("Tip: Pass --confirm-cost to run it as it is.")

    def test_backtest_json_error_of_the_cost_names_the_option(self, tmp_path):
        """
        With --format json the error of an expensive backtest is
        `invalid_argument` on `confirm_cost`, with the hint of the CLI.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             *self._expensive, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        error = json.loads(result.stderr)["error"]
        assert error["code"] == "invalid_argument"
        assert error["field"] == "confirm_cost"
        assert error["hint"] == "Pass --confirm-cost to run it as it is."
        assert "ForecasterDirect will be fit 60 times" in error["message"]

    def test_backtest_runs_with_confirm_cost(self, tmp_path):
        """
        `--confirm-cost` runs the expensive backtest as it is.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             *self._expensive, "--confirm-cost", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)["cv_config"]["n_fits"] == 6

    def test_backtest_below_threshold_ignores_confirm_cost(self, tmp_path):
        """
        Below the threshold `--confirm-cost` changes nothing: the output is
        the same with and without it.
        """
        csv_path = _write_csv(tmp_path, df_single)
        base = ["backtest", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--format", "json", "--quiet"]
        without = runner.invoke(app, base)
        with_flag = runner.invoke(app, [*base, "--confirm-cost"])
        assert without.exit_code == with_flag.exit_code == 0
        assert json.loads(without.stdout) == json.loads(with_flag.stdout)

    def test_backtest_basic(self, tmp_path):
        """
        Backtest command prints metrics table and CV configuration.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--quiet"],
        )
        assert result.exit_code == 0
        assert "Backtest Metrics" in result.output
        assert "Cross-Validation Configuration" in result.output

    def test_backtest_json_format(self, tmp_path):
        """
        Backtest --format json outputs valid JSON with expected keys.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "metrics" in data
        assert "predictions" in data
        assert "cv_config" in data
        assert "code" in data
        assert "explanation" in data

    def test_backtest_json_records_the_cv_options_passed(self, tmp_path):
        """
        Backtest --format json lists in `cv_overridden_fields` the strategy
        options given on the command line, in the canonical order, and the
        explanation of the defaults says they were requested; without
        options the list is empty and the defaults are explained.
        """
        csv_path = _write_csv(tmp_path, df_single)
        base = ["backtest", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--format", "json", "--quiet"]

        with_options = runner.invoke(app, [*base, "--gap", "1", "--refit"])
        without_options = runner.invoke(app, base)

        assert with_options.exit_code == 0, with_options.output
        assert without_options.exit_code == 0, without_options.output
        data = json.loads(with_options.output)
        assert data["cv_overridden_fields"] == ["refit", "gap"]
        assert data["cv_fields_without_effect"] == []
        assert data["cv_llm_configured"] is False
        assert data["cv_defaults_explanation"] == (
            "Initial training size by default: 70% of the 100 observations "
            "(70), up to 2023-03-11. `refit` and `gap` as requested."
        )
        default = json.loads(without_options.output)
        assert default["cv_overridden_fields"] == []
        assert default["cv_fields_without_effect"] == []
        assert default["cv_defaults_explanation"] == (
            "Initial training size by default: 70% of the 100 observations "
            "(70), up to 2023-03-11. Trained once by default: refitting in "
            "every fold would multiply the training cost by the 6 folds."
        )

    def test_backtest_interval_produces_interval_columns(self, tmp_path):
        """
        Backtest --interval produces prediction interval columns
        (lower_bound/upper_bound) in the JSON predictions output.
        """
        csv_path = _write_csv(tmp_path, df_single)
        # The default strategy leaves 49 rows for the intervals (create_cv
        # warns), and the interval covers far less than 80 % of this data.
        with (
            pytest.warns(UserWarning, match="the prediction intervals are estimated"),
            pytest.warns(IntervalCoverageWarning, match="nominal coverage of 80 %"),
        ):
            result = runner.invoke(
                app,
                ["backtest", csv_path, "--target", "sales", "--date-column",
                 "date", "--steps", "5", "--interval", "0.1,0.9", "--format",
                 "json", "--quiet"],
            )
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        predictions = data["predictions"]
        assert len(predictions) > 0
        assert "lower_bound" in predictions[0]
        assert "upper_bound" in predictions[0]

    def test_backtest_output_predictions(self, tmp_path):
        """
        Backtest --output-predictions writes a CSV file with predictions.
        """
        csv_path = _write_csv(tmp_path, df_single)
        preds_path = tmp_path / "preds.csv"
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--output-predictions", str(preds_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert preds_path.exists()
        import pandas as pd
        preds_df = pd.read_csv(preds_path)
        assert len(preds_df) > 0

    def test_backtest_output_code(self, tmp_path):
        """
        Backtest --output-code writes a valid Python file.
        """
        csv_path = _write_csv(tmp_path, df_single)
        code_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--output-code", str(code_path), "--quiet"],
        )
        assert result.exit_code == 0
        assert code_path.exists()
        ast.parse(code_path.read_text())

    def test_backtest_missing_target_and_steps(self):
        """
        Backtest without --target and --steps shows error.
        """
        result = runner.invoke(
            app,
            ["backtest", "some.csv"],
        )
        assert result.exit_code == 1

    def test_backtest_multi_series_table(self, tmp_path):
        """
        Backtest on wide multi-series renders the metrics table from the
        skforecast `levels` column without a formatting error.
        """
        csv_path = _write_csv(tmp_path, df_multi_wide)
        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "series_a,series_b",
             "--date-column", "date", "--steps", "5", "--quiet"],
        )
        assert result.exit_code == 0
        assert "Backtest Metrics" in result.output
        assert "series_a" in result.output
        assert "series_b" in result.output


# ---------------------------------------------------------------------------
# _parse_candidates helper
# ---------------------------------------------------------------------------


class TestParseCandidates:
    """Tests for the `_parse_candidates` CLI helper."""

    def test_parse_candidates_output_when_none(self):
        from skforecast_ai.cli import _parse_candidates

        assert _parse_candidates(None) is None

    def test_parse_candidates_output_when_array_of_pairs(self):
        from skforecast_ai.cli import _parse_candidates

        parsed = _parse_candidates(
            '[["rec", {"forecaster": "ForecasterRecursive"}]]'
        )
        assert parsed == [("rec", {"forecaster": "ForecasterRecursive"})]

    def test_parse_candidates_output_when_object_mapping(self):
        from skforecast_ai.cli import _parse_candidates

        parsed = _parse_candidates(
            '{"rec": {"forecaster": "ForecasterRecursive"}}'
        )
        assert parsed == [("rec", {"forecaster": "ForecasterRecursive"})]

    def test_parse_candidates_BadParameter_when_invalid_json(self):
        from skforecast_ai.cli import _parse_candidates

        with pytest.raises(typer.BadParameter):
            _parse_candidates("{not json}")

    def test_parse_candidates_BadParameter_when_entry_not_pair(self):
        from skforecast_ai.cli import _parse_candidates

        with pytest.raises(typer.BadParameter, match="name, config"):
            _parse_candidates('[["only_one"]]')


# ---------------------------------------------------------------------------
# compare command
# ---------------------------------------------------------------------------


class TestCompare:
    """Tests for the `compare` CLI command."""

    _candidates = (
        '[["rec", {"forecaster": "ForecasterRecursive"}], '
        '["dir", {"forecaster": "ForecasterDirect", "estimator": "Ridge", '
        '"lags": [1, 2, 3]}]]'
    )

    def test_compare_stops_with_the_cost_and_runs_with_confirm_cost(self, tmp_path):
        """
        A comparison whose candidates fit more than 50 estimators together
        (two ForecasterDirect of 36 and a ForecasterRecursive of 6, plus the
        baseline) exits with code 1 and the total before running, and runs
        with `--confirm-cost`.
        """
        csv_path = _write_csv(tmp_path, df_single)
        candidates = (
            '[["dir_a", {"forecaster": "ForecasterDirect", "lags": 3}], '
            '["dir_b", {"forecaster": "ForecasterDirect", "lags": 2}], '
            '["rec", {"forecaster": "ForecasterRecursive"}]]'
        )
        base = ["compare", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "6", "--initial-train-size", "64", "--refit",
                "--candidates", candidates, "--format", "json", "--quiet"]
        stopped = runner.invoke(app, base)
        confirmed = runner.invoke(app, [*base, "--confirm-cost"])
        assert stopped.exit_code == 1
        error = json.loads(stopped.stderr)["error"]
        assert error["field"] == "confirm_cost"
        assert error["hint"] == "Pass --confirm-cost to run it as it is."
        assert "The comparison will fit 78 estimators in all" in error["message"]
        assert confirmed.exit_code == 0, confirmed.output
        assert len(json.loads(confirmed.stdout)["results"]) == 4

    def test_compare_basic(self, tmp_path):
        """
        Compare command prints the leaderboard and CV configuration.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "70",
             "--candidates", self._candidates, "--quiet"],
        )
        assert result.exit_code == 0, result.output
        assert "Comparison Results" in result.output
        assert "Cross-Validation Configuration" in result.output

    def test_compare_adds_baseline_by_default(self, tmp_path):
        """
        Compare adds the seasonal naive baseline row unless --no-baseline is
        passed.
        """
        csv_path = _write_csv(tmp_path, df_single)
        args = ["compare", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--initial-train-size", "70",
                "--candidates", self._candidates, "--format", "json", "--quiet"]

        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["baseline_name"] == "Baseline (seasonal naive)"
        assert [row["name"] for row in data["results"]] == [
            "rec", "dir", "Baseline (seasonal naive)"
        ]

        result = runner.invoke(app, [*args, "--no-baseline"])
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["baseline_name"] is None
        assert [row["name"] for row in data["results"]] == ["rec", "dir"]

    def test_compare_json_format(self, tmp_path):
        """
        Compare --format json outputs valid JSON with expected keys.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "70",
             "--candidates", self._candidates, "--no-baseline",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert "results" in data
        assert "cv_config" in data
        assert "ranking_metric" in data
        assert "candidates" in data
        assert "best_name" in data
        assert "failures" in data
        assert "explanation" in data
        assert len(data["results"]) == 2
        assert data["best_name"] in data["candidates"]

    def test_compare_candidates_do_not_say_the_sizing_plan_was_not_compared(
        self, tmp_path
    ):
        """
        Compare --candidates whose configurations make other decisions than
        the default plan of the profile, which the CLI builds only to size
        the strategy, runs without the warning of `compare()` that the plan
        of the strategy was not compared, and without that sentence in the
        explanation: the user never chose that plan. The Python API, given
        the `CVResult` of a plan of the user, still says it.
        """
        csv_path = _write_csv(tmp_path, df_single)
        candidates = '[["forest", {"estimator": "RandomForestRegressor"}]]'

        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            result = runner.invoke(app, [
                "compare", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--candidates", candidates, "--no-baseline",
                "--format", "json", "--quiet",
            ])

        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert list(data["candidates"]) == ["forest"]
        assert "was not compared" not in data["explanation"]
        assert data["cv_defaults_explanation"].startswith(
            "The strategy was created for the plan (ForecasterRecursive + Ridge)."
        )

    def test_compare_json_records_the_cv_options_passed(self, tmp_path):
        """
        Compare --format json lists in `cv_overridden_fields` the strategy
        options given on the command line and says the strategy was created
        for the plan of the candidate that makes its decisions; without
        options the list is empty.
        """
        csv_path = _write_csv(tmp_path, df_single)
        base = ["compare", csv_path, "--target", "sales", "--date-column", "date",
                "--steps", "5", "--candidates", self._candidates, "--no-baseline",
                "--format", "json", "--quiet"]

        with_options = runner.invoke(app, [*base, "--refit"])
        without_options = runner.invoke(app, base)

        assert with_options.exit_code == 0, with_options.output
        assert without_options.exit_code == 0, without_options.output
        data = json.loads(with_options.output)
        assert data["cv_overridden_fields"] == ["refit"]
        assert data["cv_fields_without_effect"] == []
        assert data["cv_defaults_explanation"] == (
            "The strategy was created for the plan of row 'rec' "
            "(ForecasterRecursive + Ridge). Initial training size by default: "
            "70% of the 100 observations (70), up to 2023-03-11. `refit` as "
            "requested."
        )
        default = json.loads(without_options.output)
        assert default["cv_overridden_fields"] == []
        assert default["cv_fields_without_effect"] == []

    def test_compare_output_code_writes_winning_script(self, tmp_path):
        """
        Compare --output-code writes the winning configuration's script.
        """
        csv_path = _write_csv(tmp_path, df_single)
        code_path = tmp_path / "best.py"
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "70",
             "--candidates", self._candidates,
             "--output-code", str(code_path), "--quiet"],
        )
        assert result.exit_code == 0, result.output
        assert code_path.exists()
        ast.parse(code_path.read_text())

    def test_compare_output_code_keeps_json_stdout_parseable(self, tmp_path):
        """
        Compare --output-code with --format json writes the confirmation
        message to stderr, so stdout is the JSON document alone and can be
        piped to another command.
        """
        csv_path = _write_csv(tmp_path, df_single)
        code_path = tmp_path / "best.py"
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "70",
             "--candidates", self._candidates,
             "--output-code", str(code_path), "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        assert payload["best_name"] in payload["candidates"]
        assert "Code written to" in result.stderr
        assert "Code written to" not in result.stdout

    def test_compare_missing_steps(self, tmp_path):
        """
        Compare without --steps shows an error.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date"],
        )
        assert result.exit_code == 1

    def test_compare_metric_override(self, tmp_path):
        """
        Compare --metric restricts the ranking to the requested metric.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["compare", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--initial-train-size", "70",
             "--candidates", self._candidates,
             "--metric", "mean_absolute_scaled_error",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["ranking_metric"] == "mean_absolute_scaled_error"


# ---------------------------------------------------------------------------
# Banner of pydantic-ai
# ---------------------------------------------------------------------------


class TestPydanticAiBanner:
    """Tests for the banner of pydantic-ai in the commands that call the LLM."""

    @staticmethod
    def _record_banner(monkeypatch, method):
        """
        Replace `ForecastingAssistant.<method>` with one that records the
        banner switch of pydantic-ai when the command calls it, and stops
        the command there.
        """
        import pydantic_ai

        monkeypatch.setattr(pydantic_ai, "BANNER_ENABLED", True)
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        monkeypatch.setenv("OPENAI_API_KEY", "key-marker")
        monkeypatch.setattr("skforecast_ai.cli.load_config", lambda: {})
        seen = []

        def record(self, *args, **kwargs):
            seen.append(pydantic_ai.BANNER_ENABLED)
            raise RuntimeError("stopped by the test")

        monkeypatch.setattr(ForecastingAssistant, method, record)
        return seen

    @pytest.mark.parametrize(
        "args, method, enabled",
        [
            (["ask", "What is skforecast?"], "ask", False),
            (["check-llm", "--test-call"], "check_llm", False),
            (["check-llm"], "check_llm", True),
        ],
        ids=["ask", "check-llm with a test call", "check-llm without a call"],
    )
    def test_banner_off_before_the_command_calls_the_llm(
        self, monkeypatch, args, method, enabled
    ):
        """
        `ask` and `check-llm --test-call` turn off the banner of pydantic-ai
        before they call the LLM; `check-llm` without a call leaves it as it
        was.
        """
        seen = self._record_banner(monkeypatch, method)

        result = runner.invoke(app, [*args, "--llm", "openai:gpt-5.5", "--quiet"])

        assert result.exit_code != 0
        assert seen == [enabled]

    @pytest.mark.parametrize(
        "prompt, enabled",
        [(["--prompt", "Weekly seasonality."], False), ([], True)],
        ids=["with a prompt", "without a prompt"],
    )
    def test_banner_off_when_refine_plan_has_a_prompt(
        self, tmp_path, monkeypatch, prompt, enabled
    ):
        """
        `refine-plan --prompt` turns off the banner of pydantic-ai before it
        refines the plan; without a prompt, which calls no LLM, the banner is
        left as it was.
        """
        csv_path = _write_csv(tmp_path, df_single)
        planned = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(planned.output)
        seen = self._record_banner(monkeypatch, "refine_plan")

        result = runner.invoke(
            app,
            ["refine-plan", "--from-plan", str(plan_file), *prompt,
             "--llm", "openai:gpt-5.5", "--quiet"],
        )

        assert result.exit_code != 0
        assert seen == [enabled]

    @pytest.mark.parametrize(
        "prompt, enabled",
        [(["--prompt", "Retrain every week."], False), ([], True)],
        ids=["with a prompt", "without a prompt"],
    )
    def test_banner_off_when_backtest_has_a_prompt(
        self, tmp_path, monkeypatch, prompt, enabled
    ):
        """
        `backtest --prompt` turns off the banner of pydantic-ai before it
        creates the cross-validation strategy; without a prompt, which calls
        no LLM, the banner is left as it was.
        """
        csv_path = _write_csv(tmp_path, df_single)
        seen = self._record_banner(monkeypatch, "create_cv")

        result = runner.invoke(
            app,
            ["backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", *prompt, "--llm", "openai:gpt-5.5", "--quiet"],
        )

        assert result.exit_code != 0
        assert seen == [enabled]


# ---------------------------------------------------------------------------
# Warnings go to stderr
# ---------------------------------------------------------------------------


class TestWarningsToStderr:
    """Tests for the warning handler that the CLI sends to stderr."""

    def test_backtest_json_stdout_parseable_when_skforecast_warning(self, tmp_path):
        """
        A skforecast warning (rich panel printed on stdout by skforecast's own
        handler) goes to stderr with its format, so the JSON document on
        stdout stays parseable.
        """
        csv_path = _write_csv(tmp_path, df_single)
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.showwarning = rich_warning_handler
            result = runner.invoke(
                app,
                ["backtest", csv_path, "--target", "sales", "--date-column", "date",
                 "--steps", "1", "--initial-train-size", "40", "--fixed-train-size",
                 "--format", "json", "--quiet"],
            )
            handler_after = warnings.showwarning
        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        assert "metrics" in payload
        assert "IgnoredArgumentWarning" in result.stderr
        assert "IgnoredArgumentWarning" not in result.stdout
        assert handler_after is rich_warning_handler

    def test_backtest_json_stdout_parseable_in_a_new_interpreter(self, tmp_path):
        """
        In a new interpreter, where skforecast is first imported when the
        command runs (after the CLI installed its handler), a skforecast
        warning still goes to stderr and the JSON document on stdout stays
        parseable.
        """
        csv_path = _write_csv(tmp_path, df_single)
        proc = subprocess.run(
            [sys.executable, "-W", "always", "-m", "skforecast_ai.cli",
             "backtest", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "1", "--initial-train-size", "40", "--fixed-train-size",
             "--format", "json", "--quiet"],
            capture_output=True, text=True, timeout=300, cwd=tmp_path,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        payload = json.loads(proc.stdout)
        assert "metrics" in payload
        assert "IgnoredArgumentWarning" in proc.stderr
        assert "IgnoredArgumentWarning" not in proc.stdout

    def test_showwarning_to_stderr_keeps_explicit_file(self, capsys):
        """
        A warning shown on an explicit file is written there, not to stderr.
        """
        def file_handler(message, category, filename, lineno, file=None, line=None):
            print(f"shown: {message}", file=file)

        buffer = io.StringIO()
        handler = _showwarning_to_stderr(file_handler)
        handler(UserWarning("to the file"), UserWarning, "f.py", 1, file=buffer)
        captured = capsys.readouterr()
        assert "to the file" in buffer.getvalue()
        assert captured.out == ""
        assert captured.err == ""

    def test_showwarning_to_stderr_sends_stdout_to_stderr(self, capsys):
        """
        A handler that prints on stdout writes to stderr once wrapped.
        """
        def printing_handler(message, category, filename, lineno, file=None, line=None):
            print(f"shown: {message}")

        handler = _showwarning_to_stderr(printing_handler)
        handler(UserWarning("panel"), UserWarning, "f.py", 1)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == "shown: panel\n"

    def test_main_keeps_handler_when_already_wrapped(self):
        """
        A handler already wrapped (a command invoked from another one) is
        neither wrapped again nor replaced when the command ends.
        """
        wrapped = _showwarning_to_stderr(rich_warning_handler)
        with warnings.catch_warnings():
            warnings.showwarning = wrapped
            result = runner.invoke(app, ["config", "path"])
            assert warnings.showwarning is wrapped
        assert result.exit_code == 0, result.output

    def test_main_leaves_handler_for_mcp(self, monkeypatch):
        """
        The `mcp` command keeps the handler it finds: the server records
        warnings itself in a worker thread.
        """
        seen = {}

        def fake_run_server(**kwargs):
            seen["handler"] = warnings.showwarning

        monkeypatch.setattr("skforecast_ai.mcp.server.run_server", fake_run_server)
        with warnings.catch_warnings():
            warnings.showwarning = rich_warning_handler
            result = runner.invoke(app, ["mcp", "--allow-dir", "/tmp"])
        assert result.exit_code == 0, result.output
        assert seen["handler"] is rich_warning_handler


# ---------------------------------------------------------------------------
# Error contract
# ---------------------------------------------------------------------------


def _write_plan_bundle(tmp_path, csv_path, steps=5):
    """Write the JSON bundle of `plan` for df_single and return its path."""
    result = runner.invoke(
        app,
        ["plan", csv_path, "--target", "sales", "--date-column", "date",
         "--steps", str(steps), "--format", "json", "--quiet"],
    )
    assert result.exit_code == 0, result.output
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(result.stdout)
    return str(plan_file)


class TestErrorContract:
    """Tests for how the CLI reports errors."""

    def test_error_on_stderr_with_brackets_kept(self, tmp_path):
        """
        An error goes to stderr, with text in brackets kept: rich markup
        used to eat `[lower, upper]`.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--interval", "0.9,0.1", "--quiet"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert "Error: `interval` must be `[lower, upper]` with 0 < lower" in result.stderr

    def test_error_json_object_on_stderr_when_format_json(self, tmp_path):
        """
        With --format json an error is a JSON object `{"error": {...}}` with
        the fields of `ErrorInfo`, on stderr; stdout stays empty.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "missing", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        payload = json.loads(result.stderr)
        assert list(payload) == ["error"]
        assert set(payload["error"]) == {"code", "message", "field", "hint"}
        assert payload["error"]["code"] == "invalid_argument"
        assert payload["error"]["field"] == "target"

    def test_error_json_when_required_option_missing(self, tmp_path):
        """
        A missing required option is reported like any other error: code 1
        and, with --format json, the JSON object naming the option.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        assert json.loads(result.stderr) == {
            "error": {
                "code": "invalid_argument",
                "message": "--steps is required.",
                "field": "steps",
                "hint": None,
            }
        }

    def test_error_json_when_no_llm(self, monkeypatch):
        """
        Without an LLM, the JSON error carries the CLI message that says how
        to configure one.
        """
        monkeypatch.delenv("SKFORECAST_AI_LLM", raising=False)
        monkeypatch.setattr("skforecast_ai.cli.get_config_value", lambda key: None)
        result = runner.invoke(app, ["ask", "Why?", "--format", "json"])
        assert result.exit_code == 1
        payload = json.loads(result.stderr)["error"]
        assert payload["code"] == "llm_required"
        assert payload["message"] == (
            "No LLM configured. Set the SKFORECAST_AI_LLM environment variable "
            "or use the --llm flag."
        )

    def test_error_json_when_bundle_does_not_validate(self, tmp_path):
        """
        A bundle that does not validate is `invalid_argument` with the tip of
        the text output as `hint`.
        """
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(json.dumps({"profile": {}, "plan": {}}))
        result = runner.invoke(
            app, ["forecast-code", "--from-plan", str(plan_file), "--format", "json"]
        )
        assert result.exit_code == 1
        payload = json.loads(result.stderr)["error"]
        assert payload["code"] == "invalid_argument"
        assert payload["hint"] == (
            "Use --format json with the source command to produce valid input."
        )

    def test_error_json_when_csv_is_empty(self, tmp_path):
        """
        `profile` of an empty CSV with --format json reports the code
        'data_unreadable', the field 'data' and the hint on stderr.
        """
        csv_path = tmp_path / "empty.csv"
        csv_path.write_bytes(b"")
        result = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "sales", "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert json.loads(result.stderr) == {
            "error": {
                "code": "data_unreadable",
                "message": (
                    f"The CSV file '{csv_path}' could not be read: No columns "
                    f"to parse from file"
                ),
                "field": "data",
                "hint": (
                    "Pass a text file in UTF-8 separated by ',', ';' or tabulators, "
                    "with a header row and the same number of fields in every row."
                ),
            }
        }

    def test_error_text_shows_tip_when_csv_is_empty(self, tmp_path):
        """
        In text mode the hint of the error is shown after "Tip: " on stderr.
        """
        csv_path = tmp_path / "empty.csv"
        csv_path.write_bytes(b"")
        result = runner.invoke(
            app, ["profile", str(csv_path), "--target", "sales", "--quiet"]
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert (
            "Tip: Pass a text file in UTF-8 separated by ',', ';' or tabulators, "
            "with a header row and the same number of fields in every row."
        ) in " ".join(result.stderr.split())

    def test_report_error_execution_tip(self, capsys):
        """
        A failed script points to the `*-code` commands: `--output-code` is
        only written when the command succeeds.
        """
        error = ForecastExecutionError(
            original_error      = ValueError("boom"),
            generated_code      = "x = 1",
            execution_traceback = "Traceback",
        )
        _report_error(error, json_errors=False)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "Execution Error:" in captured.err
        assert (
            "Tip: Run forecast-code or backtest-code with the same options to "
            "get the script that failed."
        ) in " ".join(captured.err.split())

        _report_error(error, json_errors=True)
        payload = json.loads(capsys.readouterr().err)["error"]
        assert payload["code"] == "execution_failed"
        assert payload["hint"].startswith("Run forecast-code or backtest-code")

    @pytest.mark.parametrize(
        "command, value",
        [("forecast", "code"), ("forecast-code", "table"), ("ask", "code"),
         ("plan", "xml")],
    )
    def test_format_invalid_value_exit_2(self, command, value):
        """
        `--format` only accepts the values of the command: any other is a
        usage error (exit code 2) instead of the default output.
        """
        result = runner.invoke(app, [command, "data.csv", "--format", value])
        assert result.exit_code == 2
        assert "Invalid value for '--format'" in result.output

    @pytest.mark.parametrize(
        "command", ["forecast", "forecast-code", "backtest", "backtest-code"],
    )
    def test_steps_different_from_plan_raises(self, tmp_path, command):
        """
        `--steps` with `--from-plan` must match the steps of the plan, as in
        Python: it was ignored and the plan's horizon used.
        """
        csv_path = _write_csv(tmp_path, df_single)
        plan_file = _write_plan_bundle(tmp_path, csv_path, steps=5)
        result = runner.invoke(
            app,
            [command, csv_path, "--from-plan", plan_file, "--steps", "3",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        assert json.loads(result.stderr) == {
            "error": {
                "code": "invalid_argument",
                "message": (
                    "--steps (3) does not match the steps of the plan in "
                    "--from-plan (5). Omit --steps to use the plan's horizon, "
                    "or change it with `refine-plan --steps`."
                ),
                "field": "steps",
                "hint": None,
            }
        }

    @pytest.mark.parametrize("command", ["forecast", "backtest"])
    def test_data_of_another_structure_than_plan_raises(self, tmp_path, command):
        """
        Data passed with `--from-plan` whose structure differs from the
        profile of the bundle (an exogenous column is missing) exit with
        code 1 and say how they differ.
        """
        csv_path = _write_csv(tmp_path, df_single)
        plan_file = _write_plan_bundle(tmp_path, csv_path, steps=5)
        new_csv = _write_csv(
            tmp_path, df_single.drop(columns="promo"), name="new.csv"
        )
        result = runner.invoke(
            app,
            [command, new_csv, "--from-plan", plan_file, "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 1
        assert json.loads(result.stderr) == {
            "error": {
                "code": "invalid_argument",
                "message": (
                    "The data do not have the structure of the profile passed "
                    "(exog_columns: ['promo'] != []): profile these data and "
                    "build the plan from that profile."
                ),
                "field": "profile",
                "hint": (
                    "Profile these data again and build the plan from that "
                    "profile."
                ),
            }
        }

    def test_steps_different_from_plan_raises_ask(self, tmp_path):
        """
        `ask --from-plan` rejects a different `--steps` before calling the LLM.
        """
        csv_path = _write_csv(tmp_path, df_single)
        plan_file = _write_plan_bundle(tmp_path, csv_path, steps=5)
        result = runner.invoke(
            app,
            ["ask", "Why?", "--from-plan", plan_file, "--steps", "3",
             "--llm", "test", "--format", "json"],
        )
        assert result.exit_code == 1
        assert json.loads(result.stderr)["error"]["field"] == "steps"

    def test_steps_equal_to_plan_runs(self, tmp_path):
        """
        `--steps` equal to the steps of the plan is accepted.
        """
        csv_path = _write_csv(tmp_path, df_single)
        plan_file = _write_plan_bundle(tmp_path, csv_path, steps=5)
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--from-plan", plan_file, "--steps", "5",
             "--quiet"],
        )
        assert result.exit_code == 0, result.output

    @pytest.mark.parametrize(
        "bundle, missing",
        [({"plan": {}}, "'profile'"), ([1], "'profile' or 'plan'")],
        ids=["no_profile", "not_an_object"],
    )
    def test_error_json_when_bundle_has_no_profile(self, tmp_path, bundle, missing):
        """
        A `--from-plan` input without a profile or a plan, or that is not a
        JSON object, is an invalid argument naming what is missing, not an
        internal `KeyError` or `TypeError`.
        """
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(json.dumps(bundle))
        result = runner.invoke(
            app, ["forecast-code", "--from-plan", str(plan_file), "--format", "json"]
        )
        assert result.exit_code == 1
        assert json.loads(result.stderr) == {
            "error": {
                "code": "invalid_argument",
                "message": (
                    f"The --from-plan input has no {missing}: pass the file "
                    f"written by `plan` or `refine-plan` with --format json."
                ),
                "field": "from_plan",
                "hint": None,
            }
        }

    def test_error_json_when_option_value_rejected(self, tmp_path):
        """
        A value that an option parser rejects keeps exit code 2 and, with
        --format json, is the JSON object too; without it, the usage error
        of the parser.
        """
        csv_path = _write_csv(tmp_path, df_single)
        args = ["forecast-code", csv_path, "--target", "sales", "--steps", "3",
                "--interval", "0.1"]
        result = runner.invoke(app, [*args, "--format", "json"])
        assert result.exit_code == 2
        assert json.loads(result.stderr) == {
            "error": {
                "code": "invalid_argument",
                "message": "Interval must be two comma-separated quantiles, e.g. '0.1,0.9'.",
                "field": None,
                "hint": None,
            }
        }

        result = runner.invoke(app, args)
        assert result.exit_code == 2
        assert "Invalid value" in result.stderr


# ---------------------------------------------------------------------------
# Decisions added in 0.4.0: --metric, --use-exog, --differentiation,
# --calendar-features, --target-transformer, --dropna-from-series
# ---------------------------------------------------------------------------


class TestDecisionOptions:
    """Tests for the options of the overrides added in 0.4.0."""

    def test_parse_decisions_reads_each_option(self):
        """
        Each option given becomes a keyword argument of plan(): 'auto' is
        None, 'none' an empty calendar list, comma-separated metrics a list
        and 'true'/'false' bools.
        """
        assert _parse_decisions() == {}
        assert _parse_decisions(
            metric="mean_squared_error,mean_absolute_error",
            use_exog="False",
            differentiation="1",
            calendar_features="month, day_of_week",
            target_transformer="none",
            dropna_from_series="true",
        ) == {
            "metric": ["mean_squared_error", "mean_absolute_error"],
            "use_exog": False,
            "differentiation": 1,
            "calendar_features": ["month", "day_of_week"],
            "target_transformer": "none",
            "dropna_from_series": True,
        }
        assert _parse_decisions(
            metric="auto", use_exog="auto", differentiation="auto",
            calendar_features="auto", target_transformer="auto",
            dropna_from_series="auto",
        ) == dict.fromkeys(
            ["metric", "use_exog", "differentiation", "calendar_features",
             "target_transformer", "dropna_from_series"]
        )
        assert _parse_decisions(metric="mean_squared_error") == {
            "metric": "mean_squared_error"
        }
        assert _parse_decisions(calendar_features="none") == {"calendar_features": []}

    @pytest.mark.parametrize(
        "option, value, message",
        [
            ("--use-exog", "yes", "--use-exog takes 'true', 'false' or 'auto'"),
            (
                "--dropna-from-series", "1",
                "--dropna-from-series takes 'true', 'false' or 'auto'",
            ),
            ("--differentiation", "one", "--differentiation takes an integer"),
        ],
    )
    def test_plan_exit_code_2_when_decision_option_invalid(
        self, tmp_path, option, value, message
    ):
        """
        A value the option cannot read exits with the usage error of click,
        which names the values it takes.
        """
        csv_path = _write_csv(tmp_path, df_single)
        result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", option, value, "--quiet"],
        )

        assert result.exit_code == 2
        assert message in " ".join(result.output.split())

    def test_plan_and_refine_plan_with_decision_options(self, tmp_path):
        """
        plan applies the options, as plan() does, and refine-plan keeps them
        when omitted and resets one with 'auto'.
        """
        csv_path = _write_csv(tmp_path, df_single)
        planned = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--estimator", "Ridge",
             "--metric", "mean_squared_error", "--use-exog", "false",
             "--differentiation", "1", "--calendar-features", "none",
             "--target-transformer", "none", "--dropna-from-series", "true",
             "--format", "json", "--quiet"],
        )
        assert planned.exit_code == 0, planned.output
        plan = json.loads(planned.output)["plan"]
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(planned.output)
        refined = runner.invoke(
            app,
            ["refine-plan", "--from-plan", str(plan_file), "--steps", "6",
             "--use-exog", "auto", "--format", "json", "--quiet"],
        )
        assert refined.exit_code == 0, refined.output
        refined_plan = json.loads(refined.output)["plan"]

        kwargs = plan["forecaster_kwargs"]
        assert kwargs["differentiation"] == 1
        assert kwargs["calendar_features"] is None
        assert kwargs["dropna_from_series"] is True
        assert "transformer_y" not in kwargs
        assert "transformer_exog" not in kwargs
        assert plan["metrics_to_compute"] == ["mean_squared_error"]
        assert plan["use_exog"] is False
        assert plan["overridden_fields"] == [
            "estimator", "metric", "use_exog", "differentiation",
            "calendar_features", "target_transformer", "dropna_from_series",
        ]
        assert refined_plan["use_exog"] is True
        assert refined_plan["forecaster_kwargs"]["differentiation"] == 1
        assert "use_exog" not in refined_plan["overridden_fields"]

    def test_forecast_and_backtest_with_lags_and_decision_options(self, tmp_path):
        """
        forecast and backtest take --lags, --window-features and the new
        options, and run the plan they describe: forecast without --exog
        when --use-exog false.
        """
        csv_path = _write_csv(tmp_path, df_single)
        common = [csv_path, "--target", "sales", "--date-column", "date",
                  "--steps", "5", "--lags", "1,2,3", "--use-exog", "false",
                  "--metric", "mean_squared_error", "--format", "json", "--quiet"]

        forecast = runner.invoke(app, ["forecast", *common])
        backtest = runner.invoke(
            app, ["backtest", *common, "--initial-train-size", "60"]
        )

        assert forecast.exit_code == 0, forecast.output
        assert backtest.exit_code == 0, backtest.output
        forecast_plan = json.loads(forecast.output)["plan"]
        backtest_result = json.loads(backtest.output)
        assert forecast_plan["forecaster_kwargs"]["lags"] == [1, 2, 3]
        assert forecast_plan["use_exog"] is False
        assert backtest_result["plan"]["metrics_to_compute"] == ["mean_squared_error"]

    def test_forecast_code_and_backtest_code_from_plan_with_decision_options(
        self, tmp_path
    ):
        """
        With --from-plan, the options are applied on top of the saved plan
        through refine_plan, as the other overrides are. The backtesting
        script writes the order in the forecaster only, not in the strategy
        (skforecast 0.27 takes it from the window of the forecaster).
        """
        csv_path = _write_csv(tmp_path, df_single)
        planned = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--format", "json", "--quiet"],
        )
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(planned.output)

        code = runner.invoke(
            app,
            ["forecast-code", "--from-plan", str(plan_file),
             "--differentiation", "1", "--quiet"],
        )
        backtest_code = runner.invoke(
            app,
            ["backtest-code", "--from-plan", str(plan_file),
             "--differentiation", "1", "--quiet"],
        )

        assert code.exit_code == 0, code.output
        assert backtest_code.exit_code == 0, backtest_code.output
        assert re.search(r"differentiation\s+=\s+1,", code.output)
        assert len(re.findall(r"differentiation\s+=\s+1,", backtest_code.output)) == 1
        assert "differentiation" not in backtest_code.output.split(
            "cv = TimeSeriesFold("
        )[1]


    def test_forecast_and_backtest_from_plan_apply_decision_options(self, tmp_path):
        """
        forecast and backtest with --from-plan apply the options on top of
        the saved plan, and 'auto' resets a choice of the saved plan.
        """
        csv_path = _write_csv(tmp_path, df_single)
        planned = runner.invoke(
            app,
            ["plan", csv_path, "--target", "sales", "--date-column", "date",
             "--steps", "5", "--lags", "1,2,3", "--differentiation", "1",
             "--format", "json", "--quiet"],
        )
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(planned.output)

        forecast = runner.invoke(
            app,
            ["forecast", csv_path, "--from-plan", str(plan_file),
             "--use-exog", "false", "--differentiation", "auto",
             "--format", "json", "--quiet"],
        )
        backtest = runner.invoke(
            app,
            ["backtest", csv_path, "--from-plan", str(plan_file),
             "--lags", "auto", "--metric", "mean_squared_error",
             "--initial-train-size", "60", "--format", "json", "--quiet"],
        )

        assert forecast.exit_code == 0, forecast.output
        assert backtest.exit_code == 0, backtest.output
        forecast_plan = json.loads(forecast.output)["plan"]
        backtest_plan = json.loads(backtest.output)["plan"]
        assert forecast_plan["use_exog"] is False
        assert "differentiation" not in forecast_plan["forecaster_kwargs"]
        assert forecast_plan["forecaster_kwargs"]["lags"] == [1, 2, 3]
        assert backtest_plan["forecaster_kwargs"]["lags"] != [1, 2, 3]
        assert backtest_plan["forecaster_kwargs"]["differentiation"] == 1
        assert backtest_plan["metrics_to_compute"] == ["mean_squared_error"]


# ---------------------------------------------------------------------------
# --exog-columns (profile and plan)
# ---------------------------------------------------------------------------


class TestExogColumnsOption:
    """Tests for the `--exog-columns` option of `profile` and `plan`."""

    def test_parse_exog_columns_output(self):
        """
        'auto' (or the option left out) is None, 'none' an empty list and
        comma-separated names a list.
        """
        assert _parse_exog_columns(None) is None
        assert _parse_exog_columns(" Auto ") is None
        assert _parse_exog_columns("NONE") == []
        assert _parse_exog_columns("promo, weekday") == ["promo", "weekday"]

    @pytest.mark.parametrize(
        "command", [["profile"], ["plan", "--steps", "5"]], ids=["profile", "plan"]
    )
    def test_profile_and_plan_output_when_exog_columns(self, tmp_path, command):
        """
        profile and plan pass --exog-columns to profile(): the profile keeps
        the columns named and lists the others in `unused_columns`.
        """
        csv_path = _write_csv(tmp_path, df_categorical_exog)
        result = runner.invoke(
            app,
            [*command[:1], csv_path, *command[1:], "--target", "sales",
             "--date-column", "date", "--exog-columns", "promo",
             "--format", "json", "--quiet"],
        )

        assert result.exit_code == 0, result.output
        output = json.loads(result.output)
        data_profile = (output.get("profile") or output)["data_profile"]
        assert data_profile["exog_columns"] == ["promo"]
        assert data_profile["unused_columns"] == ["weekday"]

    def test_profile_exit_code_1_when_exog_columns_not_in_data(self, tmp_path):
        """
        A column of --exog-columns that is not in the data is reported with
        the message of profile().
        """
        csv_path = _write_csv(tmp_path, df_categorical_exog)
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "sales", "--date-column", "date",
             "--exog-columns", "price", "--quiet"],
        )

        assert result.exit_code == 1
        assert "`exog_columns` names columns that are not in the data: " in (
            " ".join(result.output.split())
        )

    def test_plan_exit_code_1_when_exog_columns_with_from_profile(self, tmp_path):
        """
        --exog-columns with --from-profile is an error: the profile loaded
        already chose its columns.
        """
        csv_path = _write_csv(tmp_path, df_categorical_exog)
        profiled = runner.invoke(
            app,
            ["profile", csv_path, "--target", "sales", "--date-column", "date",
             "--format", "json", "--quiet"],
        )
        profile_file = tmp_path / "profile.json"
        profile_file.write_text(profiled.output)

        result = runner.invoke(
            app,
            ["plan", "--from-profile", str(profile_file), "--steps", "5",
             "--exog-columns", "promo", "--quiet"],
        )

        assert result.exit_code == 1
        assert (
            "--exog-columns applies when the data is profiled, not with "
            "--from-profile: run `skforecast-ai profile` with --exog-columns "
            "instead."
        ) in " ".join(result.output.split())


# ---------------------------------------------------------------------------
# CSV dialects (--sep and --decimal)
# ---------------------------------------------------------------------------


class TestParseSep:
    """Tests for the `_parse_sep` CLI helper."""

    @pytest.mark.parametrize(
        "value, expected",
        [
            (None, None),
            (",", ","),
            (";", ";"),
            ("tab", "\t"),
            ("TAB", "\t"),
            ("\\t", "\t"),
            ("|", "|"),
        ],
    )
    def test_parse_sep_output(self, value, expected):
        """
        A tabulator is written as `tab` or as the two characters of its
        escape; any other value is returned as is, for the library to check.
        """
        assert _parse_sep(value) == expected


class TestCsvDialects:
    """Tests of the CSV dialects in the `profile` and `forecast` commands."""

    @pytest.mark.parametrize(
        "extra",
        [[], ["--sep", ";", "--decimal", ","], ["--sep", ";"], ["--decimal", ","]],
        ids=["detected", "both given", "sep given", "decimal given"],
    )
    def test_profile_on_semicolon_file(self, tmp_path, extra):
        """
        `profile` on a ';' file with a decimal comma works with and without
        `--sep` and `--decimal`, and the JSON records the dialect.
        """
        csv_path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--format", "json", "--quiet",
             *extra],
        )
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["csv_sep"] == ";"
        assert data_profile["csv_decimal"] == ","
        assert data_profile["data_path"] == csv_path

    @pytest.mark.parametrize("sep", ["tab", "\\t"])
    def test_profile_sep_tab(self, tmp_path, sep):
        """
        `--sep tab` (and the two characters backslash t) reads a file
        separated by tabulators.
        """
        csv_path = write_dialect(tmp_path, df_dialect, "tab_dot")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--sep", sep, "--format",
             "json", "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["csv_sep"] == "\t"
        assert data_profile["csv_decimal"] == "."

    def test_profile_on_comma_file_records_the_default_dialect(self, tmp_path):
        """
        `profile` on a comma file records ',' and '.'.
        """
        csv_path = tmp_path / "us.csv"
        df_dialect.to_csv(csv_path, index=False)
        result = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "y", "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["csv_sep"] == ","
        assert data_profile["csv_decimal"] == "."

    def test_profile_error_json_when_separator_is_ambiguous(self, tmp_path):
        """
        A file whose separator cannot be told exits with code 1 and, with
        --format json, reports the code 'data_unreadable', the field 'data'
        and the hint that names `--sep` on stderr.
        """
        csv_path = tmp_path / "ambiguous.csv"
        df_dialect.rename(columns={"y": "y,x"}).to_csv(
            csv_path, sep=";", decimal=",", index=False
        )
        result = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "y,x", "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert json.loads(result.stderr) == {
            "error": {
                "code": "data_unreadable",
                "message": (
                    f"The separator of the CSV file '{csv_path}' cannot be "
                    f"told: its header reads with ',' (2 columns) and ';' "
                    f"(2 columns)."
                ),
                "field": "data",
                "hint": (
                    "Profile the file saying how it is written, with `sep` "
                    "(',', ';' or a tabulator) and `decimal` ('.' or ',') in "
                    "`profile()`, `--sep` and `--decimal` in the `profile` "
                    "command, or `sep` and `decimal` in the `profile` tool of "
                    "the MCP server, and use that profile."
                ),
            }
        }

    def test_profile_with_sep_reads_the_ambiguous_file(self, tmp_path):
        """
        Giving `--sep ';'` reads a file whose separator cannot be told (its
        header reads with ',' in 2 columns and with ';' in 3, as every row).
        """
        csv_path = tmp_path / "ambiguous.csv"
        csv_path.write_text(
            "date;y;a,b\n"
            + "".join(f"2023-01-{day:02d};{day},5;{day}\n" for day in range(1, 29))
        )
        failed = runner.invoke(
            app, ["profile", str(csv_path), "--target", "y", "--quiet"]
        )
        result = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "y", "--sep", ";",
             "--format", "json", "--quiet"],
        )
        assert failed.exit_code == 1
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["csv_sep"] == ";"
        assert data_profile["csv_decimal"] == ","

    def test_profile_error_when_sep_is_not_valid(self, tmp_path):
        """
        An invalid `--sep` exits with code 1 and the field 'sep'.
        """
        csv_path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--sep", "|", "--format",
             "json", "--quiet"],
        )
        assert result.exit_code == 1
        error = json.loads(result.stderr)["error"]
        assert error["field"] == "sep"
        assert error["message"] == (
            "`sep` must be ',', ';' or a tabulator ('\\t'), got '|'."
        )

    def test_forecast_output_code_on_semicolon_file(self, tmp_path):
        """
        `forecast --output-code` on a ';' file with a decimal comma writes a
        script that reads it with `sep=';'` and `decimal=','`.
        """
        csv_path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
        code_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "y", "--steps", "5",
             "--test-size", "5", "--output-code", str(code_path), "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        code = code_path.read_text()
        assert f"data = pd.read_csv({csv_path!r}, sep=';', decimal=',')\n" in code
        ast.parse(code)

    def test_profile_error_json_and_thousands_when_thousands_are_ambiguous(
        self, tmp_path
    ):
        """
        A file whose numbers with a '.' all read as thousands and as three
        decimals exits with code 1, the code 'data_unreadable' and the hint
        that names `--thousands`; giving `--thousands .` reads them as
        thousands and records it in the JSON.
        """
        csv_path = tmp_path / "thousands.csv"
        csv_path.write_text(
            "date;y\n"
            + "".join(f"2023-01-{day:02d};{day}.{day:03d}\n" for day in range(1, 29))
        )
        failed = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "y", "--format", "json",
             "--quiet"],
        )
        result = runner.invoke(
            app,
            ["profile", str(csv_path), "--target", "y", "--thousands", ".",
             "--format", "json", "--quiet"],
        )
        assert failed.exit_code == 1
        error = json.loads(failed.stderr)["error"]
        assert error["code"] == "data_unreadable"
        assert "`--thousands` or `--decimal` in the `profile` command" in error["hint"]
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["csv_decimal"] == ","
        assert data_profile["csv_thousands"] == "."
        assert data_profile["target_stats"]["y"]["max"] == 28028.0

    def test_profile_error_when_thousands_is_not_valid(self, tmp_path):
        """
        An invalid `--thousands` exits with code 1 and the field 'thousands'.
        """
        csv_path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--thousands", ",",
             "--format", "json", "--quiet"],
        )
        assert result.exit_code == 1
        error = json.loads(result.stderr)["error"]
        assert error["field"] == "thousands"
        assert error["message"] == "`thousands` must be '.', got ','."

    def test_forecast_output_code_on_file_with_thousands(self, tmp_path):
        """
        `forecast --output-code` on a ';' file with '.' between thousands
        writes a script that reads it with `thousands='.'`.
        """
        csv_path = write_thousands(tmp_path, df_dialect_thousands)
        code_path = tmp_path / "script.py"
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "y", "--steps", "3",
             "--output-code", str(code_path), "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        code = code_path.read_text()
        assert (
            f"data = pd.read_csv({csv_path!r}, sep=';', decimal=',', "
            f"thousands='.', dtype={{'date': str}})\n" in code
        )
        ast.parse(code)


class TestDayFirstDates:
    """Tests of the dates written day first in the CLI."""

    @pytest.mark.parametrize(
        "flag, date_format, frequency",
        [
            ("--dayfirst", "%d/%m/%Y", "MS"),
            ("--monthfirst", "%m/%d/%Y", None),
        ],
        ids=["dayfirst", "monthfirst"],
    )
    def test_profile_with_dayfirst_reads_the_ambiguous_dates(
        self, tmp_path, flag, date_format, frequency
    ):
        """
        `profile --dayfirst` reads the first of every month as the months of
        the year (frequency 'MS') and `--monthfirst` as the days of January
        (no frequency), and the JSON records the format of the dates.
        """
        csv_path = _write_csv(tmp_path, df_dialect_monthly, name="monthly.csv")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", flag, "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["date_format"] == date_format
        assert data_profile["frequency"] == frequency
        assert data_profile["start_date"] == "2018-01-01"

    def test_profile_error_json_when_dates_read_in_both_orders(self, tmp_path):
        """
        Dates that read both day first and month first, regular in both
        orders (three months: monthly day first, daily month first), exit
        with code 1 and, with --format json, report the code
        'data_unreadable', the field 'data' and the hint that names
        `--dayfirst` and `--monthfirst` on stderr, instead of guessing the
        order.
        """
        csv_path = _write_csv(
            tmp_path, df_dialect_monthly.head(3), name="monthly.csv"
        )
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 1
        assert result.stdout == ""
        assert json.loads(result.stderr) == {
            "error": {
                "code": "data_unreadable",
                "message": (
                    "The dates of column 'date' read both day first and month "
                    "first: no day is after the 12th, so '01/02/2018' may be "
                    "'2018-02-01' or '2018-01-02', and both readings have a "
                    "regular frequency ('MS' day first and 'D' month first), "
                    "so the order is not guessed. Profile the file saying "
                    "which it is, with `dayfirst`."
                ),
                "field": "data",
                "hint": (
                    "Profile the file saying the order of its dates, with "
                    "`dayfirst` (True when they are written day first, as "
                    "'31/01/2024', False when month first, as '01/31/2024') "
                    "in `profile()`, `--dayfirst` or `--monthfirst` in the "
                    "`profile` command, or `dayfirst` (true or false) in the "
                    "`profile` tool of the MCP server, and use that profile. "
                    "The dates do not tell it: ask whoever wrote the file if "
                    "it is not known."
                ),
            }
        }

    @pytest.mark.parametrize(
        "written, read, flag",
        [("%m/%d/%Y", "month", "--dayfirst"), ("%d/%m/%Y", "day", "--monthfirst")],
        ids=["us monthly", "spanish monthly"],
    )
    def test_profile_reads_monthly_dates_in_the_only_regular_order(
        self, tmp_path, written, read, flag
    ):
        """
        `profile` of four years of monthly dates that read both ways reads
        them in the only order in which they are regular: month first for a
        US file, day first for a Spanish one, both monthly from January
        2018. The JSON records the format, and the warnings start with the
        note that names the flag for the other order.
        """
        data = df_dialect_monthly.assign(
            date=pd.date_range("2018-01-01", periods=48, freq="MS").strftime(
                written
            )
        )
        csv_path = _write_csv(tmp_path, data, name="monthly.csv")
        result = runner.invoke(
            app,
            ["profile", csv_path, "--target", "y", "--format", "json",
             "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data_profile = json.loads(result.stdout)["data_profile"]
        assert data_profile["date_format"] == written
        assert data_profile["frequency"] == "MS"
        assert data_profile["start_date"] == "2018-01-01"
        note = data_profile["warnings"][0]
        assert note.startswith(
            f"The dates of column 'date' read both day first and month first "
            f"(no day is after the 12th): they were read {read} first, the "
            f"only order in which they have a regular frequency ('MS')"
        )
        assert f"`{flag}` in the `profile` command" in note

    def test_profile_table_shows_the_date_format(self, tmp_path):
        """
        The table of `profile` shows the format of the dates when it is
        recorded.
        """
        csv_path = _write_csv(tmp_path, df_day_first)
        result = runner.invoke(
            app, ["profile", csv_path, "--target", "y", "--quiet"]
        )
        assert result.exit_code == 0, result.stderr
        assert "Date format" in result.stdout
        assert "'%d/%m/%Y'" in result.stdout

    def test_forecast_exog_reads_the_exog_dates_as_the_data(self, tmp_path):
        """
        `forecast --exog` on day-first daily data reads an exog file whose
        seven days read both ways ('01/02/2021' to '07/02/2021') with the
        format of the data: the predictions are those of 1 to 7 February
        2021, and the script reads both files' dates day first.
        """
        csv_path = _write_csv(tmp_path, df_day_first)
        exog_path = _write_csv(tmp_path, df_day_first_exog, name="exog.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "y", "--steps", "7",
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data = json.loads(result.stdout)
        assert [row["index"] for row in data["predictions"]] == [
            "2021-02-01T00:00:00", "2021-02-02T00:00:00", "2021-02-03T00:00:00",
            "2021-02-04T00:00:00", "2021-02-05T00:00:00", "2021-02-06T00:00:00",
            "2021-02-07T00:00:00",
        ]
        np.testing.assert_array_almost_equal(
            [row["pred"] for row in data["predictions"]],
            [17.757746408435324, 17.997458443344815, 18.007362026504243,
             17.80723891613638, 17.430903079968857, 16.9653885887927,
             16.427784848251246],
        )
        assert data["profile"]["data_profile"]["date_format"] == "%d/%m/%Y"
        assert data["code"].count("format='%d/%m/%Y'") == 2

    def test_forecast_exog_from_plan_reads_the_exog_dates_as_the_data(
        self, tmp_path
    ):
        """
        `forecast --from-plan --exog` reads the exog file with the format of
        the dates recorded in the profile of the plan, so it predicts the
        same days as the direct path.
        """
        csv_path = _write_csv(tmp_path, df_day_first)
        exog_path = _write_csv(tmp_path, df_day_first_exog, name="exog.csv")
        plan_result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "y", "--steps", "7", "--format",
             "json", "--quiet"],
        )
        assert plan_result.exit_code == 0, plan_result.stderr
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(plan_result.stdout)

        result = runner.invoke(
            app,
            ["forecast", csv_path, "--from-plan", str(plan_file),
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        data = json.loads(result.stdout)
        assert json.loads(plan_result.stdout)["profile"]["data_profile"][
            "date_format"
        ] == "%d/%m/%Y"
        assert [row["index"] for row in data["predictions"]] == [
            "2021-02-01T00:00:00", "2021-02-02T00:00:00", "2021-02-03T00:00:00",
            "2021-02-04T00:00:00", "2021-02-05T00:00:00", "2021-02-06T00:00:00",
            "2021-02-07T00:00:00",
        ]

    def test_forecast_exog_from_plan_on_another_file_reads_the_dates_of_that_file(
        self, tmp_path
    ):
        """
        `forecast --from-plan --exog` on another file of the same data, with
        its dates in ISO 8601, reads the ISO exog file as that data file is
        read and not with the day-first format of the profile of the plan:
        the predictions are those of the file of the profile.
        """
        csv_path = _write_csv(tmp_path, df_day_first)
        exog_path = _write_csv(tmp_path, df_day_first_exog, name="exog.csv")
        iso = pd.read_csv(csv_path)
        iso["date"] = pd.to_datetime(iso["date"], format="%d/%m/%Y").dt.strftime(
            "%Y-%m-%d"
        )
        iso_path = _write_csv(tmp_path, iso, name="iso.csv")
        exog_iso = df_day_first_exog.assign(
            date=pd.date_range("2021-02-01", periods=7).strftime("%Y-%m-%d")
        )
        exog_iso_path = _write_csv(tmp_path, exog_iso, name="exog_iso.csv")
        plan_result = runner.invoke(
            app,
            ["plan", csv_path, "--target", "y", "--steps", "7", "--format",
             "json", "--quiet"],
        )
        assert plan_result.exit_code == 0, plan_result.stderr
        plan_file = tmp_path / "plan.json"
        plan_file.write_text(plan_result.stdout)

        same_file = runner.invoke(
            app,
            ["forecast", csv_path, "--from-plan", str(plan_file),
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        other_file = runner.invoke(
            app,
            ["forecast", iso_path, "--from-plan", str(plan_file),
             "--exog", exog_iso_path, "--format", "json", "--quiet"],
        )
        assert same_file.exit_code == 0, same_file.stderr
        assert other_file.exit_code == 0, other_file.stderr
        expected = json.loads(same_file.stdout)
        data = json.loads(other_file.stdout)
        assert data["predictions"] == expected["predictions"]
        assert data["profile"]["data_profile"]["date_format"] is None
        assert "format=" not in data["code"]

    def test_forecast_exog_reads_iso_exog_dates_of_day_first_data(self, tmp_path):
        """
        `forecast --exog` with an exog file written in ISO 8601, as `to_csv()`
        writes dates, on day-first data reads it with its own format: the
        predictions are those of the same values written day first, and the
        script reads that file without a format, the dates of the data with
        theirs.
        """
        csv_path = _write_csv(tmp_path, df_day_first)
        exog_iso = df_day_first_exog.assign(
            date=pd.date_range("2021-02-01", periods=7).strftime("%Y-%m-%d")
        )
        exog_path = _write_csv(tmp_path, exog_iso, name="exog.csv")
        day_first_path = _write_csv(tmp_path, df_day_first_exog, name="exog_dm.csv")
        result = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "y", "--steps", "7",
             "--exog", exog_path, "--format", "json", "--quiet"],
        )
        day_first = runner.invoke(
            app,
            ["forecast", csv_path, "--target", "y", "--steps", "7",
             "--exog", day_first_path, "--format", "json", "--quiet"],
        )
        assert result.exit_code == 0, result.stderr
        assert day_first.exit_code == 0, day_first.stderr
        data = json.loads(result.stdout)
        assert data["predictions"] == json.loads(day_first.stdout)["predictions"]
        assert data["code"].count("format='%d/%m/%Y'") == 1
        assert (
            "exog_future['date'] = pd.to_datetime(exog_future['date'])\n"
            in data["code"]
        )


# ---------------------------------------------------------------------------
# ARIMA orders through forecast-code
# ---------------------------------------------------------------------------


class TestForecastCodeArimaOrder:
    """Tests for the ARIMA `order` given to `forecast-code`."""

    def test_forecast_code_arima_order_as_json_list(self, tmp_path):
        """
        forecast-code writes the model the JSON `order` asks for, with the
        `seasonal_order` the script adds and the comment that says so.
        """
        csv_path = _write_csv(tmp_path, df_h2o.reset_index())
        result = runner.invoke(
            app,
            ["forecast-code", csv_path, "--target", "x", "--date-column", "fecha",
             "--steps", "6", "--forecaster", "ForecasterStats",
             "--estimator-kwargs", '{"order": [1, 0, 0]}', "--quiet"],
        )
        assert result.exit_code == 0
        assert "# Create forecaster (ARIMA with the given order)" in result.output
        assert (
            "estimator = Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0), m=12),"
        ) in result.output

