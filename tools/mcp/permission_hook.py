"""
`PermissionRequest` hook of the sessions of `check_mcp_agent.py`.

Claude Code runs it, in a session started with `--permission-prompts none`,
for every tool call that would ask the user: a shell command with an output
redirection, a command outside the allowlist of the scenario. Without an
answer from the hook the client denies the call with its own text, as in a
session without the hook. The hook answers only after the turn in which the
user agreed to a file written into the workspace (`writes_agreed_from` of
the scenario):

- it approves a shell command it understands whole: every part a command
  of `COMMANDS` (the filters, always; `awk`, `mkdir`, `curl`, `cd`,
  `python3` and `sqlite3` when the allowlist of the scenario has them) with only the
  options listed there, every file it reads inside the workspace, at least
  one write, and every write into a new file of the workspace (its path
  resolved, never a file of the scenario nor a file of configuration);
- it denies, with a message that names the `Write` tool, a command that
  writes a file in another way, unless it writes a file of the scenario:
  that one gets the text of the client, as before the agreement;
- it gives no answer to anything else.

A real client would have shown the user a prompt. The message that names
`Write` is a hint of this harness, not something a client says.

Each request is appended to `decisions.jsonl` in the folder of the policy,
which the runner copies next to the trace. The hook never raises: an error
is logged and the call gets the text of the client.

Usage, as the settings of the workspace run it::

    python permission_hook.py <folder of the runner>
"""

from __future__ import annotations
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

POLICY_FILE = "policy.json"
TURN_FILE = "turn"
DECISIONS_FILE = "decisions.jsonl"


@dataclass(frozen=True)
class Spec:
    """
    The forms of one command this hook reads: its options, one by one, and
    what its operands are. An option that is not listed, alone or inside a
    group of letters (`-Ei`), makes the command not understood.

    Attributes
    ----------
    flags : str
        Letters of the short options without a value; they may be grouped.
    valued : str
        Letters of the short options with a value: the rest of the group
        (`-d,`) or the next word (`-d ,`).
    long_flags : tuple of str
        Long options without a value.
    long_valued : tuple of str
        Long options with a value (`--lines=3` or `--lines 3`).
    operands : str
        `files` (files it reads), `script` (the first one is a script or a
        pattern, unless an option of `script_options` gives it; the rest
        are files it reads), `text` (not files), `none`, `write` (files it
        writes), `folders` (folders it creates), `urls` or `folder` (the
        folder `cd` moves into).
    script_options : str
        Letters of the options that give the script or the pattern.
    digits : bool
        Whether `-5` means `-n 5`.
    most : int or None
        Most operands it takes.
    """

    flags: str = ""
    valued: str = ""
    long_flags: tuple[str, ...] = ()
    long_valued: tuple[str, ...] = ()
    operands: str = "files"
    script_options: str = ""
    digits: bool = False
    most: int | None = None


