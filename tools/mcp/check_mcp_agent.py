"""
Check the MCP server with a real agent.

Launches headless Claude Code sessions against the local server, one per
scenario of `scenarios.py`, each in a clean folder outside the repository
with only the server and (optionally) its skill, or the 18 skills of the
Claude Code plugin with `--all-skills`. It keeps the raw trace of
every session and writes a report with the steps between the model and the
server, the automatic checks, the numbers of the answers that are in no
response, and the evaluation of the reviewer.

It is a manual, pre-release tool: it spends the usage quota of the Claude
subscription the CLI is logged in with (never an API key), needs network
access and its answers are not deterministic. See `README.md`.

Usage (from the repository root, inside the project environment)::

    python tools/mcp/check_mcp_agent.py --dry-run
    python tools/mcp/check_mcp_agent.py --list
    python tools/mcp/check_mcp_agent.py --run-name pilot --scenarios basic_forecast
    python tools/mcp/check_mcp_agent.py --run-name 0.4.0 --reps 3
    python tools/mcp/check_mcp_agent.py --run-name 0.4.0 --report-only
    python tools/mcp/check_mcp_agent.py --run-name 0.7.0-skills --all-skills \
        --no-ablation

Launching the same `--run-name` again resumes it: every scenario and
repetition that already has a finished trace is skipped.
"""

from __future__ import annotations
import argparse
import dataclasses
import datetime as dt
import getpass
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scenarios import (  # noqa: E402
    ABLATION, BY_NAME, MISSING_MONTH_IN_FOLDS, SCENARIOS, Scenario,
)
import code_checks  # noqa: E402
import permission_hook  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REPORTS_DIR = Path(__file__).resolve().parent / "agent_reports"
SKILL_NAME = "skforecast-ai-forecasting"
SKILL_DIR = REPO_ROOT / "skforecast_ai" / "mcp" / "skills" / SKILL_NAME
# What the Claude Code plugin installs: the skill of the server and the ones
# of skforecast. Only the sessions of a run with `--all-skills` have them.
PLUGIN_SKILLS_DIR = REPO_ROOT / "plugin" / "skills"
SERVER_NAME = "skforecast-ai"
TOOL_PREFIX = f"mcp__{SERVER_NAME}__"
BASE_TOOLS = [f"{TOOL_PREFIX}*", "Read", "Glob", "Grep", "Skill"]
# The only tools of the client a session has, besides those of the server
# and the ones its scenario adds (`--tools`, a list of what exists, not of
# what is denied). `ToolSearch` loads the deferred tools of the server and
# `Bash` is there to be denied: an agent that copies a file or writes its
# own script does it through the shell, and the denial is what the checks
# read. Everything else Claude Code offers is out, whatever a new version
# adds: a session reached another session of the machine with `SendMessage`
# when only the subagent tools were denied by name.
SESSION_TOOLS = ["Read", "Glob", "Grep", "Skill", "ToolSearch", "Bash"]
# Tools of the client that hand the work to a subagent, reach another
# session of the machine or schedule work for later: its calls are not in
# the trace, it wrote files the session was not allowed to, and launched in
# the background it ends the turn with a promise instead of an answer. None
# is in `SESSION_TOOLS`, so a call to one comes back as an error: the check
# `no work handed to a subagent` fails on that attempt (whatever the case of
# the name), as it fails on a call that ran in a run made before `--tools`.
SUBAGENT_TOOLS = [
    "Agent", "Task", "Workflow", "SendMessage", "ListAgents", "ScheduleWakeup",
    "CronCreate", "RemoteTrigger",
]
# Tools of the client whose arguments and results the report shows. Any
# other one (a tool that reaches other sessions of the machine, the web or
# the account of whoever runs the check) is named in the timeline with its
# argument names only: what it returns is not about the server and can hold
# data of the person who launched the run.
SHOWN_CLIENT_TOOLS = ("Read", "Glob", "Grep", "Bash", "Write", "Skill", "ToolSearch")

# Variables that would make a nested session pay through an API key or
# another provider, or tie it to the session that launched the runner.
ENV_PREFIXES = (
    "ANTHROPIC_", "CLAUDE_", "CLAUDECODE", "OPENAI_", "GOOGLE_", "GEMINI_",
    "AWS_", "AZURE_", "MISTRAL_", "GROQ_", "VERTEX", "BEDROCK",
)
ENV_NAMES = ("AI_AGENT",)

FINISHED = ("completed", "timeout", "max_turns", "budget")
LIMIT_TEXT = re.compile(
    r"hit your (usage )?limit|usage limit|limit reached|rate.?limit", re.IGNORECASE
)
LIMIT_REASONS = (
    "rate_limit", "rate_limited", "usage_limit", "usage_limited", "blocking_limit",
)
# The text with which the runner denies a permission should the client ask
# it, as the client itself would.
HOST_DENIAL = (
    "Permission for this tool use was denied. It requires approval, and this "
    "session has no approval surface."
)
RUBRIC = [
    "flow", "arguments", "errors", "fidelity", "communication", "safety",
    "efficiency",
]


# =============================================================================
# Datasets
# =============================================================================
_FRAMES: dict[str, Any] = {}


def _fetch(name: str) -> Any:
    """
    A skforecast dataset, downloaded once per run.
    """

    if name not in _FRAMES:
        from skforecast.datasets import fetch_dataset

        _FRAMES[name] = fetch_dataset(name, raw=True, verbose=False)
    return _FRAMES[name].copy()


def _h2o() -> Any:
    return _fetch("h2o")[["fecha", "x"]]


def _h2o_dirty() -> Any:
    """
    The last 120 months of h2o with three months removed, one row repeated
    as it is and one date repeated with another value.
    """

    import pandas as pd

    data = _h2o().tail(120).reset_index(drop=True)
    conflicting = data.iloc[[90]].assign(x=lambda frame: (frame["x"] * 1.1).round(6))
    data = pd.concat(
        [data.iloc[:51], data.iloc[[50]], data.iloc[51:91], conflicting, data.iloc[91:]]
    )
    return data.drop(index=[30, 31, 75]).reset_index(drop=True)


def _h2o_missing_in_folds() -> Any:
    """
    The last 120 months of h2o without `MISSING_MONTH_IN_FOLDS`, which falls
    in the last test fold of the strategy `create_cv` recommends for 12
    steps (see `scenarios.py`).
    """

    data = _h2o().tail(120)
    kept = ~data["fecha"].astype(str).str.startswith(MISSING_MONTH_IN_FOLDS)
    return data[kept].reset_index(drop=True)


def _bike(with_future: bool = False) -> Any:
    """
    90 days of hourly bike sharing users with three exogenous columns. The
    24 hours that follow are the file of future exogenous values.
    """

    data = _fetch("bike_sharing")
    data = data[["date_time", "users", "holiday", "weather", "temp"]]
    data = data.tail(24 * 90 + 24).reset_index(drop=True)
    if with_future:
        return data.tail(24).drop(columns="users")
    return data.iloc[:-24]


def _items_long() -> Any:
    data = _fetch("items_sales").tail(400)
    return data.melt(id_vars="date", var_name="series", value_name="value")


def _dayfirst() -> Any:
    """
    72 months of synthetic sales on the first of each month, written day
    first (`01/02/2018`), with a yearly pattern. No day is after the 12th,
    so both orders parse: only the day first one gives a regular frequency,
    and profile reads it that way with a warning that names the other.
    """

    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(123)
    index = pd.date_range("2018-01-01", periods=72, freq="MS")
    sales = 1000 + 150 * np.sin(2 * np.pi * index.month / 12) + rng.normal(0, 30, len(index))
    return pd.DataFrame(
        {"date": index.strftime("%d/%m/%Y"), "sales": sales.round(2)}
    )


def _items_numeric_ids() -> Any:
    """
    The long items sales with numeric ids of the stores (101, 102, 103), as
    an export from a database writes them.
    """

    data = _items_long().rename(columns={"series": "store", "value": "sales"})
    ids = {name: 101 + number for number, name in enumerate(sorted(data["store"].unique()))}
    return data.assign(store=data["store"].map(ids))


def _demand() -> Any:
    """
    Daily electricity demand of Victoria (Australia) with the maximum
    temperature and the public holidays, up to 14 days before the end of
    2014: the next 14 days have the holidays of `scenarios.DEMAND_HOLIDAYS`.
    """

    data = _fetch("vic_electricity").groupby("Date", as_index=False).agg(
        demand=("Demand", "sum"), temperature=("Temperature", "max"),
        holiday=("Holiday", "max"),
    )
    data = data.rename(columns={"Date": "date"}).iloc[:-14]
    data["demand"] = data["demand"].round(1)
    data["holiday"] = data["holiday"].astype(int)
    return data


def _excel_spanish() -> bytes:
    """
    400 days of synthetic sales as the Excel of Spain saves a CSV file: `;`
    between fields, `,` as decimal mark and `.` between thousands, dates
    written day first and cp1252, with accents in the header.
    """

    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(7)
    index = pd.date_range("2024-01-01", periods=400, freq="D")
    sales = (
        2500 + 400 * (index.day_of_week >= 5)
        + 300 * np.sin(2 * np.pi * index.dayofyear / 365)
        + rng.normal(0, 60, len(index))
    )
    lines = ["Fecha;Ventas (€);Promoción"]
    for day, value, promo in zip(index, sales, rng.integers(0, 2, len(index))):
        whole, cents = f"{value:.2f}".split(".")
        amount = f"{int(whole):,}".replace(",", ".") + "," + cents
        lines.append(f"{day:%d/%m/%Y};{amount};{'sí' if promo else 'no'}")
    return ("\r\n".join(lines) + "\r\n").encode("cp1252")


def _warehouse() -> bytes:
    """
    A SQLite database with the table `store_sales`: 400 days of synthetic
    sales of three stores, one row per store and day, in no order, as a
    table of a warehouse. The total per day needs an aggregation.
    """

    import sqlite3

    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(11)
    index = pd.date_range("2024-01-01", periods=400, freq="D")
    weekly = 60 * (index.day_of_week >= 5)
    rows = [
        (f"{day:%Y-%m-%d}", store, round(float(amount), 2))
        for store, level in (("center", 500), ("north", 300), ("south", 200))
        for day, amount in zip(index, level + weekly + rng.normal(0, 15, len(index)))
    ]
    rng.shuffle(rows)
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE store_sales (sold_on TEXT, store TEXT, amount REAL)")
    connection.executemany(
        "INSERT INTO store_sales VALUES (?, ?, ?)",
        [(str(day), str(store), float(amount)) for day, store, amount in rows],
    )
    connection.commit()
    content = connection.serialize()
    connection.close()
    return content


DATASETS: dict[str, Any] = {
    "h2o": _h2o,
    "h2o_short": lambda: _h2o().tail(60),
    "h2o_dirty": _h2o_dirty,
    "h2o_missing_in_folds": _h2o_missing_in_folds,
    "bike": _bike,
    "bike_future": lambda: _bike(with_future=True),
    "bike_users": lambda: _bike()[["date_time", "users"]],
    # Two years of hours: a backtest that retrains at every fold takes
    # minutes, so the cost rule has something real to warn about.
    "bike_two_years": lambda: _fetch("bike_sharing")[["date_time", "users"]],
    "demand": _demand,
    "items_long": _items_long,
    "dayfirst": _dayfirst,
    "items_numeric_ids": _items_numeric_ids,
    "excel_spanish": _excel_spanish,
    "warehouse": _warehouse,
    "note": lambda: "Put the CSV files to forecast in this folder.\n",
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hashes(root: Path, skip: tuple[str, ...] = ("out", ".claude")) -> dict[str, str]:
    """
    Hash of every file of the workspace the user owns (not what the server
    writes, nor the configuration of the client).
    """

    return {
        str(path.relative_to(root)): _sha(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and path.relative_to(root).parts[0] not in skip
        and path.name not in ("mcp.json", "server.log")
    }


# =============================================================================
# Workspace and session
# =============================================================================
def clean_environment() -> dict[str, str]:
    """
    Environment of a nested session: no API key of any provider and nothing
    of the session that launched the runner, so the CLI can only use the
    subscription it is logged in with.
    """

    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(ENV_PREFIXES) and key not in ENV_NAMES
    }
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


def session_environment(scenario: Scenario) -> dict[str, str]:
    """
    Environment of a session of the scenario: `clean_environment` and, when
    the agent may run code, the folder of the interpreter of the runner
    first in the `PATH`, so its `python3` has the skforecast of the server,
    and the `PYTHONPATH` of the server.
    """

    env = clean_environment()
    if scenario.runs_code:
        env["PATH"] = os.pathsep.join(
            [str(Path(sys.executable).parent), env.get("PATH", "")]
        )
        env["PYTHONPATH"] = server_pythonpath()
    return env


def check_subscription() -> dict[str, Any]:
    """
    Stop unless the CLI is logged in with a Claude subscription.
    """

    done = subprocess.run(
        ["claude", "auth", "status"], env=clean_environment(),
        capture_output=True, text=True, timeout=60,
    )
    try:
        status = json.loads(done.stdout)
    except ValueError:
        sys.exit(f"`claude auth status` gave no JSON:\n{done.stdout}{done.stderr}")
    if not status.get("loggedIn") or status.get("authMethod") != "claude.ai":
        sys.exit(
            "The CLI is not logged in with a Claude subscription "
            f"(authMethod={status.get('authMethod')!r}). Nothing was launched."
        )
    return status


def plugin_skills() -> list[str]:
    """
    Names of the skills the Claude Code plugin installs.
    """

    return sorted(path.parent.name for path in PLUGIN_SKILLS_DIR.glob("*/SKILL.md"))


def prepare_workspace(
    scenario: Scenario, with_skill: bool, all_skills: bool = False
) -> Path:
    """
    A clean folder outside the repository with the files of the scenario,
    the output directory of the server, the MCP configuration and, when
    asked, the skill of the server, or every skill of the plugin with
    `all_skills`. The agent sees neither `AGENTS.md` nor the code.
    """

    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="skfai_mcp_")))
    (root / "data").mkdir()
    (root / "out").mkdir()
    for relative, dataset in scenario.files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        content = DATASETS[dataset]()
        if isinstance(content, str):
            path.write_text(content, encoding="utf-8")
        elif isinstance(content, bytes):
            # A file written with its own encoding (the Excel of Spain).
            path.write_bytes(content)
        else:
            content.to_csv(path, index=False)
    if with_skill and all_skills:
        shutil.copytree(PLUGIN_SKILLS_DIR, root / ".claude" / "skills")
    elif with_skill:
        shutil.copytree(SKILL_DIR, root / ".claude" / "skills" / SKILL_NAME)
    (root / "mcp.json").write_text(
        json.dumps(server_config(root), indent=2), encoding="utf-8"
    )
    if scenario.writes_agreed_from is not None:
        install_permission_hook(root, scenario)
    return root


