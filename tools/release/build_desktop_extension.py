"""Build the extension of skforecast-ai for the Claude desktop application.

    python tools/release/build_desktop_extension.py

It writes `dist/skforecast-ai.mcpb` from `packages/desktop-extension/`. The
name has no version, so the link of the user guide to the file of the latest
GitHub release never changes. The file does not hold the packages, only the
`uv.lock` that pins them: the application downloads them from PyPI when it
installs the extension. That is why it is built once the release is on PyPI
(`packages/README.md`).

    python tools/release/build_desktop_extension.py --trial 1

builds `dist/skforecast-ai-X.Y.Z-dev.1.mcpb` with the wheels of this
checkout inside, to try the extension before the release. A higher number
is an update for the application.

It needs `uv` and `npx` (Node.js) on the `PATH`, and `build` for `--trial`.
The official tool of the format (`@anthropic-ai/mcpb`) validates the
manifest and packs the file.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "packages" / "desktop-extension"
LAUNCHER = ROOT / "packages" / "skforecast-ai-mcp"
FILES = ("manifest.json", "pyproject.toml", "server.py", "icon.png")
PACKAGES = ("skforecast-ai", "skforecast-ai-mcp")
MCPB = "@anthropic-ai/mcpb@2.1.2"
PYPI = "https://pypi.org/simple"


def _run(*command: str, cwd: Path = ROOT) -> None:
    """Run a command and stop the build if it fails."""
    executable = shutil.which(command[0])
    if executable is None:
        sys.exit(f"`{command[0]}` is not on the PATH.")
    if subprocess.run([executable, *command[1:]], cwd=cwd).returncode:
        sys.exit(f"Failed: {' '.join(command)}")


def check_versions(source: Path = SOURCE) -> str:
    """Return the version of the extension, the same in all its files."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]["version"]
    project = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    # Only the packages of this repository follow its version.
    pins = [
        item.split("==")[-1]
        for item in project["dependencies"]
        if re.split(r"[\[=<>]", item)[0] in PACKAGES
    ]
    found = {manifest["version"], project["version"], *pins}
    if found != {version}:
        sys.exit(
            f"The files of {source.name} have the versions {sorted(found)} "
            f"and pyproject.toml has {version}: run the release-bump skill."
        )

    return version


def _add_wheels(bundle: Path, version: str, trial: int) -> None:
    """Put the wheels of this checkout in the bundle and point uv at them."""
    wheels = bundle / "wheels"
    for project in (ROOT, LAUNCHER):
        _run(
            sys.executable, "-m", "build", "--wheel",
            "--outdir", str(wheels), str(project),
        )
    sources = "".join(
        f'{name} = {{ path = "wheels/{name.replace("-", "_")}-{version}'
        '-py3-none-any.whl" }\n'
        for name in PACKAGES
    )
    with (bundle / "pyproject.toml").open("a", encoding="utf-8") as fh:
        fh.write(f"\n[tool.uv.sources]\n{sources}")
    path = bundle / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["version"] = f"{version}-dev.{trial}"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def check_no_prereleases(lock: Path) -> None:
    """
    Stop the build if `uv.lock` has a pre-release of another project.

    uv falls back to one when it is the only version that fits the newest
    NumPy: a beta of numba without a limit on it left the extension without
    ARIMA.
    """
    packages = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    found = [
        f"{package['name']} {package['version']}"
        for package in packages
        if package["name"] not in (*PACKAGES, "skforecast-ai-desktop")
        and re.search(r"\d(a|b|rc|\.dev)\d", package.get("version", ""))
    ]
    if found:
        sys.exit(f"Pre-releases in uv.lock: {', '.join(found)}.")


def build(trial: int | None) -> Path:
    """Build the extension and return the path of the file."""
    version = check_versions()
    name = "skforecast-ai" if trial is None else f"skforecast-ai-{version}-dev.{trial}"
    output = ROOT / "dist" / f"{name}.mcpb"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="skforecast-ai-mcpb-") as folder:
        bundle = Path(folder)
        for file in FILES:
            shutil.copy(SOURCE / file, bundle / file)
        if trial is not None:
            _add_wheels(bundle, version, trial)
        # The index by name: the settings of uv of this machine may have
        # another one, whose URLs would end in the file.
        _run("uv", "lock", "--default-index", PYPI, cwd=bundle)
        check_no_prereleases(bundle / "uv.lock")
        _run("npx", "--yes", MCPB, "validate", "manifest.json", cwd=bundle)
        _run("npx", "--yes", MCPB, "pack", ".", str(output), cwd=bundle)

    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--trial", type=int, metavar="N",
        help="Build X.Y.Z-dev.N with the wheels of this checkout, not PyPI.",
    )
    arguments = parser.parse_args()
    output = build(arguments.trial)
    print(f"{output} ({output.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    main()
