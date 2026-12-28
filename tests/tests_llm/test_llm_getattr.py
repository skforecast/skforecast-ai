# Unit test skforecast_ai.llm.__getattr__

import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from skforecast_ai import llm

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_llm_getattr_imports_the_names_on_first_access():
    """
    Test that importing `skforecast_ai.llm` loads neither pandas nor
    skforecast (the MCP server reads the skills before it needs them), and
    that every public name and the submodules it used to load are then
    available. It runs in a fresh interpreter because the test process has
    already imported everything.
    """
    code = (
        "import sys\n"
        "import skforecast_ai.llm as llm\n"
        "print([name for name in ('pandas', 'skforecast') if name in sys.modules])\n"
        "print(llm.context.__name__, llm.diagnostics.__name__)\n"
        "print([name for name in llm.__all__ if not hasattr(llm, name)])\n"
    )

    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=120,
    )

    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.splitlines() == [
        "[]",
        "skforecast_ai.llm.context skforecast_ai.llm.diagnostics",
        "[]",
    ]


@pytest.mark.parametrize(
    "name, module",
    [
        ("build_context_message", "skforecast_ai.llm.context"),
        ("check_llm_config", "skforecast_ai.llm.diagnostics"),
    ],
    ids=lambda value: value,
)
def test_llm_getattr_returns_the_object_of_its_module(name, module):
    """
    Test that a name imported on first access is the object of the module
    that defines it.
    """
    assert getattr(llm, name) is getattr(importlib.import_module(module), name)


def test_llm_getattr_AttributeError_when_name_does_not_exist():
    """
    Test that a name the package does not have raises `AttributeError`.
    """
    err_msg = re.escape("module 'skforecast_ai.llm' has no attribute 'no_such_name'")
    with pytest.raises(AttributeError, match=err_msg):
        llm.no_such_name