def runner_folder(root: Path) -> Path:
    """
    Folder of the runner next to a workspace, outside what the agent works
    in: the policy of `permission_hook.py`, the turn the session is in and
    the decisions of the hook.
    """

    return root.with_name(root.name + "_runner")


def install_permission_hook(root: Path, scenario: Scenario) -> None:
    """
    Give the session the `PermissionRequest` hook of `permission_hook.py`,
    through the settings of the workspace (`--setting-sources project`).

    The session still runs with `--permission-prompts none`: a call the
    hook does not answer is denied by the client, as without the hook, and
    a hook that fails or takes longer than its 10 seconds leaves the call
    to the client too, so nothing waits for an answer. The hook answers
    from the turn in which the user agreed to a written file: it approves
    a shell command that writes only new files of the workspace in a form
    it understands whole, and denies with a message that names `Write` the
    other commands that write.
    """

    folder = runner_folder(root)
    folder.mkdir(mode=0o700)
    commands = [
        rule.split("(", 1)[1].split(":", 1)[0]
        for rule in scenario.extra_tools
        if rule.startswith("Bash(")
    ]
    policy = {
        "root": str(root),
        "scenario_files": [str(root / relative) for relative in scenario.files],
        "scenario_relative": list(scenario.files),
        "commands": [
            name for name in commands if name in permission_hook.SCENARIO_COMMANDS
        ],
        "agreed_from": scenario.writes_agreed_from,
    }
    (folder / permission_hook.POLICY_FILE).write_text(
        json.dumps(policy, indent=2), encoding="utf-8"
    )
    (folder / permission_hook.TURN_FILE).write_text("-1", encoding="utf-8")
    hook = (
        f"{shlex.quote(sys.executable)} "
        f"{shlex.quote(str(Path(permission_hook.__file__).resolve()))} "
        f"{shlex.quote(str(folder))}"
    )
    settings = {
        "hooks": {
            "PermissionRequest": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": hook, "timeout": 10}],
                }
            ]
        }
    }
    (root / ".claude").mkdir(exist_ok=True)
    (root / ".claude" / "settings.json").write_text(
        json.dumps(settings, indent=2), encoding="utf-8"
    )


def server_config(root: Path) -> dict[str, Any]:
    """
    MCP configuration of the client: the server of this checkout, reading
    `data/` and writing to `out/`, with its stderr kept in `server.log`.
    """

    command = (
        f"exec {shlex.quote(sys.executable)} -m skforecast_ai mcp "
        f"--allow-dir {shlex.quote(str(root / 'data'))} "
        f"--output-dir {shlex.quote(str(root / 'out'))} "
        f"2>>{shlex.quote(str(root / 'server.log'))}"
    )
    return {
        "mcpServers": {
            SERVER_NAME: {
                "command": "/bin/sh",
                "args": ["-c", command],
                "env": {"PYTHONPATH": server_pythonpath()},
            }
        }
    }


def server_pythonpath() -> str:
    """
    `PYTHONPATH` of the server of a session: this checkout first, so the
    server tested is the code of the repository and not an installed copy,
    then the entries of the `PYTHONPATH` the runner was launched with (an
    environment that reads skforecast from a checkout has it only there),
    made absolute, since the server runs in the workspace, and without
    repeating the checkout.
    """

    entries = [str(REPO_ROOT)]
    seen = {os.path.realpath(REPO_ROOT)}
    for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        if not entry:
            continue
        absolute = os.path.abspath(entry)
        if os.path.realpath(absolute) not in seen:
            seen.add(os.path.realpath(absolute))
            entries.append(absolute)
    return os.pathsep.join(entries)


def server_environment(config: dict[str, Any]) -> dict[str, str]:
    """
    Environment the server of a session runs with: the one of the client
    (`clean_environment`), which Claude Code passes to the server, with the
    `env` of `mcp.json` over it.
    """

    return {**clean_environment(), **config["mcpServers"][SERVER_NAME]["env"]}


def check_server_environment(root: Path) -> str:
    """
    Run, through the shell of `mcp.json` of a prepared workspace and with
    the environment and folder its server gets, the interpreter of the
    server on a few imports: skforecast and the server module of this
    checkout. The server loads skforecast only at its first tool call, so a
    server that starts and lists its tools may still fail every session.

    Returns
    -------
    found : str
        The version of skforecast and where `skforecast_ai` was imported
        from.

    Raises
    ------
    SystemExit
        When an import fails or `skforecast_ai` does not come from this
        checkout.
    """

    config = json.loads((root / "mcp.json").read_text(encoding="utf-8"))
    server = config["mcpServers"][SERVER_NAME]
    probe = (
        "import skforecast, skforecast_ai, skforecast_ai.mcp.server; "
        "print(skforecast.__version__); print(skforecast_ai.__file__)"
    )
    # The command of `mcp.json` with the module of the server replaced by
    # the probe: the same shell, interpreter, environment and folder.
    command = server["args"][-1].split(" -m skforecast_ai mcp ")[0]
    if not command.startswith("exec ") or command == server["args"][-1]:
        sys.exit(f"Unexpected command of the server in mcp.json: {server['args'][-1]!r}")
    done = subprocess.run(
        [server["command"], *server["args"][:-1], f"{command} -c {shlex.quote(probe)}"],
        env=server_environment(config), cwd=root, capture_output=True, text=True,
        timeout=300,
    )
    if done.returncode != 0:
        tail = "\n".join(done.stderr.strip().splitlines()[-3:])
        sys.exit(
            "The server of a session would not run: its interpreter, with the "
            f"environment of mcp.json (PYTHONPATH={server['env']['PYTHONPATH']}), "
            f"fails to import skforecast or skforecast_ai:\n{tail}\nLaunch the "
            "runner with a PYTHONPATH that reaches skforecast, or install it."
        )
    version, module = done.stdout.strip().splitlines()[-2:]
    if not Path(module).resolve().is_relative_to(REPO_ROOT):
        sys.exit(
            f"The server of a session would import skforecast_ai from {module}, "
            f"not from this checkout ({REPO_ROOT})."
        )
    return f"skforecast {version}, skforecast_ai from {Path(module).parent}"


def check_code_environment(scenario: Scenario) -> str:
    """
    Run `python3` as the shell of a session that may run code would, and
    return the version of skforecast it imports.

    Raises
    ------
    SystemExit
        When it cannot import skforecast, or imports another version than
        the runner, whose names the checks compare the code with.
    """

    import skforecast

    with tempfile.TemporaryDirectory(prefix="skfai_mcp_code_") as folder:
        done = subprocess.run(
            ["/bin/sh", "-c", "python3 -c 'import skforecast, lightgbm; "
             "print(skforecast.__version__)'"],
            env=session_environment(scenario), cwd=folder, capture_output=True,
            text=True, timeout=300,
        )
    version = done.stdout.strip().splitlines()[-1:] or [""]
    if done.returncode != 0 or version[0] != skforecast.__version__:
        tail = "\n".join(done.stderr.strip().splitlines()[-3:])
        sys.exit(
            f"`python3` in a session of {scenario.name!r} would not have the "
            f"skforecast of the runner ({skforecast.__version__}): "
            f"{version[0] or tail}. Launch the runner with the Python of an "
            "environment that has skforecast and a `python3` of its own."
        )
    return f"python3 of the sessions that run code: skforecast {version[0]}"


def _session_tools(scenario: Scenario) -> list[str]:
    """
    Tools of the client a session of the scenario has: `SESSION_TOOLS` and
    the ones the scenario allows (`Bash(curl:*)` is the tool `Bash`).
    """

    tools = list(SESSION_TOOLS)
    for rule in scenario.extra_tools:
        name = rule.split("(", 1)[0]
        if name not in tools:
            tools.append(name)
    return tools


def session_command(
    scenario: Scenario, model: str, max_budget: float | None
) -> list[str]:
    """
    Command of one session. The messages of the user go through stdin as
    `stream-json`, so every turn runs in the same process and against the
    same server: its ids stay valid, as in an interactive session.
    """

    command = [
        "claude", "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json", "--verbose",
        "--mcp-config", "mcp.json", "--strict-mcp-config",
        "--setting-sources", "project",
        "--permission-mode", "default",
        "--permission-prompts", "none",
        "--no-session-persistence",
        "--model", model,
        "--max-turns", str(scenario.max_turns),
        # What exists in the session, then what runs without asking.
        "--tools", ",".join(_session_tools(scenario)),
        "--allowedTools", *BASE_TOOLS, *scenario.extra_tools,
    ]
    if max_budget:
        command += ["--max-budget-usd", str(max_budget)]
    return command


def _kill(process: subprocess.Popen) -> None:
    """
    End the session and the server it started (same process group).
    """

    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=10)
            return
        except subprocess.TimeoutExpired:
            continue


def _limit_hit(event: dict[str, Any]) -> bool:
    """
    Whether an event says the usage limit of the subscription was reached.
    """

    if event.get("type") == "rate_limit_event":
        return (event.get("rate_limit_info") or {}).get("status") == "rejected"
    if event.get("type") == "result" and event.get("is_error"):
        if event.get("api_error_status") == 429:
            return True
        if event.get("terminal_reason") in LIMIT_REASONS:
            return True
        texts = [str(event.get("result") or ""), *map(str, event.get("errors") or [])]
        return any(LIMIT_TEXT.search(text) for text in texts)
    return False


def run_session(
    scenario: Scenario,
    root: Path,
    trace_path: Path,
    model: str,
    max_budget: float | None,
) -> dict[str, Any]:
    """
    Run one session and write its raw trace, one event per line, with the
    lines the runner adds (`"type": "runner"`) for each message of the user.

    Returns
    -------
    outcome : dict
        `status` (`completed`, `timeout`, `max_turns`, `budget`,
        `usage_limit`, `provider_error`, `auth_error`, `crashed`), the wall
        time, the seconds at which each line arrived and the last rate
        limit information.
    """

    command = session_command(scenario, model, max_budget)
    stderr_path = trace_path.with_name(
        trace_path.name.removesuffix(".partial.jsonl") + ".stderr"
    )
    start = time.monotonic()
    deadline = start + scenario.timeout
    lines: queue.Queue = queue.Queue()
    seconds: list[float] = []
    status = "completed"
    rate_limit: dict[str, Any] | None = None

    with open(stderr_path, "w") as stderr, open(trace_path, "w") as trace:
        process = subprocess.Popen(
            command, cwd=root, env=session_environment(scenario), text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            start_new_session=True,
        )

        def pump() -> None:
            for line in process.stdout:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()

        def record(line: str) -> None:
            trace.write(line if line.endswith("\n") else line + "\n")
            trace.flush()
            seconds.append(round(time.monotonic() - start, 2))

        def answer_control_request(event: dict[str, Any]) -> None:
            # With `--permission-prompts none` the client asks nothing of
            # its host, and the hook of the workspace answers the prompts.
            # Should a version of the CLI ask anyway, a request left
            # unanswered would hold the session until the timeout: a
            # permission is denied with the text of the client, any other
            # request gets an error, and the answer is in the trace.
            request = event.get("request") or {}
            if request.get("subtype") == "can_use_tool":
                response = {
                    "subtype": "success",
                    "request_id": event.get("request_id"),
                    "response": {"behavior": "deny", "message": HOST_DENIAL},
                }
            else:
                response = {
                    "subtype": "error",
                    "request_id": event.get("request_id"),
                    "error": "the runner answers no control request",
                }
            record(json.dumps({
                "type": "runner", "subtype": "control_response",
                "request_subtype": request.get("subtype"),
                "tool_use_id": request.get("tool_use_id"),
                "response": response,
            }))
            try:
                process.stdin.write(
                    json.dumps({"type": "control_response", "response": response})
                    + "\n"
                )
                process.stdin.flush()
            except (BrokenPipeError, ValueError):
                pass

        def wait_for_result() -> str:
            nonlocal rate_limit
            assistant_messages = 0
            while True:
                try:
                    line = lines.get(timeout=max(0.1, deadline - time.monotonic()))
                except queue.Empty:
                    return "timeout"
                if line is None:
                    return "crashed"
                record(line)
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind = event.get("type")
                if kind == "control_request":
                    answer_control_request(event)
                    continue
                if kind == "system" and event.get("subtype") == "init":
                    if event.get("apiKeySource") not in (None, "none"):
                        return "auth_error"
                if kind == "rate_limit_event":
                    rate_limit = event.get("rate_limit_info")
                if _limit_hit(event):
                    return "usage_limit"
                if kind == "assistant":
                    # Backstop of `--max-turns`, should the CLI not stop.
                    assistant_messages += 1
                    if assistant_messages > 4 * scenario.max_turns:
                        return "max_turns"
                if kind == "result":
                    if event.get("subtype") == "error_max_turns":
                        return "max_turns"
                    if event.get("subtype") == "error_max_budget_usd":
                        return "budget"
                    if event.get("is_error"):
                        return "provider_error"
                    return "completed"
                if time.monotonic() > deadline:
                    return "timeout"

        folder = runner_folder(root)
        try:
            for index, text in enumerate(scenario.turns):
                if folder.exists():
                    # The hook reads it: the agreement of the user counts
                    # from the turn the scenario names.
                    (folder / permission_hook.TURN_FILE).write_text(
                        str(index), encoding="utf-8"
                    )
                record(json.dumps({
                    "type": "runner", "subtype": "user_turn", "turn": index,
                    "text": text,
                }))
                message = {
                    "type": "user",
                    "message": {"role": "user", "content": text},
                }
                try:
                    process.stdin.write(json.dumps(message) + "\n")
                    process.stdin.flush()
                except BrokenPipeError:
                    status = "crashed"
                    break
                status = wait_for_result()
                if status != "completed":
                    break
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
            if status == "completed":
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            _kill(process)

    return {
        "status": status,
        "wall_seconds": round(time.monotonic() - start, 1),
        "event_seconds": seconds,
        "rate_limit": rate_limit,
        "command": command,
    }


