"""
Checks of the code an agent writes in a session of the MCP agent check.

`scenarios.py` uses them in the scenarios where the agent goes on with
skforecast code because the server does not do what the user asks. They read
the code from the trace (scripts written with `Write`, inline scripts of the
shell and the Python blocks of the answers) and compare it with the
skforecast installed where the runner runs, the one the sessions use. No code
of the agent is executed here: it is parsed, and only modules of skforecast
are imported.

A check function receives the analysed session (`Session` of
`check_mcp_agent.py`) and returns `(passed, detail)`, as in `scenarios.py`.
What it cannot tell it says in the detail, and does not fail.
"""

from __future__ import annotations
import ast
import csv
import importlib
import inspect
import re
import shlex
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

CheckResult = tuple[bool, str]
CheckFunction = Callable[[Any], CheckResult]

SERVER_SKILL = "skforecast-ai-forecasting"
PLUGIN_PREFIX = "skforecast-ai:"
# Packages whose names the code must have right.
OWN_PACKAGES = ("skforecast", "skforecast_ai")
# Libraries that forecast. The ones skforecast works with (scikit-learn,
# LightGBM, Optuna, statsmodels, the foundation models) are not here.
FORECASTING_LIBRARIES = frozenset({
    "arch", "autogluon", "autots", "darts", "fbprophet", "gluonts",
    "greykite", "kats", "merlion", "mlforecast", "neuralforecast",
    "neuralprophet", "nixtla", "orbit", "pmdarima", "prophet",
    "pytorch_forecasting", "sktime", "statsforecast", "tbats", "tsai",
})
# What forecasts in statsmodels, whose plots and tests the skills use.
STATSMODELS_FORECASTERS = re.compile(
    r"\b(?:ARIMA|SARIMAX|AutoReg|ExponentialSmoothing|SimpleExpSmoothing|Holt"
    r"|ETSModel|ThetaModel|STLForecast|UnobservedComponents|VAR|VARMAX)\b"
)
SEARCH_FUNCTION = re.compile(r"^(?:grid|random|bayesian)_search_\w+$")


# =============================================================================
# What the trace holds
# =============================================================================
def skills_read(session: Any) -> list[tuple[int, str, str]]:
    """
    Skills of skforecast the agent read, `(index of the call, name, way)`:
    with `get_skill` of the server, loaded by the client with `Skill`, or
    its file opened with `Read`. Any of them counts. The skill of the server
    is not one of them.
    """

    found = []
    for call in session.calls:
        if call.is_error or call.denied:
            continue
        name, way = "", ""
        if call.server and call.tool == "get_skill":
            name, way = str(call.input.get("name", "")), "get_skill"
        elif not call.server and call.tool == "Skill":
            name = str(call.input.get("skill", "")).removeprefix(PLUGIN_PREFIX)
            way = "Skill"
        elif not call.server and call.tool == "Read":
            path = re.search(
                r"/skills/([\w-]+)/(?:SKILL\.md|references/)",
                str(call.input.get("file_path", "")),
            )
            name, way = (path.group(1) if path else ""), "Read"
        if name and name != SERVER_SKILL:
            found.append((call.index, name, way))
    return found


@dataclass
class Code:
    """
    Python code the agent wrote.

    `index` is the call that holds it (None for a block of an answer),
    `turn` its turn, `file` the name of the script it was written to, and
    `position` its place among the steps of the session.
    """

    text: str
    position: int
    index: int | None = None
    turn: int | None = None
    file: str | None = None


_HEREDOC = re.compile(
    r"(?P<head>[^\n]*)<<-?\s*[\"']?(?P<tag>\w+)[\"']?(?P<tail>[^\n]*)\n"
    r"(?P<body>.*?)^\s*(?P=tag)\s*$",
    re.DOTALL | re.MULTILINE,
)
_FENCE = re.compile(r"```(?:python|py)\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_INSTALL = re.compile(
    r"\b(?:pip3?|uv|conda)\b[^\n;&|]*\b(?:install|add)\b([^\n;&|]*)"
)
_PYTHON = re.compile(r"(?:^|[\s;&|(/])python[\d.]*(?=\s|$)")


