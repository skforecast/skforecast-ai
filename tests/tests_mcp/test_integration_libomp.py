# Integration test of the libomp that LightGBM loads in the MCP server

import os
import re
import sys
from pathlib import Path

import anyio
import pytest
from mcp import Client, StdioServerParameters

from skforecast_ai._macos_libomp import _bundled_libomp_dir

from .fixtures_mcp import content_of, df_h2o_csv, write_csv

LAUNCHER = Path(__file__).resolve().parents[2] / "packages" / "skforecast-ai-mcp"


@pytest.mark.slow
@pytest.mark.skipif(sys.platform != "darwin", reason="LightGBM finds libomp by itself.")
@pytest.mark.skipif(
    _bundled_libomp_dir() is None,
    reason=(
        "scikit-learn has no copy of libomp here (sklearn/.dylibs, only in its "
        "macOS wheel from PyPI), so the server starts as it is."
    ),
)
@pytest.mark.parametrize(
    "command",
    [
        ["-m", "skforecast_ai", "mcp"],
        ["-m", "skforecast_ai.cli", "mcp"],
        [
            "-c",
            f"import sys; sys.path.insert(0, {str(LAUNCHER)!r}); "
            f"from skforecast_ai_mcp import main; main()",
        ],
    ],
    ids=["skforecast_ai", "skforecast_ai.cli", "launcher"],
)
def test_stdio_server_loads_only_the_libomp_of_scikit_learn(command, tmp_path):
    """
    Test that a backtest with LightGBM in a real server loads the libomp of
    scikit-learn and no other, whichever way the server starts. That the
    backtest works is not enough: with the libomp of Homebrew installed (the
    Macs of the developers and of CI) it also works without the relaunch,
    with that copy. macOS writes to a file every library the process loads.
    """
    data = tmp_path / "data"
    data.mkdir()
    path = write_csv(data, "h2o.csv", df_h2o_csv)
    loaded = tmp_path / "loaded.txt"
    environment = {
        **os.environ, "DYLD_PRINT_LIBRARIES": "1", "DYLD_PRINT_TO_FILE": str(loaded),
    }
    environment.pop("DYLD_LIBRARY_PATH", None)
    parameters = StdioServerParameters(
        command = sys.executable,
        args    = [
            *command, "--allow-dir", str(data), "--output-dir", str(tmp_path / "out"),
        ],
        env     = environment,
    )

    async def main():
        async with Client(parameters) as client:
            profile = content_of(
                await client.call_tool("profile", {"data_path": path, "target": "x"})
            )
            plan = content_of(await client.call_tool(
                "plan",
                {"profile_id": profile["id"], "steps": 12, "estimator": "LGBMRegressor"},
            ))
            cv = content_of(
                await client.call_tool("create_cv", {"plan_id": plan["id"]})
            )
            content_of(await client.call_tool("backtest", {"cv_id": cv["id"]}))

    anyio.run(main)

    text = loaded.read_text()
    assert "lib_lightgbm.dylib" in text
    copies = {
        os.path.realpath(found) for found in re.findall(r"> (/.*/libomp\.dylib)$", text, re.M)
    }
    assert copies == {os.path.realpath(f"{_bundled_libomp_dir()}/libomp.dylib")}