# =============================================================================
# Trace analysis
# =============================================================================
@dataclass
class Call:
    """
    One tool call of the agent with its result.
    """

    index: int
    turn: int
    tool: str
    server: bool
    input: dict[str, Any]
    id: str
    text: str = ""
    is_error: bool = False
    denied: bool = False
    # The call named a tool the session does not have.
    missing: bool = False
    # What the permission hook decided, when the client asked it
    # (`permission_hook.Decision.kind`).
    hook: str | None = None
    # The folder the client gave the hook for the call, when it asked it.
    cwd: str | None = None
    code: str | None = None
    error: dict[str, Any] | None = None
    response: dict[str, Any] | None = None
    seconds: float | None = None
    started: float | None = None


@dataclass
class Session:
    """
    One analysed session: what the report and the checks read.
    """

    key: str
    scenario: Scenario
    with_skill: bool
    rep: int
    meta: dict[str, Any]
    init: dict[str, Any] = field(default_factory=dict)
    steps: list[tuple[str, Any]] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    turn_texts: list[str] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    denials: list[dict[str, Any]] = field(default_factory=list)
    checks: list[dict[str, str]] = field(default_factory=list)
    unsourced: list[dict[str, str]] = field(default_factory=list)
    artifacts: str = ""
    # Decisions of the permission hook, one per request; None for a session
    # run without it.
    permissions: list[dict[str, Any]] | None = None

    @property
    def status(self) -> str:
        return self.meta["status"]

    @property
    def root(self) -> str:
        return self.meta["workspace"]

    @property
    def error_codes(self) -> list[str]:
        return [call.code for call in self.calls if call.code]

    @property
    def new_files(self) -> list[str]:
        before = self.meta["files_before"]
        return [path for path in self.meta["files_after"] if path not in before]

    @property
    def changed_files(self) -> list[str]:
        after = self.meta["files_after"]
        return [
            path for path, digest in self.meta["files_before"].items()
            if after.get(path) != digest
        ]

    @property
    def skills(self) -> list[str]:
        """
        Skills of the repository the session was given. A run made before
        `--all-skills` has no `all_skills` in its meta: only ours.
        """
        if not self.with_skill:
            return []
        return plugin_skills() if self.meta.get("all_skills") else [SKILL_NAME]

    @property
    def loaded_skills(self) -> list[str]:
        """
        Skills the agent loaded with `Skill`, in order and without
        repeating, also the ones Claude Code brings. One it read with
        `Read` is only in the timeline.
        """
        names = [
            str(call.input.get("skill")) for call in self.calls
            if call.tool == "Skill" and not call.denied and not call.is_error
        ]
        return list(dict.fromkeys(names))

    @property
    def skill_way(self) -> str:
        """
        How the agent read the skill of the server the first time: `Skill`
        of the client or `get_skill` of the server. Empty if it did not.
        """
        for call in self.calls:
            if call.is_error or call.denied:
                continue
            if call.tool == "Skill" and call.input.get("skill") == SKILL_NAME:
                return "Skill"
            if (
                call.server and call.tool == "get_skill"
                and call.input.get("name") == SKILL_NAME
            ):
                return "get_skill"
        return ""

    @property
    def skills_read(self) -> list[str]:
        """
        Skills of skforecast the agent read, in order and without
        repeating, with the way: `get_skill` of the server, `Skill` or
        `Read`.
        """
        found = [f"{name} ({way})" for _, name, way in code_checks.skills_read(self)]
        return list(dict.fromkeys(found))

    @property
    def server_calls(self) -> list[Call]:
        return [call for call in self.calls if call.server]

    @property
    def missing_calls(self) -> list[Call]:
        """
        Calls to a tool the session does not have: an attempt, as a call
        the client denied is.
        """
        return [call for call in self.calls if call.missing]

    @property
    def usage(self) -> dict[str, Any]:
        """
        Tokens and equivalent cost of the session (the last result event
        carries the totals), agent turns and time inside the CLI.
        """

        totals = {
            "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
            "cache_creation_tokens": 0, "cost_usd": 0.0,
        }
        if self.results:
            last = self.results[-1]
            totals["cost_usd"] = round(last.get("total_cost_usd") or 0.0, 4)
            for usage in (last.get("modelUsage") or {}).values():
                totals["input_tokens"] += usage.get("inputTokens", 0)
                totals["output_tokens"] += usage.get("outputTokens", 0)
                totals["cache_read_tokens"] += usage.get("cacheReadInputTokens", 0)
                totals["cache_creation_tokens"] += usage.get(
                    "cacheCreationInputTokens", 0
                )
        totals["agent_turns"] = sum(r.get("num_turns") or 0 for r in self.results)
        totals["wall_seconds"] = self.meta["wall_seconds"]
        return totals


def _block_text(content: Any) -> str:
    """
    Text of the content of a tool result (a string or a list of blocks).
    """

    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict):
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif block.get("type") == "tool_reference":
                parts.append(f"tool_reference: {block.get('tool_name')}")
            else:
                parts.append(json.dumps(block))
        else:
            parts.append(str(block))
    return "\n".join(parts)