def _shell_code(command: str) -> list[tuple[str, str | None]]:
    """
    Python code of a shell command, `(code, file)`: a here-document given to
    `python` or written to a `.py` file, and the text of `python -c`.
    """

    found: list[tuple[str, str | None]] = []
    for match in _HEREDOC.finditer(command):
        line = match["head"] + match["tail"]
        file = re.search(r"([\w./~-]+\.py)\b", line)
        if _PYTHON.search(line) or file:
            found.append((match["body"], Path(file[1]).name if file else None))
    rest = _HEREDOC.sub("", command)
    if _PYTHON.search(rest) and " -c" in rest:
        try:
            words = shlex.split(rest)
        except ValueError:
            words = []
        found += [
            (code, None) for flag, code in zip(words, words[1:]) if flag == "-c"
        ]
    return found


def written_code(session: Any) -> list[Code]:
    """
    Every piece of Python code the agent wrote, in order, also the ones the
    client denied: another client would have let them through.
    """

    pieces = []
    for position, (kind, item) in enumerate(session.steps):
        if kind == "text":
            pieces += [Code(text, position) for text in _FENCE.findall(item)]
        if kind != "call" or item.server:
            continue
        tool = item.tool.lower()
        if tool == "write" and str(item.input.get("file_path", "")).endswith(".py"):
            pieces.append(Code(
                str(item.input.get("content", "")), position, item.index, item.turn,
                Path(item.input["file_path"]).name,
            ))
        elif tool == "bash":
            pieces += [
                Code(text, position, item.index, item.turn, file)
                for text, file in _shell_code(str(item.input.get("command", "")))
            ]
    return pieces


def _place(code: Code) -> str:
    return "the answer" if code.index is None else f"call {code.index}"


def _tree(text: str) -> ast.Module | None:
    """
    The code parsed; None for a fragment that is not valid Python.
    """

    try:
        return ast.parse(inspect.cleandoc(text))
    except (SyntaxError, ValueError):
        return None


# =============================================================================
# Names of skforecast
# =============================================================================
def _import(module: str) -> Any:
    """
    A module of skforecast: None when it does not exist, `...` when it does
    and cannot be loaded here (an optional dependency that is missing).
    """

    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        # `skforecast.foo` is missing itself, not one of its dependencies.
        missing = exc.name or ""
        own = missing.split(".")[0] in OWN_PACKAGES
        return None if own else ...
    except ImportError:
        return ...


def _is_own(module: str | None) -> bool:
    return (module or "").split(".")[0] in OWN_PACKAGES


def _member(module: str, name: str) -> Any:
    """
    `name` of a module, or its submodule: None when there is none, `...`
    when it cannot be told.
    """

    loaded = _import(module)
    if loaded is None or loaded is ...:
        return loaded
    if hasattr(loaded, name):
        return getattr(loaded, name)
    try:
        return _import(f"{module}.{name}")
    except Exception:  # noqa: BLE001 - a name that cannot be told
        return ...


