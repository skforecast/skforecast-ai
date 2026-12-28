"""
Entry point of the desktop extension of skforecast-ai.

It starts the launcher of the MCP server with the arguments of
`manifest.json`, plus `--output-dir`: the results go to a folder inside the
one the user chose. The default of the server is a temporary directory,
which the user of a desktop application cannot find and the system empties.
"""

import sys
import tempfile
from pathlib import Path

from skforecast_ai_mcp import main

RESULTS_FOLDER = "skforecast-ai-results"


def with_output_dir(args: list[str]) -> list[str]:
    """
    Add `--output-dir` to the arguments of the server.

    When the results folder cannot be written (a shared folder of only
    reading, a protected one of Windows) the arguments stay as they are and
    the server uses its temporary directory: with `--output-dir` it would
    refuse to start, and the application only says that it failed.

    Parameters
    ----------
    args : list of str
        Arguments of the server, with `--allow-dir` and its value.

    Returns
    -------
    args : list of str
        The arguments, with `--output-dir` when the folder can be written.
    """

    results = Path(args[args.index("--allow-dir") + 1]) / RESULTS_FOLDER
    try:
        results.mkdir(exist_ok=True)
        with tempfile.TemporaryFile(dir=results):
            pass
    except OSError as exc:
        print(
            f"The results go to a temporary directory: {results} cannot be "
            f"written ({exc}).",
            file=sys.stderr,
        )
        return args

    return [*args, "--output-dir", str(results)]


if __name__ == "__main__":
    sys.argv[1:] = with_output_dir(sys.argv[1:])
    main()
