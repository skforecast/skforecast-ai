# Unit test relaunch_with_libomp _macos_libomp

import os
import sys

import pytest

from skforecast_ai import _macos_libomp
from skforecast_ai._macos_libomp import relaunch_with_libomp

DIRECTORY = "/env with spaces/sklearn/.dylibs"
ARGV = ["python", "-X", "utf8", "-m", "skforecast_ai", "mcp", "--allow-dir", "/a b"]


@pytest.fixture
def execs(monkeypatch):
    """
    Pretend to be a command on macOS whose scikit-learn has its copy of
    libomp, and record the calls to `os.execve` instead of making them: a
    real one would replace the process of the tests.
    """
    calls = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", "/env with spaces/bin/python")
    monkeypatch.setattr(sys, "orig_argv", ARGV)
    monkeypatch.setattr(os, "execve", lambda *args: calls.append(args))
    monkeypatch.setattr(_macos_libomp, "_bundled_libomp_dir", lambda: DIRECTORY)
    monkeypatch.delenv("DYLD_LIBRARY_PATH", raising=False)
    monkeypatch.delenv("_SKFORECAST_AI_RELAUNCHED", raising=False)

    return calls


def test_relaunch_with_libomp_keeps_the_command_and_the_environment(
    execs, monkeypatch
):
    """
    Test that the process is replaced once by the same interpreter with the
    same options and arguments, spaces included, without a shell, and with
    its environment plus the variable and the mark with its process id.
    """
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")

    relaunch_with_libomp()

    assert len(execs) == 1
    path, argv, environment = execs[0]
    assert path == "/env with spaces/bin/python"
    assert argv == ["/env with spaces/bin/python", *ARGV[1:]]
    assert environment == {
        **os.environ,
        "DYLD_LIBRARY_PATH": DIRECTORY,
        "_SKFORECAST_AI_RELAUNCHED": str(os.getpid()),
    }
    assert environment["HF_HUB_OFFLINE"] == "1"


def test_relaunch_with_libomp_keeps_the_directories_of_the_user_first(
    execs, monkeypatch
):
    """
    Test that the directories the user has in DYLD_LIBRARY_PATH are kept as
    they are, before the one of scikit-learn, so a libomp of theirs wins.
    """
    monkeypatch.setenv("DYLD_LIBRARY_PATH", "/my libs:/other")

    relaunch_with_libomp()

    assert execs[0][2]["DYLD_LIBRARY_PATH"] == f"/my libs:/other:{DIRECTORY}"


def test_relaunch_with_libomp_returns_when_macos_drops_the_variable(
    execs, monkeypatch
):
    """
    Test that a process relaunched without the variable (macOS drops it for
    some interpreters) goes on instead of relaunching itself for ever, and
    that the mark does not stay in the environment its children inherit.
    """
    monkeypatch.setenv("_SKFORECAST_AI_RELAUNCHED", str(os.getpid()))

    relaunch_with_libomp()

    assert execs == []
    assert "_SKFORECAST_AI_RELAUNCHED" not in os.environ


def test_relaunch_with_libomp_ignores_the_mark_of_another_process(
    execs, monkeypatch
):
    """
    Test that the mark of another process does not prevent the relaunch.
    """
    monkeypatch.setenv("_SKFORECAST_AI_RELAUNCHED", str(os.getpid() + 1))

    relaunch_with_libomp()

    assert len(execs) == 1


@pytest.mark.parametrize(
    "case", ["linux", "win32", "no libomp", "already set", "no executable"]
)
def test_relaunch_with_libomp_returns_when_there_is_nothing_to_do(
    execs, monkeypatch, case
):
    """
    Test that the command goes on as it is on Linux and Windows, when
    scikit-learn has no copy of libomp (conda packages), when the directory
    is already in the variable and when the interpreter is unknown.
    """
    if case in ("linux", "win32"):
        monkeypatch.setattr(sys, "platform", case)
    elif case == "no libomp":
        monkeypatch.setattr(_macos_libomp, "_bundled_libomp_dir", lambda: None)
    elif case == "already set":
        monkeypatch.setenv("DYLD_LIBRARY_PATH", f"/my libs:{DIRECTORY}")
    else:
        monkeypatch.setattr(sys, "executable", None)

    relaunch_with_libomp()

    assert execs == []


def test_relaunch_with_libomp_returns_when_the_relaunch_fails(
    execs, monkeypatch, capfd
):
    """
    Test that the command goes on, without writing anything, when the system
    cannot start the interpreter again.
    """
    def fail(*args):
        execs.append(args)
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(os, "execve", fail)

    relaunch_with_libomp()

    assert len(execs) == 1
    assert capfd.readouterr() == ("", "")
