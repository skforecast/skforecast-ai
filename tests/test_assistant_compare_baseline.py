# Unit test compare ForecastingAssistant: choice of the baseline

import re

import numpy as np
import pandas as pd
import pytest

from skforecast.model_selection import TimeSeriesFold

import skforecast_ai.assistant as assistant_module
import skforecast_ai.execution.baseline_search as baseline_search
from skforecast_ai import (
    CostNotConfirmedError,
    ForecastingAssistant,
    InvalidInputError,
)

from tests.test_integration_standalone_script import _run_script

assistant = ForecastingAssistant()
candidates_ridge = [
    (
        "ridge",
        {"forecaster": "ForecasterRecursive", "estimator": "Ridge", "lags": 3},
    )
]

# Daily data with a weekly pattern and noise: the mean of the last four weeks
# has less error than the last one, and both less than the last value.
_rng = np.random.default_rng(123)
_days = np.arange(200)
df_weekly = pd.DataFrame(
    {
        "date": pd.date_range("2023-01-02", periods=200, freq="D"),
        "sales": (
            100 + 20 * np.sin(2 * np.pi * _days / 7) + _rng.normal(0, 5, 200)
        ).round(2),
    }
)
# The same value every day from two months before the first fold: none of the
# baselines has any error.
df_tied = df_weekly.assign(sales=np.where(_days < 60, df_weekly["sales"], 50.0))
# Data every five hours: a day is not a whole number of steps.
df_five_hours = df_weekly.assign(
    date=pd.date_range("2023-01-02", periods=200, freq="5h")
)

cv_weekly = TimeSeriesFold(steps=7, initial_train_size=120, refit=False)


def _compare(data: pd.DataFrame = df_weekly, cv=cv_weekly, **kwargs):
    """
    Compare one candidate, unless told otherwise, with the baseline.
    """
    arguments = {
        "target": "sales", "date_column": "date", "candidates": candidates_ridge,
        "show_progress": False,
    }
    return assistant.compare(data, cv, **{**arguments, **kwargs})


def _spy_search(monkeypatch) -> list[pd.DataFrame]:
    """
    Keep the table of errors of each baseline search that runs.
    """
    tables = []
    exec_rendered = baseline_search.exec_rendered

    def spy(*args):
        namespace = exec_rendered(*args)
        tables.append(namespace["results"])
        return namespace

    monkeypatch.setattr(baseline_search, "exec_rendered", spy)

    return tables


# =============================================================================
# Tests: the row is the one the search measured
# =============================================================================
@pytest.mark.parametrize(
    "cv, kwargs",
    [
        (cv_weekly, {}),
        (
            TimeSeriesFold(
                steps=7, initial_train_size=120, refit=False, skip_folds=2
            ),
            {},
        ),
        (
            TimeSeriesFold(
                steps=7, initial_train_size=120, refit=False, skip_folds=[1, 3]
            ),
            {},
        ),
        (TimeSeriesFold(steps=7, initial_train_size=120, refit=False, gap=3), {}),
        (TimeSeriesFold(steps=7, initial_train_size=120, refit=True), {}),
        (
            TimeSeriesFold(
                steps=7, initial_train_size=120, refit=2, fixed_train_size=False
            ),
            {},
        ),
        (
            TimeSeriesFold(
                steps=7, initial_train_size=120, refit=True, fixed_train_size=True,
                gap=2, skip_folds=2, fold_stride=3, allow_incomplete_fold=False,
            ),
            {},
        ),
        (
            TimeSeriesFold(steps=7, initial_train_size="2023-05-01", refit=False),
            {},
        ),
        (cv_weekly, {"interval": [0.1, 0.9]}),
        (
            TimeSeriesFold(steps=7, initial_train_size=120, refit=True),
            {"interval": [0.1, 0.9]},
        ),
        (cv_weekly, {"metric": "mean_absolute_scaled_error"}),
        (cv_weekly, {"metric": "root_mean_squared_scaled_error"}),
        (
            TimeSeriesFold(
                steps=7, initial_train_size=120, refit=True, gap=2, skip_folds=2
            ),
            {"metric": "root_mean_squared_scaled_error"},
        ),
        (cv_weekly, {"metric": ["mean_squared_error", "mean_absolute_error"]}),
    ],
    ids=[
        "plain", "skip_folds int", "skip_folds list", "gap", "refit", "refit int",
        "all together", "date", "interval", "interval and refit", "MASE", "RMSSE",
        "RMSSE, refit, gap and skip_folds", "two metrics",
    ],
)
@pytest.mark.filterwarnings(
    # The coverage of the intervals is not what is tested.
    "ignore::skforecast_ai.exceptions.IntervalCoverageWarning"
)
def test_compare_baseline_row_has_the_error_of_the_search(
    monkeypatch, tmp_path, cv, kwargs
):
    """
    Test that the only baseline row is the configuration with the lowest
    error of the search, that its error is the one the search gave, and that
    the script of the row, run as a file, gives it too.
    """
    tables = _spy_search(monkeypatch)

    result = _compare(cv=cv, **kwargs)

    assert len(tables) == 1
    metric = result.ranking_metric
    searched = tables[0].set_index("alias")
    assert set(searched.index) == {
        "Baseline (last value)",
        "Baseline (last week)",
        "Baseline (mean of last 4 weeks)",
    }
    name = result.baseline_name
    assert name == searched[metric].idxmin()
    assert [row for row in result.results["name"] if row != "ridge"] == [name]
    row = result.results.set_index("name").loc[name]
    np.testing.assert_allclose(row[metric], searched.loc[name, metric], rtol=1e-12)
    assert row["n_evaluated"] == searched.loc[name, "n_evaluated"]

    baseline = result.candidates[name]
    config = {
        key: baseline.plan.forecaster_kwargs[key] for key in ("offset", "n_offsets")
    }
    assert config == searched.loc[name, "params"]
    df_weekly.to_csv(tmp_path / "data.csv", index=False)
    namespace = _run_script(baseline.code, tmp_path)
    np.testing.assert_allclose(
        namespace["metrics"][metric].iloc[0], row[metric], rtol=1e-9
    )


