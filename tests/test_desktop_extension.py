# Unit test of the extension for the Claude desktop application

import importlib.util
import json
import re
import sys
import tomllib
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTENSION = ROOT / "packages" / "desktop-extension"


def _project(folder: Path) -> dict:
    """
    Return the `project` table of the pyproject.toml of a folder.
    """
    text = (folder / "pyproject.toml").read_text(encoding="utf-8")

    return tomllib.loads(text)["project"]


def _manifest() -> dict:
    """
    Return the manifest of the extension.
    """
    return json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))


def _server_module(monkeypatch):
    """
    Return the entry point of the extension, loaded from its file with a
    stand-in for the launcher, which the environment of the tests does not
    have installed.
    """
    launcher = types.ModuleType("skforecast_ai_mcp")
    launcher.main = lambda: None
    monkeypatch.setitem(sys.modules, "skforecast_ai_mcp", launcher)
    spec = importlib.util.spec_from_file_location(
        "desktop_extension_under_test", EXTENSION / "server.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def test_desktop_extension_versions_match_pyproject():
    """
    Test that the versions of the extension and its pins of the launcher and
    of `skforecast-ai[foundation]` are the version of pyproject.toml, and
    that it includes XGBoost, which the profile proposes to the agent.
    """
    version = _project(ROOT)["version"]
    project = _project(EXTENSION)

    assert _manifest()["version"] == version
    assert project["version"] == version
    assert project["dependencies"] == [
        f"skforecast-ai-mcp=={version}",
        f"skforecast-ai[foundation]=={version}",
        "xgboost>=3.5",
    ]


def test_desktop_extension_manifest_passes_the_data_folder():
    """
    Test that the application starts the entry point with uv and gives it as
    `--allow-dir` the folder it asks the user for, which is required.
    """
    manifest = _manifest()
    server = manifest["server"]
    folder = manifest["user_config"]["data_dir"]

    assert server["type"] == "uv"
    assert server["entry_point"] == "server.py"
    assert server["mcp_config"]["command"] == "uv"
    assert server["mcp_config"]["args"][-3:] == [
        "server.py", "--allow-dir", "${user_config.data_dir}",
    ]
    assert (folder["type"], folder["required"]) == ("directory", True)


def test_desktop_extension_python_versions_agree():
    """
    Test that the manifest and the pyproject.toml ask for the same Python.
    """
    assert (
        _manifest()["compatibility"]["runtimes"]["python"]
        == _project(EXTENSION)["requires-python"]
    )


def test_desktop_extension_texts_name_the_results_folder(monkeypatch):
    """
    Test that the description of the extension, the one of its setting and
    the user guide name the folder the entry point creates.
    """
    folder = _server_module(monkeypatch).RESULTS_FOLDER
    manifest = _manifest()
    guide = ROOT / "docs" / "user-guides" / "mcp-server.md"

    assert folder == "skforecast-ai-results"
    assert folder in manifest["long_description"]
    assert folder in manifest["user_config"]["data_dir"]["description"]
    assert folder in guide.read_text(encoding="utf-8")


def test_with_output_dir_creates_the_folder_inside_the_data_folder(
    monkeypatch, tmp_path
):
    """
    Test that the results go to a new folder inside the allowed directory,
    left empty by the check, and that a second start uses the same one.
    """
    data = tmp_path / "Previsión ventas"
    data.mkdir()
    results = data / "skforecast-ai-results"
    module = _server_module(monkeypatch)
    expected = ["--allow-dir", str(data), "--output-dir", str(results)]

    assert module.with_output_dir(["--allow-dir", str(data)]) == expected
    assert list(results.iterdir()) == []
    assert module.with_output_dir(["--allow-dir", str(data)]) == expected


def test_with_output_dir_keeps_arguments_when_folder_cannot_be_written(
    monkeypatch, tmp_path, capsys
):
    """
    Test that the arguments do not change, and the log says why, when the
    results folder cannot be created: here a file has its name.
    """
    (tmp_path / "skforecast-ai-results").write_text("", encoding="utf-8")
    module = _server_module(monkeypatch)
    args = ["--allow-dir", str(tmp_path)]

    assert module.with_output_dir(args) == args
    captured = capsys.readouterr()
    assert captured.out == ""
    assert re.match("The results go to a temporary directory: ", captured.err)


def test_with_output_dir_keeps_arguments_when_data_folder_is_missing(
    monkeypatch, tmp_path
):
    """
    Test that a data folder that does not exist (deleted, or on a disk that
    is not connected) is not created: the server gives its own error.
    """
    missing = tmp_path / "missing"
    args = ["--allow-dir", str(missing)]

    assert _server_module(monkeypatch).with_output_dir(args) == args
    assert not missing.exists()