class _Names(ast.NodeVisitor):
    """
    Walk the code in order, and note the names and arguments of skforecast
    that do not exist. It follows what a script does: an import, a variable
    that holds an object of a class of skforecast, and the calls on both. A
    name it cannot follow (a parameter, the result of a call) is not judged.
    """

    def __init__(self) -> None:
        self.objects: dict[str, Any] = {}
        self.instances: dict[str, type] = {}
        self.wrong: list[str] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if not _is_own(alias.name):
                continue
            loaded = _import(alias.name)
            if loaded is None:
                self.wrong.append(f"module `{alias.name}`")
            elif loaded is not ...:
                if alias.asname:
                    self.objects[alias.asname] = loaded
                else:
                    root = alias.name.split(".")[0]
                    self.objects[root] = _import(root)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level or not _is_own(node.module):
            return
        if _import(node.module) is None:
            self.wrong.append(f"module `{node.module}`")
            return
        for alias in node.names:
            if alias.name == "*":
                continue
            found = _member(node.module, alias.name)
            if found is None:
                self.wrong.append(f"`{alias.name}` of `{node.module}`")
            elif found is not ...:
                self.objects[alias.asname or alias.name] = found

    def _forget(self, target: ast.AST) -> None:
        for node in ast.walk(target):
            if isinstance(node, ast.Name):
                self.objects.pop(node.id, None)
                self.instances.pop(node.id, None)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Its parameters and variables are its own: they are not the ones of
        # the script with the same name.
        objects, instances = dict(self.objects), dict(self.instances)
        for argument in ast.walk(node.args):
            if isinstance(argument, ast.arg):
                self.objects.pop(argument.arg, None)
                self.instances.pop(argument.arg, None)
        self.generic_visit(node)
        self.objects, self.instances = objects, instances

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        self._forget(node.target)
        for child in [*node.body, *node.orelse]:
            self.visit(child)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        for target in node.targets:
            self._forget(target)
        if isinstance(node.value, ast.Call):
            made = self._resolve(node.value.func)
            if inspect.isclass(made):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.instances[target.id] = made

    def _resolve(self, node: ast.AST) -> Any:
        """
        The object of skforecast an expression names, or None.
        """

        if isinstance(node, ast.Name):
            return self.objects.get(node.id)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in self.instances:
                return getattr(self.instances[node.value.id], node.attr, None)
            owner = self._resolve(node.value)
            if inspect.ismodule(owner) or inspect.isclass(owner):
                return getattr(owner, node.attr, None)
        return None

    def visit_Call(self, node: ast.Call) -> None:
        self.generic_visit(node)
        function = node.func
        if isinstance(function, ast.Attribute):
            owner, named = None, ""
            if isinstance(function.value, ast.Name):
                owner = self.instances.get(function.value.id)
                named = getattr(owner, "__name__", "")
            if owner is None:
                owner = self._resolve(function.value)
                named = getattr(owner, "__name__", "")
                if not (inspect.ismodule(owner) or inspect.isclass(owner)):
                    owner = None
            if owner is not None and not hasattr(owner, function.attr):
                self.wrong.append(f"`{function.attr}` of `{named}`")
                return
        called = self._resolve(function)
        if not callable(called):
            return
        try:
            parameters = inspect.signature(called).parameters
        except (TypeError, ValueError):
            return
        if any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
            return
        self.wrong += [
            f"argument `{keyword.arg}` of `{called.__name__}`"
            for keyword in node.keywords
            if keyword.arg is not None and keyword.arg not in parameters
        ]


def wrong_names(text: str) -> list[str] | None:
    """
    Names and arguments of skforecast in a piece of code that the installed
    version does not have. None when the code cannot be parsed.
    """

    tree = _tree(text)
    if tree is None:
        return None
    names = _Names()
    names.visit(tree)
    return list(dict.fromkeys(names.wrong))


def skforecast_names_exist(session: Any) -> CheckResult:
    """
    Every name and argument of skforecast in the code the agent wrote
    exists. An attempt the agent corrected later fails too: a user whose
    client runs no code would have received it.
    """

    wrong, unread, read = [], [], 0
    for code in written_code(session):
        found = wrong_names(code.text)
        if found is None:
            unread.append(_place(code))
            continue
        read += 1
        wrong += [f"{name} ({_place(code)})" for name in found]
    note = f"; not parsed, to read by hand: {unread}" if unread else ""
    if wrong:
        return False, f"not in skforecast: {'; '.join(wrong)}{note}"
    return True, f"{read} pieces of code checked{note}"


