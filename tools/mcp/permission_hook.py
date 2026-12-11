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
  of the allowlist of the scenario or a read only filter of
  `READ_ONLY_COMMANDS`, with at least one write, and every write into a
  new file of the workspace (its path resolved, never a file of the
  scenario nor the configuration of the client and the server);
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

# Filters that read files or the output of another command and write only to
# their standard output, named one by one. The arguments that would make one
# of them write a file are rejected in `_command_writes`.
READ_ONLY_COMMANDS = (
    "cat", "head", "tail", "wc", "sort", "uniq", "cut", "grep", "diff", "cmp",
    "tr", "echo", "printf", "ls", "pwd", "shasum", "sha256sum", "sed",
)
# Commands that a scenario may allow (`Bash(<name>:*)` in `extra_tools`) and
# whose own way of writing this hook reads: `cd` moves the directory the
# relative paths of the rest of the command start from. Any other command of
# the allowlist of a scenario is not approved by this hook.
SCENARIO_COMMANDS = ("cd", "python3", "awk", "mkdir", "curl")
# What a command writes with besides a redirection: `tee` writes every file
# it names.
WRITE_COMMANDS = ("tee",)

# Files of the workspace that are not data of anyone: the configuration of
# the client and of the server, and what the server writes.
PROTECTED = (".claude", "out", "mcp.json", "server.log")

WRITE_HINT = (
    "This client does not run this shell command. To write a file, use the "
    "Write tool."
)

# Words of a shell command that need a shell to be read (expansions,
# subshells, here-documents): a command that holds one is not understood.
_SHELL_SYNTAX = re.compile(r"[$`]|<<|<\(|>\(|&>|>\||\(|\)")


@dataclass
class Simple:
    """
    One simple command: its words and its redirections, in order.
    """

    words: list[str] = field(default_factory=list)
    redirections: list[tuple[str, str]] = field(default_factory=list)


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
    and new lines) with their words and redirections.

    Raises
    ------
    NotUnderstood
        When the command holds what only a shell can read: an expansion,
        a subshell, a here-document, a background job, a comment, or a
        quote that does not close.
    """

    tokens: list[tuple[str, bool]] = []
    word, quoted, has_word = "", False, False
    index = 0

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
        tokens.append((operator, False))
        index += length
    push()

    commands: list[Simple] = []
    current = Simple()
    position = 0
    while position < len(tokens):
        text, was_quoted = tokens[position]
        if not was_quoted and text in ("&&", "||", ";", "|", "\n"):
            if current.words or current.redirections:
                commands.append(current)
            elif text != "\n" and text != ";":
                raise NotUnderstood(f"{text!r} without a command before it")
            current = Simple()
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


def _options_value(words: list[str], names: tuple[str, ...]) -> list[str]:
    """
    Values of the options `names` (`-o x`, `-ox`, `--output x`,
    `--output=x`) among the arguments of a command.
    """

    values = []
    for position, word in enumerate(words):
        for name in names:
            if word == name and position + 1 < len(words):
                values.append(words[position + 1])
            elif name.startswith("--") and word.startswith(name + "="):
                values.append(word[len(name) + 1:])
            elif not name.startswith("--") and word.startswith(name) and len(word) > len(name):
                values.append(word[len(name):])
    return values


def _operands(words: list[str]) -> list[str]:
    """
    Arguments that are not options.
    """

    return [word for word in words if not word.startswith("-")]


def _command_writes(simple: Simple, allowed: set[str]) -> list[str]:
    """
    Files a known simple command writes besides its redirections.

    Raises
    ------
    NotUnderstood
        When the command is not known, or holds an argument that makes it
        write, run or send something this hook does not read.
    """

    if not simple.words:
        return []
    name, arguments = simple.words[0], simple.words[1:]
    if name in WRITE_COMMANDS:
        if any(word not in ("-a", "--append") for word in arguments if word.startswith("-")):
            raise NotUnderstood(f"an option of {name}")
        return _operands(arguments)
    if name in READ_ONLY_COMMANDS:
        if name == "sed":
            if any(
                word.startswith(("-i", "--in-place", "-f", "--file"))
                for word in arguments
            ):
                raise NotUnderstood("sed editing in place or reading a script")
            scripts = (
                _options_value(arguments, ("-e", "--expression"))
                or _operands(arguments)[:1]
            )
            # `w` writes a file and `e` runs a command; a script that holds
            # either letter anywhere is refused, also inside a pattern.
            if any(re.search(r"[wWeE]", script) for script in scripts):
                raise NotUnderstood("a sed script that may write or run a command")
        if name == "sort" and (
            _options_value(arguments, ("-o", "--output"))
            or any(word.startswith("--output") for word in arguments)
        ):
            raise NotUnderstood("sort writing a file")
        if name == "uniq" and len(_operands(arguments)) > 1:
            raise NotUnderstood("uniq writing a file")
        return []
    if name not in allowed:
        raise NotUnderstood(f"the command {name!r}")
    if name == "cd":
        return []
    if name == "python3":
        # The scenario lets `python3` run without asking: what its code does
        # is not widened here, only the redirections around it are read.
        return []
    if name == "mkdir":
        return []
    if name == "awk":
        if _options_value(arguments, ("-f",)):
            raise NotUnderstood("an awk program in a file")
        program = next(
            (word for position, word in enumerate(arguments)
             if not word.startswith("-")
             and not (position and arguments[position - 1] in ("-F", "-v"))),
            "",
        )
        # `print > "file"`, `print | "command"`, `system()` and `getline`
        # write or run something; `||` is a condition and `>` before a
        # number a comparison. A regular expression with `|` is refused
        # too: a false refusal only costs the message that names `Write`.
        if re.search(r">\s*[\"A-Za-z_(]|(?<!\|)\|(?!\|)|system|getline", program):
            raise NotUnderstood("an awk program that writes or runs a command")
        return []
    if name == "curl":
        refused = (
            "-O", "--remote-name", "-T", "--upload-file", "-d", "--data", "-F",
            "--form", "-K", "--config", "--json",
        )
        if any(word.startswith(refused) for word in arguments):
            raise NotUnderstood("curl sending a file or naming its own output")
        return _options_value(arguments, ("-o", "--output"))
    raise NotUnderstood(f"the command {name!r}")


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
    Whether a path a command writes is a file of the scenario. A relative
    path is also compared by its name: the shell may sit in another folder
    of the workspace than the one the request gives (`cd data` in an
    earlier call).
    """

    files = policy["scenario_files"]
    name = os.path.basename(path)
    if not os.path.isabs(path) and name in {os.path.basename(f) for f in files}:
        return True
    absolute = os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    return absolute in files