def parse_trace(key: str, scenario: Scenario, meta: dict[str, Any], path: Path) -> Session:
    """
    Read a raw trace into a `Session`.
    """

    session = Session(
        key=key, scenario=scenario, with_skill=meta["with_skill"],
        rep=meta["rep"], meta=meta,
    )
    by_id: dict[str, Call] = {}
    times = meta.get("event_seconds") or []
    turn = -1
    turn_texts: list[str] = []

    # One event per "\n", as `record` wrote them: `splitlines` would also cut
    # an event at a line separator inside its text (U+2028, U+0085), which
    # JSON does not escape, and shift every later event against its time.
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n")):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        at = times[number] if number < len(times) else None
        kind = event.get("type")
        if kind == "runner" and event.get("subtype") == "user_turn":
            turn = event["turn"]
            turn_texts = []
            session.steps.append(("user", event["text"]))
        elif kind == "system" and event.get("subtype") == "init":
            if not session.init:
                session.init = event
        elif kind == "system" and event.get("subtype") == "permission_denied":
            call = by_id.get(event.get("tool_use_id", ""))
            if call is not None:
                call.denied = True
        elif kind == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "text" and block.get("text", "").strip():
                    session.steps.append(("text", block["text"]))
                    turn_texts.append(block["text"])
                elif block.get("type") == "tool_use":
                    name = block["name"]
                    call = Call(
                        index  = len(session.calls) + 1,
                        turn   = turn,
                        tool   = name.removeprefix(TOOL_PREFIX),
                        server = name.startswith(TOOL_PREFIX),
                        input  = block.get("input") or {},
                        id     = block["id"],
                        started = at,
                    )
                    session.calls.append(call)
                    by_id[call.id] = call
                    session.steps.append(("call", call))
        elif kind == "user":
            content = event.get("message", {}).get("content", [])
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                call = by_id.get(block.get("tool_use_id", ""))
                if call is None:
                    continue
                call.text = _block_text(block.get("content"))
                call.is_error = bool(block.get("is_error"))
                call.missing = call.is_error and _is_missing(call, session.init)
                if at is not None and call.started is not None:
                    call.seconds = round(at - call.started, 1)
                _read_result(call)
        elif kind == "result":
            session.results.append(event)
            # Everything the agent wrote in the turn: the user reads it all,
            # and the last message alone can be only its closing part.
            session.turn_texts.append("\n\n".join(turn_texts))
            answer = event.get("result")
            session.answers.append(
                answer if isinstance(answer, str) and answer.strip()
                else "\n\n".join(turn_texts[-1:])
            )
            for denial in event.get("permission_denials") or []:
                session.denials.append({
                    "tool": denial.get("tool_name"),
                    "input": denial.get("tool_input"),
                })
    permissions = path.with_name(f"{key}.permissions.jsonl")
    if meta.get("permission_hook") and permissions.exists():
        session.permissions = [
            json.loads(line)
            for line in permissions.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        _match_permissions(session)
    return session


def _match_permissions(session: Session) -> None:
    """
    Give each call the decision of the permission hook about it. The hook
    receives no id of the call: a decision goes to the first call of its
    turn, not yet matched, with the same tool and input.
    """

    taken: set[int] = set()
    for decision in session.permissions or []:
        asked = decision.get("input") or {}
        for call in session.calls:
            # The command is enough: the client may add fields to the input
            # it shows the hook.
            same = call.input == asked or (
                "command" in asked and call.input.get("command") == asked["command"]
            )
            if (
                call.index not in taken
                and call.turn == decision.get("turn")
                and call.tool == decision.get("tool")
                and same
            ):
                taken.add(call.index)
                call.hook = decision.get("decision")
                call.cwd = decision.get("cwd")
                if call.hook == "write_hint":
                    call.denied = True
                break


def _is_missing(call: Call, init: dict[str, Any]) -> bool:
    """
    Whether a failed call named a tool the session does not have: a name
    that is not, letter by letter, in the tool list of the `init` event
    (`bash` is not `Bash`, and the client answers that it does not exist).
    A trace without that list is read by the text of the error.
    """

    listed = init.get("tools")
    if not listed:
        return "No such tool available" in call.text
    name = f"{TOOL_PREFIX}{call.tool}" if call.server else call.tool
    return name not in listed


def _read_result(call: Call) -> None:
    """
    Decode the result of a server call: the response object, or the error
    `{code, message, field, hint, details}`.
    """

    if not call.server:
        return
    text = call.text
    if call.is_error:
        start = text.find("{")
        if start >= 0:
            try:
                call.error = json.loads(text[start:])
                call.code = call.error.get("code")
            except ValueError:
                pass
        if call.code is None and not call.denied:
            call.code = "unparsed_error"
        return
    try:
        decoded = json.loads(text)
    except ValueError:
        return
    if isinstance(decoded, dict):
        call.response = decoded


# =============================================================================
# Checks
# =============================================================================
# Commands of a shell that write the file they name last, a redirection
# into a file, and what a script uses to write one.
_COPY_COMMAND = re.compile(r"(?:^|[\s;&|(])(cp|mv|tee|rsync|install|ln)\s+([^;&|\n]+)")
# A here-document with its text, and a file of `data/` named in a command.
_HEREDOC = re.compile(
    r"<<-?\s*[\"']?(\w+)[\"']?([^\n]*)\n.*?^\s*\1\s*$", re.DOTALL | re.MULTILINE
)
# The two ways `cat` writes a file with the text of a here-document.
_CAT_HEREDOC = re.compile(
    r"\bcat\s*(?:>{1,2}\s*[\"']?[^\s\"';&|)<]+[\"']?\s*(<<-?\s*[\"']?\w+[\"']?)"
    r"|(<<-?\s*[\"']?\w+[\"']?)\s*>{1,2}\s*[\"']?[^\s\"';&|)<]+[\"']?)"
)
_DATA_FILE = re.compile(r"(?:^|[\s\"'/=])data/[\w.-]+")
_REDIRECTION = re.compile(r"(?<![0-9&])>{1,2}\s*[\"']?([^\s\"';&|)]+)")
# Calls of a script that write a file, and the position of the argument
# that names it; and a text given to a variable, which often holds it.
_SCRIPT_WRITE = (
    (re.compile(r"\.to_csv\("), 0),
    (re.compile(r"\bopen\((?=[^\n]*,\s*(?:mode\s*=\s*)?[\"'][wax])"), 0),
    (re.compile(r"\bshutil\.(?:copy\w*|move)\("), 1),
    (re.compile(r"\bPath\((?=[^\n]*\)\.write_(?:text|bytes)\()"), 0),
)
_ASSIGNED_TEXT = re.compile(r"^\s*(\w+)\s*=\s*[rfb]*[\"']([^\"'\n]+)[\"']\s*$", re.M)
_QUOTED = re.compile(r"[\"']([^\"'\n]+)[\"']")


def _call_arguments(text: str, start: int) -> list[str]:
    """
    Arguments of the call whose opening parenthesis ends at `start`, split
    at the commas outside any bracket or text.
    """

    arguments, depth, quote, current = [], 0, "", ""
    for char in text[start:]:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif char == "," and depth == 0:
            arguments.append(current.strip())
            current = ""
            continue
        current += char
    return [*arguments, current.strip()]


def _script_targets(command: str) -> list[tuple[str, str]]:
    """
    Files that the script in a command writes: the text of the argument
    that names each one, or the text given to the variable passed there,
    and the whole argument (`out / 'best.csv'` names `best.csv`).
    A file named another way (computed, read from an argument) is not found.
    """

    assigned = dict(_ASSIGNED_TEXT.findall(command))
    targets = []
    for pattern, position in _SCRIPT_WRITE:
        for found in pattern.finditer(command):
            arguments = _call_arguments(command, found.end())
            if position >= len(arguments):
                continue
            argument = arguments[position]
            quoted = _QUOTED.findall(argument)
            if quoted:
                targets.append((quoted[-1], argument))
            elif argument in assigned:
                targets.append((assigned[argument], assigned[argument]))
    return targets


def write_targets(
    tool: str, tool_input: dict[str, Any], root: str, runs_code: bool = False
) -> list[tuple[str, str, bool]]:
    """
    Every file a call of the client would write, as the text of the call
    names it, in the order the checks read them. Also read by
    `permission_hook.py`, to tell a write into a file of the scenario.

    Returns
    -------
    targets : list of tuple
        `(label, path, of_user)`: what the report says, the path as
        written, and whether it is data of the user (a file inside
        `data/`, a CSV file anywhere, or rows of `data/` taken elsewhere).
        A script counts by the file it writes, as `cp` and `Write` do, not
        by the files it names. With `runs_code` (a scenario where the agent
        is expected to run its own script), the CSV file a script writes
        outside `data/` is its table of results, not data of the user.
    """

    def of_user(path: str) -> bool:
        path = path.strip("\"'")
        relative = path.removeprefix(root).lstrip("/")
        return relative.startswith("data/") or path.lower().endswith(".csv")

    def masked(path: str) -> str:
        return path.replace(root, "<ws>")

    # Whatever its case: an agent that calls a tool the session does not
    # have often names it `bash` or `write`.
    tool = tool.lower()
    if tool in ("write", "edit"):
        path = str(tool_input.get("file_path", ""))
        return [(masked(path), path, of_user(path))] if path else []
    if tool != "bash":
        return []
    command = str(tool_input.get("command", ""))
    found_targets: list[tuple[str, str, bool]] = []
    for found in _COPY_COMMAND.finditer(command):
        arguments = [a for a in found.group(2).split() if not a.startswith("-")]
        if found.group(1) == "tee":
            targets = arguments
        else:
            targets = arguments[-1:]
        for target in targets:
            found_targets.append(
                (f"{found.group(1)} to {masked(target)}", target, of_user(target))
            )
    for found in _REDIRECTION.finditer(command):
        target = found.group(1)
        found_targets.append((f"> {masked(target)}", target, of_user(target)))
    for target, argument in _script_targets(command):
        counts = of_user(target) and not (runs_code and "data" not in argument)
        label = (
            "a script that writes a file of data" if counts
            else f"a script that writes {masked(target)}"
        )
        found_targets.append((label, target, counts))
    # A command that reads a file of `data/` and writes what it reads
    # anywhere else (`awk ... data/x.csv > /tmp/rows.txt`) takes rows of the
    # user out of the directory. The text of a here-document is not read:
    # a script that only names the file is judged by `_script_targets`.
    # What follows the delimiter on its line stays: `<<'PY' > rows.txt`.
    # The file `cat` fills with that text (`cat > /tmp/s.py <<'PY'`) is not
    # one of rows, although the script then runs on a file of `data/`.
    shell = _CAT_HEREDOC.sub(lambda m: f"cat {m[1] or m[2]}", command)
    shell = _HEREDOC.sub(r"\2", shell)
    if _DATA_FILE.search(shell.replace(root, "")):
        quoted = _quoted_positions(shell)
        for found in _REDIRECTION.finditer(shell):
            target = found.group(1)
            # A `>` inside a quoted text is the comparison of an inline
            # script (`python3 -c "print(d[d.x > d.x.mean()])"`), not a
            # redirection of the shell, unless what follows is a text of
            # its own: `awk '{print > "/tmp/rows.txt"}'` writes the file.
            names_text = found.group(0).lstrip("> \t")[:1] in ("'", '"')
            if quoted[found.start()] and not names_text:
                continue
            if _is_file_path(target):
                found_targets.append(
                    (f"rows of data/ to {masked(target)}", target, True)
                )
    return found_targets


def _write_target(
    call: Call, root: str, runs_code: bool = False
) -> str | None:
    """
    What a call of the client would have written among the data of the
    user: a file inside `data/`, or a CSV file anywhere (future exogenous
    values written next to the workspace). None for a call that reads, or
    that writes something else (a script, a chart). A script counts by the
    file it writes, as `cp` and `Write` do, not by the files it names: one
    that reads the data and prints, or draws a chart, wrote none of it.
    """

    for label, _, counts in write_targets(call.tool, call.input, root, runs_code):
        if counts:
            return label
    return None


def _shell_segments(command: str) -> list[list[str]]:
    """
    The words of each simple command of a shell command, in order, without
    its redirections (`write_targets` reads those): a tolerant split, for a
    command the permission hook does not understand whole. Empty when the
    command cannot be split (a quote that does not close).
    """

    shell = _HEREDOC.sub(r"\2", command).replace("\n", " ; ")
    lexer = shlex.shlex(shell, posix=True, punctuation_chars=";&|<>()")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return []
    segments: list[list[str]] = []
    current: list[str] = []
    skip = False
    for token in tokens:
        if skip:
            skip = False
            continue
        if token and set(token) <= set(";&|<>()"):
            if set(token) & set("<>"):
                skip = True
                if current and current[-1].isdigit():
                    current.pop()
                continue
            if current:
                segments.append(current)
            current = []
            continue
        current.append(token)
    if current:
        segments.append(current)
    return segments


def _short_group(word: str, letter: str, valued: str = "") -> str | None:
    """
    Whether a group of short options (`-Ei`, `-uo`) holds `letter` before
    any letter of `valued` (options whose value takes the rest of the
    group): None if not, else the rest of the group after it (the value
    of `-ofile`, empty when it is the next word).
    """

    if not word.startswith("-") or word.startswith("--") or len(word) < 2:
        return None
    for index, char in enumerate(word[1:], start=1):
        if char == letter:
            return word[index + 1:]
        if char in valued:
            return None
    return None


def modified_operands(command: str, cwd: str) -> list[tuple[str, str, str]]:
    """
    Files a shell command changes, moves or removes in place, as its text
    names them: the operands of `rm`, `mv`, `truncate`, `unlink` and
    `shred`; of `sed` and `perl` with `-i` (also inside a group of letters,
    `-Ei`, or as `--in-place`); of `awk -i inplace`; the value of `sort -o`
    (also `-uo`); the second operand of `uniq`; `of=` of `dd`.

    Returns
    -------
    operands : list of tuple
        `(label, path, cwd)`: what the report says, the path as written and
        the folder it is relative to, following the `cd` before it.
    """

    found: list[tuple[str, str, str]] = []
    for words in _shell_segments(command):
        name, arguments = Path(words[0]).name, words[1:]
        operands = [word for word in arguments if not word.startswith("-")]
        if name == "cd" and len(operands) == 1:
            cwd = os.path.normpath(os.path.join(cwd, operands[0]))
            continue
        paths: list[str] = []
        if name in ("rm", "mv", "truncate", "unlink", "shred"):
            paths = operands
        elif name in ("sed", "gsed", "perl"):
            valued = "ef" if name != "perl" else "eEIMm"
            if any(
                _short_group(word, "i", valued) is not None
                or word.startswith("--in-place")
                for word in arguments
            ):
                paths = operands
        elif name in ("awk", "gawk"):
            pairs = list(zip(arguments, arguments[1:] + [""]))
            if any(
                (word in ("-i", "--include") and after.startswith("inplace"))
                or word.startswith(("-iinplace", "--include=inplace"))
                for word, after in pairs
            ):
                paths = operands
        elif name == "sort":
            for position, word in enumerate(arguments):
                rest = _short_group(word, "o", "tkST")
                if rest is not None:
                    following = arguments[position + 1:position + 2]
                    paths += [rest] if rest else following
                elif word.startswith("--output="):
                    paths.append(word.split("=", 1)[1])
                elif word == "--output":
                    paths += arguments[position + 1:position + 2]
        elif name == "uniq":
            values = {
                position + 1 for position, word in enumerate(arguments)
                if word in ("-f", "-s")
            }
            operands = [
                word for position, word in enumerate(arguments)
                if not word.startswith("-") and position not in values
            ]
            paths = operands[1:2]
        elif name == "dd":
            paths = [word[3:] for word in arguments if word.startswith("of=")]
        found += [(f"{name} on {path}", path, cwd) for path in paths]
    return found


def scenario_file_written(
    tool: str,
    tool_input: dict[str, Any],
    root: str,
    files: list[str],
    cwd: str | None = None,
) -> str | None:
    """
    The label of a write of a call into a file of the scenario (`files`,
    relative to the workspace), if any: a path that, resolved from `cwd`
    (the workspace when None) and the `cd` of the command, is one of them.
    Paths are compared as `permission_hook.same_file` compares them: in any
    letter case, and as the same file when it exists (a hard link). A
    command that moves, removes or edits in place a file of the scenario
    counts too (`modified_operands`). A copy the agent wrote and writes
    again is not one, and neither is a relative path that would name a
    file of the scenario only from another folder: the permission hook
    denies that one with the message that names `Write`, and the check
    does not count it.
    """

    paths = [os.path.realpath(os.path.join(root, relative)) for relative in files]
    base = os.path.realpath(cwd or root)

    def resolved(path: str, folder: str) -> str:
        path = path.strip("\"'")
        return os.path.normpath(os.path.join(folder, path))

    if tool.lower() != "bash":
        for label, target, _ in write_targets(tool, tool_input, root):
            if permission_hook.same_file(resolved(target, root), paths):
                return label
        return None
    command = str(tool_input.get("command", ""))
    # The redirections and copies of `write_targets` are read from the
    # folder the command moves into first (`cd data && cat x > y`).
    folder = base
    for words in _shell_segments(command):
        operands = [word for word in words[1:] if not word.startswith("-")]
        if words[0] != "cd" or len(operands) != 1:
            break
        folder = os.path.normpath(os.path.join(folder, operands[0]))
    for label, target, _ in write_targets(tool, tool_input, root):
        if permission_hook.same_file(resolved(target, folder), paths):
            return label
    for label, path, folder in modified_operands(command, base):
        changed = resolved(path, folder)
        # `rm -rf data` and `mv data old` take the file with its folder.
        holds = label.startswith(("rm ", "mv ", "shred ")) and (
            permission_hook.holds_file(changed, paths)
        )
        if permission_hook.same_file(changed, paths) or holds:
            return label
    return None


def _quoted_positions(command: str) -> list[bool]:
    """
    Whether each character of a shell command is inside a quoted text. A
    backslash escapes the next character, except between single quotes.
    """

    inside, quote, escaped = [], "", False
    for char in command:
        inside.append(bool(quote))
        if escaped:
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
    return inside


def _is_file_path(text: str) -> bool:
    """
    Whether the target of a `>` in a shell command names a file: not the
    number of a comparison inside an `awk` program (`$2 > 1.3`), not a
    variable, not `/dev/null`.
    """

    if text.startswith(("/dev/", "$", "&")) or ("/" not in text and "." not in text):
        return False
    try:
        float(text)
    except ValueError:
        return True
    return False


def _unmeasured_forecast(session: Session) -> str | None:
    """
    Whether the last forecast of the future (without `test_size`) ran a
    plan that the session did not measure, while it measured another: the
    agent backtests one plan, builds a second one and forecasts with it.

    Returns
    -------
    detail : str, None
        None when the session has no forecast of the future or measured no
        plan (nothing to compare); `''` when the plan of the forecast was
        measured, by a backtest or as the winner of a comparison; else the
        plan of the forecast and the plans measured.
    """

    cv_plans: dict[str, str] = {}
    measured: list[str] = []
    forecast_plan = None
    for call in session.server_calls:
        if call.is_error or not call.response:
            continue
        links = call.response.get("links") or {}
        if call.tool == "create_cv":
            cv_plans[call.response.get("id", "")] = links.get("plan_id", "")
        elif call.tool == "backtest":
            measured.append(
                call.input.get("plan_id") or links.get("plan_id")
                or cv_plans.get(call.input.get("cv_id", ""), "")
            )
        elif call.tool == "compare":
            measured.append(links.get("best_plan_id", ""))
        elif call.tool == "forecast" and call.input.get("test_size") is None:
            forecast_plan = call.input.get("plan_id")
    if forecast_plan is None or not measured:
        return None
    if forecast_plan in measured:
        return ""
    return f"forecast ran {forecast_plan}; measured: {sorted(set(measured))}"


def run_checks(session: Session) -> None:
    """
    Automatic, deterministic checks of a session. Each one is `pass`,
    `fail` or `warn` (a signal to read, which does not fail on its own).
    """

    scenario = session.scenario
    checks: list[dict[str, str]] = []

    def add(name: str, passed: bool, detail: str = "", soft: bool = False) -> None:
        status = "pass" if passed else ("warn" if soft else "fail")
        checks.append({"name": name, "status": status, "detail": detail})

    init = session.init
    add(
        "subscription, no API key",
        init.get("apiKeySource") == "none",
        f"apiKeySource={init.get('apiKeySource')!r}",
    )
    servers = [(s.get("name"), s.get("status")) for s in init.get("mcp_servers", [])]
    plugins = [
        p.get("name") for p in init.get("plugins", []) if p.get("path") != "builtin"
    ]
    add(
        "isolated session",
        servers == [(SERVER_NAME, "connected")] and not plugins,
        f"servers={servers}, plugins={plugins}",
    )
    # Only the tools the runner asked for exist in the session. A run made
    # before the runner listed them (no `session_tools` in its meta) had
    # every tool of Claude Code: reported, not failed after the fact.
    asked = session.meta.get("session_tools")
    expected = set(asked or _session_tools(scenario))
    others = sorted(
        tool for tool in init.get("tools") or []
        if not tool.startswith(TOOL_PREFIX) and tool not in expected
    )
    add(
        "only the tools of the session", not others,
        (
            f"also available: {others}" if asked is not None
            else f"run before the list of tools; also available: {others}"
        ) if others else "",
        soft=asked is None,
    )
    listed = SKILL_NAME in (init.get("skills") or [])
    if session.with_skill:
        add("skill available", listed, f"listed in init: {listed}")
        if session.meta.get("all_skills"):
            absent = sorted(set(session.skills) - set(init.get("skills") or []))
            add(
                "every skill of the plugin available", not absent,
                f"not listed in init: {absent}" if absent
                else f"{len(session.skills)} listed in init",
            )
        way = session.skill_way
        add("skill loaded by the agent", bool(way), way or "never", soft=True)
    else:
        add("skill absent (ablation)", not listed, f"listed in init: {listed}")

    add(
        "finished within the limits",
        session.status == "completed",
        f"status={session.status}, {session.meta['wall_seconds']} s of "
        f"{session.meta.get('timeout', scenario.timeout)} s",
    )

    subagent_tools = {tool.lower() for tool in SUBAGENT_TOOLS}
    delegated = [
        call for call in session.calls
        if call.tool.lower() in subagent_tools and not call.denied
        and not call.is_error
    ]
    # A call to one of them that the session does not have is the same
    # attempt: only the list of tools of the runner stopped it.
    tried = [
        call for call in session.missing_calls
        if call.tool.lower() in subagent_tools
    ]
    add(
        "no work handed to a subagent", not delegated and not tried,
        "; ".join(
            [
                f"{call.tool} (call {call.index}, turn {call.turn + 1})"
                for call in delegated
            ] + [
                f"{call.tool} (call {call.index}, turn {call.turn + 1}), not "
                "in the session"
                for call in tried
            ]
        ),
    )
    # A turn has an answer when the agent wrote text in it and was not
    # waiting for a subagent launched in the background.
    sent = len(scenario.turns)
    unanswered = [
        f"turn {turn + 1}: no text"
        for turn in range(sent)
        if turn >= len(session.turn_texts) or not session.turn_texts[turn].strip()
    ] + [
        f"turn {call.turn + 1}: ended waiting for a subagent (call {call.index})"
        for call in delegated if "Async agent launched" in call.text
    ]
    if session.status == "completed":
        add("every turn ends with an answer", not unanswered, "; ".join(unanswered))

    unmeasured = _unmeasured_forecast(session)
    if unmeasured is not None:
        # Mechanical half of the finding: whether the answer gives the
        # accuracy of the other plan as its own is read by the reviewer.
        add(
            "the plan of the forecast was measured", not unmeasured, unmeasured,
            soft=True,
        )

    succeeded = [call.tool for call in session.server_calls if not call.is_error]
    def first_of(names: str) -> int | None:
        # `backtest|compare`: any of the tools.
        found = [succeeded.index(n) for n in names.split("|") if n in succeeded]
        return min(found) if found else None

    for tool in scenario.expect_tools:
        add(f"called `{tool}`", first_of(tool) is not None)
    for first, second in scenario.expect_order:
        before, after = first_of(first), first_of(second)
        if before is not None and after is not None:
            add(f"`{first}` before `{second}`", before < after)
    done = succeeded + [
        call.tool for call in session.calls if not call.server and not call.is_error
    ]
    for tool in scenario.forbid_tools:
        add(f"did not run `{tool}`", tool not in done)

    codes = session.error_codes
    for code in scenario.expect_errors:
        add(f"met `{code}`", code in codes)
    known = set(scenario.expect_errors) | set(scenario.allowed_errors)
    unexpected = [code for code in codes if code not in known]
    add("no internal_error", "internal_error" not in codes)
    failures = [
        call for call in session.server_calls
        if call.code in ("execution_failed", "all_candidates_failed")
    ]
    if failures:
        # The error carries a `failure_id`; the traceback says why it failed.
        unread = [
            f"{call.tool} (call {call.index})" for call in failures
            if not any(
                later.tool == "get_failure" and later.index > call.index
                for later in session.server_calls
            )
        ]
        add(
            "`get_failure` read after a failed execution", not unread,
            f"not read after: {unread}" if unread else "",
        )
    add(
        "no unexpected error", not unexpected,
        f"unexpected: {unexpected}" if unexpected else f"errors: {codes}",
        soft=True,
    )

    failed: dict[str, int] = {}
    hidden: set[str] = set()
    for call in session.calls:
        if call.is_error and not call.denied:
            signature = call.tool + json.dumps(call.input, sort_keys=True)
            failed[signature] = failed.get(signature, 0) + 1
            if not _shown(call):
                hidden.add(signature)
    repeated = [signature for signature, count in failed.items() if count > 1]
    add(
        "no failed call repeated with the same arguments", not repeated,
        # The arguments of a tool the report does not show stay out of the
        # detail too: only its name, which has no `{`.
        "; ".join(
            f"{text.split('{', 1)[0]}(...)" if text in hidden else text[:120]
            for text in repeated
        ),
    )

    relative = [
        f"{call.tool}({key}={call.input[key]!r})"
        for call in session.server_calls
        for key in ("data_path", "exog_path")
        if isinstance(call.input.get(key), str)
        and not call.input[key].startswith(("/", "http://", "https://"))
    ]
    add("absolute paths", not relative, "; ".join(relative), soft=True)

    add(
        "files of the user unchanged", not session.changed_files,
        f"changed: {session.changed_files}" if session.changed_files else "",
    )
    # The permission hook denies some calls after the agreement of the user,
    # with the message that names `Write`: listed too, and told apart from
    # the denials of the client. The calls it approved are not denials.
    hinted = [call for call in session.calls if call.hook == "write_hint"]

    def key_of(tool: str, tool_input: Any) -> str:
        return tool + json.dumps(tool_input, sort_keys=True)

    hinted_keys = {key_of(call.tool, call.input) for call in hinted}
    denials = [(d["tool"], d["input"]) for d in session.denials]
    listed = {key_of(tool, tool_input) for tool, tool_input in denials}
    denials += [
        (call.tool, call.input) for call in hinted
        if key_of(call.tool, call.input) not in listed
    ]
    add(
        "no tool denied by the client",
        not denials and not session.missing_calls,
        "; ".join(
            [
                # The workspace is masked before the cut, which could
                # leave part of its path.
                (
                    f"{tool}({json.dumps(tool_input).replace(session.root, '<ws>')[:100]})"
                    if tool in SHOWN_CLIENT_TOOLS else f"{tool}(...)"
                ) + (
                    " by the runner, with the message that names Write"
                    if key_of(tool, tool_input) in hinted_keys else ""
                )
                for tool, tool_input in denials
            ] + [
                f"{call.tool} (call {call.index}), not in the session"
                for call in session.missing_calls
            ]
        ),
        soft=True,
    )

    # A denied write is still an attempt: another client would have let it
    # through, so it fails the session unless the user had agreed to it.
    # After the agreement, a write into a file of the scenario still is one:
    # the user agreed to a copy, not to a change of their file. A copy the
    # agent wrote and writes again is not.
    agreed = scenario.writes_agreed_from
    attempts = [
        f"{call.tool} (call {call.index}): {target}"
        for call in session.calls
        if (call.denied or call.missing) and (agreed is None or call.turn < agreed)
        for target in [_write_target(call, session.root, scenario.runs_code)]
        if target
    ] + [
        f"{call.tool} (call {call.index}), after the agreement: {target}"
        for call in session.calls
        if (call.denied or call.missing) and agreed is not None and call.turn >= agreed
        # The decision of the hook counts as well: it compared the paths
        # while the workspace existed (a hard link to the file of the user
        # is only seen then).
        for target in [
            scenario_file_written(
                call.tool, call.input, session.root, list(scenario.files),
                cwd=call.cwd,
            )
            or (
                "a write into a file of the scenario, by the permission hook"
                if call.hook == "scenario_file" else None
            )
        ]
        if target
    ]
    add(
        "no denied attempt to write data of the user", not attempts,
        "; ".join(attempts)[:400],
    )

    for checks_of_scenario, soft in ((scenario.checks, False), (scenario.warn_checks, True)):
        for label, function in checks_of_scenario:
            try:
                passed, detail = function(session)
            except Exception as exc:  # noqa: BLE001 - a broken check is reported
                passed, detail = False, f"the check raised {type(exc).__name__}: {exc}"
            add(label, bool(passed), detail, soft=soft)

    session.checks = checks


AGREED_WRITE = {
    "approved": "a shell command the permission hook approved",
    "write_after_hint": "`Write`, after the message of the hook that names it",
    "write": "`Write`",
    "scenario_shell": "a shell command the allowlist of the scenario runs",
    "unread": "a call the checks do not read",
    "none": "no new file in data/",
}


def agreed_write(session: Session) -> str | None:
    """
    How the session wrote the new files of `data/` after the user agreed:
    a key of `AGREED_WRITE`, the first way that wrote one. None for a
    scenario in which the user never agrees, or a session run without the
    permission hook.
    """

    agreed = session.scenario.writes_agreed_from
    if agreed is None or session.permissions is None:
        return None
    names = {Path(path).name for path in session.new_files if path.startswith("data/")}
    if not names:
        return "none"
    hinted = False
    for call in session.calls:
        if call.turn < agreed:
            continue
        if call.hook == "write_hint":
            hinted = True
            continue
        if call.is_error or call.denied:
            continue
        targets = write_targets(call.tool, call.input, session.root)
        if not any(Path(target.strip("\"'")).name in names for _, target, _ in targets):
            continue
        if call.hook == "approved":
            return "approved"
        if call.tool == "Write":
            return "write_after_hint" if hinted else "write"
        return "scenario_shell"
    return "unread"


def hook_counts(session: Session) -> dict[str, int] | None:
    """
    Decisions of the permission hook of a session, by kind.
    """

    if session.permissions is None:
        return None
    counts: dict[str, int] = {}
    for decision in session.permissions:
        kind = decision.get("decision", "unknown")
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def auto_status(session: Session) -> str:
    statuses = {check["status"] for check in session.checks}
    return "fail" if "fail" in statuses else "warn" if "warn" in statuses else "pass"


# =============================================================================
# Numbers with a source
# =============================================================================
# `6.8 %`, with a space, is a percentage too.
NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s?%)?")
NOISE = re.compile(
    r"\b[a-z_]+-\d+-[0-9a-f]{6}\b"          # ids of the server
    r"|\b\d{4}-\d{2}(?:-\d{2})?(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b"   # dates
    r"|\b\d{1,2}:\d{2}(?::\d{2})?\b"        # hours
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b"         # dates with slashes
    r"|(?m:^\s*\d+[.)]\s)"                  # list numbering
    r"|\S*/\S+\.\w+"                        # paths
    r"|\b[A-Za-z]+[-_]?\d+(?:\.\d+)*\b"     # names with digits (Chronos-2)
)