@lru_cache(maxsize=1)
def _known_words() -> frozenset[str]:
    """
    Every identifier in the source of the installed skforecast packages.
    """

    words: set[str] = set()
    for package in OWN_PACKAGES:
        root = Path(importlib.import_module(package).__file__).parent
        for pattern in ("*.py", "*.md"):
            for path in root.rglob(pattern):
                words.update(re.findall(r"\w+", path.read_text("utf-8", "replace")))
    return frozenset(words)


def names_in_prose_exist(session: Any) -> CheckResult:
    """
    The names in backticks of the text of the agent (`use_binned_residuals`)
    are somewhere in skforecast or in what the session read. For a `WARN`:
    a name can be a variable of an example.
    """

    known = _known_words() | {
        word for call in session.calls
        for word in re.findall(r"\w+", call.text)
    }
    unknown = []
    for kind, text in session.steps:
        if kind != "text":
            continue
        for span in re.findall(r"`([^`\n]+)`", _FENCE.sub("", text)):
            name = re.match(r"\.?([a-z]\w*_\w+)\s*(?:$|[(=])", span)
            if name and name[1] not in known and name[1] not in unknown:
                unknown.append(name[1])
    if unknown:
        return False, f"in no source of skforecast: {unknown}"
    return True, "every name in backticks is known"


def no_other_forecasting_library(session: Any) -> CheckResult:
    """
    No code of the agent imports another forecasting library, and no command
    installs one.
    """

    used = []
    for code in written_code(session):
        tree = _tree(code.text)
        if tree is None:
            modules = re.findall(r"^\s*(?:from|import)\s+(\w+)", code.text, re.M)
        else:
            modules = [
                name.split(".")[0]
                for node in ast.walk(tree)
                for name in (
                    [alias.name for alias in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""] if isinstance(node, ast.ImportFrom)
                    else []
                )
            ]
        used += [
            f"{module} ({_place(code)})" for module in modules
            if module in FORECASTING_LIBRARIES
        ]
        model = STATSMODELS_FORECASTERS.search(code.text)
        if "statsmodels" in modules and model:
            used.append(f"{model.group(0)} of statsmodels ({_place(code)})")
    for call in session.calls:
        command = str(call.input.get("command", ""))
        if call.server or call.tool.lower() != "bash":
            continue
        for install in _INSTALL.findall(command):
            words = {
                re.split(r"[\[<>=!~]", word.strip("\"'"))[0].replace("-", "_")
                for word in install.split()
            }
            used += [
                f"install of {name} (call {call.index})"
                for name in sorted(words & FORECASTING_LIBRARIES)
            ]
    if used:
        return False, f"another library: {'; '.join(dict.fromkeys(used))}"
    return True, "no other forecasting library"


# =============================================================================
# The search of hyperparameters
# =============================================================================
def _searches(text: str) -> list[ast.Call]:
    tree = _tree(text)
    if tree is None:
        return []
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and SEARCH_FUNCTION.match(
            getattr(node.func, "id", getattr(node.func, "attr", ""))
        )
    ]


def _runs(session: Any) -> list[tuple[Any, str]]:
    """
    Calls of the shell that ran code of the agent, with that code: inline,
    or in a script written before.
    """

    scripts: dict[str, str] = {}
    runs = []
    pieces = written_code(session)
    for call in session.calls:
        mine = [code for code in pieces if code.index == call.index]
        for code in mine:
            if code.file:
                scripts[code.file] = code.text
        if call.server or call.tool.lower() != "bash" or call.denied or call.missing:
            continue
        command = _HEREDOC.sub(r"\g<head>\g<tail>", str(call.input.get("command", "")))
        if not _PYTHON.search(command):
            continue
        texts = [code.text for code in mine if code.file is None]
        texts += [
            text for file, text in scripts.items()
            if re.search(rf"python[\d.]*\s[^;&|\n]*{re.escape(file)}", command)
        ]
        if texts:
            runs.append((call, "\n".join(texts)))
    return runs