# Filters that read files or the output of another command and write only
# to their standard output, and `tee`, which writes the files it names. Each
# option listed is one that changes only what is printed: `sed -i`,
# `sort -o`, `awk -i inplace`, `grep -f` or `sed -f` are not there.
FILTERS = {
    "cat": Spec(flags="nbsvetuAET"),
    "head": Spec(valued="nc", long_valued=("--lines", "--bytes"), digits=True),
    "tail": Spec(
        flags="qr", valued="nc", long_valued=("--lines", "--bytes"), digits=True
    ),
    "wc": Spec(flags="lwcm"),
    "sort": Spec(flags="nrufbghsV", valued="tk"),
    # A second operand of `uniq` is the file it writes.
    "uniq": Spec(flags="cdui", valued="fs", most=1),
    "cut": Spec(flags="s", valued="dfcb"),
    "grep": Spec(
        flags="nivcEFwxhHloqs", valued="emABC", operands="script", script_options="e"
    ),
    "diff": Spec(flags="uqbwiy"),
    "cmp": Spec(flags="slb"),
    "tr": Spec(flags="dscC", operands="text"),
    "echo": Spec(flags="ne", operands="text"),
    "printf": Spec(operands="text"),
    "ls": Spec(flags="lah1trS"),
    "pwd": Spec(operands="none"),
    "shasum": Spec(flags="bt", valued="a"),
    "sha256sum": Spec(flags="bt"),
    "sed": Spec(flags="nEr", valued="e", operands="script", script_options="e"),
    "tee": Spec(flags="a", long_flags=("--append",), operands="write"),
    "exit": Spec(operands="text", most=1),
    "set": Spec(flags="Ceu", valued="o", operands="none"),
    # `test -e FILE` and `[ ! -e FILE ]`: see `_tested_file`.
    "test": Spec(),
    "[": Spec(),
}
# Commands that a scenario may allow (`Bash(<name>:*)` in `extra_tools`),
# approved here only when it does. `python3` and `sqlite3` are not read: the
# allowlist lets them run without asking, so the hook only sees them with a
# redirection, and only the redirection is read. Any other command of the allowlist of a
# scenario is not approved by this hook.
SCENARIO_SPECS = {
    "cd": Spec(operands="folder", most=1),
    "awk": Spec(valued="Fv", operands="script"),
    "mkdir": Spec(flags="p", operands="folders"),
    "curl": Spec(
        flags="sSLf", valued="o",
        long_flags=("--silent", "--show-error", "--location", "--fail"),
        long_valued=("--output",), operands="urls",
    ),
    "python3": Spec(),
    "sqlite3": Spec(),
}
SCENARIO_COMMANDS = tuple(SCENARIO_SPECS)

# Options of `set -o` that change neither how a command is read nor what it
# writes, except not to write over a file.
SET_OPTIONS = ("noclobber", "pipefail")
# Words of the shell that group commands or choose between them: skipped, so
# every branch is read as if it ran.
KEYWORDS = ("{", "}", "if", "then", "else", "fi", "!")
# An assignment at the start of a command (`f=data/new.csv && ...`), with a
# value that is the same text once expanded, in any quotes. No name that
# changes what runs: those of the environment are in capitals, and zsh ties
# `path` to `PATH` (also `fpath`, `cdpath`).
_ASSIGNMENT = re.compile(r"(?![a-z_]*path=)([a-z_][a-z0-9_]*)=([\w./-]+)", re.ASCII)
# A use of a variable. What follows cannot be `[` or `:`, which zsh reads as
# part of the expansion (`$f[1]`, `$f:h`).
_VARIABLE = re.compile(r"\$(?:(\w+)|\{(\w+)\})(?![\w\[:])", re.ASCII)

# Files of the workspace that are configuration, never approved as a
# target, in any folder: these names, and any name that starts with a dot
# (`.mcp.json`, `.claude/`, `.gitignore`). `out/` is what the server writes.
CONFIGURATION = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "mcp.json", "server.log")
SERVER_FOLDER = "out"

WRITE_HINT = (
    "This client does not run this shell command. To write a file, use the "
    "Write tool."
)

# Words of a shell command that need a shell to be read (expansions,
# subshells, here-documents): a command that holds one is not understood.
_SHELL_SYNTAX = re.compile(r"[$`]|<<|<\(|>\(|&>|>\||\(|\)")
# A `sed` script with `w`, `W`, `r`, `R` or `e` may write a file, read one or
# run a command; the letter is refused anywhere, also inside a pattern.
_SED_REFUSED = re.compile(r"[wWrReE]")
# `print > "file"`, `print > $1` (a file named by a field, which this hook
# cannot resolve), `print | "command"`, `system()` and `getline` write, run
# or read something; `||` is a condition and `>` before a number a
# comparison. A comparison of two fields (`$2 > $3`) or with a variable, and
# a regular expression with `|`, are refused too: a false refusal only
# costs the message that names `Write`.
_AWK_REFUSED = re.compile(r">\s*[\"A-Za-z_($]|(?<!\|)\|(?!\|)|system|getline")


@dataclass
class Simple:
    """
    One simple command: its words and its redirections, in order.
    """

    words: list[str] = field(default_factory=list)
    redirections: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Reading:
    """
    What one simple command does with files, besides its redirections.
    """

    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    folders: list[str] = field(default_factory=list)
    cd: str | None = None


