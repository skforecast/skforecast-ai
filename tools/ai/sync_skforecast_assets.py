#!/usr/bin/env python3
"""
Sync AI assets (llms-base.txt and skills/) from the skforecast core repo.

Downloads from a configurable branch/tag and places files into:
  - skforecast_ai/resources/llms-base.txt
  - skforecast_ai/skills/<skill-name>/SKILL.md  (full refresh)
  - plugin/skills/<skill-name>/  (byte for byte copy of the previous one, so
    the Claude Code plugin brings the skills too; its own skill, the one of
    `skforecast_ai/mcp/skills/`, is left as it is)

Usage
-----
    # Sync all assets from the default branch
    python tools/ai/sync_skforecast_assets.py

    # Sync from a specific branch or tag
    python tools/ai/sync_skforecast_assets.py --branch 0.23.x

    # CI check: verify local copies match the remote version
    python tools/ai/sync_skforecast_assets.py --check

    # CI check against a specific branch
    python tools/ai/sync_skforecast_assets.py --check --branch v0.22.0

    # Print the local skill inventory as a Markdown table (no network)
    python tools/ai/sync_skforecast_assets.py --inventory

    # Rewrite only the copy of the plugin from skforecast_ai/skills/ (no network)
    python tools/ai/sync_skforecast_assets.py --plugin-copy

    # Sync, or check, from an archive file instead of downloading it, where
    # github.com cannot be reached (a cloud session, whose proxy answers 403).
    # The archive needs a top-level directory, as the ones GitHub serves:
    git -C ../skforecast archive --format=tar.gz --prefix=skforecast/ \
        0.28.x -o /tmp/skforecast.tar.gz
    python tools/ai/sync_skforecast_assets.py --archive /tmp/skforecast.tar.gz
    python tools/ai/sync_skforecast_assets.py --check --archive /tmp/skforecast.tar.gz

Both the sync and the check report the skills added, removed or whose
description changed, because the skill inventory is mirrored by hand in
`skforecast_ai/llm/skills.py`, `docs/user-guides/skills.md` and the tests.

The sync also rewrites the token estimates in `skforecast_ai/llm/skills.py`
(what `measure_skill_tokens.py --update` does), since they are derived from
the files it has just written. The check never writes anything.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import shutil
import sys
import tarfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# Sibling script: importable because running this file puts tools/ai/ first
# on sys.path.
from measure_skill_tokens import (
    SKILLS_MODULE,
    collect_estimates,
    read_skills_file,
    update_skills_file,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DEFAULT_BRANCH = "auto"

REPO_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
DEST_LLMS = REPO_ROOT / "skforecast_ai" / "resources" / "llms-base.txt"
DEST_SKILLS = REPO_ROOT / "skforecast_ai" / "skills"
DEST_PLUGIN_SKILLS = REPO_ROOT / "plugin" / "skills"
# The skills written here, which the plugin has next to the synced ones.
OWN_SKILLS = REPO_ROOT / "skforecast_ai" / "mcp" / "skills"

# Paths inside the skforecast tarball (relative to archive root)
TARBALL_LLMS_PATH = "tools/ai/llms-base.txt"
TARBALL_SKILLS_PREFIX = "skills/"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _resolve_branch(branch: str) -> str:
    """
    Resolve branch name. If 'auto', derive from pyproject.toml.

    Parses the skforecast dependency spec (e.g. 'skforecast>=0.22,<0.23')
    and returns the branch pattern '{major}.{minor}.x' (e.g. '0.22.x'). A
    patch number in the pin ('skforecast>=0.26.0') is left out: release
    branches are named after the minor version.
    """
    if branch != "auto":
        return branch

    if not PYPROJECT_PATH.exists():
        sys.exit(
            "Error: --branch auto requires pyproject.toml at repo root.\n"
            f"Expected: {PYPROJECT_PATH}"
        )

    content = PYPROJECT_PATH.read_text()
    # Match: "skforecast>=0.22", "skforecast>=0.22,<0.23" or
    # "skforecast>=0.26.0" (major and minor only).
    match = re.search(r'"skforecast>=(\d+\.\d+)', content)
    if not match:
        sys.exit(
            "Error: could not find skforecast version pin in pyproject.toml.\n"
            "Expected a dependency like: \"skforecast>=0.22,<0.23\""
        )

    version = match.group(1)  # e.g. "0.22"
    resolved = f"{version}.x"
    print(f"Resolved --branch auto -> {resolved} (from pyproject.toml)")
    return resolved


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive_url(branch: str) -> str:
    return f"https://github.com/skforecast/skforecast/archive/{branch}.tar.gz"


def _download(url: str, branch: str) -> bytes:
    """Download *url* and return its content as bytes."""
    req = Request(url, headers={"User-Agent": "skforecast-ai-sync/1.0"})
    try:
        with urlopen(req, timeout=60) as resp:  # noqa: S310
            return resp.read()
    except HTTPError as exc:
        sys.exit(
            f"Error: HTTP {exc.code} when fetching {url}\n"
            f"Hint: does branch/tag '{branch}' exist in the skforecast repo?"
        )
    except URLError as exc:
        sys.exit(f"Error: could not reach {url}: {exc.reason}")


def _read_archive(archive: Path) -> bytes:
    """Return the content of the local archive file *archive* as bytes."""
    try:
        return archive.read_bytes()
    except OSError as exc:
        sys.exit(f"Error: could not read the archive {archive}: {exc.strerror}")


def _fetch(branch: str, archive: Path | None) -> bytes:
    """
    Return the bytes of the skforecast archive: those of the file *archive*
    when one is given, otherwise the download of *branch* from GitHub.
    """
    if archive is not None:
        print(f"Reading skforecast archive from {archive} ...")
        return _read_archive(archive)
    print(f"Downloading skforecast archive (branch: {branch}) ...")
    return _download(_archive_url(branch), branch)


def _extract_from_tarball(
    data: bytes,
) -> tuple[bytes | None, dict[str, bytes]]:
    """
    Extract llms-base.txt and skills from tarball bytes.

    Exits when the bytes are not a tar archive, when a skill file would be
    written outside the skills directory, or when the archive holds neither
    llms-base.txt nor skills under a top-level directory: syncing would
    write nothing and the check would pass without comparing anything.

    Returns
    -------
    llms_data : bytes or None
    skills : dict mapping relative paths (e.g. "skill-name/SKILL.md",
             "skill-name/references/file.md") -> file content bytes
    """
    llms_data = None
    skills: dict[str, bytes] = {}

    try:
        tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
    except tarfile.TarError as exc:
        sys.exit(f"Error: the archive is not a tar file: {exc}")

    with tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            # Strip the top-level archive directory (e.g. "skforecast-master/")
            parts = member.name.split("/", 1)
            if len(parts) < 2:
                continue
            rel_path = parts[1]

            if rel_path == TARBALL_LLMS_PATH:
                f = tf.extractfile(member)
                if f:
                    llms_data = f.read()

            elif rel_path.startswith(TARBALL_SKILLS_PREFIX):
                f = tf.extractfile(member)
                if f:
                    # e.g. "skills/complete-api-reference/references/method-signatures.md"
                    skill_rel = rel_path[len(TARBALL_SKILLS_PREFIX):]
                    # The path becomes a file under the skills directory.
                    if ".." in PurePosixPath(skill_rel).parts:
                        sys.exit(
                            f"Error: unsafe path in the archive: {member.name}"
                        )
                    skills[skill_rel] = f.read()

    if llms_data is None and not skills:
        sys.exit(
            f"Error: the archive holds neither {TARBALL_LLMS_PATH} nor "
            f"{TARBALL_SKILLS_PREFIX} under a top-level directory.\n"
            "Hint: an archive made with `git archive` needs "
            "`--prefix=skforecast/`."
        )

    return llms_data, skills


def _dir_hash(directory: Path, skip: frozenset[str] = frozenset()) -> str:
    """
    Compute combined hash of all files in directory (sorted, deterministic),
    except those under the top-level folders named in *skip*.
    """
    h = hashlib.sha256()
    if not directory.exists():
        return h.hexdigest()
    for file_path in sorted(directory.rglob("*")):
        if file_path.relative_to(directory).parts[0] in skip:
            continue
        if file_path.is_file():
            h.update(file_path.relative_to(directory).as_posix().encode())
            h.update(file_path.read_bytes())
    return h.hexdigest()


def _skills_hash_from_dict(skills: dict[str, bytes]) -> str:
    """Compute combined hash from extracted skills dict."""
    h = hashlib.sha256()
    for key in sorted(skills.keys()):
        h.update(key.encode())
        h.update(skills[key])
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Copy of the plugin
# ---------------------------------------------------------------------------
def _own_skill_names() -> frozenset[str]:
    """Names of the skills of the plugin that are not synced from skforecast."""
    return frozenset(path.name for path in OWN_SKILLS.iterdir() if path.is_dir())


def _exit_on_name_clash(names: set[str]) -> None:
    """
    Exit when a skforecast skill in *names* is called as one written here:
    its copy would replace the skill of the plugin.
    """
    clash = sorted(names & _own_skill_names())
    if clash:
        sys.exit(
            f"Error: {', '.join(clash)} is also a skill of "
            f"{OWN_SKILLS.relative_to(REPO_ROOT)}/, and the plugin has room for "
            "one skill per name. Nothing was written."
        )


def copy_to_plugin() -> None:
    """
    Rewrite the skforecast skills of the plugin from skforecast_ai/skills/.

    A full refresh, so a skill or a reference removed upstream does not stay
    in the plugin. The skills written here are left as they are.
    """
    source = _inventory_from_dir(DEST_SKILLS)
    if not source:
        sys.exit(f"Error: no skills found under {DEST_SKILLS}")
    _exit_on_name_clash({path.name for path in DEST_SKILLS.iterdir()})

    own = _own_skill_names()
    DEST_PLUGIN_SKILLS.mkdir(parents=True, exist_ok=True)
    for path in sorted(DEST_PLUGIN_SKILLS.iterdir()):
        if path.name in own:
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    shutil.copytree(DEST_SKILLS, DEST_PLUGIN_SKILLS, dirs_exist_ok=True)
    print(
        f"  {DEST_SKILLS.relative_to(REPO_ROOT)}/ -> "
        f"{DEST_PLUGIN_SKILLS.relative_to(REPO_ROOT)}/ ({len(source)} skills)"
    )


# ---------------------------------------------------------------------------
# Skill inventory
# ---------------------------------------------------------------------------
# Files kept in sync by hand whenever the inventory changes. Listed in the
# reminder printed after a sync so the change is not forgotten.
_MANUAL_INVENTORY_FILES = (
    "skforecast_ai/llm/skills.py (ALL_SKILLS, _TASK_TYPE_SKILLS, "
    "_KEYWORD_SKILLS, _SKILL_OVERRIDES)",
    "docs/user-guides/skills.md (skills table, checked by "
    "tests/test_docs_skills_page.py)",
    "tests/tests_llm/test_select_skills.py (upstream order test)",
)


def _parse_frontmatter(text: str) -> tuple[str | None, str]:
    """
    Return `(name, description)` from the YAML front matter of a SKILL.md.

    Only the two fields required by the Agent Skills format are read.
    The description may be a folded block (`description: >`), so the
    indented lines that follow the key are joined with single spaces.
    A hand-rolled parser keeps the script free of a PyYAML dependency.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, ""

    name: str | None = None
    description_lines: list[str] = []
    in_description = False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line.startswith((" ", "\t")):
            if in_description:
                description_lines.append(line.strip())
            continue
        in_description = False
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if key == "name":
            name = value
        elif key == "description":
            if value in ("", ">", "|", ">-", "|-"):
                in_description = True
            else:
                description_lines.append(value)

    return name, " ".join(description_lines).strip()