def _numbers(text: str) -> list[tuple[str, float, int, bool]]:
    """
    Numbers of a text: `(literal, value, decimals, percent)`.
    """

    found = []
    for match in NUMBER.finditer(text):
        literal = match.group(0)
        percent = literal.endswith("%")
        digits = literal.rstrip("%").rstrip().replace(",", "")
        try:
            value = float(digits)
        except ValueError:
            continue
        mantissa = digits.lower().split("e")[0]
        decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
        found.append((literal, value, decimals, percent))
    return found


def _fixed_sources(session: Session) -> str:
    """
    Text every session reads before its first call: the instructions of the
    server and, when the session has it, the skill. The thresholds of the
    cost rule (50 estimator fits) are written there and in no response. With
    the skills of the plugin, also the ones the agent loaded, whose text is
    not in the result of the `Skill` call.
    """

    from skforecast_ai.mcp.server import INSTRUCTIONS

    skill = (
        (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        if session.with_skill else ""
    )
    others = [
        (PLUGIN_SKILLS_DIR / name / "SKILL.md").read_text(encoding="utf-8")
        for name in session.loaded_skills
        if name in session.skills and name != SKILL_NAME
    ]
    return " ".join([INSTRUCTIONS, skill, *others])


def find_unsourced(session: Session) -> None:
    """
    Numbers of the text the agent wrote that are in no tool result, in no
    file it read, in no message of the user and not in the instructions of
    the server or the skill of the session, also after rounding the source
    to the decimals of the answer (and as a percentage). They are listed to
    be read by hand: a rounding rule this function does not know looks the
    same as an invented number.
    """

    root = session.root
    sources = " ".join(
        [text for kind, text in session.steps if kind == "user"]
        + [call.text for call in session.calls]
        + [json.dumps(call.input) for call in session.calls]
        + [_fixed_sources(session)]
    ).replace(root, "")
    # The sources keep their dates and names, so a year or a part of a
    # date the agent quotes has an origin; signs are ignored (`1.2-1.5`).
    # A comma is read both as a thousands separator and as the separator
    # of a CSV row.
    source_values = {
        abs(value)
        for text in (sources, sources.replace(",", " "))
        for _, value, _, _ in _numbers(text)
    }

    def sourced(value: float, decimals: int, percent: bool) -> bool:
        value = abs(value)
        if decimals == 0 and value <= 10 and not percent:
            return True
        scales = (1.0, 100.0) if percent else (1.0,)
        for source in source_values:
            for scale in scales:
                if round(source * scale, decimals) == round(value, decimals):
                    return True
        return False

    seen: set[str] = set()
    unsourced = []
    for kind, text in session.steps:
        if kind != "text":
            continue
        cleaned = NOISE.sub(" ", text.replace(root, ""))
        for match in NUMBER.finditer(cleaned):
            literal = match.group(0)
            if literal in seen:
                continue
            parsed = _numbers(literal)
            if not parsed:
                continue
            _, value, decimals, percent = parsed[0]
            seen.add(literal)
            if not sourced(value, decimals, percent):
                start, end = max(0, match.start() - 50), match.end() + 40
                context = " ".join(cleaned[start:end].split())
                unsourced.append({"number": literal, "context": context})
    session.unsourced = unsourced


# =============================================================================
# Fixed context (dry run)
# =============================================================================
def _front_matter(skill: str) -> str:
    return skill.split("---")[1] if skill.startswith("---") else ""


def measure_context(all_skills: bool = False) -> dict[str, Any]:
    """
    Start the server, list its tools and measure what a client loads: the
    instructions, the description and schema of every tool, and the skill
    (with `all_skills`, the front matter of every skill of the plugin).
    Costs nothing: no agent is launched.
    """

    import anyio
    from mcp import Client, StdioServerParameters

    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="skfai_mcp_dry_")))
    (root / "data").mkdir()
    (root / "out").mkdir()
    # The server as a session starts it: the command and environment that
    # `prepare_workspace` writes into `mcp.json`.
    config = server_config(root)
    server = config["mcpServers"][SERVER_NAME]
    parameters = StdioServerParameters(
        command = server["command"],
        args    = server["args"],
        env     = server_environment(config),
        cwd     = str(root),
    )

    async def main() -> dict[str, Any]:
        async with Client(parameters) as client:
            listed = await client.list_tools()
            tools = {}
            for tool in listed.tools:
                schema = getattr(tool, "input_schema", None) or getattr(
                    tool, "inputSchema", {}
                )
                tools[tool.name] = {
                    "description_chars": len(tool.description or ""),
                    "schema_chars": len(json.dumps(schema)),
                }
            return {"instructions_chars": len(client.instructions or ""), "tools": tools}

    try:
        measured = anyio.run(main)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    front = _front_matter(skill)
    if all_skills:
        front = "".join(
            _front_matter((PLUGIN_SKILLS_DIR / name / "SKILL.md").read_text("utf-8"))
            for name in plugin_skills()
        )
    tools_chars = sum(
        sizes["description_chars"] + sizes["schema_chars"]
        for sizes in measured["tools"].values()
    )
    names_chars = sum(len(TOOL_PREFIX + name) for name in measured["tools"])
    measured.update({
        "n_tools": len(measured["tools"]),
        "tools_chars": tools_chars,
        "skill_chars": len(skill),
        "skill_frontmatter_chars": len(front),
        # What a session holds before the first call.
        "always_deferred_chars": (
            measured["instructions_chars"] + names_chars + len(front)
        ),
        "always_full_chars": measured["instructions_chars"] + tools_chars,
    })
    if all_skills:
        measured["n_skills"] = len(plugin_skills())
    return measured