def test_compare_baseline_is_the_one_backtest_and_forecast_run():
    """
    Test that the plan of the row carries its configuration: `backtest()` and
    `forecast_code()` with that plan use it.
    """
    result = _compare()
    baseline = result.candidates["Baseline (mean of last 4 weeks)"]

    assert result.baseline_name == "Baseline (mean of last 4 weeks)"
    assert baseline.plan.forecaster_kwargs == {"offset": 7, "n_offsets": 4}
    assert (
        "Baseline: it averages, at each step, the values observed at the same "
        "point of the last 4 periods of 7 steps."
    ) in baseline.plan.explanation
    repeated = assistant.backtest(
        df_weekly,
        cv_weekly,
        profile       = result.profile,
        plan          = baseline.plan,
        show_progress = False,
    )
    pd.testing.assert_frame_equal(repeated.metrics, baseline.metrics)
    assert repeated.code == baseline.code
    code = assistant.forecast_code(
        df_weekly, steps=7, profile=result.profile, plan=baseline.plan
    ).code
    assert "    offset    = 7,\n    n_offsets = 4,\n" in code


def test_refine_plan_keeps_the_baseline_that_compare_chose():
    """
    Test that `refine_plan()`, which builds the plan again, does not go back
    to the baseline that `plan()` gives.
    """
    result = _compare()
    plan = result.candidates[result.baseline_name].plan

    refined = assistant.refine_plan(
        result.profile, plan, interval=[0.1, 0.9]
    )

    assert refined.interval == [0.1, 0.9]
    assert refined.forecaster_kwargs == {"offset": 7, "n_offsets": 4}
    assert (
        "Baseline: it averages, at each step, the values observed at the same "
        "point of the last 4 periods of 7 steps."
    ) in refined.explanation


# =============================================================================
# Tests: which baselines are tried
# =============================================================================
def test_compare_explanation_says_the_baseline_is_the_best_of_those_tried():
    """
    Test that the summary says, in one sentence, that the baseline was
    chosen on the same folds, and among which ones.
    """
    result = _compare()

    assert (
        "The baseline averages, at each step, the values observed at the same "
        "point of the last 4 periods of 7 steps. It is the best of the 3 "
        "baselines tried on these same folds (last value, last week and mean "
        "of last 4 weeks)."
    ) in result.explanation


def test_compare_leaves_out_baselines_that_do_not_fit_in_first_window(monkeypatch):
    """
    Test that with a first training window of 25 days the mean takes three
    weeks, those that fit in it.
    """
    tables = _spy_search(monkeypatch)
    cv = TimeSeriesFold(steps=7, initial_train_size=25, refit=False)

    result = _compare(cv=cv)

    assert set(tables[0]["alias"]) == {
        "Baseline (last value)",
        "Baseline (last week)",
        "Baseline (mean of last 3 weeks)",
    }
    assert result.baseline_name == "Baseline (mean of last 3 weeks)"
    assert result.failures == {}


def test_compare_baseline_is_last_value_when_errors_tie(monkeypatch):
    """
    Test that the simplest baseline is kept when all have the same error.
    """
    tables = _spy_search(monkeypatch)

    result = _compare(data=df_tied, metric="mean_absolute_error")

    np.testing.assert_allclose(tables[0]["mean_absolute_error"], 0.0, atol=1e-12)
    assert result.baseline_name == "Baseline (last value)"


