# Integration test of the relaunch of the commands on macOS

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from skforecast_ai import __version__
from skforecast_ai._macos_libomp import _bundled_libomp_dir

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "packages" / "skforecast-ai-mcp"
RUN_LAUNCHER = (
    f"import sys; sys.path.insert(0, {str(LAUNCHER)!r}); "
    f"from skforecast_ai_mcp import main; main()"
)

# Replaces `os.execve` before anything of the package is imported (its
# `__init__` could call it) and then the relaunch, so a call is recorded on
# every system, not only on a Mac without the variable.
RECORDER = """
import os, runpy, sys
calls = []
os.execve = lambda *args: calls.append("execve")
import skforecast_ai._macos_libomp as module
module.relaunch_with_libomp = lambda: calls.append("relaunch")
"""

needs_bundled_libomp = pytest.mark.skipif(
    sys.platform != "darwin" or _bundled_libomp_dir() is None,
    reason=(
        "The commands are only relaunched on macOS with the libomp that the "
        "scikit-learn wheel carries (sklearn/.dylibs)."
    ),
)


def _environment(**variables) -> dict:
    """
    Environment without the variable, as the one of a client or a terminal.
    """
    environment = {**os.environ, **variables}
    if "DYLD_LIBRARY_PATH" not in variables:
        environment.pop("DYLD_LIBRARY_PATH", None)

    return environment


def _run(code: str, *args: str) -> subprocess.CompletedProcess:
    """
    Run Python code in a fresh interpreter.
    """
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        capture_output=True, text=True, timeout=120, env=_environment(),
    )


def test_relaunch_is_never_run_by_an_import_or_by_the_python_api():
    """
    Test that importing the modules of the entry points, running a command
    inside Python and using the assistant up to a backtest do not relaunch
    the process: in a notebook or a script it would start the program of the
    user again.
    """
    code = RECORDER + """
import numpy as np
import pandas as pd
from typer.testing import CliRunner
import skforecast_ai.__main__
import skforecast_ai.cli
import skforecast_ai.mcp.server
from skforecast_ai import ForecastingAssistant

result = CliRunner().invoke(skforecast_ai.cli.app, ["--version"])
data = pd.DataFrame(
    {"y": np.sin(np.arange(120)) + 5},
    index=pd.date_range("2020-01-01", periods=120, freq="D"),
)
assistant = ForecastingAssistant()
profile = assistant.profile(data, target="y")
plan = assistant.plan(profile=profile, steps=5, estimator="Ridge")
cv = assistant.create_cv(profile=profile, plan=plan)
assistant.backtest(data=data, cv=cv, profile=profile, plan=plan)
print(result.exit_code, calls)
"""

    proc = _run(code)

    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.strip().splitlines()[-1] == "0 []"


@pytest.mark.parametrize(
    "start",
    [
        "from skforecast_ai.__main__ import main; main()",
        "runpy.run_module('skforecast_ai', run_name='__main__')",
        "runpy.run_module('skforecast_ai.cli', run_name='__main__')",
        f"sys.path.insert(0, {str(LAUNCHER)!r})\n"
        "    import skforecast_ai_mcp; skforecast_ai_mcp.main()",
    ],
    ids=["command", "python -m skforecast_ai", "python -m skforecast_ai.cli",
         "launcher"],
)
def test_relaunch_is_run_once_by_every_entry_point(start):
    """
    Test that the command, both `python -m` forms and the launcher of the
    MCP server relaunch the process once, before pandas, scikit-learn or
    LightGBM are imported.
    """
    code = RECORDER + f"""
def relaunch():
    heavy = {{"pandas", "sklearn", "skforecast", "lightgbm"}} & set(sys.modules)
    calls.append(("relaunch", sorted(heavy)))
module.relaunch_with_libomp = relaunch
sys.argv = ["skforecast-ai", "--help"]
try:
    {start}
except SystemExit as exc:
    print()
    print(exc.code, calls)
"""

    proc = _run(code)

    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.splitlines()[-1] == "0 [('relaunch', [])]"


def test_relaunch_entry_point_of_the_package():
    """
    Test that the `skforecast-ai` command starts through the entry point
    that relaunches it.
    """
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    assert 'skforecast-ai = "skforecast_ai.__main__:main"' in text.splitlines()


@needs_bundled_libomp
@pytest.mark.parametrize("module", ["skforecast_ai", "skforecast_ai.cli"])
def test_relaunch_real_process_ends_as_the_command(module, tmp_path):
    """
    Test in real processes that a relaunched command writes to stdout only
    its own output, and that a command that fails keeps its exit code.
    """
    version = subprocess.run(
        [sys.executable, "-m", module, "--version"],
        capture_output=True, text=True, timeout=120, env=_environment(),
    )
    failed = subprocess.run(
        [sys.executable, "-m", module, "profile", str(tmp_path / "not here.csv"),
         "--target", "y"],
        capture_output=True, text=True, timeout=120, env=_environment(),
    )

    assert (version.returncode, version.stdout, version.stderr) == (
        0, f"skforecast-ai {__version__}\n", ""
    )
    assert failed.returncode == 1
    assert failed.stdout == ""
    assert "not here.csv" in failed.stderr.replace("\n", "")