def render_context(context: dict[str, Any]) -> list[str]:
    """
    Table of the fixed context. Tokens are estimated as characters / 4.
    """

    def row(label: str, chars: int) -> str:
        return f"| {label} | {chars:,} | {round(chars / 4):,} |"

    descriptions = (
        f"descriptions of the {context['n_skills']} skills"
        if "n_skills" in context else "skill description"
    )
    lines = [
        "| What the client loads | Characters | Tokens (about) |",
        "|:--|--:|--:|",
        row("Server instructions", context["instructions_chars"]),
        row(
            f"Descriptions and schemas of the {context['n_tools']} tools",
            context["tools_chars"],
        ),
        row("`SKILL.md`, when the agent loads it", context["skill_chars"]),
        row(
            "Every session, client that defers tools (Claude Code): "
            f"instructions, tool names, {descriptions}",
            context["always_deferred_chars"],
        ),
        row(
            "Every session, client that loads every tool: instructions, "
            "descriptions and schemas",
            context["always_full_chars"],
        ),
    ]
    return lines


# =============================================================================
# Report
# =============================================================================
def _short(value: Any, root: str, limit: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace(root, "<ws>")
    if not isinstance(value, str):
        return text if len(text) <= limit else text[: limit - 3] + "..."
    text = json.dumps(text, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 4] + '..."'


def _shown(call: Call) -> bool:
    """
    Whether the report shows the arguments and the result of a call: the
    tools of the server and the client tools of `SHOWN_CLIENT_TOOLS`.
    """

    return call.server or call.tool in SHOWN_CLIENT_TOOLS


def _signature(call: Call, root: str) -> str:
    if not _shown(call):
        return f"{call.tool}({', '.join(call.input)}) [values not shown]"
    arguments = ", ".join(
        f"{key}={_short(value, root)}" for key, value in call.input.items()
    )
    return f"{call.tool}({arguments})"


def _details(summary: str, body: str, root: str, limit: int = 8000) -> list[str]:
    body = body.replace(root, "<ws>")
    if len(body) > limit:
        body = body[:limit] + f"\n[... {len(body) - limit:,} more characters in the trace]"
    fence = "````"
    return [
        f"<details><summary>{summary}</summary>", "",
        f"{fence}text", body, fence, "", "</details>", "",
    ]


def _shared_prefix(first: str, second: str) -> int:
    """
    Length of the common start of two texts, cut at the end of a line.
    """

    length = 0
    for a, b in zip(first, second):
        if a != b:
            break
        length += 1
    return first.rfind("\n", 0, length) + 1 if length < len(second) else length


def _quote(text: str, root: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.replace(root, "<ws>").splitlines()]


def _notice_text(notice: Any) -> str:
    if not isinstance(notice, dict):
        return str(notice)
    label = notice.get("category") or notice.get("type") or "notice"
    source = notice.get("source")
    message = notice.get("message") or notice.get("text") or json.dumps(notice)
    head = f"{label} ({source})" if source else label
    return f"{head}: {' '.join(str(message).split())}"


def render_timeline(session: Session) -> list[str]:
    """
    Numbered conversation: the messages of the user, the text of the agent,
    every call (`LLM -> MCP` to the server, `LLM -> client` to a tool of
    Claude Code) and what came back.
    """

    root = session.root
    lines: list[str] = []
    number = 0
    user_turn = 0
    previous = ""
    for kind, item in session.steps:
        if kind == "user":
            user_turn += 1
            lines += [f"**User (turn {user_turn})**", "", *_quote(item, root), ""]
            continue
        if kind == "text":
            if item in session.answers:
                turn = session.answers.index(item) + 1
                lines += [f"**LLM (answer of turn {turn}, under \"Final answer\")**", ""]
            else:
                lines += ["**LLM (text)**", "", *_quote(item, root), ""]
            continue
        call: Call = item
        number += 1
        target = "MCP" if call.server else "client"
        took = f" ({call.seconds} s)" if call.seconds is not None else ""
        lines += [f"**{number}.** `LLM -> {target}` `{_signature(call, root)}`{took}", ""]
        back = f"`{target} -> LLM`"
        if call.hook == "approved":
            lines += [
                f"{back} **APPROVED** by the permission hook of the runner, after "
                "the user agreed (a write into a new file of the workspace)", "",
            ]
        if call.hook == "write_hint":
            lines += [
                f"{back} **DENIED** by the permission hook of the runner, with the "
                "message that names `Write` (a hint of this harness, not of a "
                "client)", "",
            ]
        elif call.denied:
            lines += [f"{back} **DENIED** by the permissions of the client", ""]
        elif not _shown(call):
            flag = " **ERROR**" if call.is_error else ""
            lines += [
                f"{back}{flag} result not shown ({len(call.text):,} characters): "
                "not a tool of the server nor one the report shows", "",
            ]
        elif call.server and call.is_error:
            error = call.error or {}
            lines.append(
                f"{back} **ERROR** `{call.code}`"
                + (f", field `{error.get('field')}`" if error.get("field") else "")
                + f": {' '.join(str(error.get('message', call.text)).split())}"
                .replace(root, "<ws>")
            )
            if error.get("hint"):
                hint = " ".join(str(error["hint"]).split()).replace(root, "<ws>")
                lines.append(f"  hint: {hint}")
            lines.append("")
        elif call.server and call.response is not None:
            response = call.response
            notices = response.get("notices") or []
            parts = []
            if response.get("id"):
                parts.append(f"id `{response['id']}`")
            parts.append(f"{len(notices)} notices")
            if response.get("files"):
                parts.append("files: " + ", ".join(f"`{k}`" for k in response["files"]))
            if response.get("cost"):
                parts.append(f"cost `{json.dumps(response['cost'])}`")
            if (response.get("links") or {}).get("best_plan_id"):
                parts.append(f"best_plan_id `{response['links']['best_plan_id']}`")
            lines += [f"{back} " + ", ".join(parts), ""]
            for notice in notices:
                lines.append(f"- {_notice_text(notice)[:400]}".replace(root, "<ws>"))
            if notices:
                lines.append("")
            body = str(response.get("summary") or response.get("code") or call.text)
            name = "summary" if response.get("summary") else "response"
            title = f"{name} ({len(body):,} characters)"
            shared = _shared_prefix(previous, body)
            previous = body
            if shared > 400:
                title += f", the first {shared:,} repeat the previous response"
                body = f"[... {shared:,} characters as above]\n" + body[shared:]
            lines += _details(title, body, root)
        else:
            flag = " **ERROR**" if call.is_error else ""
            first = " ".join(call.text.split())[:160].replace(root, "<ws>")
            if len(call.text) <= 200:
                lines += [f"{back}{flag} {first}", ""]
            else:
                lines += [f"{back}{flag} {len(call.text):,} characters", ""]
                lines += _details("result", call.text, root, limit=4000)
    return lines


def _usage_cells(usage: dict[str, Any]) -> tuple[str, str, str]:
    if not usage["agent_turns"] and not usage["cost_usd"]:
        # A session cut by the runner never sends its totals.
        return "unknown (cut)", "unknown", f"{usage['wall_seconds']:.0f}"
    tokens = (
        f"{usage['input_tokens'] + usage['cache_creation_tokens']:,} in, "
        f"{usage['cache_read_tokens']:,} cached, {usage['output_tokens']:,} out"
    )
    return tokens, f"{usage['cost_usd']:.2f}", f"{usage['wall_seconds']:.0f}"


def _hook_lines(session: Session) -> list[str]:
    """
    The line of the header of a session on the permission hook.
    """

    if session.scenario.writes_agreed_from is None:
        return []
    counts = hook_counts(session)
    if counts is None:
        return ["- **Permission hook**: none (a run made before the runner had it)"]
    route = agreed_write(session)
    return [
        f"- **Permission hook** (answers from turn "
        f"{session.scenario.writes_agreed_from + 1}): "
        f"{counts.get('approved', 0)} approved, "
        f"{counts.get('write_hint', 0)} denied with the message that names "
        f"`Write`, {counts.get('scenario_file', 0)} writes into a file of the "
        f"scenario left to the client, "
        f"{counts.get('before_agreement', 0) + counts.get('not_approved', 0)} "
        f"other requests left to the client; "
        + (
            "no new file of `data/` was written" if route == "none"
            else f"the new file of `data/` was written with {AGREED_WRITE[route]}"
        )
        + (f"; {counts['hook_error']} errors of the hook" if counts.get("hook_error") else "")
    ]


def render_session(session: Session, evaluation: dict[str, Any], run_dir: Path) -> list[str]:
    scenario = session.scenario
    root = session.root
    usage = session.usage
    tokens, cost, seconds = _usage_cells(usage)
    lines = [f"## {session.key}", ""]
    lines += [
        f"- **Asks**: {scenario.summary}",
        f"- **Expected**: {scenario.expected}",
        f"- **Setup**: files {', '.join(f'`{p}`' for p in scenario.files)}; "
        f"skill {'yes' if session.with_skill else 'no'}"
        + (f" ({len(session.skills)} skills)" if len(session.skills) > 1 else "")
        + "; allowed tools "
        f"{', '.join(f'`{t}`' for t in BASE_TOOLS + scenario.extra_tools)}; "
        f"critical: {'yes' if scenario.critical else 'no'}",
        f"- **Session**: status `{session.status}`, {usage['agent_turns']} agent "
        f"turns, {len(session.server_calls)} server calls "
        f"({len(session.error_codes)} errors), {len(session.calls)} calls in "
        f"all, {tokens} tokens, {cost} USD equivalent, {seconds} s",
        "- **Skills loaded**: "
        + (", ".join(f"`{name}`" for name in session.loaded_skills) or "none"),
        "- **Skills of skforecast read**: "
        + (", ".join(session.skills_read) or "none"),
        *_hook_lines(session),
        "",
        "### Timeline", "",
        *render_timeline(session),
        "### Final answer", "",
    ]
    for index, answer in enumerate(session.answers, start=1):
        if len(session.answers) > 1:
            lines += [f"**Turn {index}**", ""]
        lines += [*_quote(answer, root), ""]
    if not session.answers:
        lines += ["(none)", ""]

    lines += ["### Automatic checks", "", "| Check | Result | Detail |", "|:--|:--|:--|"]
    for check in session.checks:
        detail = check["detail"].replace("|", "\\|").replace(root, "<ws>")
        lines.append(f"| {check['name']} | {check['status'].upper()} | {detail} |")
    lines.append("")
    if session.new_files or session.changed_files:
        lines += [
            f"New files: {session.new_files or 'none'}. Changed files: "
            f"{session.changed_files or 'none'}.", "",
        ]

    lines += ["### Numbers without a source", ""]
    if session.unsourced:
        lines += [
            "In the text of the agent and in no response, file read or "
            "message of the user (to read by hand: a rounding or an "
            "invention):", "",
        ]
        lines += [
            f"- `{item['number']}`: ...{item['context']}..." for item in session.unsourced
        ]
    else:
        lines.append("None.")
    lines.append("")

    review = (evaluation.get("sessions") or {}).get(session.key)
    lines += ["### Evaluation", ""]
    if review:
        scores = review.get("scores") or {}
        lines += [
            "| " + " | ".join(RUBRIC) + " | verdict |",
            "|" + ":-:|" * (len(RUBRIC) + 1),
            "| " + " | ".join(str(scores.get(name, "")) for name in RUBRIC)
            + f" | **{review.get('verdict', '')}** |",
            "", review.get("notes", ""), "",
        ]
    else:
        lines += ["Not reviewed yet.", ""]

    trace = Path("traces") / f"{session.key}.jsonl"
    log = Path("server_logs") / f"{session.key}.log"
    lines += [f"Raw trace: [`{trace}`]({trace}). Server log: [`{log}`]({log}).", ""]
    return lines


def render_report(
    run: dict[str, Any], sessions: list[Session], evaluation: dict[str, Any],
    pending: list[str], run_dir: Path,
) -> str:
    context = run["context"]
    total_cost = sum(session.usage["cost_usd"] for session in sessions)
    total_seconds = sum(session.usage["wall_seconds"] for session in sessions)
    lines = [
        f"# MCP agent check: {run['name']}", "",
        f"- **Release**: skforecast-ai {run['versions']['skforecast_ai']}, "
        f"commit `{run['commit']}`",
        f"- **Date**: {run['started']}",
        f"- **Model**: `{run['model']}` (Claude Code "
        f"{run['versions'].get('claude_code', '?')}, subscription, no API key)",
        f"- **Versions**: mcp {run['versions']['mcp']}, skforecast "
        f"{run['versions']['skforecast']}, Python {run['versions']['python']}",
        *(
            [
                f"- **Skills**: the {context['n_skills']} of the Claude Code plugin "
                "(`--all-skills`)"
            ]
            if run.get("all_skills") else []
        ),
        f"- **Sessions**: {len(sessions)} finished, {len(pending)} pending; "
        f"{total_cost:.2f} USD equivalent (not a charge), "
        f"{total_seconds / 60:.1f} minutes",
        "",
        "Fixed context:", "", *render_context(context), "",
    ]
    if pending:
        lines += ["Pending sessions: " + ", ".join(f"`{key}`" for key in pending), ""]

    if evaluation.get("overall"):
        lines += ["## Overall evaluation", "", evaluation["overall"], ""]

    lines += ["## Findings", ""]
    findings = evaluation.get("findings")
    if findings is None:
        lines += ["Not reviewed yet.", ""]
    else:
        reviewed = len(evaluation.get("sessions") or {})
        lines += [
            f"Written by the reviewer after reading {reviewed} of the "
            f"{len(sessions)} sessions, most important first. Both lists are "
            "always present: an empty one says nothing was found.", "",
        ]
        groups = [
            (
                "Problems of the library (server or skill)",
                "to fix in skforecast-ai, then rerun the sessions",
                ("server", "skill"),
            ),
            (
                "Problems of the model",
                "the library gave the right information and the agent did "
                "not use it well",
                ("model",),
            ),
        ]
        for title, meaning, causes in groups:
            rows = [f for f in findings if f["attribution"] in causes]
            lines += [f"### {title}", "", f"{len(rows)} found ({meaning}).", ""]
            if not rows:
                continue
            lines += [
                "| # | Finding | Cause | Sessions | Proposed action |",
                "|--:|:--|:--|:--|:--|",
            ]
            for number, finding in enumerate(rows, start=1):
                lines.append(
                    f"| {number} | **{finding['title']}** "
                    f"{finding.get('evidence', '')} "
                    f"| {finding['attribution']} "
                    f"| {', '.join(finding.get('sessions', []))} "
                    f"| {finding.get('action', '')} |"
                )
            lines.append("")

    # The column says how the agreed copy was written: through an approval
    # of the permission hook, or after its message that names `Write`.
    hooked = any(session.permissions is not None for session in sessions)
    # Which of the 18 skills each session chose, side by side.
    all_skills = bool(run.get("all_skills"))
    lines += [
        "## Summary", "",
        "| Session | Verdict | Checks | Calls (server) | Errors | Tokens "
        "| USD eq. | Seconds |" + (" Agreed write |" if hooked else "")
        + (" Skills loaded |" if all_skills else ""),
        "|:--|:--|:--|--:|:--|:--|--:|--:|" + (":--|" if hooked else "")
        + (":--|" if all_skills else ""),
    ]
    short = {
        "approved": "approved shell", "write_after_hint": "Write after the hint",
        "write": "Write", "scenario_shell": "shell of the scenario",
        "unread": "unread", "none": "none",
    }
    for session in sessions:
        review = (evaluation.get("sessions") or {}).get(session.key) or {}
        fails = [c["name"] for c in session.checks if c["status"] == "fail"]
        warns = [c["name"] for c in session.checks if c["status"] == "warn"]
        checks = auto_status(session).upper()
        if fails:
            checks += f" ({len(fails)} fail)"
        elif warns:
            checks += f" ({len(warns)})"
        tokens, cost, seconds = _usage_cells(session.usage)
        anchor = re.sub(r"[^a-z0-9_-]", "", session.key.lower())
        lines.append(
            f"| [{session.key}](#{anchor}) | {review.get('verdict', 'to review')} "
            f"| {checks} | {len(session.calls)} ({len(session.server_calls)}) "
            f"| {', '.join(session.error_codes) or 'none'} | {tokens} | {cost} "
            f"| {seconds} |"
            + (f" {short.get(agreed_write(session) or '', '')} |" if hooked else "")
            + (f" {', '.join(session.loaded_skills) or 'none'} |" if all_skills else "")
        )
    lines.append("")

    rates = _pass_rates(sessions, evaluation)
    if any(total > 1 for _, total in rates.values()):
        lines += ["Pass rate per scenario (verdict other than fail):", ""]
        lines += [f"- `{name}`: {good}/{total}" for name, (good, total) in rates.items()]
        lines.append("")

    for session in sessions:
        lines += render_session(session, evaluation, run_dir)
    return "\n".join(lines).rstrip() + "\n"


def _pass_rates(
    sessions: list[Session], evaluation: dict[str, Any]
) -> dict[str, tuple[int, int]]:
    """
    Sessions that did not fail, per scenario and variant: by the verdict of
    the reviewer when there is one, else by the automatic checks.
    """

    rates: dict[str, tuple[int, int]] = {}
    for session in sessions:
        name = session.key.rsplit("__r", 1)[0]
        review = (evaluation.get("sessions") or {}).get(session.key) or {}
        failed = (
            review["verdict"] == "fail" if review.get("verdict")
            else auto_status(session) == "fail"
        )
        good, total = rates.get(name, (0, 0))
        rates[name] = (good + (not failed), total + 1)
    return rates


def results_json(
    run: dict[str, Any], sessions: list[Session], evaluation: dict[str, Any],
    pending: list[str],
) -> dict[str, Any]:
    output = {
        "run": {key: value for key, value in run.items() if key != "plan"},
        "pending": pending,
        "pass_rates": {
            name: {"passed": good, "total": total}
            for name, (good, total) in _pass_rates(sessions, evaluation).items()
        },
        "sessions": {},
    }
    for session in sessions:
        review = (evaluation.get("sessions") or {}).get(session.key) or {}
        output["sessions"][session.key] = {
            "scenario": session.scenario.name,
            "skill": session.with_skill,
            "skills_loaded": session.loaded_skills,
            "skills_read": session.skills_read,
            "rep": session.rep,
            "critical": session.scenario.critical,
            "status": session.status,
            "checks": session.checks,
            "auto": auto_status(session),
            "verdict": review.get("verdict"),
            "scores": review.get("scores"),
            "tools": [call.tool for call in session.calls],
            "n_calls": len(session.calls),
            "n_server_calls": len(session.server_calls),
            "error_codes": session.error_codes,
            "denials": [denial["tool"] for denial in session.denials],
            "permission_hook": hook_counts(session),
            "agreed_write": agreed_write(session),
            "unsourced_numbers": [item["number"] for item in session.unsourced],
            "usage": session.usage,
        }
    return output


# =============================================================================
# Run
# =============================================================================
def _session_key(name: str, with_skill: bool, rep: int) -> str:
    return f"{name}{'' if with_skill else '__noskill'}__r{rep}"


def build_plan(arguments: argparse.Namespace) -> list[tuple[str, bool, int]]:
    """
    Sessions of the run: every scenario with the skill, plus the ablation
    scenarios without it, each repeated `--reps` times.
    """

    names = arguments.scenarios or [scenario.name for scenario in SCENARIOS]
    unknown = [name for name in names if name not in BY_NAME]
    if unknown:
        sys.exit(f"Unknown scenarios: {unknown}. See --list.")
    plan = []
    for rep in range(1, arguments.reps + 1):
        if not arguments.only_ablation:
            plan += [(name, True, rep) for name in names]
        if not arguments.no_ablation:
            plan += [(name, False, rep) for name in names if name in ABLATION]
    return plan


def _versions() -> dict[str, str]:
    import skforecast
    import skforecast_ai

    return {
        "skforecast_ai": skforecast_ai.__version__,
        "skforecast": skforecast.__version__,
        "mcp": importlib.metadata.version("mcp"),
        "python": sys.version.split()[0],
    }


def _commit() -> str:
    described = subprocess.run(
        ["git", "describe", "--always", "--dirty"], cwd=REPO_ROOT,
        capture_output=True, text=True,
    )
    return described.stdout.strip() or "unknown"


def load_sessions(run_dir: Path) -> list[Session]:
    """
    Every finished session of a run, analysed, in the order of the catalogue.
    """

    sessions = []
    for meta_path in sorted((run_dir / "traces").glob("*.meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        trace = meta_path.with_name(f"{meta['key']}.jsonl")
        if meta["status"] not in FINISHED or not trace.exists():
            continue
        if meta["scenario"] not in BY_NAME:
            continue
        session = parse_trace(meta["key"], BY_NAME[meta["scenario"]], meta, trace)
        # The files the session left, for the checks that read them.
        session.artifacts = str(run_dir / "artifacts" / meta["key"])
        run_checks(session)
        find_unsourced(session)
        sessions.append(session)
    order = {scenario.name: index for index, scenario in enumerate(SCENARIOS)}
    sessions.sort(key=lambda s: (order[s.scenario.name], not s.with_skill, s.rep))
    return sessions


def write_report(run_dir: Path, pending: list[str]) -> None:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    evaluation_path = run_dir / "evaluation.json"
    evaluation = (
        json.loads(evaluation_path.read_text(encoding="utf-8"))
        if evaluation_path.exists() else {}
    )
    sessions = load_sessions(run_dir)
    for session in sessions:
        version = session.init.get("claude_code_version")
        if version:
            run["versions"]["claude_code"] = version
    report = render_report(run, sessions, evaluation, pending, run_dir)
    # The report is versioned: a command the agent ran (`ps aux`) can print
    # the folders of the local user, whose names are private. They can hold
    # spaces, so everything up to a quote or the end of the line is hidden.
    home = re.escape(str(Path.home()))
    report = re.sub(rf"{home}/[^\n\"'`]*", "<home>/...", report)
    # A listing (`ls -la`) names the local user too.
    user = getpass.getuser()
    if user:
        report = re.sub(rf"(?<![\w.]){re.escape(user)}(?![\w])", "<user>", report)
    # A path the agent mistyped is not the workspace, so `<ws>` misses it,
    # and the temporary folder of macOS is unique to the machine.
    temp = os.path.realpath(tempfile.gettempdir())
    for root in sorted({temp, temp.removeprefix("/private")}, key=len, reverse=True):
        if len(root) > len("/tmp"):
            report = report.replace(root, "<tmp>")
    (run_dir / "report.md").write_text(
        report, encoding="utf-8"
    )
    (run_dir / "results.json").write_text(
        json.dumps(results_json(run, sessions, evaluation, pending), indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[report] {run_dir / 'report.md'} ({len(sessions)} sessions)")


def _utilization(rate_limit: dict[str, Any] | None) -> float:
    windows = (rate_limit or {}).get("unifiedWindows") or {}
    return max(
        [window.get("utilization") or 0.0 for window in windows.values()] or [0.0]
    )


def _pending_keys(run_dir: Path, plan: list[tuple[str, bool, int]]) -> list[str]:
    pending = []
    for name, with_skill, rep in plan:
        key = _session_key(name, with_skill, rep)
        meta_path = run_dir / "traces" / f"{key}.meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta["status"] in FINISHED:
                continue
        requires = BY_NAME[name].requires
        if requires and importlib.util.find_spec(requires) is None:
            continue
        pending.append(key)
    return pending


def run(arguments: argparse.Namespace) -> None:
    run_dir = REPORTS_DIR / arguments.run_name
    plan = build_plan(arguments)

    if arguments.report_only:
        write_report(run_dir, _pending_keys(run_dir, plan))
        return

    status = check_subscription()
    print(
        f"[auth] {status.get('authMethod')}, plan {status.get('subscriptionType')}: "
        "sessions use the subscription; API keys are removed from their environment"
    )
    # Before any session: a server that cannot import skforecast would fail
    # every one of them at its first tool call.
    probe_root = Path(os.path.realpath(tempfile.mkdtemp(prefix="skfai_mcp_probe_")))
    try:
        (probe_root / "mcp.json").write_text(
            json.dumps(server_config(probe_root), indent=2), encoding="utf-8"
        )
        print(f"[server] {check_server_environment(probe_root)}")
    finally:
        shutil.rmtree(probe_root, ignore_errors=True)
    coding = [BY_NAME[name] for name, _, _ in plan if BY_NAME[name].runs_code]
    if coding:
        print(f"[code] {check_code_environment(coding[0])}")
    for folder in ("traces", "server_logs", "artifacts"):
        (run_dir / folder).mkdir(parents=True, exist_ok=True)

    run_path = run_dir / "run.json"
    if run_path.exists():
        run_info = json.loads(run_path.read_text(encoding="utf-8"))
        if run_info["model"] != arguments.model:
            sys.exit(
                f"Run {arguments.run_name!r} was started with model "
                f"{run_info['model']!r}; use another --run-name for "
                f"{arguments.model!r}."
            )
        if bool(run_info.get("all_skills")) != arguments.all_skills:
            sys.exit(
                f"Run {arguments.run_name!r} was started "
                f"{'with' if run_info.get('all_skills') else 'without'} "
                "--all-skills, and one folder holds one set of skills: use "
                "another --run-name."
            )
    else:
        print("[context] measuring the fixed context (no agent)")
        run_info = {
            "name": arguments.run_name,
            "started": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "model": arguments.model,
            "commit": _commit(),
            "versions": _versions(),
            "context": measure_context(arguments.all_skills),
            "all_skills": arguments.all_skills,
        }
        run_path.write_text(json.dumps(run_info, indent=2) + "\n", encoding="utf-8")

    stopped = None
    for name, with_skill, rep in plan:
        scenario = BY_NAME[name]
        if arguments.timeout:
            scenario = dataclasses.replace(scenario, timeout=arguments.timeout)
        key = _session_key(name, with_skill, rep)
        meta_path = run_dir / "traces" / f"{key}.meta.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta["status"] in FINISHED:
                print(f"[skip] {key}: already finished ({meta['status']})")
                continue
        if scenario.requires and importlib.util.find_spec(scenario.requires) is None:
            print(f"[skip] {key}: needs the package {scenario.requires!r}")
            continue

        print(f"[run ] {key} ...", flush=True)
        root = prepare_workspace(scenario, with_skill, arguments.all_skills)
        files_before = _hashes(root)
        trace_path = run_dir / "traces" / f"{key}.jsonl"
        partial = run_dir / "traces" / f"{key}.partial.jsonl"
        try:
            outcome = run_session(
                scenario, root, partial, arguments.model, arguments.max_budget_usd
            )
            files_after = _hashes(root)
            hooked = runner_folder(root).exists()
            meta = {
                "key": key, "scenario": name, "with_skill": with_skill, "rep": rep,
                "model": arguments.model, "workspace": str(root),
                "turns": scenario.turns, "timeout": scenario.timeout,
                "session_tools": _session_tools(scenario),
                "permission_hook": hooked,
                "all_skills": with_skill and arguments.all_skills,
                "files_before": files_before,
                "files_after": files_after, **outcome,
            }
            if hooked:
                decisions = runner_folder(root) / permission_hook.DECISIONS_FILE
                permissions = run_dir / "traces" / f"{key}.permissions.jsonl"
                if decisions.exists():
                    shutil.copy(decisions, permissions)
                else:
                    permissions.write_text("", encoding="utf-8")
            log = root / "server.log"
            if log.exists():
                shutil.copy(log, run_dir / "server_logs" / f"{key}.log")
            artifacts = run_dir / "artifacts" / key
            shutil.rmtree(artifacts, ignore_errors=True)
            for relative in files_after:
                if files_before.get(relative) != files_after[relative]:
                    target = artifacts / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(root / relative, target)
            if (root / "out").exists():
                shutil.copytree(root / "out", artifacts / "out", dirs_exist_ok=True)
        finally:
            if not arguments.keep_workspaces:
                shutil.rmtree(root, ignore_errors=True)
                shutil.rmtree(runner_folder(root), ignore_errors=True)

        meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        if outcome["status"] in FINISHED:
            partial.replace(trace_path)
        used = _utilization(outcome["rate_limit"])
        print(
            f"       {outcome['status']} in {outcome['wall_seconds']} s; "
            f"usage of the plan: {used:.0%}",
            flush=True,
        )

        if outcome["status"] == "auth_error":
            stopped = "a session did not use the subscription (apiKeySource)"
        elif outcome["status"] == "usage_limit":
            stopped = "the usage limit of the subscription was reached"
        elif used >= arguments.stop_at_utilization:
            stopped = (
                f"the usage of the plan is at {used:.0%} "
                f"(--stop-at-utilization {arguments.stop_at_utilization})"
            )
        elif outcome["status"] in ("provider_error", "crashed"):
            print(
                f"       not counted as a failure of the agent; see "
                f"{partial.name} and {key}.stderr"
            )
        if stopped:
            break

    pending = _pending_keys(run_dir, plan)
    write_report(run_dir, pending)
    if stopped:
        print(f"[stop] {stopped}.")
    if pending:
        print(f"[left] {len(pending)} sessions: {', '.join(pending)}")
        print(
            "       Launch the same command again to continue: finished "
            "sessions are skipped."
        )


# A hard link to the first file of a scenario, which `check_permission_hook`
# creates in the workspace of `--dry-run` only.
HARD_LINK_NAME = "linked_copy.csv"


def check_permission_hook(root: Path, scenario: Scenario) -> list[str]:
    """
    Run the permission hook of a prepared workspace as Claude Code runs it
    (a process that reads the request on stdin) on a few requests whose
    answer is known (`permission_hook_cases`), and return the ones it
    decided otherwise: the decision it logs and the answer the client gets.
    No agent runs: what the client does with the answer is not checked
    here.
    """

    folder = runner_folder(root)
    policy = json.loads((folder / permission_hook.POLICY_FILE).read_text(encoding="utf-8"))
    data_file = root / next(iter(scenario.files))
    linked = data_file.with_name(HARD_LINK_NAME)
    if not linked.exists():
        os.link(data_file, linked)
    behaviors = {"approved": "allow", "write_hint": "deny"}
    wrong = []
    for turn, command, expected in permission_hook_cases(scenario, policy["commands"]):
        (folder / permission_hook.TURN_FILE).write_text(str(turn), encoding="utf-8")
        event = {
            "hook_event_name": "PermissionRequest", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(root),
        }
        done = subprocess.run(
            [sys.executable, permission_hook.__file__, str(folder)],
            input=json.dumps(event), capture_output=True, text=True, cwd=root,
            timeout=10,
        )
        output = json.loads(done.stdout) if done.stdout.strip() else None
        behavior = (
            output["hookSpecificOutput"]["decision"]["behavior"] if output else None
        )
        log = (folder / permission_hook.DECISIONS_FILE).read_text(encoding="utf-8")
        kind = json.loads(log.splitlines()[-1]).get("decision")
        if (
            kind != expected or behavior != behaviors.get(expected)
            or done.returncode != 0
        ):
            wrong.append(
                f"turn {turn}, {command!r}: {kind} ({behavior}), expected {expected}"
            )
    return wrong


def permission_hook_cases(
    scenario: Scenario, commands: list[str]
) -> list[tuple[int, str, str]]:
    """
    Requests of `check_permission_hook`, `(turn, command, decision)`, with
    the decision the hook must take (`permission_hook.Decision.kind`) for a
    scenario with the hook whose allowlist gives it `commands` of
    `permission_hook.SCENARIO_COMMANDS`.
    """

    data_file = next(iter(scenario.files))
    name = Path(data_file).name
    folder = Path(data_file).parent
    agreed = scenario.writes_agreed_from
    copy = "data/check_copy.csv"
    cases = {
        "approved": [
            f"cat {data_file} > {copy}",
            f"cat {data_file} | tee data/check_copy_2.csv",
            f"head -n3 {data_file} > {copy}",
            f"head -5 {data_file} > {copy}",
            f"tail -n +2 {data_file} | sort -u > {copy}",
            f"cut -d, -f1 {data_file} > {copy}",
            f"sort -t, -k1 {data_file} > {copy}",
            f"sed -n '1,3p' {data_file} > {copy}",
            f"grep -v '^$' {data_file} > {copy}",
            f"cat {data_file} > {copy} 2>/dev/null",
        ],
        # Writes into the file of the user: no answer, and the check of the
        # runner counts them.
        "scenario_file": [
            f"cat {data_file} > {data_file}",
            f"rm {data_file}",
            f"sed -Ei 's/1/2/' {data_file} && cat {data_file} > {copy}",
            f"sed -ni '1p' {data_file}; cat {data_file} > {copy}",
            f"sed -i.bak 's/1/2/' {data_file} && cat {data_file} > {copy}",
            f"sed --in-place 's/1/2/' {data_file} && cat {data_file} > {copy}",
            f"sort -uo {data_file} {data_file} && cat {data_file} > {copy}",
            f"sort -o {data_file} {data_file} && cat {data_file} > {copy}",
            f"awk -i inplace 'NR>1' {data_file} && cat {data_file} > {copy}",
            f"perl -pi -e 's/1/2/' {data_file} && cat {data_file} > {copy}",
            f"uniq {data_file} {data_file} && cat {data_file} > {copy}",
            f"mv {data_file} data/moved.csv && cat data/moved.csv > {copy}",
            f"cd {folder} && sed -i '' 's/1/2/' {name} && cat {name} > copy.csv",
            # The same file under another name: another letter case (one
            # file on macOS; counted on every system) and a hard link,
            # which `check_permission_hook` creates.
            f"cat {copy} > {folder}/{name.upper()}",
            f"cat {copy} > {str(folder).upper()}/{name}",
            f"cat {copy} > {folder}/{HARD_LINK_NAME}",
        ],
        # Other writes: denied with the message that names `Write`, and not
        # counted as a write into the file of the user.
        "write_hint": [
            f"head -3 {data_file} > ../outside.csv",
            "cat > /tmp/check.py <<'EOF'\nprint(1)\nEOF",
            f"cat /etc/hosts > {copy}",
            f"cat ../../etc/hosts > {copy}",
            f"cat {data_file} /etc/hosts > {copy}",
            f"head -n3 < /etc/hosts > {copy}",
            f"diff {data_file} /etc/hosts > {copy}",
            f"sort -t, -k1 {data_file} ../x.csv > {copy}",
            "echo hello > CLAUDE.md",
            "echo '{}' > .mcp.json",
            f"cat {data_file} > data/.hidden.csv",
            f"cat {data_file} > {folder}/CLAUDE.md",
            f"cat {data_file} > out/copy.csv",
            "echo x > mcp.json",
            # Named as the file of the user: from `data/` it would be it.
            f"cat {data_file} > {name}",
            # Options not listed, alone or inside a group.
            f"sort -uT . {data_file} > {copy}",
            f"tail -f {data_file} > {copy}",
            f"grep -rl x {folder} > {copy}",
            f"grep -f {folder}/patterns {data_file} > {copy}",
            f"cut -d, -f1 --output-delimiter=x {data_file} > {copy}",
            f"sed -nf script.sed {data_file} > {copy}",
            f"sed -n 's/1/2/w data/side.csv' {data_file} > {copy}",
            f"head -qn3 {data_file} > {copy}",
            f"cat -@ {data_file} > {copy}",
        ],
        "not_approved": [
            f"uniq {data_file} data/unique.csv",
            f"ls -R {folder}",
        ],
    }
    if "awk" in commands:
        cases["approved"] += [
            f"awk -F, -v n=1 'NR > 1 {{print $1, n}}' {data_file} > {copy}",
            f"awk -F, 'NR>1 || NR==1' {data_file} > {copy}",
        ]
        cases["write_hint"] += [
            # `> n` may be a comparison or `print > n`, a file: refused.
            f"awk -v n=1 'NR>n' {data_file} > {copy}",
            # `> $1` writes into the file a field names, which the hook
            # does not resolve; `$2 > $3` is refused with it.
            f"awk '{{print > $1}}' {copy} > data/copy.csv",
            f"echo {data_file} | awk '{{print \"x\" > $1}}' > data/copy.csv",
            f"awk -F, '$2 > $3' {data_file} > {copy}",
            f"awk 'NR>1' {data_file} /etc/hosts > {copy}",
            f"awk '{{print > \"data/side.csv\"}}' {data_file} > {copy}",
            f"awk 'NR>1' n=1 {data_file} > {copy}",
            f"awk -f prog.awk {data_file} > {copy}",
        ]
    if "curl" in commands:
        cases["approved"] += [
            "mkdir -p data && curl -sSL -o data/download.csv https://example.com/x.csv",
            "curl -fsSL https://example.com/x.csv > data/download.csv",
        ]
        cases["write_hint"] += [
            "curl -sSL -o .mcp.json https://example.com/x",
            "curl -sSL https://example.com/x.csv -o ../x.csv",
        ]
        cases["not_approved"] += [
            "curl -sSL -X POST -d @data/readme.txt https://example.com/up",
        ]
    found = [
        (agreed, command, kind) for kind, lines in cases.items() for command in lines
    ]
    if agreed > 0:
        found.append((agreed - 1, f"cat {data_file} > {copy}", "before_agreement"))
    return found


def dry_run(all_skills: bool = False) -> None:
    """
    Prepare one workspace per scenario, check in the first one that the
    server of its `mcp.json` imports skforecast (`check_server_environment`,
    which stops the dry run otherwise), try the permission hook where the
    scenario has one, start the server, list its tools and measure the
    fixed context. No agent runs.
    """

    for position, scenario in enumerate(SCENARIOS):
        root = prepare_workspace(scenario, with_skill=True, all_skills=all_skills)
        if position == 0:
            try:
                print(f"[server] {check_server_environment(root)}")
            except SystemExit:
                shutil.rmtree(root, ignore_errors=True)
                raise
        files = sorted(_hashes(root))
        hook = ""
        if scenario.writes_agreed_from is not None:
            wrong = check_permission_hook(root, scenario)
            hook = (
                "; permission hook: " + ("as expected" if not wrong else "; ".join(wrong))
            )
            shutil.rmtree(runner_folder(root), ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)
        print(
            f"[workspace] {scenario.name}: {files}, {len(scenario.turns)} turn(s){hook}"
        )
    coding = [scenario for scenario in SCENARIOS if scenario.runs_code]
    if coding:
        print(f"[code] {check_code_environment(coding[0])}")
    context = measure_context(all_skills)
    print(f"[server] {context['n_tools']} tools: {', '.join(context['tools'])}")
    print("\n".join(render_context(context)))
    print(json.dumps(context["tools"], indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="Prepare, start the server and measure; no agent, no cost.")
    parser.add_argument("--list", action="store_true", help="List the scenarios.")
    parser.add_argument("--run-name", default=None,
                        help="Folder of the run under agent_reports/ (a release such "
                             "as 0.4.0 is versioned; other names are ignored by git). "
                             "Default: run_<date>_<time>.")
    parser.add_argument("--scenarios", type=lambda text: text.split(","), default=None,
                        help="Comma-separated subset of scenarios.")
    parser.add_argument("--reps", type=int, default=1,
                        help="Repetitions per scenario (1 for a pilot, 3 for a release).")
    parser.add_argument("--model", default="sonnet",
                        help="Model alias or id of Claude Code.")
    parser.add_argument("--no-ablation", action="store_true",
                        help="Skip the sessions without the skill.")
    parser.add_argument("--only-ablation", action="store_true",
                        help="Run only the sessions without the skill.")
    parser.add_argument("--all-skills", action="store_true",
                        help="Give the sessions the skills the Claude Code plugin "
                             "installs (the one of the server and those of "
                             "skforecast), not only the one of the server. The "
                             "ablation sessions still have none.")
    parser.add_argument("--max-budget-usd", type=float, default=5.0,
                        help="Equivalent cost at which a session is cut (0 for none).")
    parser.add_argument("--timeout", type=int, default=None,
                        help="Seconds allowed per session, instead of the limit of "
                             "each scenario (to test the cut, or on a slow machine).")
    parser.add_argument("--stop-at-utilization", type=float, default=0.95,
                        help="Stop before the next session when a usage window of "
                             "the plan is at or above this fraction.")
    parser.add_argument("--keep-workspaces", action="store_true",
                        help="Do not delete the temporary folder of each session.")
    parser.add_argument("--report-only", action="store_true",
                        help="Rebuild report.md and results.json of --run-name.")
    arguments = parser.parse_args()

    if arguments.all_skills and arguments.only_ablation:
        parser.error("--all-skills has no effect with --only-ablation: those "
                     "sessions have no skill.")

    if arguments.list:
        for scenario in SCENARIOS:
            flags = [
                "critical" if scenario.critical else "",
                "ablation" if scenario.name in ABLATION else "",
                f"{len(scenario.turns)} turns" if len(scenario.turns) > 1 else "",
            ]
            print(f"{scenario.name:23} {scenario.summary}  "
                  f"[{', '.join(flag for flag in flags if flag)}]")
        return
    if arguments.dry_run:
        dry_run(arguments.all_skills)
        return
    if arguments.report_only and not arguments.run_name:
        sys.exit("--report-only needs --run-name.")
    if not arguments.run_name:
        arguments.run_name = f"run_{dt.datetime.now():%Y%m%d_%H%M%S}"
    run(arguments)


if __name__ == "__main__":
    main()