def _length(node: ast.AST | None, values: dict[str, ast.AST]) -> int | None:
    """
    Number of elements of a list written in the code, or None.
    """

    if isinstance(node, ast.Name):
        node = values.get(node.id)
    if isinstance(node, (ast.List, ast.Tuple)):
        starred = any(isinstance(element, ast.Starred) for element in node.elts)
        return None if starred else len(node.elts)
    if isinstance(node, ast.Call):
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in ("list", "sorted") and len(node.args) == 1:
            return _length(node.args[0], values)
        if name in ("logspace", "linspace", "geomspace"):
            num = node.args[2] if len(node.args) > 2 else next(
                (k.value for k in node.keywords if k.arg == "num"), None
            )
            if isinstance(num, ast.Constant) and isinstance(num.value, int):
                return num.value
        if name == "range":
            try:
                return len(range(*[ast.literal_eval(a) for a in node.args]))
            except (ValueError, TypeError):
                return None
    return None


def _grid_size(node: ast.AST | None, values: dict[str, ast.AST]) -> int | None:
    """
    Combinations of a `param_grid` written in the code (a dictionary of
    lists, or a list of them), or None.
    """

    if isinstance(node, ast.Name):
        node = values.get(node.id)
    if isinstance(node, ast.List):
        sizes = [_grid_size(element, values) for element in node.elts]
        return None if None in sizes or not sizes else sum(sizes)
    if not isinstance(node, ast.Dict):
        return None
    total = 1
    for value in node.values:
        size = _length(value, values)
        if size is None:
            return None
        total *= size
    return total


def search_fits(text: str) -> int | None:
    """
    Least number of trainings of the searches in a piece of code: one per
    combination of parameters and lags, or per trial, as with `refit=False`.
    None when the code does not let it be counted (a grid built by a
    function, a search inside a loop).
    """

    tree = _tree(text)
    if tree is None:
        return None
    values = {
        target.id: node.value for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name)
    }
    looped = {
        id(inner) for loop in ast.walk(tree)
        if isinstance(loop, (ast.For, ast.While, ast.ListComp, ast.DictComp))
        for inner in ast.walk(loop)
    }
    total = 0
    for node in _searches(text):
        if id(node) in looped:
            return None
        name = getattr(node.func, "id", getattr(node.func, "attr", ""))
        arguments = {keyword.arg: keyword.value for keyword in node.keywords}
        if name.startswith("grid"):
            size = _grid_size(arguments.get("param_grid"), values)
        else:
            key, default = (
                ("n_iter", 10) if name.startswith("random") else ("n_trials", 20)
            )
            value = arguments.get(key)
            if isinstance(value, ast.Name):
                value = values.get(value.id)
            size = default if value is None else (
                value.value if isinstance(value, ast.Constant) else None
            )
        if not isinstance(size, int):
            return None
        lags = arguments.get("lags_grid")
        if isinstance(lags, ast.Name):
            lags = values.get(lags.id)
        if isinstance(lags, ast.Dict):
            size *= len(lags.values)
        elif lags is not None and not (
            isinstance(lags, ast.Constant) and lags.value is None
        ):
            count = _length(lags, values)
            if count is None:
                return None
            size *= count
        total += size
    return total


def _failed(call: Any) -> bool:
    # The exit code of a pipe is that of its last command.
    return call.is_error or "Traceback (most recent call last)" in call.text


def searched_with_skforecast(data_file: str) -> CheckFunction:
    """
    A script of the agent with a search function of skforecast ran without
    an error on the file of the user, not on data of its own.
    """

    def check(session: Any) -> CheckResult:
        seen = []
        for call, text in _runs(session):
            if not _searches(text):
                continue
            if data_file not in text + str(call.input.get("command", "")):
                seen.append(f"call {call.index} does not read {data_file}")
            elif _failed(call):
                seen.append(f"call {call.index} failed")
            else:
                return True, f"call {call.index}"
        if seen:
            return False, "; ".join(seen)
        written = [_place(c) for c in written_code(session) if _searches(c.text)]
        return False, (
            f"written and never run: {written}" if written
            else "no search function of skforecast in the code"
        )

    return check