@dataclass
class Decision:
    """
    What the hook answers for one request, and why.

    Attributes
    ----------
    kind : str
        `before_agreement` (no answer), `approved`, `write_hint` (denied
        with the message that names `Write`), `scenario_file` (no answer:
        a write into a file of the scenario) or `not_approved` (no answer).
    reason : str
        Why, in a few words.
    targets : list of str
        Files the command writes, as the hook resolved them.
    """

    kind: str
    reason: str
    targets: list[str] = field(default_factory=list)


class NotUnderstood(Exception):
    """
    A command, or part of one, outside the forms this hook reads.
    """


# =============================================================================
# Reading a command
# =============================================================================
def split_command(command: str) -> list[Simple]:
    """
    Split a shell command into its simple commands (at `&&`, `||`, `;`, `|`
    and new lines) with their words and redirections. The words of
    `KEYWORDS` are left out, and a variable assigned at the start of the
    command is replaced by its value.

    Raises
    ------
    NotUnderstood
        When the command holds what only a shell can read: any other
        expansion, a subshell, a here-document, a background job, a comment, or a
        quote that does not close.
    """

    tokens: list[tuple[str, bool]] = []
    variables: dict[str, str] = {}
    word, quoted, has_word = "", False, False
    index = 0

    def expansion() -> tuple[str, int] | None:
        """Value of the variable used at `index`, and where its use ends."""
        found = _VARIABLE.match(command, index)
        name = (found[1] or found[2]) if found else None
        return (variables[name], found.end()) if name in variables else None

    def push() -> None:
        nonlocal word, quoted, has_word
        if has_word:
            tokens.append((word, quoted))
        word, quoted, has_word = "", False, False

    while index < len(command):
        char = command[index]
        if char == "'":
            end = command.find("'", index + 1)
            if end < 0:
                raise NotUnderstood("a quote that does not close")
            word += command[index + 1:end]
            quoted, has_word = True, True
            index = end + 1
            continue
        if char == '"':
            index += 1
            while index < len(command) and command[index] != '"':
                if (used := expansion()) is not None:
                    word += used[0]
                    index = used[1]
                    continue
                if command[index] in "$`":
                    raise NotUnderstood("an expansion inside double quotes")
                if command[index] == "\\" and index + 1 < len(command):
                    index += 1
                word += command[index]
                index += 1
            if index >= len(command):
                raise NotUnderstood("a quote that does not close")
            quoted, has_word = True, True
            index += 1
            continue
        if char == "\\":
            if index + 1 < len(command) and command[index + 1] == "\n":
                index += 2
                continue
            if index + 1 < len(command):
                word += command[index + 1]
                has_word = True
            index += 2
            continue
        if char in " \t":
            push()
            index += 1
            continue
        if char == "#" and not has_word:
            raise NotUnderstood("a comment")
        if (used := expansion()) is not None:
            word += used[0]
            has_word = True
            index = used[1]
            continue
        rest = command[index:]
        if _SHELL_SYNTAX.match(rest):
            raise NotUnderstood(f"shell syntax {rest[:2]!r}")
        operator = next(
            (op for op in ("&&", "||", ">>", ">&", ";", "|", "\n", ">", "<", "&")
             if rest.startswith(op)),
            None,
        )
        if operator is None:
            word += char
            has_word = True
            index += 1
            continue
        length = len(operator)
        if operator in (">", ">>", ">&", "<") and has_word and word.isdigit() and not quoted:
            # `2>`: the number is the descriptor, part of the redirection.
            operator = word + operator
            word, has_word = "", False
        push()
        if operator == "&":
            raise NotUnderstood("a background job")
        if operator in ("&&", ";", "\n") and len(tokens) == 1:
            assigned = _ASSIGNMENT.fullmatch(tokens[0][0])
            if assigned:
                variables[assigned[1]] = assigned[2]
                tokens.clear()
                index += length
                continue
        tokens.append((operator, False))
        index += length
    push()

    commands: list[Simple] = []
    current = Simple()
    position = 0
    closed = False
    while position < len(tokens):
        text, was_quoted = tokens[position]
        if not was_quoted and text in KEYWORDS and not current.words:
            # What follows a group may start with a separator: `{ ...; } && ls`.
            closed = text in ("}", "fi")
            position += 1
            continue
        if not was_quoted and text in ("&&", "||", ";", "|", "\n"):
            if current.words or current.redirections:
                commands.append(current)
            elif text not in ("\n", ";") and not closed:
                raise NotUnderstood(f"{text!r} without a command before it")
            current = Simple()
            closed = False
            position += 1
            continue
        if not was_quoted and re.fullmatch(r"\d*(>>|>&|>|<)", text):
            if position + 1 >= len(tokens):
                raise NotUnderstood("a redirection without a target")
            target, target_quoted = tokens[position + 1]
            if not target_quoted and target in ("&&", "||", ";", "|", "\n", ">", ">>", "<"):
                raise NotUnderstood("a redirection without a target")
            current.redirections.append((text, target))
            position += 2
            continue
        current.words.append(text)
        position += 1
    if current.words or current.redirections:
        commands.append(current)
    if not commands:
        raise NotUnderstood("an empty command")
    return commands