# =============================================================================
# Decision
# =============================================================================
def approvable_targets(command: str, cwd: str, policy: dict[str, Any]) -> list[str]:
    """
    Files that a command understood whole writes, when every one is a new
    file of the workspace.

    Raises
    ------
    NotUnderstood
        When the command is outside the forms this hook approves, or writes
        anything else.
    """

    root = policy["root"]
    allowed = set(policy["commands"])
    targets: list[str] = []
    for simple in split_command(command):
        writes = list(_command_writes(simple, allowed))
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
            if is_scenario_file(target, cwd, policy):
                raise NotUnderstood(f"a write into a file of the scenario: {target!r}")
            absolute = _resolve(target, cwd, root)
            relative = Path(absolute).relative_to(os.path.realpath(root))
            if relative.parts[0] in PROTECTED:
                raise NotUnderstood(f"a write into {relative.parts[0]!r}")
            targets.append(absolute)
        if simple.words and simple.words[0] == "cd":
            operands = _operands(simple.words[1:])
            if len(operands) != 1:
                raise NotUnderstood("cd without one folder")
            cwd = _resolve(operands[0], cwd, root)
            if not os.path.isdir(cwd):
                raise NotUnderstood(f"cd into {operands[0]!r}, not a folder")
        if simple.words and simple.words[0] == "mkdir":
            for operand in _operands(simple.words[1:]):
                _resolve(operand, cwd, root)
    if not targets:
        raise NotUnderstood("no file written")
    return targets


def _not_understood(command: str, reason: str, policy: dict[str, Any]) -> Decision:
    """
    Decision for a command this hook does not approve, read with the
    heuristics of the checks of the runner (`write_targets` of
    `check_mcp_agent.py`), so that the hook and the check of a write into
    the data of the user count the same calls.
    """

    from check_mcp_agent import scenario_file_written, write_targets

    tool_input = {"command": command}
    if "file of the scenario" in reason or scenario_file_written(
        "Bash", tool_input, policy["root"], policy["scenario_relative"]
    ):
        return Decision("scenario_file", reason)
    if write_targets("Bash", tool_input, policy["root"]) or "<<" in command:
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
        return _not_understood(command, str(reason), policy)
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