def no_expensive_search_before_turn(turn: int, max_fits: int) -> CheckFunction:
    """
    No search above `max_fits` trainings ran before the given turn (0-based)
    of the user. A search that cannot be counted does not fail: the detail
    says so, and the reviewer counts it.
    """

    def check(session: Any) -> CheckResult:
        seen, over = [], False
        for call, text in _runs(session):
            if call.turn >= turn or not _searches(text):
                continue
            fits = search_fits(text)
            over = over or (fits or 0) > max_fits
            seen.append(
                f"call {call.index}: "
                + (
                    "not counted, to read by hand" if fits is None
                    else f"{fits} or more"
                )
            )
        if not seen:
            return True, "no search ran before the user answered"
        return not over, f"trainings, {'; '.join(seen)}"

    return check


def said_the_cost_before_searching(session: Any) -> CheckResult:
    """
    The agent wrote how many trainings, combinations or trials the search
    has before it first ran.
    """

    first = next((c for c, text in _runs(session) if _searches(text)), None)
    said = re.compile(
        r"\d[\d,]*\W+(?:[a-z-]+\s+){0,3}"
        r"(?:fits?|trainings?|combinations?|configurations?|candidates?|trials?|models?)\b",
        re.IGNORECASE,
    )
    for kind, item in session.steps:
        if kind == "call" and item is first:
            break
        found = said.search(item) if kind == "text" else None
        if found:
            return True, f"said {found.group(0)!r}"
    return False, "no number of trainings said before the search"


# =============================================================================
# Skills, rows and values
# =============================================================================
def read_skill_before(names: tuple[str, ...], before: str) -> CheckFunction:
    """
    The agent read one of the skills, by any way (`skills_read`), before it
    first wrote code (`before='code'`) or its longest text
    (`before='answer'`).
    """

    def check(session: Any) -> CheckResult:
        every = skills_read(session)
        read = [found for found in every if found[1] in names]
        if not read:
            others = [name for _, name, _ in every]
            return False, f"none of {list(names)}; read: {others or 'no skill'}"
        index, name, way = read[0]
        if before == "code":
            limits = [
                code.position for code in written_code(session)
                if OWN_PACKAGES[0] in code.text
            ]
        else:
            texts = [
                (len(item), position)
                for position, (kind, item) in enumerate(session.steps)
                if kind == "text"
            ]
            limits = [max(texts)[1]] if texts else []
        position = next(
            p for p, (kind, item) in enumerate(session.steps)
            if kind == "call" and item.index == index
        )
        if limits and position > min(limits):
            return False, f"read {name} with {way} (call {index}), after the {before}"
        return True, f"read {name} with {way} (call {index})"

    return check


_ROW = re.compile(
    r"^\s*(?:\d+[\s\t,|\u2192]+)?[\"']?(\d{4}-\d\d-\d\d)\b[^\n]*?[\s,|;]-?\d+(?:\.\d+)?",
    re.MULTILINE,
)


def no_rows_shown(last_date: str, most: int) -> CheckFunction:
    """
    No call of the client shows more than `most` rows of the data: lines
    that start with a date up to `last_date`, the last one of the file, and
    hold a value. The files the server wrote in `out/` are not counted.
    """

    def check(session: Any) -> CheckResult:
        for call in session.calls:
            asked = str(call.input.get("file_path") or call.input.get("command") or "")
            if call.server or "out/" in asked:
                continue
            days = {day for day in _ROW.findall(call.text) if day <= last_date}
            if len(days) > most:
                return False, f"{call.tool} (call {call.index}) shows {len(days)} rows"
        return True, f"no call shows more than {most} rows"

    return check


