# Unit test of the Claude Code plugin and its marketplace

import json
import re
import struct
from pathlib import Path

from skforecast_ai import __version__

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_SKILL = (
    ROOT / "skforecast_ai" / "mcp" / "skills" / "skforecast-ai-forecasting" / "SKILL.md"
)
SYNCED_SKILLS = ROOT / "skforecast_ai" / "skills"
PLUGIN = ROOT / "plugin"


def _pyproject_version() -> str:
    """
    Return the version of the package written in pyproject.toml.
    """
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")

    return re.search(r'^version = "([^"]+)"$', text, flags=re.MULTILINE).group(1)


def _json(path: Path) -> dict:
    """
    Return the content of a JSON file.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def _files(directory: Path) -> dict[str, bytes]:
    """
    Return the content of every file under a directory by its relative path,
    without the `.DS_Store` files that macOS leaves and git ignores.
    """
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and path.name != ".DS_Store"
    }


def test_plugin_skill_is_a_copy_of_the_package_skill():
    """
    Test that the SKILL.md of the plugin is a byte for byte copy of the one
    in the package, which is the source. After changing the package one,
    copy it: `cp skforecast_ai/mcp/skills/skforecast-ai-forecasting/SKILL.md
    plugin/skills/skforecast-ai-forecasting/SKILL.md`.
    """
    copy = PLUGIN / "skills" / "skforecast-ai-forecasting" / "SKILL.md"

    assert copy.read_bytes() == PACKAGE_SKILL.read_bytes()


def test_plugin_skforecast_skills_are_a_copy_of_the_synced_ones():
    """
    Test that the plugin has the skills of `skforecast_ai/skills/`, byte for
    byte, with no file missing and none left over: besides them it only has
    the skill of the server. The original is synced from skforecast, so the
    copy is never edited: rewrite it with
    `python tools/ai/sync_skforecast_assets.py --plugin-copy`.
    """
    original = _files(SYNCED_SKILLS)
    copy = {
        path: content
        for path, content in _files(PLUGIN / "skills").items()
        if not path.startswith("skforecast-ai-forecasting/")
    }
    different = sorted(
        path
        for path in original.keys() | copy.keys()
        if original.get(path) != copy.get(path)
    )

    assert different == [], (
        "plugin/skills/ is not a copy of skforecast_ai/skills/. Rewrite it with "
        "`python tools/ai/sync_skforecast_assets.py --plugin-copy`."
    )


def test_plugin_versions_match_pyproject():
    """
    Test that `skforecast_ai.__version__`, the versions of plugin.json, of
    the marketplace and of its plugin entry, and the pin of the package in
    .mcp.json are the version of pyproject.toml, so a release never
    installs another server.
    """
    version = _pyproject_version()
    plugin = _json(PLUGIN / ".claude-plugin" / "plugin.json")
    marketplace = _json(ROOT / ".claude-plugin" / "marketplace.json")
    mcp = _json(PLUGIN / ".mcp.json")
    args = mcp["mcpServers"]["skforecast-ai"]["args"]

    assert __version__ == version
    assert plugin["version"] == version
    assert marketplace["metadata"]["version"] == version
    assert [p["version"] for p in marketplace["plugins"]] == [version]
    assert args[0] == f"skforecast-ai-mcp=={version}"


def test_plugin_marketplace_and_server_command():
    """
    Test that the marketplace serves one plugin, named as the package, from
    `./plugin`, and that the server starts with uvx, through the launcher,
    reading the project the agent works in and without serving the skills,
    which the plugin already brings. The command carries no path:
    the plugin directory of Anthropic rejects one written with a variable
    other than `${CLAUDE_PLUGIN_ROOT}`.
    """
    marketplace = _json(ROOT / ".claude-plugin" / "marketplace.json")
    plugin = _json(PLUGIN / ".claude-plugin" / "plugin.json")
    server = _json(PLUGIN / ".mcp.json")["mcpServers"]

    assert marketplace["name"] == "skforecast-ai"
    assert [(p["name"], p["source"]) for p in marketplace["plugins"]] == [
        ("skforecast-ai", "./plugin")
    ]
    assert plugin["name"] == "skforecast-ai"
    assert plugin["license"] == "Apache-2.0"
    assert list(server) == ["skforecast-ai"]
    assert server["skforecast-ai"]["command"] == "uvx"
    assert server["skforecast-ai"]["args"][1:] == [
        "--allow-project-dir", "--no-skills"
    ]


def test_plugin_listing_fields_of_the_directory():
    """
    Test the fields the plugin directory of Anthropic reads for the listing:
    the name shown is the name of the package, not a title made from it, the
    documentation and support links are https URLs of the project, and the
    privacy link points to a section that the README of the plugin has.
    """
    plugin = _json(PLUGIN / ".claude-plugin" / "plugin.json")
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")

    assert plugin["privacyPolicyUrl"] == (
        "https://github.com/skforecast/skforecast-ai/blob/main/plugin/README.md"
        "#privacy"
    )
    assert "## Privacy" in readme.splitlines()

    assert plugin["displayName"] == "skforecast-ai"
    assert plugin["documentationUrl"] == (
        "https://ai.skforecast.org/stable/user-guides/mcp-server.html"
    )
    assert plugin["supportUrl"] == (
        "https://github.com/skforecast/skforecast-ai/issues"
    )


def test_plugin_readme_meets_the_directory_requirements():
    """
    Test that the plugin folder has a README with at least 40 words outside
    code blocks, which the plugin directory of Anthropic requires and shows
    as the description of the listing, and that it shows the command the
    plugin runs.
    """
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    prose = re.sub(r"```.*?```", "", readme, flags=re.DOTALL)

    assert len(prose.split()) >= 40
    assert "uvx skforecast-ai-mcp==<version> --allow-project-dir --no-skills" in readme


def test_plugin_icon_meets_the_directory_requirements():
    """
    Test that the icon of the plugin is where the plugin directory of
    Anthropic looks for it and is what it accepts: a square PNG of 512 to
    2048 pixels on each side, under 2 MB.
    """
    icon = (PLUGIN / ".claude-plugin" / "icon.png").read_bytes()
    width, height = struct.unpack(">II", icon[16:24])

    assert icon[:8] == b"\x89PNG\r\n\x1a\n"
    assert width == height
    assert 512 <= width <= 2048
    assert len(icon) < 2 * 1024 * 1024