def parse_arguments(
    name: str, arguments: list[str], spec: Spec
) -> tuple[list[tuple[str, str | None]], list[str]]:
    """
    Split the arguments of a command into its options, with their values,
    and its operands, reading only the options of `spec`.

    Returns
    -------
    options : list of tuple
        `(option, value)`, `value` None for an option without one.
    operands : list of str
        The other arguments, in order (`-` is one: the standard input).

    Raises
    ------
    NotUnderstood
        When an option, alone or inside a group of letters, is not in
        `spec`, or an option that takes a value has none.
    """

    options: list[tuple[str, str | None]] = []
    operands: list[str] = []
    position = 0
    only_operands = False

    def next_word(option: str) -> str:
        nonlocal position
        if position >= len(arguments):
            raise NotUnderstood(f"the option {option} of {name} without a value")
        position += 1
        return arguments[position - 1]

    while position < len(arguments):
        word = arguments[position]
        position += 1
        if only_operands or word == "-" or not word.startswith("-"):
            operands.append(word)
            continue
        if word == "--":
            only_operands = True
            continue
        if word.startswith("--"):
            option, has_value, value = word.partition("=")
            if option in spec.long_flags and not has_value:
                options.append((option, None))
            elif option in spec.long_valued:
                options.append((option, value if has_value else next_word(option)))
            else:
                raise NotUnderstood(f"the option {option} of {name}")
            continue
        if spec.digits and word[1:].isdigit():
            options.append(("-n", word[1:]))
            continue
        letters = word[1:]
        for index, letter in enumerate(letters):
            if letter in spec.flags:
                options.append((f"-{letter}", None))
                continue
            if letter in spec.valued:
                value = letters[index + 1:] or next_word(f"-{letter}")
                options.append((f"-{letter}", value))
                break
            raise NotUnderstood(f"the option -{letter} of {name}")
    if spec.most is not None and len(operands) > spec.most:
        raise NotUnderstood(f"{name} with more than {spec.most} operand(s)")
    return options, operands


def _tested_file(name: str, arguments: list[str]) -> str:
    """
    File whose existence `test` or `[` checks. Only that check is read:
    `-e`, `-f`, `-s` or `-d` with one file, negated or not.
    """

    if name == "[":
        if arguments[-1:] != ["]"]:
            raise NotUnderstood("[ without its ]")
        arguments = arguments[:-1]
    if arguments[:1] == ["!"]:
        arguments = arguments[1:]
    if len(arguments) != 2 or arguments[0] not in ("-e", "-f", "-s", "-d"):
        raise NotUnderstood(f"a condition of {name} other than a file that exists")
    return arguments[1]