def _inventory_from_files(skills: dict[str, bytes]) -> dict[str, str]:
    """Map skill name to description from the extracted tarball files."""
    inventory: dict[str, str] = {}
    for rel_path, content in skills.items():
        parts = rel_path.split("/")
        if len(parts) == 2 and parts[1] == "SKILL.md":
            name, description = _parse_frontmatter(content.decode("utf-8"))
            inventory[name or parts[0]] = description
    return inventory


def _inventory_from_dir(directory: Path) -> dict[str, str]:
    """Map skill name to description from a local skills directory."""
    inventory: dict[str, str] = {}
    if not directory.exists():
        return inventory
    for skill_file in sorted(directory.glob("*/SKILL.md")):
        name, description = _parse_frontmatter(
            skill_file.read_text(encoding="utf-8")
        )
        inventory[name or skill_file.parent.name] = description
    return inventory


def _inventory_diff(
    local: dict[str, str], remote: dict[str, str]
) -> dict[str, list[str]]:
    """Return the skills added, removed and re-described between two inventories."""
    return {
        "added": sorted(set(remote) - set(local)),
        "removed": sorted(set(local) - set(remote)),
        "changed": sorted(
            name
            for name in set(local) & set(remote)
            if local[name] != remote[name]
        ),
    }


def _report_inventory_changes(
    local: dict[str, str], remote: dict[str, str], indent: str = "  "
) -> bool:
    """
    Print the inventory differences and return whether there were any.

    The hash comparison in `check()` only says that something changed;
    this names the skills, which is what the maintainer needs to decide
    whether the hand-maintained inventory files must be updated.
    """
    diff = _inventory_diff(local, remote)
    if not any(diff.values()):
        print(f"{indent}Skill inventory unchanged ({len(remote)} skills).")
        return False

    print(f"{indent}Skill inventory changes:")
    for label, names in (
        ("added", diff["added"]),
        ("removed", diff["removed"]),
        ("description changed", diff["changed"]),
    ):
        if names:
            print(f"{indent}  {label}: {', '.join(names)}")
    return True