@needs_bundled_libomp
def test_relaunch_real_process_keeps_spaces_and_the_piped_data(tmp_path):
    """
    Test that relaunched commands, from an environment and with arguments
    whose paths have spaces, can be piped: the first start of the second
    command must not consume any of its standard input.
    """
    # A virtual environment only for its path: it takes the packages from the
    # environment of the tests, which can be a virtual environment too.
    environment = tmp_path / "my env"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", "--symlinks",
         str(environment)],
        check=True, timeout=120,
    )
    packages = os.pathsep.join(path for path in sys.path if path)
    python = str(environment / "bin" / "python")
    data = tmp_path / "my data" / "the series.csv"
    data.parent.mkdir()
    rows = [f"2020-{m:02d}-{d:02d},{m + d}" for m in range(1, 13) for d in range(1, 29)]
    data.write_text("date,my column\n" + "\n".join(rows) + "\n")

    profile = subprocess.run(
        [python, "-m", "skforecast_ai", "profile", str(data),
         "--target", "my column", "--format", "json"],
        capture_output=True, text=True, timeout=120,
        env=_environment(PYTHONPATH=packages),
    )
    plan = subprocess.run(
        [python, "-m", "skforecast_ai", "plan", "--from-profile", "-",
         "--steps", "7", "--format", "json"],
        input=profile.stdout,
        capture_output=True, text=True, timeout=120,
        env=_environment(PYTHONPATH=packages),
    )

    assert profile.returncode == 0, profile.stderr[-2000:]
    assert plan.returncode == 0, plan.stderr[-2000:]
    bundle = json.loads(plan.stdout)
    assert bundle["profile"]["data_profile"]["data_path"] == str(data)
    assert bundle["plan"]["steps"] == 7


@needs_bundled_libomp
@pytest.mark.parametrize("variable", [None, "/my libs"])
def test_relaunch_real_process_starts_when_macos_drops_the_variable(
    variable, tmp_path
):
    """
    Test that a command whose relaunch loses the variable, as macOS does
    with a protected interpreter, runs as before, without a loop: the
    relaunch goes through `/usr/bin/env`, a protected binary, which macOS
    starts without the DYLD variables.
    """
    count = tmp_path / "relaunches"
    code = f"""
import os, sys
import skforecast_ai._macos_libomp
real = os.execve
def execve(path, argv, environment):
    with open({str(count)!r}, "a") as file:
        file.write(environment["DYLD_LIBRARY_PATH"] + "\\n")
    real("/usr/bin/env", ["/usr/bin/env", *argv], environment)
os.execve = execve
from skforecast_ai.__main__ import main
main()
"""
    variables = {} if variable is None else {"DYLD_LIBRARY_PATH": variable}

    proc = subprocess.run(
        [sys.executable, "-c", code, "--version"],
        capture_output=True, text=True, timeout=120,
        env=_environment(**variables),
    )

    assert (proc.returncode, proc.stdout, proc.stderr) == (
        0, f"skforecast-ai {__version__}\n", ""
    )
    directory = _bundled_libomp_dir()
    expected = directory if variable is None else f"{variable}:{directory}"
    assert count.read_text().splitlines() == [expected]


@needs_bundled_libomp
def test_relaunch_real_process_stops_with_ctrl_c(tmp_path):
    """
    Test that a relaunched server has the process id its client knows and
    that SIGINT (Ctrl+C) stops it.
    """
    log = tmp_path / "log"
    with log.open("w") as stderr:
        proc = subprocess.Popen(
            [sys.executable, "-m", "skforecast_ai", "mcp", "--allow-dir",
             str(tmp_path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            env=_environment(),
        )
        try:
            deadline = time.monotonic() + 60
            while "MCP server: reads" not in log.read_text():
                assert proc.poll() is None and time.monotonic() < deadline
                time.sleep(0.05)
            command = subprocess.run(
                ["ps", "-E", "-ww", "-o", "command=", "-p", str(proc.pid)],
                capture_output=True, text=True, check=True,
            ).stdout
            proc.send_signal(signal.SIGINT)
            stdout, _ = proc.communicate(timeout=60)
        finally:
            proc.kill()

    assert f"DYLD_LIBRARY_PATH={_bundled_libomp_dir()}" in command
    assert stdout == b""
    assert proc.returncode != 0