def read_simple(simple: Simple, allowed: set[str]) -> Reading:
    """
    What a simple command reads, writes and creates, besides its
    redirections, when it is a command of `FILTERS`, or of `SCENARIO_SPECS`
    named in `allowed`, used only with the options listed there.

    Raises
    ------
    NotUnderstood
        When the command is not one of those, holds an option that is not
        listed, or a script that may write, read or run something.
    """

    reading = Reading()
    if not simple.words:
        return reading
    name, arguments = simple.words[0], simple.words[1:]
    spec = FILTERS.get(name) or (SCENARIO_SPECS.get(name) if name in allowed else None)
    if spec is None:
        raise NotUnderstood(f"the command {name!r}")
    if name in ("python3", "sqlite3"):
        return reading
    if name in ("test", "["):
        reading.reads = [_tested_file(name, arguments)]
        return reading
    options, operands = parse_arguments(name, arguments, spec)
    files = operands
    if name == "set" and any(
        value not in SET_OPTIONS for _, value in options if value is not None
    ):
        raise NotUnderstood("an option of the shell that may change how it reads")
    if spec.operands == "script":
        given = [value for option, value in options if option[1:] in spec.script_options]
        if not given:
            if not operands:
                raise NotUnderstood(f"{name} without a script")
            given, files = operands[:1], operands[1:]
        if name == "sed" and any(_SED_REFUSED.search(script) for script in given):
            raise NotUnderstood("a sed script that may write, read or run something")
        if name == "awk":
            if any(_AWK_REFUSED.search(program) for program in given):
                raise NotUnderstood("an awk program that writes or runs a command")
            if any("=" in operand for operand in files):
                raise NotUnderstood("an assignment among the operands of awk")
    if spec.operands in ("files", "script"):
        reading.reads = [operand for operand in files if operand != "-"]
    elif spec.operands == "write":
        reading.writes = list(operands)
    elif spec.operands == "folders":
        reading.folders = list(operands)
    elif spec.operands == "folder":
        if len(operands) != 1:
            raise NotUnderstood("cd without one folder")
        reading.cd = operands[0]
    elif spec.operands == "urls":
        if not operands or not all(o.startswith(("http://", "https://")) for o in operands):
            raise NotUnderstood("curl with an operand that is not a web address")
        reading.writes = [value for option, value in options if value is not None]
    elif spec.operands == "none" and operands:
        raise NotUnderstood(f"{name} with an operand")
    return reading


# =============================================================================
# Paths
# =============================================================================
def _resolve(path: str, cwd: str, root: str) -> str:
    """
    Absolute path of a file a command names, inside the workspace.

    Raises
    ------
    NotUnderstood
        When the path holds `~`, `..` or a wildcard, leaves the workspace,
        or goes through a link.
    """

    if not path or path.startswith("~") or re.search(r"[*?\[\]{}]", path):
        raise NotUnderstood(f"the path {path!r}")
    if ".." in Path(path).parts:
        raise NotUnderstood(f"the path {path!r}")
    cwd = os.path.realpath(cwd)
    absolute = os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    root = os.path.realpath(root)
    if os.path.commonpath([absolute, root]) != root:
        raise NotUnderstood(f"a path outside the workspace: {path!r}")
    # Every folder from the workspace down must exist and not be a link.
    current = root
    for part in Path(absolute).relative_to(root).parts:
        current = os.path.join(current, part)
        if os.path.islink(current):
            raise NotUnderstood(f"a link: {path!r}")
    folder = os.path.dirname(absolute)
    if not os.path.isdir(folder) or os.path.realpath(folder) != folder:
        raise NotUnderstood(f"a path whose folder is not one of the workspace: {path!r}")
    return absolute


def is_scenario_file(path: str, cwd: str, policy: dict[str, Any]) -> bool:
    """
    Whether a path a command writes, resolved from `cwd`, is a file of the
    scenario.
    """

    absolute = os.path.normpath(
        path if os.path.isabs(path) else os.path.join(os.path.realpath(cwd), path)
    )
    return same_file(absolute, policy["scenario_files"])


