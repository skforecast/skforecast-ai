# Unit test tool get_skill

import subprocess
import sys
from pathlib import Path
from typing import get_args

import pytest

from skforecast_ai.llm.skills import ALL_SKILLS, skforecast_docs_version
from skforecast_ai.mcp import _preload, create_server
from skforecast_ai.mcp._preload import Preload
from skforecast_ai.mcp.models import SERVER_SKILL, SkillName

from .fixtures_mcp import call, content_of, error_of, run_session

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO_ROOT / "skforecast_ai" / "skills"
SERVER_SKILL_PATH = (
    REPO_ROOT / "skforecast_ai" / "mcp" / "skills" / SERVER_SKILL / "SKILL.md"
)

# Size from which Claude Code writes a result to a file instead of showing it
# to the agent.
MAX_RESULT_CHARS = 50_000

FEATURE_ENGINEERING_REFERENCES = [
    "calendar-features-reference.md",
    "rolling-stats-reference.md",
]


def test_tool_get_skill_returns_every_file_of_every_skill(tmp_path):
    """
    Test that the SKILL.md and each reference file of the 17 skills are
    returned whole and identical to the file, with the names of the
    references of the skill and the version of skforecast, and that no
    response reaches the size Claude Code does not show to the agent.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    expected = {}
    for name in ALL_SKILLS:
        references = sorted(
            path.name for path in (SKILLS_DIR / name).glob("references/*")
        )
        expected[name, None] = (SKILLS_DIR / name / "SKILL.md", references)
        for reference in references:
            path = SKILLS_DIR / name / "references" / reference
            expected[name, reference] = (path, references)

    async def steps(client):
        return {
            (name, reference): await client.call_tool(
                "get_skill", {"name": name, "reference": reference}
            )
            for name, reference in expected
        }

    results = run_session(server, steps)

    files = {path for path in SKILLS_DIR.rglob("*") if path.is_file()}
    assert {path for path, _ in expected.values()} == files
    for (name, reference), (path, references) in expected.items():
        assert content_of(results[name, reference]) == {
            "name": name,
            "reference": reference,
            "text": path.read_text(encoding="utf-8"),
            "references": references,
            "skforecast_version": skforecast_docs_version(),
        }
        assert len(results[name, reference].content[0].text) < MAX_RESULT_CHARS


def test_tool_get_skill_returns_the_skill_of_the_server(tmp_path):
    """
    Test that the skill of the server, which its instructions name, is
    returned whole, so a client without the plugin can read it, that it
    lists no references, and that a reference of it is `invalid_argument`.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    result = call(server, "get_skill", {"name": SERVER_SKILL})
    error = error_of(
        call(server, "get_skill", {"name": SERVER_SKILL, "reference": "a.md"}),
        "get_skill",
    )

    assert content_of(result) == {
        "name": "skforecast-ai-forecasting",
        "reference": None,
        "text": SERVER_SKILL_PATH.read_text(encoding="utf-8"),
        "references": [],
        "skforecast_version": skforecast_docs_version(),
    }
    assert len(result.content[0].text) < MAX_RESULT_CHARS
    assert (error["code"], error["field"]) == ("invalid_argument", "reference")
    assert error["message"] == (
        "The skill 'skforecast-ai-forecasting' has no reference file 'a.md'. "
        "It has none: leave `reference` null."
    )


def test_tool_get_skill_names_are_those_of_the_package():
    """
    Test that the names the schema lists are that of the server, first, and
    those of `ALL_SKILLS`, in the same order.
    """
    assert list(get_args(SkillName)) == ["skforecast-ai-forecasting", *ALL_SKILLS]


