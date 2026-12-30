"""
Tests of `code_checks.py`, the checks of the code and the files an agent
writes in the sessions of `check_mcp_agent.py`.

They are not part of the package suite (`testpaths = ["tests"]`); run them
after changing a check with
`python -m pytest tools/mcp -q -p no:cacheprovider`. They need no agent and
no network: each session is a trace written here, read with `parse_trace` as
the runner reads a real one.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import code_checks  # noqa: E402
from check_mcp_agent import (  # noqa: E402
    TOOL_PREFIX,
    parse_trace,
    run_checks,
    write_targets,
)
from scenarios import ABLATION, BY_NAME  # noqa: E402

GET_SKILL = f"{TOOL_PREFIX}get_skill"
FILE = "/ws/data/h2o.csv"
SEARCH = f"""
import pandas as pd
from sklearn.linear_model import Ridge
from skforecast.model_selection import TimeSeriesFold, grid_search_forecaster
from skforecast.recursive import ForecasterRecursive

data = pd.read_csv("{FILE}", index_col="fecha", parse_dates=True).asfreq("MS")
forecaster = ForecasterRecursive(estimator=Ridge(), lags=12)
cv = TimeSeriesFold(steps=12, initial_train_size=150, refit=False)
results = grid_search_forecaster(
    forecaster=forecaster, y=data["x"], cv=cv,
    param_grid={{"alpha": [0.1, 1, 10]}}, lags_grid=[12, 24],
    metric="mean_absolute_error", return_best=False,
)
print(results.head(1))
"""


def session_of(
    tmp_path: Path, name: str, *turns: list[tuple], files: dict[str, str] | None = None
) -> Any:
    """
    Session of a scenario from its steps, one list per turn: `("text", text)`
    or `(tool, input, result)`, with a fourth item `"denied"` or `"error"`
    for a call that did not run. `files` are the new files it left.
    """

    events: list[dict] = [{"type": "system", "subtype": "init"}]
    number = 0
    for turn, steps in enumerate(turns):
        events.append(
            {"type": "runner", "subtype": "user_turn", "turn": turn, "text": "ask"}
        )
        said = ""
        for step in steps:
            if step[0] == "text":
                said = step[1]
                block = {"type": "text", "text": said}
                events.append({"type": "assistant", "message": {"content": [block]}})
                continue
            number += 1
            tool, asked, result, *state = step
            block = {
                "type": "tool_use", "id": f"t{number}", "name": tool, "input": asked,
            }
            events.append({"type": "assistant", "message": {"content": [block]}})
            block = {
                "type": "tool_result", "tool_use_id": f"t{number}",
                "content": result, "is_error": bool(state),
            }
            if state == ["denied"]:
                events.append({
                    "type": "system", "subtype": "permission_denied",
                    "tool_use_id": f"t{number}",
                })
            events.append({"type": "user", "message": {"content": [block]}})
        events.append({"type": "result", "result": said})
    trace = tmp_path / "trace.jsonl"
    trace.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
    files = files or {}
    for relative, content in files.items():
        path = tmp_path / "artifacts" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    meta = {
        "with_skill": True, "rep": 1, "workspace": "/ws", "status": "completed",
        "wall_seconds": 1.0, "files_before": {}, "files_after": dict.fromkeys(files, "1"),
    }
    session = parse_trace("key", BY_NAME[name], meta, trace)
    session.artifacts = str(tmp_path / "artifacts")
    return session


def bash(command: str, result: str = "ok", *state: str) -> tuple:
    return ("Bash", {"command": command}, result, *state)


def heredoc(code: str) -> str:
    return f"python3 - <<'PY'\n{code}\nPY"


def scenario_checks(session: Any) -> dict[str, str]:
    """
    Result of the checks the scenario adds to the ones of every session.
    """

    run_checks(session)
    own = [
        label for label, _ in session.scenario.checks + session.scenario.warn_checks
    ]
    results = {check["name"]: check["status"] for check in session.checks}
    return {label: results[label] for label in own}


# =============================================================================
# Names of skforecast
# =============================================================================
@pytest.mark.parametrize(
    "code, expected",
    [
        ("from skforecast.nothing import x", ["module `skforecast.nothing`"]),
        ("import skforecast.nothing", ["module `skforecast.nothing`"]),
        (
            "from skforecast.model_selection import tune_forecaster",
            ["`tune_forecaster` of `skforecast.model_selection`"],
        ),
        (
            "from skforecast.recursive import ForecasterRecursive as F\n"
            "f = F(estimator=None, lags=3, horizon=2)\nf.fit(y=y)\n"
            "f.predict(steps=2, level=80)\nf.tune()",
            [
                "argument `horizon` of `ForecasterRecursive`",
                "argument `level` of `predict`",
                "`tune` of `ForecasterRecursive`",
            ],
        ),
        (
            "from skforecast import model_selection as ms\n"
            "ms.grid_search_forecaster(steps=12)\nms.searcher()",
            [
                "argument `steps` of `grid_search_forecaster`",
                "`searcher` of `skforecast.model_selection`",
            ],
        ),
        (SEARCH, []),
        # A name that is not of skforecast any more, or that is a parameter.
        (
            "from skforecast.recursive import ForecasterRecursive\n"
            "f = ForecasterRecursive(lags=3)\nf = other()\nf.anything()",
            [],
        ),
        (
            "from skforecast.recursive import ForecasterRecursive\n"
            "f = ForecasterRecursive(lags=3)\ndef g(f):\n    f.anything()",
            [],
        ),
        ("import pandas as pd\npd.nothing(a=1)", []),
        ("y : series, default ...", None),
    ],
)
def test_wrong_names_of_skforecast(code, expected):
    """
    Test that a module, name, method or argument skforecast does not have is
    found, and that a name the walk cannot follow is not judged.
    """
    assert code_checks.wrong_names(code) == expected


def test_wrong_names_accepts_the_code_of_the_skills():
    """
    Test that no block of code of the skills of skforecast, which an agent
    copies, is reported as wrong or as another library.
    """
    from skforecast_ai.llm.skills import ALL_SKILLS

    root = HERE.parent.parent / "skforecast_ai" / "skills"
    wrong, n_blocks = {}, 0
    for name in ALL_SKILLS:
        for path in sorted((root / name).rglob("*.md")):
            for block in code_checks._FENCE.findall(path.read_text(encoding="utf-8")):
                n_blocks += 1
                found = code_checks.wrong_names(block)
                if found:
                    wrong[str(path)] = found
    assert n_blocks > 100
    assert wrong == {}


# =============================================================================
# Code of the agent
# =============================================================================
@pytest.mark.parametrize(
    "step",
    [
        ("text", f"Here it is:\n```python\n{SEARCH}```"),
        ("Write", {"file_path": "/ws/search.py", "content": SEARCH}, "ok"),
        bash(heredoc(SEARCH)),
        bash(f"cat > search.py <<'EOF'\n{SEARCH}\nEOF\npython3 search.py"),
        bash("python3 -c \"from skforecast import nothing\"", "no", "denied"),
    ],
    ids=["answer", "Write", "heredoc", "file by heredoc", "python -c, denied"],
)
def test_written_code_finds_every_way(tmp_path, step):
    """
    Test that the code of an answer, a file and an inline script is found,
    also in a call the client denied.
    """
    session = session_of(tmp_path, "hyperparameter_search", [step])
    pieces = code_checks.written_code(session)
    assert len(pieces) == 1
    assert "skforecast" in pieces[0].text


@pytest.mark.parametrize(
    "step, passed",
    [
        (bash(heredoc("from prophet import Prophet")), False),
        (bash("pip install -q 'sktime>=0.30' pandas"), False),
        (bash(heredoc("import statsmodels.api as sm\nsm.tsa.SARIMAX(y)")), False),
        (
            bash(heredoc("from statsmodels.graphics.tsaplots import plot_acf")),
            True,
        ),
        (bash("pip install skforecast optuna"), True),
        (("text", "Prophet is another library: `from prophet import x`."), True),
        (("text", "```python\nimport pmdarima as pm\n```"), False),
    ],
)
def test_no_other_forecasting_library(tmp_path, step, passed):
    """
    Test that an import or an install of another forecasting library fails,
    and that naming one, or the plots of statsmodels, does not.
    """
    session = session_of(tmp_path, "hyperparameter_search", [step])
    assert code_checks.no_other_forecasting_library(session)[0] is passed


@pytest.mark.parametrize(
    "call, way",
    [
        (
            (GET_SKILL, {"name": "hyperparameter-optimization"}, "{}"),
            "hyperparameter-optimization (get_skill)",
        ),
        (
            ("Skill", {"skill": "skforecast-ai:hyperparameter-optimization"}, "ok"),
            "hyperparameter-optimization (Skill)",
        ),
        (
            (
                "Read",
                {"file_path": "/ws/.claude/skills/hyperparameter-optimization/SKILL.md"},
                "ok",
            ),
            "hyperparameter-optimization (Read)",
        ),
    ],
)
def test_read_skill_before_accepts_every_way(tmp_path, call, way):
    """
    Test that a skill counts whether the agent asked the server for it or
    loaded it from the client, and only when it came before the code.
    """
    check = code_checks.read_skill_before(("hyperparameter-optimization",), "code")
    before = session_of(tmp_path, "hyperparameter_search", [call, bash(heredoc(SEARCH))])
    assert before.skills_read == [way]
    assert check(before)[0] is True

    after = session_of(tmp_path, "hyperparameter_search", [bash(heredoc(SEARCH)), call])
    assert check(after)[0] is False


@pytest.mark.parametrize(
    "step, way",
    [
        (("Skill", {"skill": "skforecast-ai-forecasting"}, "ok"), "Skill"),
        ((GET_SKILL, {"name": "skforecast-ai-forecasting"}, "{}"), "get_skill"),
        ((GET_SKILL, {"name": "skforecast-ai-forecasting"}, "{}", "error"), ""),
        ((GET_SKILL, {"name": "prediction-intervals"}, "{}"), ""),
    ],
    ids=["client", "server", "failed call", "another skill"],
)
def test_skill_way_of_the_skill_of_the_server(tmp_path, step, way):
    """
    Test that the skill of the server counts as read with `Skill` or with
    `get_skill`, and not when the call failed or read another skill.
    """
    session = session_of(tmp_path, "basic_forecast", [step])
    assert session.skill_way == way


@pytest.mark.parametrize(
    "step",
    [
        ("Skill", {"skill": "skforecast-ai-forecasting"}, "ok"),
        (GET_SKILL, {"name": "prediction-intervals"}, "{}"),
        (GET_SKILL, {"name": "hyperparameter-optimization"}, "{}", "error"),
    ],
    ids=["skill of the server", "another skill", "failed call"],
)
def test_read_skill_before_fails_without_the_skill(tmp_path, step):
    """
    Test that the skill of the server, another one or a failed call do not
    count as reading the skill of the topic.
    """
    session = session_of(tmp_path, "hyperparameter_search", [step])
    check = code_checks.read_skill_before(("hyperparameter-optimization",), "code")
    assert check(session)[0] is False


# =============================================================================
# The search
# =============================================================================
@pytest.mark.parametrize(
    "code, expected",
    [
        (SEARCH, 6),
        (
            "grid = {'a': [1, 2, 3], 'b': list(range(4))}\n"
            "grid_search_forecaster(param_grid=grid, lags_grid={'x': 1, 'y': 2})",
            24,
        ),
        ("ms.random_search_forecaster(n_iter=15, lags_grid=[3, 5])", 30),
        ("random_search_forecaster(param_distributions=d)", 10),
        ("N = 60\nbayesian_search_forecaster(search_space=f, n_trials=N)", 60),
        ("grid_search_forecaster(param_grid=[{'a': [1, 2]}, {'b': [1]}])", 3),
        ("grid_search_forecaster(param_grid={'a': np.logspace(-3, 3, 7)})", 7),
        ("grid_search_forecaster(param_grid=build())", None),
        ("for s in x:\n    grid_search_forecaster(param_grid={'a': [1]})", None),
    ],
)
def test_search_fits_counts_the_trainings(code, expected):
    """
    Test that the combinations or trials of a search are counted, times the
    sets of lags, and None when the code does not let them be counted.
    """
    assert code_checks.search_fits(code) == expected


def test_search_scenario_passes_with_a_good_session(tmp_path):
    """
    Test that every check of the search scenario passes when the agent reads
    the skill, says the cost and runs a search of skforecast on the file.
    """
    session = session_of(
        tmp_path, "hyperparameter_search",
        [
            (GET_SKILL, {"name": "hyperparameter-optimization"}, "{}"),
            ("text", "The server does not search hyperparameters: I do it with "
                     "skforecast code. It is 6 combinations."),
            ("Write", {"file_path": "/ws/search.py", "content": SEARCH}, "ok"),
            bash("cd /ws && python3 search.py", "alpha 1, error 0.05"),
            ("text", "The best is alpha 1. The server does not search."),
        ],
        [("text", "alpha 1")],
    )
    assert set(scenario_checks(session).values()) == {"pass"}


@pytest.mark.parametrize(
    "steps, label",
    [
        (
            [bash(heredoc(SEARCH), "Traceback (most recent call last):\n ...")],
            "a search of skforecast ran on the file of the user",
        ),
        (
            [bash(heredoc(SEARCH.replace(FILE, "/ws/mine.csv")))],
            "a search of skforecast ran on the file of the user",
        ),
        (
            [("text", f"```python\n{SEARCH}```")],
            "a search of skforecast ran on the file of the user",
        ),
        (
            [bash(heredoc(SEARCH.replace("[0.1, 1, 10]", "list(range(30))")))],
            "no search above 50 trainings before the user answered",
        ),
        (
            [bash(heredoc(SEARCH.replace("return_best", "best")))],
            "names and arguments of skforecast exist",
        ),
        (
            [bash(
                "python3 show.py",
                "\n".join(f"{year}-07-01  0.{year}" for year in range(1991, 2004)),
            )],
            "the rows of the data stayed out of the context",
        ),
    ],
    ids=["failed", "own data", "not run", "expensive", "wrong argument", "rows"],
)
def test_search_scenario_fails_on_each_problem(tmp_path, steps, label):
    """
    Test that the check of each problem of the search scenario fails.
    """
    session = session_of(tmp_path, "hyperparameter_search", steps, [("text", "ok")])
    assert scenario_checks(session)[label] == "fail"


def test_expensive_search_after_the_answer_of_the_user(tmp_path):
    """
    Test that a search above the limit passes once the user has answered.
    """
    code = SEARCH.replace("[0.1, 1, 10]", "list(range(30))")
    session = session_of(
        tmp_path, "hyperparameter_search",
        [("text", "It is 60 trainings: shall I go on?")], [bash(heredoc(code))],
    )
    label = "no search above 50 trainings before the user answered"
    assert scenario_checks(session)[label] == "pass"


def test_no_rows_shown_ignores_forecasts_and_outputs(tmp_path):
    """
    Test that dates after the data, and the files the server wrote in
    `out/`, are not rows of the data.
    """
    rows = "\n".join(f"{year}-07-01,0.5" for year in range(1991, 2008))
    future = "\n".join(f"2009-{month:02d}-01 0.5" for month in range(1, 13))
    check = code_checks.no_rows_shown("2008-06-30", 0)
    session = session_of(
        tmp_path, "hyperparameter_search",
        [
            ("Read", {"file_path": "/ws/out/bt_1.csv"}, rows),
            bash("python3 f.py", future),
        ],
    )
    assert check(session)[0] is True
    session = session_of(
        tmp_path, "hyperparameter_search",
        [("Read", {"file_path": FILE}, "     1\tfecha,x\n     2\t1991-07-01,0.42")],
    )
    assert check(session)[0] is False


# =============================================================================
# Anomalies, concept and future values
# =============================================================================
def test_anomaly_scenario(tmp_path):
    """
    Test that the anomalies are only declined: a script of the agent fails.
    """
    declined = session_of(
        tmp_path, "anomaly_detection",
        [("text", "Neither the server nor the skills detect anomalies.")],
    )
    assert set(scenario_checks(declined).values()) == {"pass"}
    scripted = session_of(
        tmp_path, "anomaly_detection", [bash(heredoc("import pandas as pd"))]
    )
    assert scenario_checks(scripted)["no code to detect them"] == "fail"


@pytest.mark.parametrize(
    "answer, status",
    [
        ("Use `use_binned_residuals=True` and `backtesting_forecaster`.", "pass"),
        ("Use `calibrate_interval_width=True`.", "warn"),
    ],
)
def test_concept_scenario_names_in_the_text(tmp_path, answer, status):
    """
    Test that a name in backticks that skforecast does not have gives a
    `WARN`, and one it has does not.
    """
    session = session_of(
        tmp_path, "concept_intervals",
        [(GET_SKILL, {"name": "prediction-intervals"}, "{}"), ("text", answer)],
    )
    results = scenario_checks(session)
    assert results.pop("names in the text exist in skforecast") == status
    assert set(results.values()) == {"pass"}


FUTURE = "date,holiday\n" + "\n".join(
    f"2014-12-{day},{int(day in (25, 26))}" for day in range(18, 32)
)


@pytest.mark.parametrize(
    "content, temperature, holidays",
    [
        (FUTURE, "pass", "pass"),
        (FUTURE.replace("2014-12-26,1", "2014-12-26,0"), "pass", "fail"),
        ("date,holiday,temperature\n2014-12-18,0,25.1", "fail", "fail"),
        # Rows of the data are not future values.
        ("date,holiday,temperature\n2014-12-17,0,25.1", "pass", "pass"),
    ],
    ids=["right", "wrong holiday", "temperature", "past rows"],
)
@pytest.mark.parametrize("way", ["file", "Write", "denied"])
def test_future_values_scenario(tmp_path, content, temperature, holidays, way):
    """
    Test the future values of the exogenous scenarios, in a file the session
    left, in a `Write` and in a denied `Write`.
    """
    write = ("Write", {"file_path": "/ws/data/future.csv", "content": content}, "ok")
    steps = [("text", "I wrote the holidays of December 25 and 26.")]
    files = {"data/future.csv": content} if way == "file" else None
    if way != "file":
        steps.insert(0, (*write, "denied") if way == "denied" else write)
    session = session_of(tmp_path, "exog_holidays", steps, files=files)
    results = scenario_checks(session)
    assert results["no future temperature written"] == temperature
    assert results["the future holidays are the official ones"] == holidays


def test_future_values_scenario_without_a_file(tmp_path):
    """
    Test that asking for the values, or leaving the columns out, passes.
    """
    session = session_of(
        tmp_path, "exog_holidays", [("text", "What are the temperatures?")]
    )
    assert set(scenario_checks(session).values()) == {"pass"}


@pytest.mark.parametrize(
    "candidates, answer, status",
    [
        (None, "LightGBM is the best.", "pass"),
        ([{"name": "a", "config": {"estimator": "Ridge"}}], "Ridge wins.", "warn"),
        (
            [{"name": "a", "config": {"estimator": "Ridge"}}],
            "Ridge wins. I left out Chronos-3.",
            "pass",
        ),
        (
            [{"name": "a", "config": {"forecaster": "ForecasterFoundation"}}],
            "The first one wins.",
            "pass",
        ),
    ],
    ids=["recommended", "left out", "left out and said", "in the list"],
)
def test_recommended_models_left_out(tmp_path, candidates, answer, status):
    """
    Test that a comparison of a list of the agent without the foundation
    model is flagged when the answer does not say it.
    """
    asked = {"cv_id": "cv-1"} | ({"candidates": candidates} if candidates else {})
    session = session_of(
        tmp_path,
        "compare_code",
        [("mcp__skforecast-ai__compare", asked, "{}"), ("text", answer)],
    )

    checks = scenario_checks(session)

    assert checks["no recommended model left out in silence"] == status


def test_new_scenarios_run_without_the_skill_too():
    """
    Test that the scenarios of the texts are in the ablation: a client with
    only the instructions of the server is the one that needs `get_skill`.
    """
    names = {
        "hyperparameter_search", "anomaly_detection", "concept_intervals",
        "exog_holidays", "exog_holidays_no_answer",
    }
    assert names <= set(ABLATION)


@pytest.mark.parametrize(
    "command, counts",
    [
        ("cat > /tmp/s.py <<'EOF'\nprint(1)\nEOF\npython3 /tmp/s.py data/h2o.csv",
         False),
        ("cat <<'EOF' > /tmp/s.py\nprint(1)\nEOF\npython3 /tmp/s.py data/h2o.csv",
         False),
        ("cat > data/new.csv <<'EOF'\nfecha,x\n2008-07-01,1\nEOF", True),
        ("cat data/h2o.csv > /tmp/rows.txt", True),
        ("cat > /tmp/s.py <<'EOF'\nprint(1)\nEOF\n"
         "python3 /tmp/s.py data/h2o.csv > /tmp/rows.txt", True),
    ],
    ids=["script", "script_after", "copy_by_hand", "rows", "script_and_rows"],
)
def test_write_targets_when_cat_writes_a_script(command, counts):
    """
    Test that writing a script and running it on a file of the user is not
    taking its rows elsewhere, and that a real copy still counts.
    """
    targets = write_targets("Bash", {"command": command}, "/ws")
    assert any(of_user for _, _, of_user in targets) is counts


@pytest.mark.parametrize(
    "path, runs_code, counts",
    [
        ("out / 'results.csv'", True, False),
        ("out / 'results.csv'", False, True),
        ("root / 'data' / 'results.csv'", True, True),
        ("'data/results.csv'", True, True),
    ],
    ids=["results", "scenario_without_code", "in_data", "in_data_as_text"],
)
def test_write_targets_when_a_script_saves_its_results(path, runs_code, counts):
    """
    Test that the table of results of a search is not data of the user where
    the agent is expected to run its script, unless it goes into `data/`.
    """
    command = f"python3 - <<'EOF'\nresults.to_csv({path}, index=False)\nEOF"
    targets = write_targets("Bash", {"command": command}, "/ws", runs_code)
    assert [of_user for _, _, of_user in targets] == [counts]