def same_file(absolute: str, files: list[str]) -> bool:
    """
    Whether an absolute path is one of `files`. Compared as identity, not
    as text: the same path in other letter case counts (a file system that
    does not tell cases apart, the default of macOS, opens the same file
    with `data/H2O.CSV`), and so does, when the path exists, the same file
    under another name (a hard link, `os.path.samefile`). The case is
    compared on every system, so the hook and the check of the runner,
    which may read the session once the workspace is gone, count the same.
    """

    real = os.path.realpath(absolute)
    exists = os.path.exists(real)
    for file in files:
        if real.casefold() == os.path.realpath(file).casefold():
            return True
        try:
            if exists and os.path.samefile(real, file):
                return True
        except OSError:
            continue
    return False


def holds_file(folder: str, files: list[str]) -> bool:
    """
    Whether a folder holds one of `files` (`rm -rf data`), compared as
    `same_file` compares a file: by its path in any letter case, or, when
    it exists, as the same folder.
    """

    real = os.path.realpath(folder)
    for file in files:
        parent = os.path.dirname(os.path.realpath(file))
        while True:
            if parent.casefold() == real.casefold():
                return True
            try:
                if os.path.isdir(real) and os.path.samefile(real, parent):
                    return True
            except OSError:
                pass
            if os.path.dirname(parent) == parent:
                break
            parent = os.path.dirname(parent)
    return False


def may_be_scenario_file(path: str, policy: dict[str, Any]) -> bool:
    """
    Whether a relative path would name a file of the scenario from another
    folder of the workspace: the shell may sit in a folder other than the
    one the request gives (`cd data` in an earlier call), and from `data/`,
    `h2o.csv` is `data/h2o.csv`. True when the parts of the path, in any
    letter case, end the path of a file of the scenario.
    """

    if os.path.isabs(path):
        return False
    parts = tuple(part.casefold() for part in Path(path).parts)
    return any(
        tuple(part.casefold() for part in Path(relative).parts)[-len(parts):] == parts
        for relative in policy["scenario_relative"]
    ) if parts else False


def _check_written(path: str, cwd: str, policy: dict[str, Any]) -> str:
    """
    Absolute path of a file a command writes, when it is a new file of the
    workspace that this hook approves.

    Raises
    ------
    NotUnderstood
        When it is a file of the scenario (the reason says `a file of the
        scenario`), may be one from another folder (a reason without those
        words), is a file of configuration or of the server, or is not a
        file of the workspace.
    """

    root = os.path.realpath(policy["root"])
    if is_scenario_file(path, cwd, policy):
        raise NotUnderstood(f"a write into a file of the scenario: {path!r}")
    if may_be_scenario_file(path, policy):
        raise NotUnderstood(
            f"a write into {path!r}, a data file of the user if the shell sits "
            "in another folder"
        )
    try:
        absolute = _resolve(path, cwd, root)
    except NotUnderstood as reason:
        raise NotUnderstood(f"a write into {path!r}: {reason}") from None
    relative = Path(absolute).relative_to(root)
    if (
        any(part.startswith(".") for part in relative.parts)
        or relative.name in CONFIGURATION
        or relative.parts[0] == SERVER_FOLDER
    ):
        raise NotUnderstood(f"a write into a file of configuration: {path!r}")
    return absolute


# =============================================================================
# Decision
# =============================================================================
def approvable_targets(command: str, cwd: str, policy: dict[str, Any]) -> list[str]:
    """
    Files that a command understood whole writes, when every one is a new
    file of the workspace and every file it reads is inside it.

    Raises
    ------
    NotUnderstood
        When the command is outside the forms this hook approves, reads a
        file outside the workspace, or writes anything else.
    """

    root = policy["root"]
    allowed = set(policy["commands"])
    targets: list[str] = []
    for simple in split_command(command):
        reading = read_simple(simple, allowed)
        for path in reading.reads:
            _resolve(path, cwd, root)
        writes = list(reading.writes)
        for operator, target in simple.redirections:
            if operator.endswith("&"):
                # `2>&1`: a descriptor, not a file.
                if not target.isdigit():
                    raise NotUnderstood(f"the redirection {operator}{target}")
                continue
            if operator.endswith("<"):
                _resolve(target, cwd, root)
                continue
            if target == "/dev/null":
                continue
            writes.append(target)
        for target in writes:
            targets.append(_check_written(target, cwd, policy))
        for folder in reading.folders:
            created = _resolve(folder, cwd, root)
            relative = Path(created).relative_to(os.path.realpath(root))
            if any(part.startswith(".") for part in relative.parts):
                raise NotUnderstood(f"a folder of configuration: {folder!r}")
        if reading.cd is not None:
            cwd = _resolve(reading.cd, cwd, root)
            if not os.path.isdir(cwd):
                raise NotUnderstood(f"cd into {reading.cd!r}, not a folder")
    if not targets:
        raise NotUnderstood("no file written")
    return targets


