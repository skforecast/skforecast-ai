# Unit test skill_references skforecast_ai.llm.skills

from skforecast_ai.llm.skills import _SKILLS_DIR, skill_references


NAMES = [
    "forecaster-constructors.md",
    "forecaster-methods.md",
    "model-selection-signatures.md",
    "preprocessing-signatures.md",
]


def test_skill_references_output_files_by_name():
    """
    Test that the reference files of a skill are returned by name, sorted,
    with their paths, and that a skill without them gives an empty dict.
    """
    references_dir = _SKILLS_DIR / "complete-api-reference" / "references"

    result = skill_references("complete-api-reference")

    assert list(result) == NAMES
    assert result == {name: references_dir / name for name in NAMES}
    assert skill_references("drift-detection") == {}
