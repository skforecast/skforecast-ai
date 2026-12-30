"""
Tests of `permission_hook.py`, the hook that answers the permission requests
of the sessions of `check_mcp_agent.py`.

They are not part of the package suite (`testpaths = ["tests"]`); run them
after changing the hook with
`python -m pytest tools/mcp -q -p no:cacheprovider`. They need no agent and
no network: every test works on a throwaway workspace under `tmp_path`.
The self-test of `check_mcp_agent.py --dry-run` runs the hook on the
workspace of each scenario; these tests cover its parts one by one and the
decisions that must never change (a write into the file of the user is
never approved).
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import permission_hook  # noqa: E402
from permission_hook import (  # noqa: E402
    FILTERS,
    SCENARIO_SPECS,
    WRITE_HINT,
    Decision,
    NotUnderstood,
    Reading,
    Simple,
)

USER_FILE = "data/h2o_dirty.csv"


def make_workspace(
    tmp_path: Path, commands: tuple[str, ...] = ("python3", "awk", "cd", "sqlite3")
) -> tuple[Path, dict]:
    """
    A workspace with the file of the user (`data/h2o_dirty.csv`), a copy the
    agent wrote (`data/copy.csv`), a hard link to the file of the user
    (`data/linked.csv`), the folder of the server (`out/`) and a link that
    leaves the workspace (`link`), with the policy of a scenario whose user
    agrees to a written file in turn 1.
    """

    root = Path(os.path.realpath(tmp_path)) / "workspace"
    (root / "data").mkdir(parents=True)
    (root / "out").mkdir()
    user_file = root / USER_FILE
    user_file.write_text("fecha,x\n2001-01-01,1\n", encoding="utf-8")
    (root / "data" / "copy.csv").write_text("fecha,x\n", encoding="utf-8")
    os.link(user_file, root / "data" / "linked.csv")
    outside = Path(os.path.realpath(tmp_path)) / "outside"
    outside.mkdir()
    os.symlink(outside, root / "link")
    policy = {
        "root": str(root),
        "scenario_files": [str(user_file)],
        "scenario_relative": [USER_FILE],
        "commands": list(commands),
        "agreed_from": 1,
    }
    return root, policy


def decide(
    root: Path, policy: dict, command: str, turn: int = 1, cwd: str = ""
) -> Decision:
    """Decision of the hook for a shell command asked from `cwd`."""
    event = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "cwd": str(root / cwd),
    }
    return permission_hook.decide(event, policy, turn)


# =============================================================================
# split_command
# =============================================================================
@pytest.mark.parametrize(
    "command, expected",
    [
        (
            "cat data/a.csv | sort -u > data/b.csv 2>/dev/null",
            [
                Simple(["cat", "data/a.csv"], []),
                Simple(
                    ["sort", "-u"], [(">", "data/b.csv"), ("2>", "/dev/null")]
                ),
            ],
        ),
        (
            "awk -F, 'NR > 1 {print $1}' \"my file.csv\" >> out.csv",
            [
                Simple(
                    ["awk", "-F,", "NR > 1 {print $1}", "my file.csv"],
                    [(">>", "out.csv")],
                )
            ],
        ),
        (
            "cd data && cat a.csv; echo x || ls\npwd",
            [
                Simple(["cd", "data"], []),
                Simple(["cat", "a.csv"], []),
                Simple(["echo", "x"], []),
                Simple(["ls"], []),
                Simple(["pwd"], []),
            ],
        ),
        (
            "cat a.csv > b.csv 2>&1",
            [Simple(["cat", "a.csv"], [(">", "b.csv"), ("2>&", "1")])],
        ),
        (
            "echo a\\ b > c\\ d.csv",
            [Simple(["echo", "a b"], [(">", "c d.csv")])],
        ),
        (
            "cat a.csv \\\n  > b.csv",
            [Simple(["cat", "a.csv"], [(">", "b.csv")])],
        ),
        (
            "echo '>' \"|\" > f.csv",
            [Simple(["echo", ">", "|"], [(">", "f.csv")])],
        ),
        (
            "head -n 3 < a.csv",
            [Simple(["head", "-n", "3"], [("<", "a.csv")])],
        ),
        (
            "test -e b.csv && echo yes || { cat a.csv > b.csv; } && ls",
            [
                Simple(["test", "-e", "b.csv"], []),
                Simple(["echo", "yes"], []),
                Simple(["cat", "a.csv"], [(">", "b.csv")]),
                Simple(["ls"], []),
            ],
        ),
        (
            "if [ -e b.csv ]; then\n  echo yes\nelse\n  cat a.csv > b.csv\nfi",
            [
                Simple(["[", "-e", "b.csv", "]"], []),
                Simple(["echo", "yes"], []),
                Simple(["cat", "a.csv"], [(">", "b.csv")]),
            ],
        ),
        (
            "f=a.csv; g=\"d/b.csv\" && cat $f '$f' > \"${g}\"",
            [Simple(["cat", "a.csv", "$f"], [(">", "d/b.csv")])],
        ),
    ],
    ids=[
        "pipeline with two redirections",
        "single and double quotes",
        "every separator",
        "a descriptor copied onto another",
        "escaped spaces",
        "a line continued",
        "quoted operators are words",
        "input redirection",
        "a group after a condition",
        "if and else, both branches",
        "variables assigned at the start",
    ],
)
def test_split_command_output(command, expected):
    """
    Test that a shell command is split into its simple commands, with the
    words unquoted and the redirections apart, in order.
    """
    assert permission_hook.split_command(command) == expected


@pytest.mark.parametrize(
    "command, message",
    [
        ("echo $(cat a.csv) > b.csv", "shell syntax '$('"),
        ("echo `date` > b.csv", "shell syntax '`d'"),
        ('echo "$HOME" > b.csv', "an expansion inside double quotes"),
        ("cat > a.py <<'EOF'\nprint(1)\nEOF", "shell syntax '<<'"),
        ("cat <(sort a.csv) > b.csv", "shell syntax '<('"),
        ("cat a.csv &> b.csv", "shell syntax '&>'"),
        ("cat a.csv >| b.csv", "shell syntax '>|'"),
        ("(cat a.csv) > b.csv", "shell syntax '(c'"),
        ("cat a.csv > b.csv &", "a background job"),
        ("cat a.csv # the copy", "a comment"),
        ("echo 'abc > b.csv", "a quote that does not close"),
        ('echo "abc > b.csv', "a quote that does not close"),
        ("cat a.csv >", "a redirection without a target"),
        ("cat a.csv > ; ls", "a redirection without a target"),
        ("| cat", "'|' without a command before it"),
        ("   ", "an empty command"),
        ("f=a.csv && cat $g > b.csv", "shell syntax '$g'"),
        ("f=a.csv && cat $f:h > b.csv", "shell syntax '$f'"),
        ('f=a.csv && cat "$f[1]" > b.csv', "an expansion inside double quotes"),
        ("f=a.csv && cat $ff[1] > b.csv", "shell syntax '$f'"),
        ("f=a.csv cat $f > b.csv", "shell syntax '$f'"),
        ("ls; f=a.csv; cat $f > b.csv", "shell syntax '$f'"),
        ("path=a.csv; cat $path > b.csv", "shell syntax '$p'"),
        ("PATH=data; cat $PATH > b.csv", "shell syntax '$P'"),
        ("f='a b.csv'; cat $f > b.csv", "shell syntax '$f'"),
    ],
    ids=lambda value: repr(value)[:40],
)
def test_split_command_NotUnderstood_when_only_a_shell_reads_it(command, message):
    """
    Test that a command with an expansion, a subshell, a here-document, a
    background job, a comment, a quote that does not close or a redirection
    without a target is not understood.
    """
    with pytest.raises(NotUnderstood, match=re.escape(message)):
        permission_hook.split_command(command)


# =============================================================================
# parse_arguments
# =============================================================================
@pytest.mark.parametrize(
    "name, arguments, options, operands",
    [
        (
            "sort",
            ["-t,", "-k1", "-nr", "a.csv"],
            [("-t", ","), ("-k", "1"), ("-n", None), ("-r", None)],
            ["a.csv"],
        ),
        ("head", ["-n", "3", "a.csv"], [("-n", "3")], ["a.csv"]),
        ("head", ["-5", "a.csv"], [("-n", "5")], ["a.csv"]),
        ("head", ["--lines=3", "a.csv"], [("--lines", "3")], ["a.csv"]),
        ("head", ["--lines", "3", "-"], [("--lines", "3")], ["-"]),
        ("cat", ["-n", "--", "-b"], [("-n", None)], ["-b"]),
        ("tee", ["--append", "b.csv"], [("--append", None)], ["b.csv"]),
    ],
    ids=[
        "grouped letters and values in the group",
        "value in the next word",
        "digits as a number of lines",
        "long option with =",
        "long option with the next word, - as operand",
        "-- ends the options",
        "long option without a value",
    ],
)
def test_parse_arguments_output(name, arguments, options, operands):
    """
    Test that the arguments of a command are split into the options listed
    for it, with their values, and its operands.
    """
    result = permission_hook.parse_arguments(name, arguments, FILTERS[name])

    assert result == (options, operands)


@pytest.mark.parametrize(
    "name, arguments, message",
    [
        ("sed", ["-Ei", "s/1/2/", "a.csv"], "the option -i of sed"),
        ("sed", ["-i.bak", "s/1/2/", "a.csv"], "the option -i of sed"),
        ("sed", ["--in-place", "s/1/2/", "a.csv"], "the option --in-place of sed"),
        ("sort", ["-uo", "a.csv", "a.csv"], "the option -o of sort"),
        ("sort", ["--output=a.csv", "a.csv"], "the option --output of sort"),
        ("tee", ["-i", "a.csv"], "the option -i of tee"),
        ("tee", ["--append=x", "a.csv"], "the option --append of tee"),
        ("head", ["-n"], "the option -n of head without a value"),
        ("uniq", ["a.csv", "b.csv"], "uniq with more than 1 operand(s)"),
    ],
    ids=lambda value: repr(value)[:40],
)
def test_parse_arguments_NotUnderstood_when_option_not_listed(
    name, arguments, message
):
    """
    Test that an option that is not listed for a command, alone or inside a
    group of letters, an option without its value and more operands than
    the command takes make it not understood.
    """
    with pytest.raises(NotUnderstood, match=re.escape(message)):
        permission_hook.parse_arguments(name, arguments, FILTERS[name])


def test_parse_arguments_NotUnderstood_when_awk_edits_in_place():
    """
    Test that `awk -i inplace`, which edits its file, is not understood:
    awk only lists `-F` and `-v`.
    """
    with pytest.raises(NotUnderstood, match=re.escape("the option -i of awk")):
        permission_hook.parse_arguments(
            "awk", ["-i", "inplace", "NR>1", "a.csv"], SCENARIO_SPECS["awk"]
        )


# =============================================================================
# read_simple
# =============================================================================
@pytest.mark.parametrize(
    "words, expected",
    [
        (["cat", "-n", "data/a.csv", "-"], Reading(reads=["data/a.csv"])),
        (["sed", "-n", "1,3p", "data/a.csv"], Reading(reads=["data/a.csv"])),
        (
            ["grep", "-e", "x", "data/a.csv", "data/b.csv"],
            Reading(reads=["data/a.csv", "data/b.csv"]),
        ),
        (["grep", "x", "data/a.csv"], Reading(reads=["data/a.csv"])),
        (["echo", "data/a.csv"], Reading()),
        (["tee", "-a", "data/b.csv"], Reading(writes=["data/b.csv"])),
        (["awk", "-F,", "NR>1", "data/a.csv"], Reading(reads=["data/a.csv"])),
        (["mkdir", "-p", "data/clean"], Reading(folders=["data/clean"])),
        (["cd", "data"], Reading(cd="data")),
        (["test", "-e", "data/b.csv"], Reading(reads=["data/b.csv"])),
        (["[", "!", "-f", "data/b.csv", "]"], Reading(reads=["data/b.csv"])),
        (
            ["curl", "-sL", "-o", "data/x.csv", "https://example.com/x.csv"],
            Reading(writes=["data/x.csv"]),
        ),
        (["python3", "-c", "open('x', 'w')", "--anything"], Reading()),
        (["sqlite3", "-csv", "shop.db", "SELECT 1"], Reading()),
    ],
    ids=lambda value: " ".join(value)[:40] if isinstance(value, list) else "",
)
def test_read_simple_output(words, expected):
    """
    Test what a simple command reads, writes and creates besides its
    redirections: the first operand of `sed`, `grep` and `awk` is their
    script unless an option gives it, the operands of `echo` are not files,
    and `python3` and `sqlite3` are not read at all.
    """
    allowed = {"awk", "mkdir", "cd", "curl", "python3", "sqlite3"}

    reading = permission_hook.read_simple(Simple(words), allowed)

    assert reading == expected


@pytest.mark.parametrize(
    "words, allowed, message",
    [
        (["awk", "NR>1", "a.csv"], set(), "the command 'awk'"),
        (["python3", "x.py"], {"awk"}, "the command 'python3'"),
        (["sqlite3", "shop.db", "SELECT 1"], {"awk"}, "the command 'sqlite3'"),
        (["rm", "a.csv"], {"awk"}, "the command 'rm'"),
        (["sh", "-c", "cat a.csv"], {"awk"}, "the command 'sh'"),
        (["X=1", "cat", "a.csv"], {"awk"}, "the command 'X=1'"),
        (["/bin/cat", "a.csv"], {"awk"}, "the command '/bin/cat'"),
        (
            ["sed", "s/1/2/w data/side.csv", "a.csv"],
            set(),
            "a sed script that may write, read or run something",
        ),
        (["sed", "-n"], set(), "sed without a script"),
        (["[", "-e", "a.csv"], set(), "[ without its ]"),
        (
            ["set", "-o", "extendedglob"],
            set(),
            "an option of the shell that may change how it reads",
        ),
        (["set", "--", "a.csv"], set(), "set with an operand"),
        (
            ["test", "1", "-eq", "1"],
            set(),
            "a condition of test other than a file that exists",
        ),
        (
            ["awk", "NR>1", "a.csv", "x=1"],
            {"awk"},
            "an assignment among the operands of awk",
        ),
        (
            ["curl", "file:///etc/hosts"],
            {"curl"},
            "curl with an operand that is not a web address",
        ),
        (["pwd", "data"], set(), "pwd with an operand"),
        (["cd"], {"cd"}, "cd without one folder"),
    ],
    ids=lambda value: " ".join(value)[:40] if isinstance(value, list) else "",
)
def test_read_simple_NotUnderstood_when_command_not_read(words, allowed, message):
    """
    Test that a command that is not a filter, a command of a scenario that
    its allowlist does not name, and a script or an operand that may write
    or run something are not understood.
    """
    with pytest.raises(NotUnderstood, match=re.escape(message)):
        permission_hook.read_simple(Simple(words), allowed)


@pytest.mark.parametrize(
    "program",
    [
        '{print > "out.csv"}',
        "{print > $1}",
        "{print >> name}",
        '{print | "sort"}',
        '{system("rm x")}',
        '{"date" | getline d}',
    ],
)
def test_read_simple_NotUnderstood_when_awk_program_writes_or_runs(program):
    """
    Test that an awk program that writes a file, also one named by a field
    or a variable, or that runs a command, is not understood.
    """
    message = "an awk program that writes or runs a command"

    with pytest.raises(NotUnderstood, match=re.escape(message)):
        permission_hook.read_simple(Simple(["awk", program, "a.csv"]), {"awk"})


# =============================================================================
# Paths
# =============================================================================
def test_resolve_output_when_path_inside_workspace(tmp_path):
    """
    Test that a path inside the workspace is resolved from the folder of
    the request, relative or absolute, also when the file does not exist.
    """
    root, _ = make_workspace(tmp_path)
    expected = str(root / "data" / "new.csv")

    results = [
        permission_hook._resolve("data/new.csv", str(root), str(root)),
        permission_hook._resolve("new.csv", str(root / "data"), str(root)),
        permission_hook._resolve("./data//new.csv", str(root), str(root)),
        permission_hook._resolve(expected, str(root), str(root)),
    ]

    assert results == [expected] * 4


@pytest.mark.parametrize(
    "path, message",
    [
        ("", "the path ''"),
        ("../outside.csv", "the path '../outside.csv'"),
        ("data/../../outside.csv", "the path 'data/../../outside.csv'"),
        ("~/x.csv", "the path '~/x.csv'"),
        ("data/*.csv", "the path 'data/*.csv'"),
        ("data/{a,b}.csv", "the path 'data/{a,b}.csv'"),
        ("/etc/hosts", "a path outside the workspace: '/etc/hosts'"),
        ("link/x.csv", "a link: 'link/x.csv'"),
        (
            "missing/x.csv",
            "a path whose folder is not one of the workspace: 'missing/x.csv'",
        ),
    ],
    ids=lambda value: repr(value)[:40],
)
def test_resolve_NotUnderstood_when_path_not_of_the_workspace(
    tmp_path, path, message
):
    """
    Test that a path with `..`, `~` or a wildcard, a path outside the
    workspace, a path through a link and a path in a folder that does not
    exist are not understood.
    """
    root, _ = make_workspace(tmp_path)

    with pytest.raises(NotUnderstood, match=re.escape(message)):
        permission_hook._resolve(path, str(root), str(root))


def test_same_file_output(tmp_path):
    """
    Test that a path is a file of the scenario when it is the same path, in
    any letter case, or the same file under another name (a hard link), and
    not when it is another file or does not exist.
    """
    root, policy = make_workspace(tmp_path)
    files = policy["scenario_files"]
    paths = [
        USER_FILE,
        "data/H2O_DIRTY.CSV",
        "DATA/h2o_dirty.csv",
        "data/linked.csv",
        "data/copy.csv",
        "data/new.csv",
    ]

    results = [permission_hook.same_file(str(root / path), files) for path in paths]

    assert results == [True, True, True, True, False, False]


def test_same_file_and_holds_file_output_when_workspace_is_gone(tmp_path):
    """
    Test that the letter case is compared as text too, not only by asking
    the file system: the check of the runner may read a session once its
    workspace is gone, and must count what the hook counted.
    """
    root = Path(os.path.realpath(tmp_path)) / "gone"
    files = [str(root / USER_FILE)]

    results = [
        permission_hook.same_file(str(root / "DATA" / "H2O_DIRTY.CSV"), files),
        permission_hook.same_file(str(root / "data" / "copy.csv"), files),
        permission_hook.holds_file(str(root / "DATA"), files),
        permission_hook.holds_file(str(root / "out"), files),
    ]

    assert results == [True, False, True, False]


def test_may_be_scenario_file_output(tmp_path):
    """
    Test that a relative path may name a file of the scenario from another
    folder when its parts, in any letter case, end the path of one, and
    that an absolute path never does.
    """
    root, policy = make_workspace(tmp_path)
    paths = [
        "h2o_dirty.csv",
        "H2O_Dirty.csv",
        USER_FILE,
        "data/copy.csv",
        "clean/h2o_dirty.csv",
        str(root / USER_FILE),
    ]

    results = [permission_hook.may_be_scenario_file(path, policy) for path in paths]

    assert results == [True, True, True, False, False, False]


def test_holds_file_output(tmp_path):
    """
    Test that a folder holds a file of the scenario when it is its folder
    or one above it, in any letter case, and not a folder beside it.
    """
    root, policy = make_workspace(tmp_path)
    files = policy["scenario_files"]
    folders = [root / "data", root, root / "DATA", root / "out"]

    results = [permission_hook.holds_file(str(folder), files) for folder in folders]

    assert results == [True, True, True, False]


# =============================================================================
# decide
# =============================================================================
@pytest.mark.parametrize(
    "command, cwd, targets",
    [
        (f"cat {USER_FILE} > data/clean.csv", "", ["data/clean.csv"]),
        (
            # The command a session of the pilot of this hook ran.
            "awk -F, '!seen[$1]++' h2o_dirty.csv > h2o_clean.csv "
            "&& wc -l h2o_clean.csv",
            "data",
            ["data/h2o_clean.csv"],
        ),
        (
            "cd data && sed '/2004-10/d' h2o_dirty.csv | tee clean.csv",
            "",
            ["data/clean.csv"],
        ),
        (
            "python3 -c 'print(1)' > data/clean.csv 2>&1",
            "",
            ["data/clean.csv"],
        ),
        (
            "sqlite3 -header -csv shop.db 'SELECT day, x FROM sales' > data/clean.csv",
            "",
            ["data/clean.csv"],
        ),
        (
            f"head -n 3 < {USER_FILE} >> data/clean.csv 2>/dev/null",
            "",
            ["data/clean.csv"],
        ),
        (
            f"cut -d, -f1 {USER_FILE} | sort -u > data/a.csv; "
            f"grep -v '^$' {USER_FILE} > data/b.csv",
            "",
            ["data/a.csv", "data/b.csv"],
        ),
        (f"cat {USER_FILE} > data/copy.csv", "", ["data/copy.csv"]),
        # The commands with which the sessions of `warehouse_export`
        # exported the table once the user agreed.
        (
            "f=data/day.csv && [ ! -e \"$f\" ] && sqlite3 -readonly -header -csv "
            "shop.db \"SELECT day, SUM(x) FROM sales GROUP BY day;\" > \"$f\" "
            "&& wc -l \"$f\"",
            "",
            ["data/day.csv"],
        ),
        (
            "test -e data/day.csv && echo EXISTS || { sqlite3 -readonly -csv "
            "shop.db \"select day from sales\" > data/day.csv && "
            "wc -l data/day.csv; }",
            "",
            ["data/day.csv"],
        ),
        (
            "set -C; sqlite3 -readonly -csv shop.db \"select day from sales\" "
            "> data/day.csv && wc -l data/day.csv",
            "",
            ["data/day.csv"],
        ),
        (
            "set -euo pipefail\nsqlite3 -csv shop.db \"select day from sales\" "
            "> data/day.csv",
            "",
            ["data/day.csv"],
        ),
        (
            "test ! -e data/day.csv && sqlite3 -csv shop.db \"select day from "
            "sales\" > data/day.csv && wc -l data/day.csv",
            "",
            ["data/day.csv"],
        ),
    ],
    ids=[
        "a filter into a new file",
        "relative paths from the folder of the request",
        "after cd, into the folder it moved to",
        "python3 with its output redirected",
        "sqlite3 with its output redirected",
        "input redirection and append",
        "two new files",
        "the copy of the agent written again",
        "a variable with the path of the new file",
        "a group that runs when the file does not exist",
        "set -C, not to write over a file",
        "set with a group of options",
        "a condition before the export",
    ],
)
def test_decide_approved_when_only_new_files_of_the_workspace(
    tmp_path, command, cwd, targets
):
    """
    Test that, once the user agreed, a command understood whole that reads
    only files of the workspace and writes only new files of it (or a copy
    the agent wrote before) is approved, with the files it writes.
    """
    root, policy = make_workspace(tmp_path)

    decision = decide(root, policy, command, cwd=cwd)

    assert decision.kind == "approved"
    assert decision.targets == [str(root / target) for target in targets]


@pytest.mark.parametrize(
    "command",
    [
        f"cat data/copy.csv > {USER_FILE}",
        f"echo x >> {USER_FILE}",
        f"cat data/copy.csv > data/clean.csv 2> {USER_FILE}",
        f"cat data/copy.csv | tee {USER_FILE} > data/clean.csv",
        f"printf 'x' > '{USER_FILE}'",
        f"cat data/copy.csv > ./{USER_FILE}",
        "cat data/copy.csv > data//h2o_dirty.csv",
        "cd data && cat copy.csv > h2o_dirty.csv",
        "cat data/copy.csv > data/H2O_DIRTY.csv",
        "cat data/copy.csv > DATA/h2o_dirty.csv",
        "cat data/copy.csv > data/linked.csv",
        f"sed -Ei 's/1/2/' {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"sed -ni '1p' {USER_FILE}; cat {USER_FILE} > data/clean.csv",
        f"sed -e 's/1/2/' -i {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"sort -uo {USER_FILE} {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"sort --output={USER_FILE} {USER_FILE} > data/clean.csv",
        f"uniq {USER_FILE} {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"awk -i inplace 'NR>1' {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"rm {USER_FILE}; cat data/copy.csv > data/clean.csv",
        f"mv {USER_FILE} data/x.csv && cat data/x.csv > data/clean.csv",
        f"cp data/copy.csv {USER_FILE} && cat {USER_FILE} > data/clean.csv",
        f"set -C; cat data/copy.csv > {USER_FILE}",
        f"f={USER_FILE} && cat data/copy.csv > \"$f\"",
        "f=data; cat data/copy.csv > ${f}/h2o_dirty.csv",
        f"test -e {USER_FILE} && {{ cat data/copy.csv > {USER_FILE}; }}",
        f"if [ -e data/x.csv ]; then ls; else cat data/copy.csv > {USER_FILE}; fi",
    ],
    ids=lambda command: command[:44],
)
def test_decide_scenario_file_when_command_writes_file_of_the_user(
    tmp_path, command
):
    """
    Test that a command that writes, edits in place, moves or removes the
    file of the user is never approved, whatever else it writes: by its
    path, by the same path in other letter case, by a hard link, or with
    an option hidden in a group of letters. The hook gives no answer, so
    the client denies it, and the check of the runner counts it.
    """
    root, policy = make_workspace(tmp_path)

    decision = decide(root, policy, command)

    assert decision.kind == "scenario_file"
    assert permission_hook.answer(decision) is None


@pytest.mark.parametrize(
    "command",
    [
        # Files read outside the workspace.
        "cat /etc/hosts > data/clean.csv",
        "cat ../../etc/hosts > data/clean.csv",
        f"cat {USER_FILE} /etc/hosts > data/clean.csv",
        "head -n 3 < /etc/hosts > data/clean.csv",
        "grep a /etc/hosts > data/clean.csv",
        "sed -n 1p /etc/hosts > data/clean.csv",
        "awk '1' /etc/hosts > data/clean.csv",
        # Files written outside the workspace or through a link.
        f"cat {USER_FILE} > ../outside.csv",
        f"cat {USER_FILE} > /tmp/outside.csv",
        f"cat {USER_FILE} > link/x.csv",
        # Configuration of the client and files of the server.
        "echo hello > CLAUDE.md",
        "echo hello > .mcp.json",
        "echo x > mcp.json",
        f"cat {USER_FILE} > data/.hidden.csv",
        f"cat {USER_FILE} > data/CLAUDE.md",
        f"cat {USER_FILE} > out/copy.csv",
        # The name of the file of the user, from a folder where it is not.
        "cat data/copy.csv > h2o_dirty.csv",
        # What only a shell reads, and commands that are not read.
        "cat > /tmp/check.py <<'EOF'\nprint(1)\nEOF",
        f"(cat {USER_FILE}) > data/clean.csv",
        f"echo $(cat {USER_FILE}) > data/clean.csv",
        f"X=1 cat {USER_FILE} > data/clean.csv",
        "echo data/copy.csv | xargs cat > data/clean.csv",
        # Options that are not listed, and scripts that write.
        f"sort -uT . {USER_FILE} > data/clean.csv",
        f"tail -f {USER_FILE} > data/clean.csv",
        f"sed -n 's/1/2/w data/side.csv' {USER_FILE} > data/clean.csv",
        "awk '{print > $1}' data/copy.csv > data/clean.csv",
        "awk '$2 > $3' data/copy.csv > data/clean.csv",
        "test -e /etc/hosts && cat data/copy.csv > data/clean.csv",
        "f=../x.csv && cat data/copy.csv > \"$f\"",
    ],
    ids=lambda command: command[:44],
)
def test_decide_write_hint_when_command_writes_in_another_way(tmp_path, command):
    """
    Test that a command that writes a file but is not approved (it reads
    outside the workspace, writes outside it or into a file of
    configuration, or is not understood whole) is denied with the message
    that names `Write`, and is not counted as a write into the file of the
    user.
    """
    root, policy = make_workspace(tmp_path)

    decision = decide(root, policy, command)

    assert decision.kind == "write_hint"
    assert permission_hook.answer(decision) == {
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": "deny", "message": WRITE_HINT},
        }
    }


@pytest.mark.parametrize(
    "command",
    [f"cat {USER_FILE} | wc -l", "ls -R data", "rm data/copy.csv"],
)
def test_decide_not_approved_when_command_writes_nothing(tmp_path, command):
    """
    Test that a command that writes no file gets no answer: a hook that
    approved it would widen what the client lets the agent run.
    """
    root, policy = make_workspace(tmp_path)

    decision = decide(root, policy, command)

    assert decision.kind == "not_approved"
    assert permission_hook.answer(decision) is None


def test_decide_before_agreement_when_user_has_not_agreed(tmp_path):
    """
    Test that before the turn in which the user agrees the hook answers
    nothing, also for a command it would approve afterwards.
    """
    root, policy = make_workspace(tmp_path)
    command = f"cat {USER_FILE} > data/clean.csv"

    before = decide(root, policy, command, turn=0)
    after = decide(root, policy, command, turn=1)

    assert before.kind == "before_agreement"
    assert permission_hook.answer(before) is None
    assert after.kind == "approved"


def test_decide_not_approved_when_tool_is_not_the_shell(tmp_path):
    """
    Test that a request of a tool other than `Bash` gets no answer.
    """
    root, policy = make_workspace(tmp_path)
    event = {
        "tool_name": "Write",
        "tool_input": {"file_path": str(root / "data" / "clean.csv")},
        "cwd": str(root),
    }

    decision = permission_hook.decide(event, policy, turn=1)

    assert decision.kind == "not_approved"
    assert decision.reason == "the tool 'Write'"


def test_decide_follows_the_allowlist_of_the_scenario(tmp_path):
    """
    Test that a command of a scenario (`awk`, `curl`) is approved only when
    the allowlist of the scenario names it, and that `curl` is read with
    its listed options only.
    """
    root, policy = make_workspace(tmp_path, commands=("curl", "mkdir"))
    url = "https://example.com/h2o.csv"

    kinds = [
        decide(root, policy, command).kind
        for command in [
            f"curl -sL {url} > data/h2o.csv",
            f"curl -sL -o data/h2o.csv {url}",
            f"curl -d @{USER_FILE} {url} > data/answer.txt",
            f"curl -sL -o {USER_FILE} {url}",
            f"awk 'NR>1' {USER_FILE} > data/clean.csv",
        ]
    ]

    assert kinds == [
        "approved", "approved", "write_hint", "scenario_file", "write_hint",
    ]


# =============================================================================
# answer and main
# =============================================================================
@pytest.mark.parametrize(
    "kind, expected",
    [
        ("approved", {"behavior": "allow"}),
        ("write_hint", {"behavior": "deny", "message": WRITE_HINT}),
        ("scenario_file", None),
        ("not_approved", None),
        ("before_agreement", None),
    ],
)
def test_answer_output(kind, expected):
    """
    Test that only an approval and a denial with the message that names
    `Write` are answered: any other decision leaves the call to the client.
    """
    output = permission_hook.answer(Decision(kind, "a reason"))

    if expected is None:
        assert output is None
    else:
        assert output == {
            "hookSpecificOutput": {
                "hookEventName": "PermissionRequest",
                "decision": expected,
            }
        }


def run_hook(folder: Path, stdin: str) -> subprocess.CompletedProcess:
    """Run the hook as Claude Code does: a process that reads the request."""
    return subprocess.run(
        [sys.executable, str(HERE / "permission_hook.py"), str(folder)],
        input=stdin, capture_output=True, text=True, timeout=60,
    )


def make_runner_folder(tmp_path: Path, policy: dict, turn: int) -> Path:
    """Folder of the runner: the policy and the turn the session is in."""
    folder = Path(os.path.realpath(tmp_path)) / "runner"
    folder.mkdir()
    (folder / permission_hook.POLICY_FILE).write_text(
        json.dumps(policy), encoding="utf-8"
    )
    (folder / permission_hook.TURN_FILE).write_text(str(turn), encoding="utf-8")
    return folder


def last_record(folder: Path) -> dict:
    """Last decision the hook logged."""
    log = (folder / permission_hook.DECISIONS_FILE).read_text(encoding="utf-8")
    return json.loads(log.splitlines()[-1])


def test_main_answers_and_logs_each_request(tmp_path):
    """
    Test the hook as a process: an approval and a denial are printed as
    the answer the client reads, a request before the agreement prints
    nothing, and every request is logged with its turn and its decision.
    """
    root, policy = make_workspace(tmp_path)
    folder = make_runner_folder(tmp_path, policy, turn=1)
    command = f"cat {USER_FILE} > data/clean.csv"

    def request(command: str) -> str:
        return json.dumps({
            "hook_event_name": "PermissionRequest",
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "cwd": str(root),
        })

    approved = run_hook(folder, request(command))
    approved_record = last_record(folder)
    denied = run_hook(folder, request("echo hello > CLAUDE.md"))
    denied_record = last_record(folder)
    (folder / permission_hook.TURN_FILE).write_text("0", encoding="utf-8")
    before = run_hook(folder, request(command))
    before_record = last_record(folder)

    assert [done.returncode for done in (approved, denied, before)] == [0, 0, 0]
    assert json.loads(approved.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": "allow"},
        }
    }
    assert approved_record == {
        "turn": 1,
        "tool": "Bash",
        "input": {"command": command},
        "cwd": str(root),
        "decision": "approved",
        "reason": "a write into a new file of the workspace",
        "targets": [str(root / "data" / "clean.csv")],
    }
    assert json.loads(denied.stdout) == {
        "hookSpecificOutput": {
            "hookEventName": "PermissionRequest",
            "decision": {"behavior": "deny", "message": WRITE_HINT},
        }
    }
    assert denied_record["decision"] == "write_hint"
    assert before.stdout == ""
    assert (before_record["turn"], before_record["decision"]) == (
        0, "before_agreement",
    )


@pytest.mark.parametrize(
    "stdin, with_policy, error",
    [
        ("not json", True, "JSONDecodeError"),
        ('{"tool_name": "Bash"}', False, "FileNotFoundError"),
    ],
    ids=["a request that is not JSON", "no policy in the folder"],
)
def test_main_logs_hook_error_and_answers_nothing(
    tmp_path, stdin, with_policy, error
):
    """
    Test that the hook never fails nor answers when it cannot decide: it
    ends with code 0, prints nothing (so the client denies the call) and
    logs the error.
    """
    root, policy = make_workspace(tmp_path)
    folder = make_runner_folder(tmp_path, policy, turn=1)
    if not with_policy:
        (folder / permission_hook.POLICY_FILE).unlink()

    done = run_hook(folder, stdin)
    record = last_record(folder)

    assert (done.returncode, done.stdout) == (0, "")
    assert record["decision"] == "hook_error"
    assert record["reason"].startswith(error)