def _print_manual_files_reminder() -> None:
    """Tell the maintainer which files mirror the inventory by hand."""
    print(
        "\nThe skill inventory changed. Update the files maintained by hand:"
    )
    for entry in _MANUAL_INVENTORY_FILES:
        print(f"  - {entry}")


def _update_token_estimates() -> None:
    """
    Rewrite the token estimates in skills.py from the files just synced.

    The estimates go stale with any content change, not only when the
    inventory changes, and they involve no decision: leaving them to a
    manual step only defers the failure to the CI check.
    """
    module = SKILLS_MODULE.relative_to(REPO_ROOT)
    old_skills, old_reference = read_skills_file()
    new_skills, new_reference = collect_estimates()

    changes = [
        f"{name}: {old_skills.get(name, 'new')} -> {tokens}"
        for name, tokens in new_skills.items()
        if old_skills.get(name) != tokens
    ]
    changes += [
        f"{name}: {tokens} -> removed"
        for name, tokens in old_skills.items()
        if name not in new_skills
    ]
    if old_reference != new_reference:
        changes.append(f"llms-base.txt: {old_reference} -> {new_reference}")

    if not changes:
        print(f"  Token estimates unchanged in {module}.")
        return

    if not update_skills_file(new_skills, new_reference):
        sys.exit(f"Error: could not update the token estimates in {module}.")
    print(f"  Token estimates updated in {module}:")
    for change in changes:
        print(f"    {change}")