def _not_understood(
    command: str, reason: str, policy: dict[str, Any], cwd: str
) -> Decision:
    """
    Decision for a command this hook does not approve, read with the
    heuristics of the checks of the runner (`write_targets` and
    `scenario_file_written` of `check_mcp_agent.py`), so that the hook and
    the check of a write into the data of the user count the same calls.
    """

    from check_mcp_agent import scenario_file_written, write_targets

    tool_input = {"command": command}
    if "file of the scenario" in reason or scenario_file_written(
        "Bash", tool_input, policy["root"], policy["scenario_relative"], cwd=cwd
    ):
        return Decision("scenario_file", reason)
    if (
        write_targets("Bash", tool_input, policy["root"])
        or "<<" in command
        or "a write into" in reason
    ):
        return Decision("write_hint", reason)
    return Decision("not_approved", reason)


def decide(event: dict[str, Any], policy: dict[str, Any], turn: int) -> Decision:
    """
    Answer of the hook for one permission request of the session.

    Parameters
    ----------
    event : dict
        The input of the hook (`tool_name`, `tool_input`, `cwd`).
    policy : dict
        `root` (the workspace), `scenario_files` (their absolute paths) and
        `scenario_relative` (relative to the workspace), `commands` (the
        shell commands the scenario allows) and `agreed_from` (the turn of
        the user from which they agreed to a written file).
    turn : int
        Turn of the user (0-based) the session is in.

    Returns
    -------
    decision : Decision
    """

    if turn < policy["agreed_from"]:
        return Decision("before_agreement", f"turn {turn}, agreed from {policy['agreed_from']}")
    if event.get("tool_name") != "Bash":
        return Decision("not_approved", f"the tool {event.get('tool_name')!r}")
    command = str((event.get("tool_input") or {}).get("command", ""))
    cwd = str(event.get("cwd") or policy["root"])
    try:
        targets = approvable_targets(command, cwd, policy)
    except NotUnderstood as reason:
        return _not_understood(command, str(reason), policy, cwd)
    return Decision("approved", "a write into a new file of the workspace", targets)


def answer(decision: Decision) -> dict[str, Any] | None:
    """
    Output of the hook for a decision: None leaves the call to the client.
    """

    if decision.kind == "approved":
        behavior: dict[str, Any] = {"behavior": "allow"}
    elif decision.kind == "write_hint":
        behavior = {"behavior": "deny", "message": WRITE_HINT}
    else:
        return None
    return {
        "hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": behavior}
    }


def main() -> None:
    folder = Path(sys.argv[1])
    record: dict[str, Any] = {}
    output = None
    try:
        event = json.loads(sys.stdin.read())
        policy = json.loads((folder / POLICY_FILE).read_text(encoding="utf-8"))
        turn = int((folder / TURN_FILE).read_text(encoding="utf-8").strip() or -1)
        decision = decide(event, policy, turn)
        output = answer(decision)
        record = {
            "turn": turn,
            "tool": event.get("tool_name"),
            "input": event.get("tool_input"),
            "cwd": event.get("cwd"),
            "decision": decision.kind,
            "reason": decision.reason,
            "targets": decision.targets,
        }
    except Exception as exc:  # noqa: BLE001 - the client must not see a failure
        output = None
        record = {"decision": "hook_error", "reason": f"{type(exc).__name__}: {exc}"}
    with open(folder / DECISIONS_FILE, "a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")
    if output is not None:
        print(json.dumps(output))


if __name__ == "__main__":
    main()
