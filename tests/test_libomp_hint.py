# Unit test libomp_hint _macos_libomp

import json
import re

import pytest

from skforecast_ai._macos_libomp import LIBOMP_HINT, libomp_hint
from skforecast_ai.exceptions import ForecastExecutionError
from skforecast_ai.execution._exec import exec_rendered
from skforecast_ai.mcp._errors import error_payload

# The errors of the wheels in a Mac without Homebrew, shortened.
LIGHTGBM_ERROR = (
    "dlopen(/env/lightgbm/lib/lib_lightgbm.dylib, 0x0006): Library not loaded: "
    "@rpath/libomp.dylib\n  Referenced from: <59CC> /env/lightgbm/lib/"
    "lib_lightgbm.dylib\n  Reason: tried: '/opt/homebrew/opt/libomp/lib/"
    "libomp.dylib' (no such file)"
)
XGBOOST_LIST = (
    "XGBoost Library (libxgboost.dylib) could not be loaded.\nLikely causes:\n"
    "  * OpenMP runtime is not installed\n    - libomp.dylib for Mac OSX\n"
)


@pytest.mark.parametrize(
    "message, expected",
    [
        (LIGHTGBM_ERROR, LIBOMP_HINT),
        (XGBOOST_LIST + "Error message(s): [\"" + LIGHTGBM_ERROR + "\"]", LIBOMP_HINT),
        (XGBOOST_LIST + "Error message(s): ['invalid ELF header']", None),
        ("dlopen(x.so): Library not loaded: @rpath/libfoo.dylib", None),
        ("No such file or directory", None),
    ],
    ids=["lightgbm", "xgboost", "xgboost_other_cause", "other_library", "other"],
)
def test_libomp_hint_only_for_a_libomp_that_cannot_be_loaded(message, expected):
    """
    Test that the hint is given for the errors of LightGBM and XGBoost when
    macOS cannot load libomp, and not for other errors, one of them an error
    of XGBoost with another cause, which names libomp.dylib too.
    """
    assert libomp_hint(OSError(message)) == expected


def test_libomp_hint_reaches_the_error_of_the_script_and_of_the_server():
    """
    Test that a script stopped by LightGBM without libomp raises a
    ForecastExecutionError whose hint names `brew install libomp`, that the
    message is the one of always, and that the MCP server sends the hint.
    """
    code = f"raise OSError({json.dumps(LIGHTGBM_ERROR)})"

    with pytest.raises(
        ForecastExecutionError, match=re.escape("Library not loaded")
    ) as exc_info:
        exec_rendered(code, {}, "<backtesting>")

    error = exc_info.value
    assert str(error) == (
        "Error executing generated forecasting code.\n\n  OSError: " + LIGHTGBM_ERROR
    )
    assert error.hint == (
        "The estimator needs the OpenMP library (libomp), which macOS does not "
        "include. Install it with `brew install libomp` and restart Python (or "
        "the MCP server)."
    )
    assert error_payload(error)["hint"] == error.hint


def test_libomp_hint_is_none_in_other_script_errors():
    """
    Test that a script that fails for another reason has no hint, as before.
    """
    with pytest.raises(ForecastExecutionError) as exc_info:
        exec_rendered("1 / 0", {}, "<backtesting>")

    assert exc_info.value.hint is None