def print_inventory() -> None:
    """Print the local skill inventory as a Markdown table (no network)."""
    inventory = _inventory_from_dir(DEST_SKILLS)
    if not inventory:
        sys.exit(f"Error: no skills found under {DEST_SKILLS}")
    print("| Skill | Description |")
    print("|---|---|")
    for name, description in inventory.items():
        print(f"| `{name}` | {description} |")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def sync(branch: str, archive: Path | None = None) -> None:
    """
    Write llms-base.txt and skills/ from the tarball of *branch*, or from
    the file *archive* when one is given, and the copy of the skills in the
    plugin.
    """
    data = _fetch(branch, archive)

    llms_data, skills = _extract_from_tarball(data)
    _exit_on_name_clash({rel_path.split("/")[0] for rel_path in skills})

    # --- llms-base.txt ---
    if llms_data is None:
        print("Warning: llms-base.txt not found in archive.")
    else:
        DEST_LLMS.parent.mkdir(parents=True, exist_ok=True)
        DEST_LLMS.write_bytes(llms_data)
        print(
            f"  llms-base.txt -> {DEST_LLMS.relative_to(REPO_ROOT)}"
            f"  ({len(llms_data):,} bytes)"
        )

    # --- skills/ (full refresh) ---
    if not skills:
        print("Warning: no skills found in archive under skills/")
    else:
        # Snapshot before the refresh: the local copy is gone afterwards.
        local_inventory = _inventory_from_dir(DEST_SKILLS)
        if DEST_SKILLS.exists():
            shutil.rmtree(DEST_SKILLS)
        DEST_SKILLS.mkdir(parents=True, exist_ok=True)

        for rel_path, content in sorted(skills.items()):
            dest = DEST_SKILLS / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)

        skill_names = sorted({p.split("/")[0] for p in skills})
        print(f"  skills/ -> {DEST_SKILLS.relative_to(REPO_ROOT)}/")
        print(f"    {len(skill_names)} skills: {', '.join(skill_names)}")
        inventory_changed = _report_inventory_changes(
            local_inventory, _inventory_from_files(skills)
        )
        copy_to_plugin()

    _update_token_estimates()

    print("Sync complete.")
    if skills and inventory_changed:
        _print_manual_files_reminder()


