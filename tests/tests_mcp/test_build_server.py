# Unit test _build_server

import logging
import sys
from pathlib import Path
import anyio
import pytest
from mcp import Client
from mcp.extensions.skills import server as skills_extension
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.extensions.skills.types import EXTENSION_ID
from mcp.server.mcpserver import MCPServer

import skforecast_ai
from skforecast_ai.llm.skills import ALL_SKILLS
from skforecast_ai.mcp import create_server, run_server

from .fixtures_mcp import call, run_session

PACKAGE = Path(skforecast_ai.__file__).parent
SERVER_SKILL = "skforecast-ai-forecasting"
WARNING = (
    "The server starts without the Skills extension of MCP ({error}). The "
    "tools work as usual, and `get_skill` gives the skills."
)


def _run_skills_session(server, steps):
    """
    Open an in-memory client of `server` that supports the Skills extension,
    await `steps(client, skills)` and return its result.
    """

    async def main():
        async with Client(server, extensions=[SkillsClientExtension()]) as client:
            return await steps(client, client.extension(SkillsClientExtension))

    return anyio.run(main)


def _tools_and_extensions(server, **client_arguments):
    """
    Return the number of tools of `server` and the extensions it advertises.
    """

    async def main():
        async with Client(server, **client_arguments) as client:
            tools = (await client.list_tools()).tools
            return len(tools), client.server_capabilities.extensions or {}

    return anyio.run(main)


def _raise(error):
    """
    Return a function that raises `error` whatever its arguments.
    """

    def fail(*args, **kwargs):
        raise error

    return fail


def test_build_server_offers_the_skills_of_the_package(tmp_path):
    """
    Test that a client with the Skills extension lists the 17 skills of
    skforecast and the one of the server, and that every file it reads is
    the one of the package (the client also checks it against the digest the
    server gives).
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    async def steps(client, skills):
        listed = (await skills.list_skills()).skills
        return {
            skill.frontmatter["name"]: {
                resource.uri: (await skills.read_file(skill, resource.uri)).content
                for resource in skill.resources
            }
            for skill in listed
        }

    served = _run_skills_session(server, steps)

    assert len(served) == 18
    assert set(served) == {*ALL_SKILLS, SERVER_SKILL}
    for name, files in served.items():
        root = PACKAGE / "mcp" / "skills" if name == SERVER_SKILL else PACKAGE / "skills"
        expected = {
            f"skill://{path.relative_to(root).as_posix()}": path.read_bytes()
            for path in (root / name).rglob("*")
            if path.is_file()
        }
        assert files == expected


def test_build_server_without_skills_when_serve_skills_is_false(tmp_path):
    """
    Test that `serve_skills=False` leaves the extension out, with its files
    as resources, and that the tools, `get_skill` among them, do not change.
    """
    server = create_server(
        allow_dir=tmp_path, output_dir=tmp_path / "out", serve_skills=False
    )

    async def steps(client):
        return (await client.list_resources()).resources

    assert _tools_and_extensions(server) == (12, {})
    assert run_session(server, steps) == []
    assert not call(server, "get_skill", {"name": "choosing-a-forecaster"}).is_error


def test_build_server_tools_work_for_a_client_of_the_previous_protocol(tmp_path):
    """
    Test that a client that connects with the `initialize` handshake, which
    knows no extensions, sees the same tools.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    n_tools, _ = _tools_and_extensions(server, mode="legacy")

    assert n_tools == 12
    assert list(_tools_and_extensions(server)[1]) == [EXTENSION_ID]


@pytest.mark.parametrize("fault", ["import", "read", "register"])
def test_build_server_without_the_extension_when_it_fails(
    tmp_path, monkeypatch, caplog, fault
):
    """
    Test that the server is created with all its tools, and a warning in its
    log, when the installed version of `mcp` no longer has the extension
    where it was, cannot read the skills (PyYAML is missing) or does not
    accept the extension.
    """
    if fault == "import":
        monkeypatch.setitem(sys.modules, "mcp.extensions.skills.server", None)
        error = (
            "ModuleNotFoundError: import of mcp.extensions.skills.server "
            "halted; None in sys.modules"
        )
    elif fault == "read":
        monkeypatch.setattr(
            skills_extension, "Skills", _raise(ImportError("needs PyYAML"))
        )
        error = "ImportError: needs PyYAML"
    else:
        original = MCPServer.__init__

        def init(self, *args, **kwargs):
            if "extensions" in kwargs:
                raise TypeError("unexpected keyword argument 'extensions'")
            original(self, *args, **kwargs)

        monkeypatch.setattr(MCPServer, "__init__", init)
        error = "TypeError: unexpected keyword argument 'extensions'"

    with caplog.at_level(logging.WARNING, logger="skforecast_ai.mcp"):
        server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    assert [record.getMessage() for record in caplog.records] == [
        WARNING.format(error=error)
    ]
    assert _tools_and_extensions(server) == (12, {})
    assert not call(server, "get_skill", {"name": "choosing-a-forecaster"}).is_error


def test_build_server_failure_of_the_extension_is_in_the_log_of_run_server(
    tmp_path, monkeypatch, capsys
):
    """
    Test that `run_server` starts without the extension when it fails and
    writes it as one line of its log, where the user can find why the client
    lists no skills.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(skills_extension, "Skills", _raise(ValueError("no skills")))
    served = []
    monkeypatch.setattr(
        MCPServer, "run", lambda self, transport="stdio": served.append(self.name)
    )

    run_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    lines = capsys.readouterr().err.splitlines()
    assert served == ["skforecast-ai"]
    assert len(lines) == 2
    assert lines[1].endswith(
        "WARNING skforecast_ai.mcp: "
        + WARNING.format(error="ValueError: no skills")
    )
