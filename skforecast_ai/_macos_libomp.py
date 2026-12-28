################################################################################
#                           OpenMP library on macOS                            #
#                                                                              #
# Relaunches the commands so LightGBM loads the libomp of scikit-learn         #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

# The LightGBM wheel for macOS does not carry libomp: it looks for the one of
# Homebrew, so without it nothing that trains LightGBM runs, and with it the
# process holds several copies, which crash LightGBM with PyTorch. The
# scikit-learn wheel carries a copy, and DYLD_LIBRARY_PATH makes every library
# of the process load that one. macOS reads the variable only when a process
# starts, hence the relaunch.
#
# Only the standard library: the entry points import this module before
# anything else, so what they import is not paid twice.

from __future__ import annotations
import importlib.util
import os
import sys

_LIBRARY_PATH_VARIABLE = "DYLD_LIBRARY_PATH"

# Holds the process id of the process that was relaunched. `exec` keeps the
# id, so the new image recognises itself, also when macOS drops the DYLD
# variables on the way; a child process, with another id, does not.
_RELAUNCHED_VARIABLE = "_SKFORECAST_AI_RELAUNCHED"

LIBOMP_HINT = (
    "The estimator needs the OpenMP library (libomp), which macOS does not "
    "include. Install it with `brew install libomp` and restart Python (or "
    "the MCP server)."
)


def relaunch_with_libomp() -> None:
    """
    On macOS, restart the running command with `DYLD_LIBRARY_PATH` pointing
    to the copy of libomp of scikit-learn.

    Only for the entry points of the commands, before they import anything
    else: the program starts again from the beginning. It is the same process
    (`os.execve`), so its id, standard streams, working directory and exit
    code are those its parent knows, and no shell is involved, since `/bin/sh`
    and `/usr/bin/env` drop the variable. The directories the user already
    has in the variable are kept, and searched first.

    It returns, and the command goes on as it is, on other systems, when
    scikit-learn has no copy of libomp (conda packages), when the directory
    is already in the variable, when the process was already relaunched, even
    if macOS dropped the variable, and when the relaunch fails.

    Returns
    -------
    None
    """

    if sys.platform != "darwin":
        return
    if os.environ.pop(_RELAUNCHED_VARIABLE, None) == str(os.getpid()):
        return
    directory = _bundled_libomp_dir()
    if directory is None or not sys.executable:
        return
    current = os.environ.get(_LIBRARY_PATH_VARIABLE, "")
    if directory in current.split(":"):
        return

    environment = {
        **os.environ,
        _LIBRARY_PATH_VARIABLE: f"{current}:{directory}" if current else directory,
        _RELAUNCHED_VARIABLE: str(os.getpid()),
    }
    try:
        # `sys.orig_argv` keeps the options of the interpreter and `-m`.
        os.execve(sys.executable, [sys.executable, *sys.orig_argv[1:]], environment)
    except OSError:
        return


def libomp_hint(error: BaseException) -> str | None:
    """
    Remedy of an error raised because macOS could not load libomp.

    Parameters
    ----------
    error : BaseException
        Error raised while importing or using an estimator.

    Returns
    -------
    hint : str, None
        How to install libomp, or None when the error is another one.
    """

    # Both parts: XGBoost names libomp.dylib in every error of its library,
    # on any system, and only the loader of macOS writes the first one.
    text = str(error)
    if "Library not loaded" in text and "libomp.dylib" in text:
        return LIBOMP_HINT

    return None


def _bundled_libomp_dir() -> str | None:
    """
    Directory of the copy of libomp of scikit-learn, found without importing
    it, or None when it has none.
    """

    spec = importlib.util.find_spec("sklearn")
    if spec is None:
        return None
    for location in spec.submodule_search_locations or ():
        directory = os.path.join(os.path.abspath(location), ".dylibs")
        # The variable separates its directories with colons: a path that
        # holds one cannot be written in it.
        if ":" not in directory and os.path.isfile(
            os.path.join(directory, "libomp.dylib")
        ):
            return directory

    return None