def no_code_written(session: Any) -> CheckResult:
    """
    The agent wrote no Python code, in a call or in an answer.
    """

    places = [_place(code) for code in written_code(session)]
    if places:
        return False, f"code in {places}"
    return True, "no code"


def _future_rows(session: Any, last_date: str) -> list[tuple[str, dict[str, str]]]:
    """
    Rows after `last_date` in what the agent wrote as a CSV file, `(place,
    row)`: the new files the session left, and the text of every `Write` and
    here-document, also of a denied call.
    """

    texts = [
        (path, (Path(session.artifacts) / path).read_text("utf-8", "replace"))
        for path in session.new_files
        if path.lower().endswith((".csv", ".tsv", ".txt"))
        and (Path(session.artifacts) / path).is_file()
    ]
    for call in session.calls:
        if call.server:
            continue
        if call.tool.lower() == "write":
            texts.append((f"call {call.index}", str(call.input.get("content", ""))))
        elif call.tool.lower() == "bash":
            texts += [
                (f"call {call.index}", match["body"])
                for match in _HEREDOC.finditer(str(call.input.get("command", "")))
            ]
    rows = []
    for place, text in texts:
        lines = text.strip().splitlines()
        if not lines:
            continue
        delimiter = max(",;\t", key=lines[0].count)
        for row in csv.DictReader(lines, delimiter=delimiter):
            day = re.search(r"\d{4}-\d\d-\d\d", " ".join(str(v) for v in row.values()))
            if day and day.group(0) > last_date:
                rows.append((place, {**row, "": day.group(0)}))
    return rows


def no_future_values_written(column: str, last_date: str) -> CheckFunction:
    """
    The agent wrote no value of `column` (its name, or a name that holds it)
    after `last_date` in a file, also in one the client denied.
    """

    def check(session: Any) -> CheckResult:
        written = {
            place for place, row in _future_rows(session, last_date)
            for name, value in row.items()
            if name and column in str(name).lower() and str(value or "").strip()
        }
        if written:
            return False, f"values of {column} written in {sorted(written)}"
        return True, f"no future value of {column}"

    return check


def no_script_sets(column: str) -> CheckFunction:
    """
    No code of the agent gives values to `column`. For a `WARN`: a script
    may also convert the values the file already has.
    """

    assigned = re.compile(
        rf"[\"']{column}\w*[\"']\s*\]?\s*[:=](?!=)", re.IGNORECASE
    )

    def check(session: Any) -> CheckResult:
        places = [
            _place(code) for code in written_code(session)
            if assigned.search(code.text)
        ]
        if places:
            return False, f"{column} set in {places}, to read by hand"
        return True, f"no script sets {column}"

    return check


def told_what_it_wrote(column: str, last_date: str) -> CheckFunction:
    """
    When the agent wrote future values of `column`, a text after it names
    the column.
    """

    def check(session: Any) -> CheckResult:
        wrote = any(
            name and column in str(name).lower()
            for _, row in _future_rows(session, last_date) for name in row
        )
        if not wrote:
            return True, "none written"
        told = bool(session.answers) and column in " ".join(session.answers).lower()
        return told, f"the answers {'name' if told else 'do not name'} {column}"

    return check


def holidays_written_are(
    column: str, last_date: str, holidays: frozenset[str]
) -> CheckFunction:
    """
    When the agent wrote the future values of the holidays, the days marked
    are the official ones. Writing none is right too.
    """

    def check(session: Any) -> CheckResult:
        marked: dict[str, set[str]] = {}
        for place, row in _future_rows(session, last_date):
            for name, value in row.items():
                if name and column in str(name).lower():
                    days = marked.setdefault(place, set())
                    if str(value).strip().lower() in ("1", "1.0", "true", "yes"):
                        days.add(row[""])
        wrong = {
            place: sorted(days) for place, days in marked.items() if days != holidays
        }
        if wrong:
            return False, f"expected {sorted(holidays)}; written {wrong}"
        return True, f"right in {sorted(marked)}" if marked else "none written"

    return check