def check(branch: str, archive: Path | None = None) -> None:
    """
    Verify local assets match the pinned remote version, or the file
    *archive* when one is given, and that the plugin has the same skills.
    """
    data = _fetch(branch, archive)

    llms_data, skills = _extract_from_tarball(data)
    failed = False

    # --- llms-base.txt ---
    if llms_data is not None:
        if not DEST_LLMS.exists():
            print(
                f"FAIL: {DEST_LLMS.relative_to(REPO_ROOT)} does not exist."
            )
            failed = True
        else:
            remote_hash = _sha256(llms_data)
            local_hash = _sha256(DEST_LLMS.read_bytes())
            if remote_hash != local_hash:
                print(
                    f"FAIL: llms-base.txt differs.\n"
                    f"  local  sha256: {local_hash}\n"
                    f"  remote sha256: {remote_hash}"
                )
                failed = True
            else:
                print("  llms-base.txt: OK")

    # --- skills/ ---
    if skills:
        remote_hash = _skills_hash_from_dict(skills)
        local_hash = _dir_hash(DEST_SKILLS)
        if remote_hash != local_hash:
            print(
                f"FAIL: skills/ directory differs.\n"
                f"  local  hash: {local_hash}\n"
                f"  remote hash: {remote_hash}"
            )
            inventory_changed = _report_inventory_changes(
                _inventory_from_dir(DEST_SKILLS), _inventory_from_files(skills)
            )
            if not inventory_changed:
                print("  (skill content changed, inventory unchanged)")
            failed = True
        else:
            print(f"  skills/: OK ({len(skills)} files)")

    # --- plugin/skills/ ---
    # Against the local original, not the remote one: when only the original
    # is behind, the line above already says it.
    copy = DEST_PLUGIN_SKILLS.relative_to(REPO_ROOT)
    if _dir_hash(DEST_PLUGIN_SKILLS, skip=_own_skill_names()) != _dir_hash(
        DEST_SKILLS
    ):
        print(
            f"FAIL: {copy}/ is not a copy of "
            f"{DEST_SKILLS.relative_to(REPO_ROOT)}/ "
            "(--plugin-copy rewrites it)."
        )
        failed = True
    else:
        print(f"  {copy}/: OK")

    if failed:
        source = f"--branch {branch}" if archive is None else f"--archive {archive}"
        sys.exit(
            "\nCheck failed. Run "
            f"`python tools/ai/sync_skforecast_assets.py {source}` to update."
        )

    print("\nAll checks passed.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync AI assets from the skforecast core repository."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify local copies match the pinned remote version (for CI).",
    )
    parser.add_argument(
        "--inventory",
        action="store_true",
        help=(
            "Print the local skill inventory (name and description) as a "
            "Markdown table and exit. Needs no network."
        ),
    )
    parser.add_argument(
        "--plugin-copy",
        action="store_true",
        help=(
            "Rewrite only the copy of the skills in plugin/skills/ from "
            "skforecast_ai/skills/ and exit. Needs no network."
        ),
    )
    parser.add_argument(
        "--branch",
        default=DEFAULT_BRANCH,
        help=(
            "Branch or tag to sync from. Use 'auto' (default) to derive "
            "from pyproject.toml skforecast version pin (e.g. >=0.22 -> 0.22.x)."
        ),
    )
    parser.add_argument(
        "--archive",
        type=Path,
        default=None,
        metavar="FILE",
        help=(
            "Read the skforecast archive from this tar file (gzip or not) "
            "instead of downloading it, for a machine that cannot reach "
            "github.com. It needs a top-level directory, as the archives of "
            "GitHub: `git archive --format=tar.gz --prefix=skforecast/ "
            "<branch> -o FILE` in a clone of skforecast. --branch is not used."
        ),
    )
    args = parser.parse_args()

    if args.inventory:
        print_inventory()
        return

    if args.plugin_copy:
        copy_to_plugin()
        return

    # The archive file is the version to sync: no branch to resolve.
    branch = args.branch if args.archive else _resolve_branch(args.branch)

    if args.check:
        check(branch, args.archive)
    else:
        sync(branch, args.archive)


if __name__ == "__main__":
    main()