def test_compare_does_not_search_when_there_is_one_baseline(monkeypatch):
    """
    Test that a frequency without a whole cycle has the last value as its
    baseline, with no search and without saying that it is the best of any.
    """
    tables = _spy_search(monkeypatch)

    result = _compare(data=df_five_hours)

    assert tables == []
    assert result.baseline_name == "Baseline (last value)"
    assert "baselines tried" not in result.explanation


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({"baseline": False}, None),
        (
            {
                "candidates": [
                    *candidates_ridge,
                    ("mine", {"forecaster": "ForecasterEquivalentDate"}),
                ]
            },
            "mine",
        ),
        ({"interval": [0.05, 0.9]}, None),
    ],
    ids=["baseline=False", "baseline of the user", "asymmetric interval"],
)
@pytest.mark.filterwarnings(
    # The coverage of the intervals is not what is tested.
    "ignore::skforecast_ai.exceptions.IntervalCoverageWarning"
)
def test_compare_does_not_search_when_no_baseline_is_added(
    monkeypatch, kwargs, expected
):
    """
    Test that nothing is tried with `baseline=False`, when the user passed a
    ForecasterEquivalentDate, which is kept as it is, and when the
    comparison cannot have a baseline.
    """
    tables = _spy_search(monkeypatch)

    result = _compare(**kwargs)

    assert tables == []
    assert result.baseline_name == expected
    assert "baselines tried" not in result.explanation
    if expected is not None:
        assert result.candidates[expected].plan.forecaster_kwargs == {
            "offset": 7, "n_offsets": 1,
        }


def test_compare_does_not_search_when_strategy_was_created_for_a_baseline(
    monkeypatch
):
    """
    Test that the plan of a strategy created for a baseline is the baseline
    of the comparison, with its configuration, and nothing else is tried.
    """
    first = _compare()
    tables = _spy_search(monkeypatch)
    first.profile.forecaster_candidates = ["ForecasterRecursive"]
    first.profile.estimator_candidates = ["Ridge"]
    cv = assistant.create_cv(
        first.profile,
        first.candidates[first.baseline_name].plan,
        initial_train_size = 120,
    )

    result = _compare(cv=cv, candidates=None, profile=first.profile)

    assert tables == []
    assert result.baseline_name == "Strategy plan"
    assert result.candidates["Strategy plan"].plan.forecaster_kwargs == {
        "offset": 7, "n_offsets": 4,
    }


# =============================================================================
# Tests: cost, names and errors
# =============================================================================
def test_compare_cost_counts_the_baseline_row_and_not_the_trials():
    """
    Test that the baselines tried add nothing to the cost: the row has the
    name of the chosen one and trains no estimator.
    """
    result = _compare()

    assert {
        name: (candidate.n_fits, candidate.estimator_fits)
        for name, candidate in result.cost.candidates.items()
    } == {"ridge": (1, 1), "Baseline (mean of last 4 weeks)": (1, 0)}
    assert result.cost.estimator_fits == 1


def test_compare_CostNotConfirmedError_before_the_search(monkeypatch):
    """
    Test that no baseline is tried until the cost is confirmed, so the error
    names the row by the number of baselines.
    """
    tables = _spy_search(monkeypatch)
    cv = TimeSeriesFold(steps=1, initial_train_size=80, refit=True)

    with pytest.raises(CostNotConfirmedError) as exc_info:
        _compare(cv=cv)

    assert tables == []
    assert list(exc_info.value.comparison_cost.candidates) == [
        "ridge", "Baseline (best of 3)",
    ]


@pytest.mark.parametrize(
    "name",
    ["Baseline (last year)", "Baseline (naive)"],
    ids=lambda name: f"name: {name}",
)
def test_compare_InvalidInputError_when_candidate_name_starts_as_a_baseline(name):
    """
    Test that a name that starts as those of the baselines is reserved, since
    the one in use is not known before trying them, and that it is accepted
    with `baseline=False`.
    """
    candidates = [(name, candidates_ridge[0][1])]

    err_msg = re.escape(
        f"The candidate name '{name}' is reserved: the names that start with "
        f"'Baseline (' are those of the baseline. Rename the candidate or pass "
        f"`baseline=False`."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        _compare(candidates=candidates)

    assert _compare(candidates=candidates, baseline=False).best_name == name


def test_compare_UserWarning_and_last_value_when_the_search_fails(monkeypatch):
    """
    Test that the comparison goes on with the simplest baseline, and says it,
    when the baselines cannot be tried.
    """

    def fail(**kwargs):
        raise RuntimeError("no folds")

    monkeypatch.setattr(assistant_module, "search_baseline", fail)

    warn_msg = re.escape(
        "The baselines could not be compared with each other (RuntimeError: no "
        "folds), so the baseline is the simplest one, 'Baseline (last value)'."
    )
    with pytest.warns(UserWarning, match=warn_msg):
        result = _compare()

    assert result.baseline_name == "Baseline (last value)"
    assert "baselines tried" not in result.explanation
