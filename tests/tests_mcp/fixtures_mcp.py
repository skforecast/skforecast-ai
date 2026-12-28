# Fixtures for the tests of the MCP server

import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import anyio
import numpy as np
import pandas as pd
from mcp import Client

from skforecast_ai.mcp import _inputs

from ..fixtures_assistant import df_multi_long_numeric_ids
from ..fixtures_datasets import df_h2o

# h2o (monthly, 204 observations) with the dates in the column 'fecha'.
df_h2o_csv = df_h2o.reset_index()

# Daily series whose first column holds dates with two empty cells, so the
# column 'date' is used instead with a warning, and an exogenous variable.
_n_obs = 60
_dates = pd.date_range("2023-01-01", periods=_n_obs, freq="D")
_event = pd.Series(_dates.strftime("%Y-%m-%d"), dtype=object)
_event[[3, 10]] = None
df_data_warning = pd.DataFrame(
    {
        "event": _event,
        "date": _dates.strftime("%Y-%m-%d"),
        "y": np.arange(_n_obs, dtype=float) % 7 + np.arange(_n_obs) * 0.1,
    }
)

DATA_WARNING = (
    "The dates of column 'event' have 2 empty cell(s), at row position(s) 3, "
    "10 (counting from 0, header excluded). Column 'date' is used as the date "
    "column instead; pass `date_column` to choose another one."
)
# The column of those dates is an exogenous column with 2 missing values,
# which the profile records in `data_profile.warnings`.
DATA_MISSING_EXOG_WARNING = (
    "Missing values in exogenous columns: 'event': 2. An estimator that does "
    "not accept missing values fails when it reads them."
)

# h2o without three months in 2005 (missing timestamps, which the profile
# records in `data_profile.warnings` without emitting a Python warning).
df_h2o_gaps_csv = df_h2o_csv.drop(index=[50, 51, 52]).reset_index(drop=True)

# The last 120 months of h2o without three of them (positions 30, 31 and 75
# of the 120). With 12 steps, an initial training window of 84 observations
# and no refit, the third (2004-10-01) is read by a lag to predict a test fold.
df_h2o_backtest_gaps_csv = (
    df_h2o_csv.iloc[-120:].drop(index=[204 - 120 + i for i in (30, 31, 75)])
    .reset_index(drop=True)
)

GAPS_WARNING = (
    "Missing timestamps: 3 timestamps of frequency 'MS' are missing from the "
    "date range. asfreq() inserts them as rows with missing values."
)

# Hint the server adds to an error of the library about the values of the
# data, in `backtest`, `compare` and `forecast`.
DATA_VALUES_HINT = (
    "The values the message names are data of the user: do not fill in, drop "
    "or write any of them yourself, and ask before a corrected copy is "
    "written. Say in your answer that this call failed and why. Only when the "
    "message names an estimator that accepts missing values does changing the "
    "plan as the message says avoid this error without touching the data: if "
    "you switch to it, say in your answer that you changed the estimator and "
    "why."
)

# Units of MSE and RMSE in the `MetricUnitNotice` of a result that
# computes them.
MSE_UNIT = (
    "`mean_squared_error` is in the squared units of the target: do not "
    "write it with the unit of the target."
)
RMSE_UNIT = (
    "`root_mean_squared_error` is in the units of the target: report it as "
    "it is."
)

# Ten future values of `promo` after the last date of `df_single`.
df_single_future_exog = pd.DataFrame(
    {
        "date": pd.date_range("2023-04-11", periods=10, freq="D").strftime("%Y-%m-%d"),
        "promo": np.tile([0.0, 1.0], 5),
    }
)

# Long data whose series ids are numbers ('001', '1', '10'), with an
# exogenous variable, and its future values for the 7 days after its last
# date, with the same ids (finding G02 of the MCP audit: every run failed
# with `KeyError: 1` and the profile named the series '1' and '10').
df_numeric_ids_exog = df_multi_long_numeric_ids.assign(
    promo=(np.arange(len(df_multi_long_numeric_ids)) % 5 == 0).astype(float)
)
df_numeric_ids_future_exog = pd.DataFrame(
    {
        "series_id": np.repeat(["001", "1", "10"], 7),
        "date": np.tile(
            pd.date_range("2023-04-11", periods=7, freq="D").strftime("%Y-%m-%d"),
            3,
        ),
        "promo": np.tile([1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0], 3),
    }
)

# Two years of hourly values (17544 rows), as bike_sharing: a plan of 24
# steps has 220 folds with the default strategy, where the fit budget of
# `compare()` leaves ForecasterDirect out until `refit=12` (review of the
# 0.5.0 agent check fixes).
_hours = pd.date_range("2011-01-01", periods=17544, freq="h")
df_hourly_two_years = pd.DataFrame(
    {
        "date_time": _hours.strftime("%Y-%m-%d %H:%M:%S"),
        "users": np.round(
            100
            + 60 * np.sin(2 * np.pi * _hours.hour / 24)
            + 20 * (_hours.day_of_week < 5)
            + np.random.default_rng(42).normal(0, 10, len(_hours)),
            1,
        ),
    }
)

# Candidates of `compare` for h2o: two that run and one that fails.
COMPARE_CANDIDATES = [
    {
        "name": "ridge",
        "config": {"forecaster": "ForecasterRecursive", "estimator": "Ridge"},
    },
    {
        "name": "bad",
        "config": {
            "forecaster": "ForecasterRecursive",
            "estimator": "NoSuchEstimator",
        },
    },
    {"name": "direct", "config": {"forecaster": "ForecasterDirect", "lags": 3}},
]

ID_PATTERN = re.compile(
    r"(profile|plan|cv|backtest|comparison|forecast|failure)-\d+-[0-9a-f]{6}"
)