@pytest.mark.parametrize(
    "reference",
    [
        "no-such-file.md",
        "",
        "SKILL.md",
        "../SKILL.md",
        "../../drift-detection/SKILL.md",
        "references/../SKILL.md",
        "references/references/rolling-stats-reference.md",
        "./rolling-stats-reference.md",
        str(SKILLS_DIR / "drift-detection" / "SKILL.md"),
    ],
    ids=lambda reference: f"reference: {reference[:40]!r}",
)
def test_tool_get_skill_invalid_argument_when_reference_is_not_a_file_of_the_skill(
    tmp_path, reference
):
    """
    Test that `reference` is only compared with the names of the reference
    files: any other text, also the path of a file that exists, is
    `invalid_argument` with the list of the valid ones, and reads nothing.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    error = error_of(
        call(
            server,
            "get_skill",
            {"name": "feature-engineering", "reference": reference},
        ),
        "get_skill",
    )

    assert error == {
        "code": "invalid_argument",
        "message": (
            f"The skill 'feature-engineering' has no reference file "
            f"{reference.removeprefix('references/')!r}. Its reference files: "
            f"{FEATURE_ENGINEERING_REFERENCES}."
        ),
        "field": "reference",
        "hint": None,
        "details": None,
    }


def test_tool_get_skill_accepts_a_reference_as_the_skill_links_it(tmp_path):
    """
    Test that `references/<file>`, as the SKILL.md files write their links,
    reads the same file as its name alone.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    name = "rolling-stats-reference.md"

    linked, alone = (
        content_of(
            call(
                server,
                "get_skill",
                {"name": "feature-engineering", "reference": reference},
            )
        )
        for reference in (f"references/{name}", name)
    )

    assert linked == alone
    assert linked["reference"] == name


def test_tool_get_skill_invalid_argument_when_the_skill_has_no_references(tmp_path):
    """
    Test that a reference of a skill without reference files is
    `invalid_argument`, and that the message says to leave it null.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    error = error_of(
        call(server, "get_skill", {"name": "drift-detection", "reference": "a.md"}),
        "get_skill",
    )

    assert (error["code"], error["field"]) == ("invalid_argument", "reference")
    assert error["message"] == (
        "The skill 'drift-detection' has no reference file 'a.md'. It has none: "
        "leave `reference` null."
    )


@pytest.mark.parametrize(
    "name",
    ["ask", "../mcp/skills/skforecast-ai-forecasting", "drift-detection/SKILL.md"],
    ids=lambda name: f"name: {name}",
)
def test_tool_get_skill_invalid_argument_when_name_is_not_a_skill(tmp_path, name):
    """
    Test that a name out of the list is `invalid_argument` on `name`, also a
    path or the forms that `load_skill` takes, with the valid names.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")

    error = error_of(call(server, "get_skill", {"name": name}), "get_skill")

    assert (error["code"], error["field"]) == ("invalid_argument", "name")
    assert [skill for skill in ALL_SKILLS if skill not in error["message"]] == []


def test_tool_get_skill_answers_without_pandas_nor_skforecast(tmp_path):
    """
    Test that a call reads a skill without starting the background import of
    the core nor importing pandas, NumPy, scipy, scikit-learn or skforecast.
    It runs in a fresh interpreter because the test process has already
    imported everything.
    """
    code = (
        "import sys\n"
        "import anyio\n"
        "from mcp import Client\n"
        "from skforecast_ai.mcp import create_server\n"
        "from skforecast_ai.mcp._preload import PRELOAD\n"
        f"server = create_server(allow_dir={str(tmp_path)!r}, "
        f"output_dir={str(tmp_path / 'out')!r})\n"
        "async def main():\n"
        "    async with Client(server) as client:\n"
        "        arguments = {'name': 'drift-detection'}\n"
        "        return await client.call_tool('get_skill', arguments)\n"
        "result = anyio.run(main)\n"
        "heavy = {'pandas', 'numpy', 'scipy', 'sklearn', 'skforecast'}\n"
        "loaded = sorted({name.split('.')[0] for name in sys.modules} & heavy)\n"
        "print(result.is_error, PRELOAD.started, loaded)\n"
    )

    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT, capture_output=True, text=True, timeout=120,
    )

    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.strip() == "False False []"


def test_tool_get_skill_answers_when_the_background_import_failed(
    tmp_path, monkeypatch
):
    """
    Test that a skill is still read when the core could not be imported,
    while a wrong name, whose error the schemas of the core describe, is
    then the `internal_error` of the other tools.
    """
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    monkeypatch.setattr(
        _preload, "PRELOAD", Preload(["skforecast_ai_module_that_does_not_exist"])
    )

    result = content_of(call(server, "get_skill", {"name": "drift-detection"}))
    error = error_of(call(server, "get_skill", {"name": "ask"}), "get_skill")

    assert result["name"] == "drift-detection"
    assert error["code"] == "internal_error"
    assert error["details"]["error_type"] == "ModuleNotFoundError"