# Python code that creates the file at {marker} when it runs, for the
# regressions of code injection: a payload that ran would leave the file.
MARKER_CODE = "__import__('pathlib').Path({marker!r}).touch()"


def h2o_server(directory: Path, **limits):
    """
    Write the h2o file into `directory` and return a server allowed to read
    it (writing to `directory / 'out'`) and the path of the file.
    """

    from skforecast_ai.mcp import create_server

    path = write_csv(directory, "h2o.csv", df_h2o_csv)
    server = create_server(
        allow_dir=directory, output_dir=Path(directory) / "out", **limits
    )

    return server, path


def profile_and_plan(server, path: str, target: str = "x", **plan_arguments):
    """
    Profile `path` and build a plan with `plan_arguments` (`steps` 12 unless
    given) in the server; return the ids of the profile and the plan.
    """

    plan_arguments.setdefault("steps", 12)

    async def steps(client):
        profile = content_of(
            await client.call_tool("profile", {"data_path": path, "target": target})
        )
        plan = content_of(
            await client.call_tool(
                "plan", {"profile_id": profile["id"], **plan_arguments}
            )
        )
        return profile["id"], plan["id"]

    return run_session(server, steps)


def write_csv(directory: Path, name: str, frame: pd.DataFrame) -> str:
    """
    Write a frame to a CSV file without its index and return the path.
    """

    path = Path(directory) / name
    frame.to_csv(path, index=False)

    return str(path)


def accented_dir(parent: Path, monkeypatch) -> dict[str, Path]:
    """
    Create a directory with accents in its name and return its path in the
    Unicode forms NFC and NFD, both of which open it, as on macOS.

    The file system of macOS does it by itself. On the others the directory
    is NFD, a link gives the NFC name, and `realpath` keeps the path as
    written, as that of macOS does with the form of the names.
    """

    paths = {
        form: Path(parent) / unicodedata.normalize(form, "Previsi\u00f3n a\u00f1o")
        for form in ("NFC", "NFD")
    }
    paths["NFD"].mkdir()
    if sys.platform != "darwin":
        os.symlink(paths["NFD"], paths["NFC"])
        monkeypatch.setattr(_inputs, "_SAME_NAME_IN_ANY_UNICODE_FORM", True)
        monkeypatch.setattr(
            os.path, "realpath", lambda path, **kwargs: os.path.abspath(path)
        )

    return paths


def run_session(server, steps):
    """
    Open an in-memory client of `server`, await `steps(client)` and return
    its result.
    """

    async def main():
        async with Client(server) as client:
            return await steps(client)

    return anyio.run(main)


def call(server, name: str, arguments: dict):
    """
    Call one tool in a new session and return the `CallToolResult`.
    """

    async def steps(client):
        return await client.call_tool(name, arguments)

    return run_session(server, steps)


def error_of(result, tool: str) -> dict:
    """
    Return the JSON object of the error of a tool call.
    """

    assert result.is_error
    text = result.content[0].text
    prefix = f"Error executing tool {tool}: "
    assert text.startswith(prefix), text

    return json.loads(text[len(prefix) :])


def content_of(result) -> dict:
    """
    Return the structured content of a successful tool call.
    """

    assert not result.is_error, result.content[0].text

    return result.structured_content


GOLDEN_SCHEMAS = Path(__file__).parent / "golden" / "tool_schemas.json"


def tool_schemas(server) -> list[dict]:
    """
    Return the name, description, annotations and input and output schemas
    of every tool of `server`, as an MCP client lists them.
    """

    async def steps(client):
        return (await client.list_tools()).tools

    return [
        {
            "name": tool.name,
            "description": tool.description,
            "annotations": tool.annotations.model_dump(mode="json", by_alias=True),
            "input_schema": tool.input_schema,
            "output_schema": tool.output_schema,
        }
        for tool in run_session(server, steps)
    ]


def write_golden_schemas(directory: str) -> None:
    """
    Write the golden file of the tool schemas. Run it after a deliberate
    change of the tools and review the diff:
    `python -c "from tests.tests_mcp.fixtures_mcp import write_golden_schemas;
    write_golden_schemas('/tmp')"`.
    """

    from skforecast_ai.mcp import create_server

    server = create_server(allow_dir=directory, output_dir=directory)
    GOLDEN_SCHEMAS.parent.mkdir(exist_ok=True)
    GOLDEN_SCHEMAS.write_text(
        json.dumps(tool_schemas(server), indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )


def text_of(path: str) -> str:
    """
    Return the text of a file written by the server.
    """

    return Path(path).read_text(encoding="utf-8")


def csv_of(frame: pd.DataFrame) -> str:
    """
    Return a frame as the text of the CSV file the server writes for it, as
    `text_of` reads it: with line feeds on every platform (pandas ends the
    lines of a CSV with a carriage return too on Windows).
    """

    return frame.to_csv(lineterminator="\n")


def cv_of(
    server,
    path: str,
    target: str = "x",
    cv_arguments: dict | None = None,
    profile_arguments: dict | None = None,
    **plan_arguments,
):
    """
    Profile `path`, build a plan and a cross-validation strategy in the
    server; return the ids of the profile, the plan and the strategy.
    """

    plan_arguments.setdefault("steps", 12)
    profile_arguments = {
        "data_path": path,
        "target": target,
        **(profile_arguments or {}),
    }

    async def steps(client):
        profile = content_of(await client.call_tool("profile", profile_arguments))
        plan = content_of(
            await client.call_tool(
                "plan", {"profile_id": profile["id"], **plan_arguments}
            )
        )
        cv = content_of(
            await client.call_tool(
                "create_cv", {"plan_id": plan["id"], **(cv_arguments or {})}
            )
        )
        return profile["id"], plan["id"], cv["id"]

    return run_session(server, steps)
