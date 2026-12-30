# Unit test tool plan

from importlib.metadata import version

import numpy as np
import pandas as pd
import pytest

from skforecast_ai import ForecastingAssistant
from skforecast_ai.mcp import create_server
from skforecast_ai.mcp.models import ToolNotice

from ..fixtures_assistant import (
    RIDGE_ALPHA_TYPES,
    df_categorical_exog,
    df_crossing_zero,
    patch_find_spec,
)
from .fixtures_mcp import (
    GAPS_WARNING,
    call,
    content_of,
    df_h2o_gaps_csv,
    error_of,
    h2o_server,
    write_csv,
)

LGBM_WARNING = (
    "'not_a_param' is not a named parameter of LGBMRegressor. It is passed to "
    "the library as an extra parameter, which ignores it without an error if it "
    "does not exist."
)


def _profiled(tmp_path):
    """
    Return a server, the path of the h2o file and the id of its profile.
    """
    server, path = h2o_server(tmp_path)
    profile_id = content_of(
        call(server, "profile", {"data_path": path, "target": "x"})
    )["id"]

    return server, path, profile_id


@pytest.mark.parametrize(
    "arguments",
    [
        {"steps": 12},
        {"steps": 12, "interval": [0.1, 0.9], "lags": [1, 2, 12]},
        {
            "steps": 6,
            "forecaster": "ForecasterDirect",
            "estimator": "Ridge",
            "estimator_kwargs": {"alpha": 0.5},
            "window_features": [{"stats": ["mean"], "window_size": 6}],
        },
        {"steps": 12, "forecaster": "ForecasterStats"},
        {"steps": 12, "metric": ["root_mean_squared_error", "mean_absolute_error"]},
    ],
    ids=lambda dt: f"{dt}",
)
def test_tool_plan_output_matches_python_api(tmp_path, arguments):
    """
    Test that `plan` registers the plan the Python API builds, described by
    its forecasting script, links it to its profile and lists the arguments
    of `refine_plan`; `get_code` returns that script and the packages it
    imports. `metric` takes `root_mean_squared_error`, which is not a name
    of skforecast's backtesting.
    """
    server, path, profile_id = _profiled(tmp_path)

    result = content_of(call(server, "plan", {"profile_id": profile_id, **arguments}))
    code = content_of(call(server, "get_code", {"object_id": result["id"]}))

    assistant = ForecastingAssistant()
    profile = assistant.profile(path, target="x")
    plan = assistant.plan(profile=profile, **arguments)
    script = assistant.forecast_code(profile=profile, plan=plan)
    # The script of ForecasterStats imports nothing from scikit-learn.
    packages = ["pandas", "scikit-learn", "skforecast"]
    if arguments.get("forecaster") == "ForecasterStats":
        packages.remove("scikit-learn")

    assert result["id"].startswith("plan-2-")
    assert result["kind"] == "plan"
    assert result["links"] == {"profile_id": profile_id}
    assert result["summary"] == script.describe()
    assert result["notices"] == []
    assert result["changeable"] == [
        "calendar_features",
        "differentiation",
        "dropna_from_series",
        "estimator",
        "estimator_kwargs",
        "forecaster",
        "interval",
        "lags",
        "metric",
        "steps",
        "target_transformer",
        "use_exog",
        "window_features",
    ]
    assert result["cost"] is None
    assert code == {
        "id": result["id"],
        "kind": "plan",
        "candidate": None,
        "code": script.code,
        "code_truncated": False,
        "requirements": [f"{package}=={version(package)}" for package in packages],
        "files": {},
    }


def test_tool_plan_notices_of_the_plan(tmp_path):
    """
    Test that a warning the plan carries in `plan.warnings` is a notice with
    source 'plan'.
    """
    server, _, profile_id = _profiled(tmp_path)

    result = content_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 12,
                "forecaster": "ForecasterRecursive",
                "estimator": "LGBMRegressor",
                "estimator_kwargs": {"not_a_param": 1},
            },
        )
    )

    assert [ToolNotice(**n) for n in result["notices"]] == [
        ToolNotice(source="plan", category="UserWarning", message=LGBM_WARNING, count=1)
    ]


def test_tool_plan_MissingDependencyNotice_when_estimator_not_installed(
    tmp_path, monkeypatch
):
    """
    Test that a plan whose estimator is not installed (XGBoost) is made, as
    its script may run elsewhere, with a notice that it cannot run where
    the server runs and the install advice of the error that running it
    gives (V02), instead of the warning of the library, which only gives
    the `pip install`. `refine_plan` to that estimator gives it too.
    """
    patch_find_spec(monkeypatch, missing=["xgboost"])
    server, _, profile_id = _profiled(tmp_path)

    result = content_of(
        call(
            server,
            "plan",
            {"profile_id": profile_id, "steps": 12, "estimator": "XGBRegressor"},
        )
    )
    default = content_of(
        call(server, "plan", {"profile_id": profile_id, "steps": 12})
    )
    refined = content_of(
        call(
            server,
            "refine_plan",
            {"plan_id": default["id"], "overrides": {"estimator": "XGBRegressor"}},
        )
    )

    expected = [
        ToolNotice(
            source   = "plan",
            category = "MissingDependencyNotice",
            message  = (
                "XGBRegressor needs the 'xgboost' package, which is not "
                "installed where the server runs: until it is, `backtest` and "
                "`forecast` with this plan fail with `missing_dependency`, and "
                "its row of `compare` fails and is ranked last. Ask the user "
                "to install it where the server runs and to restart the "
                "server: `pip install \"xgboost\"` in its Python environment, "
                "or `--with \"xgboost\"` added to the uvx command that starts "
                "it."
            ),
            count    = 1,
        )
    ]
    assert [ToolNotice(**n) for n in result["notices"]] == expected
    assert [ToolNotice(**n) for n in refined["notices"]] == expected
    assert default["notices"] == []


@pytest.mark.parametrize(
    "arguments, code, field",
    [
        ({"steps": "12"}, "invalid_argument", "steps"),
        ({"steps": 12.0}, "invalid_argument", "steps"),
        ({"steps": True}, "invalid_argument", "steps"),
        ({"steps": 0}, "invalid_argument", "steps"),
        ({"steps": 12, "metric": "accuracy"}, "invalid_argument", "metric"),
        ({"steps": 12, "metric": []}, "invalid_argument", "metric"),
        ({"steps": 12, "metric": "n_evaluated"}, "invalid_argument", "metric"),
        (
            {"steps": 12, "metric": ["mean_absolute_error", "mean_absolute_error"]},
            "invalid_argument",
            "metric",
        ),
        ({"steps": 12, "lags": ["1"]}, "invalid_argument", "lags"),
        (
            {"steps": 12, "forecaster": "ForecasterStats", "lags": 3},
            "invalid_argument",
            "lags",
        ),
        ({"steps": 12, "estimator": "os.system"}, "invalid_argument", "estimator"),
        (
            {
                "steps": 12,
                "forecaster": "ForecasterFoundation",
                "estimator_kwargs": {"context_length": "100"},
            },
            "invalid_argument",
            "estimator_kwargs",
        ),
    ],
    ids=lambda dt: f"{dt}",
)
def test_tool_plan_invalid_argument(tmp_path, arguments, code, field):
    """
    Test that the arguments are checked strictly (no text for a number, no
    float or bool for an integer, no unknown argument) and that the errors of
    the core keep their field.
    """
    server, _, profile_id = _profiled(tmp_path)

    error = error_of(
        call(server, "plan", {"profile_id": profile_id, **arguments}), "plan"
    )

    assert error["code"] == code
    assert error["field"] == field


def test_tool_plan_invalid_argument_when_window_features_has_an_unknown_key(
    tmp_path,
):
    """
    Test that an unknown key of an entry of `window_features` is
    `invalid_argument` naming the key and the valid ones, instead of a plan
    that drops it from its script and shows it as chosen (V25).
    """
    server, _, profile_id = _profiled(tmp_path)
    window_features = [
        {"stats": ["mean"], "window_size": 3, "min_periods": 2},
        {"stats": ["max"], "window_size": 6},
    ]

    error = error_of(
        call(
            server,
            "plan",
            {"profile_id": profile_id, "steps": 12, "window_features": window_features},
        ),
        "plan",
    )

    assert error["code"] == "invalid_argument"
    assert error["field"] == "window_features"
    assert error["message"] == (
        "`window_features[0]` has unknown key(s): ['min_periods']. Each entry "
        "takes only 'stats' and 'window_size'; add one entry per window size to "
        "use several sizes."
    )


def test_tool_plan_invalid_argument_when_estimator_kwargs_value_not_valid(tmp_path):
    """
    Test that a value of `estimator_kwargs` that the estimator rejects is
    `invalid_argument` on `estimator_kwargs` with the message of its
    library when the plan is made, not an `execution_failed` when it runs
    (V33).
    """
    server, _, profile_id = _profiled(tmp_path)

    error = error_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 12,
                "estimator": "Ridge",
                "estimator_kwargs": {"alpha": "abc"},
            },
        ),
        "plan",
    )

    assert error["code"] == "invalid_argument"
    assert error["field"] == "estimator_kwargs"
    assert error["message"] == (
        "`estimator_kwargs` is not valid for Ridge: The 'alpha' parameter of "
        f"Ridge must be {RIDGE_ALPHA_TYPES}. Got 'abc' instead."
    )


def test_tool_plan_unknown_or_wrong_id(tmp_path):
    """
    Test that an id that does not exist is `unknown_id` and the id of a plan
    passed as a profile is `invalid_argument`, both naming `profile_id`.
    """
    server, _, profile_id = _profiled(tmp_path)
    plan_id = content_of(call(server, "plan", {"profile_id": profile_id, "steps": 12}))[
        "id"
    ]

    unknown = error_of(
        call(server, "plan", {"profile_id": "profile-99-000000", "steps": 12}), "plan"
    )
    wrong = error_of(call(server, "plan", {"profile_id": plan_id, "steps": 12}), "plan")

    assert (unknown["code"], unknown["field"]) == ("unknown_id", "profile_id")
    assert (wrong["code"], wrong["field"]) == ("invalid_argument", "profile_id")
    assert wrong["message"] == (
        f"{plan_id!r} is the id of a plan, and `profile_id` takes the id of a "
        f"profile (returned by profile)."
    )


def test_tool_plan_announces_model_download_once(tmp_path, monkeypatch):
    """
    Test that the first plan with a foundation model whose weights are not
    in the local Hugging Face cache carries a `ModelDownloadNotice` (source
    'plan') with its license, and that a second plan with the same model, or
    a plan with a model already in the cache, carries a `ModelLicenseNotice`
    with the license instead.
    """
    cache = tmp_path / "hf"
    (cache / "models--Synthefy--Nori" / "snapshots" / "abc").mkdir(parents=True)
    (cache / "models--Synthefy--Nori" / "snapshots" / "abc" / "f").write_text("")
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    server, _, profile_id = _profiled(tmp_path)
    base = {"profile_id": profile_id, "steps": 12, "forecaster": "ForecasterFoundation"}

    first = content_of(call(server, "plan", base))
    second = content_of(call(server, "plan", {**base, "interval": [0.1, 0.9]}))
    cached = content_of(call(server, "plan", {**base, "estimator": "Synthefy/Nori"}))

    assert first["notices"] == [
        ToolNotice(
            source   = "plan",
            category = "ModelDownloadNotice",
            message  = (
                "The weights of 'amazon/chronos-3-small' were not found in "
                "the local Hugging Face cache: the first run may download "
                "them from the Hugging Face Hub. License (by the name of the model, as skforecast registers it): its license is "
                "Apache-2.0 (https://huggingface.co/amazon/chronos-3-small)."
            ),
            count    = 1,
        ).model_dump()
    ]
    assert second["notices"] == [
        ToolNotice(
            source   = "plan",
            category = "ModelLicenseNotice",
            message  = (
                "Foundation model 'amazon/chronos-3-small'. License (by "
                "the name of the model, as skforecast registers it): its "
                "license is Apache-2.0 "
                "(https://huggingface.co/amazon/chronos-3-small)."
            ),
            count    = 1,
        ).model_dump()
    ]
    assert [(n["category"], n["message"]) for n in cached["notices"]] == [
        (
            "ModelLicenseNotice",
            "Foundation model 'Synthefy/Nori'. License (by the name of the "
            "model, as skforecast registers it): its license is Apache-2.0 "
            "(https://huggingface.co/Synthefy/Nori).",
        )
    ]


@pytest.mark.parametrize("steps", [205, 500, 10**9], ids=lambda s: f"steps={s}")
def test_tool_plan_invalid_argument_when_steps_longer_than_the_series(
    tmp_path, steps
):
    """
    Test that a horizon longer than the longest series of the profile (h2o
    has 204 observations) is `invalid_argument` on `steps` when the plan is
    built, instead of failing when it runs, with a hint that leaves the
    choice of a shorter one to the user, and that 204 is accepted.
    """
    server, _, profile_id = _profiled(tmp_path)

    error = error_of(
        call(server, "plan", {"profile_id": profile_id, "steps": steps}), "plan"
    )
    longest = call(server, "plan", {"profile_id": profile_id, "steps": 204})

    assert (error["code"], error["field"]) == ("invalid_argument", "steps")
    assert error["message"] == (
        f"`steps` is {steps}, more than the 204 observations of the longest "
        f"series of the data. The horizon must not exceed the history."
    )
    assert error["hint"] == (
        "Stop and ask the user which horizon they want, of at most 204 and "
        "usually far fewer: do not choose one for them, run a shorter one "
        "meanwhile nor pass this limit with code of your own."
    )
    assert error["details"] == {"steps": steps, "longest_series": 204}
    assert content_of(longest)["kind"] == "plan"


def test_tool_plan_invalid_argument_when_msle_and_target_below_minus_one(tmp_path):
    """
    Test that `mean_squared_log_error` on a target with values at or below
    -1, which scikit-learn rejects when the script runs, is
    `invalid_argument` on `metric` when the plan is built.
    """
    path = write_csv(tmp_path, "profit.csv", df_crossing_zero)
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    profile_id = content_of(
        call(
            server,
            "profile",
            {"data_path": path, "target": "profit", "date_column": "date"},
        )
    )["id"]

    error = error_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 6,
                "metric": "mean_squared_log_error",
            },
        ),
        "plan",
    )

    assert (error["code"], error["field"]) == ("invalid_argument", "metric")
    assert error["message"] == (
        "`mean_squared_log_error` cannot be computed on this data: it takes "
        "the logarithm of 1 plus each value, so it needs values above -1, "
        "and the target has values down to -10. Use a metric without a "
        "logarithm, such as `mean_absolute_error` or "
        "`root_mean_squared_error`."
    )


def test_tool_plan_notices_of_the_plan_and_of_its_data(tmp_path):
    """
    Test that a plan carries, as notices, the warnings of the data it was
    built from (source 'data') besides its own (source 'plan'), so the agent
    sees a data problem where it decides the plan.
    """
    path = write_csv(tmp_path, "gaps.csv", df_h2o_gaps_csv)
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    profile_id = content_of(
        call(server, "profile", {"data_path": path, "target": "x"})
    )["id"]

    result = content_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 12,
                "estimator_kwargs": {"not_a_param": 1},
                "estimator": "LGBMRegressor",
            },
        )
    )

    assert [ToolNotice(**n) for n in result["notices"]] == [
        ToolNotice(source="data", category="DataProfileWarning",
                   message=GAPS_WARNING, count=1),
        ToolNotice(source="plan", category="UserWarning",
                   message=LGBM_WARNING, count=1),
    ]


# Daily series with an exogenous column 'promo' whose first 30 values are
# missing and a text column 'growth' of numbers with a final '%', which the
# profile warns about (the missing values of 'promo', the numbers as text),
# besides the high rate of missing values they cause.
_n_obs = 60
_promo = np.arange(_n_obs, dtype=float) % 2
_promo[:30] = np.nan
df_exog_warnings = pd.DataFrame(
    {
        "date": pd.date_range("2023-01-01", periods=_n_obs, freq="D").strftime(
            "%Y-%m-%d"
        ),
        "y": np.arange(_n_obs, dtype=float) % 7 + np.arange(_n_obs) * 0.1,
        "promo": _promo,
        "growth": np.where(np.arange(_n_obs) % 2 == 0, "3.5%", "4.5%"),
    }
)

RATE_EXOG = "High missing value rate (50.0%). Consider imputation before forecasting."
RATE_TARGET = "High missing value rate (25.0%). Consider imputation before forecasting."
MISSING_EXOG = (
    "Missing values in exogenous columns: 'promo': 30. An estimator that does "
    "not accept missing values fails when it reads them."
)
TEXT_NUMBERS = "Numbers written as text in exogenous column 'growth': "


def _data_warnings(result):
    """
    Return the messages of the `DataProfileWarning` notices of a result.
    """
    return [
        n["message"] for n in result["notices"] if n["category"] == "DataProfileWarning"
    ]


def test_tool_plan_leaves_out_the_warnings_of_the_exogenous_columns_when_use_exog_false(
    tmp_path,
):
    """
    Test that a plan with `use_exog: false` on data whose exogenous columns
    have many missing values and numbers written as text carries none of their
    warnings as `DataProfileWarning` notices (neither the rate of missing
    values, which the target alone does not reach, nor the missing values
    of the exogenous column, nor the numbers as text), and its summary does
    not name them, while the plan with the default `use_exog` carries all
    three, in the same order.
    """
    path = write_csv(tmp_path, "exog.csv", df_exog_warnings)
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    profile_id = content_of(
        call(server, "profile", {"data_path": path, "target": "y"})
    )["id"]

    default = content_of(call(server, "plan", {"profile_id": profile_id, "steps": 5}))
    left_out = content_of(
        call(server, "plan", {"profile_id": profile_id, "steps": 5, "use_exog": False})
    )

    messages = _data_warnings(default)
    assert len(messages) == 3
    assert messages[:2] == [RATE_EXOG, MISSING_EXOG]
    assert messages[2].startswith(TEXT_NUMBERS)
    assert all(message in default["summary"] for message in messages)
    assert _data_warnings(left_out) == []
    assert [n["category"] for n in left_out["notices"]] == []
    for text in (RATE_EXOG, "Missing values in exogenous columns", TEXT_NUMBERS):
        assert text not in left_out["summary"]


def test_tool_plan_rate_of_missing_values_counts_only_the_target_when_use_exog_false(
    tmp_path,
):
    """
    Test that a plan with `use_exog: false` keeps the warning about the high
    rate of missing values when the target alone reaches it (15 of 60 values,
    25.0 %), with the rate computed on the target, while the plan that uses
    the exogenous column counts its missing values too (37.5 %).
    """
    data = df_exog_warnings.copy()
    data.loc[:14, "y"] = np.nan
    path = write_csv(tmp_path, "exog.csv", data)
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    profile_id = content_of(
        call(server, "profile", {"data_path": path, "target": "y"})
    )["id"]

    default = content_of(call(server, "plan", {"profile_id": profile_id, "steps": 5}))
    left_out = content_of(
        call(server, "plan", {"profile_id": profile_id, "steps": 5, "use_exog": False})
    )

    assert _data_warnings(default)[0] == (
        "High missing value rate (37.5%). Consider imputation before forecasting."
    )
    left_out_messages = _data_warnings(left_out)
    assert left_out_messages[0] == RATE_TARGET
    assert not any("exogenous column" in message for message in left_out_messages)
    assert RATE_TARGET in left_out["summary"]
    assert "Missing values in exogenous columns" not in left_out["summary"]


def test_tool_plan_future_exog_notice_of_a_stats_plan_names_only_numeric_columns(
    tmp_path,
):
    """
    Test that the `FutureExogNotice` of a ForecasterStats plan on data with a
    numeric ('promo') and a categorical ('weekday') exogenous column names
    only the numeric one, the only column its script reads, while the plan of
    a recursive forecaster names both.
    """
    path = write_csv(
        tmp_path,
        "categorical.csv",
        df_categorical_exog.assign(date=df_categorical_exog["date"].dt.strftime("%Y-%m-%d")),
    )
    server = create_server(allow_dir=tmp_path, output_dir=tmp_path / "out")
    profile_id = content_of(
        call(server, "profile", {"data_path": path, "target": "sales"})
    )["id"]

    stats = content_of(
        call(
            server, "plan",
            {"profile_id": profile_id, "steps": 5, "forecaster": "ForecasterStats"},
        )
    )
    recursive = content_of(call(server, "plan", {"profile_id": profile_id, "steps": 5}))

    def future_exog(result):
        return [
            n["message"] for n in result["notices"] if n["category"] == "FutureExogNotice"
        ]

    assert [m.split(":")[0] for m in future_exog(stats)] == [
        "This plan uses the exogenous columns 'promo'"
    ]
    assert [m.split(":")[0] for m in future_exog(recursive)] == [
        "This plan uses the exogenous columns 'promo', 'weekday'"
    ]


def test_tool_plan_output_when_arima_order_given_as_json_list(tmp_path):
    """
    Test that `plan` takes the ARIMA `order` as a JSON list (the form an
    agent sends), keeps it as given and its script writes the model asked
    for, with `seasonal_order=(0, 0, 0)` that was not given.
    """
    server, _, profile_id = _profiled(tmp_path)

    result = content_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 6,
                "forecaster": "ForecasterStats",
                "estimator_kwargs": {"order": [1, 0, 0]},
            },
        )
    )
    code = content_of(call(server, "get_code", {"object_id": result["id"]}))

    assert result["notices"] == []
    assert (
        "    estimator = Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0), m=12),\n"
    ) in code["code"]


@pytest.mark.parametrize(
    "estimator_kwargs, message",
    [
        (
            {"seasonal_order": [1, 0, 0]},
            "`estimator_kwargs` gives `seasonal_order`=(1, 0, 0) without "
            "`order`: ForecasterStats selects the ARIMA orders automatically "
            "when `order` is None, and the selection cannot keep a given "
            "`seasonal_order`. Give `order` too (for example "
            "`order=(1, 0, 0)`) to fit the model you give, or leave out "
            "`seasonal_order` to select both orders automatically.",
        ),
        (
            {"seasonal_order": [0, 0, 0]},
            "`estimator_kwargs` gives `seasonal_order`=(0, 0, 0) without "
            "`order`, which asks for an automatic non-seasonal model, but "
            "the seasonal period is m=12. Add `m=1` to select a non-seasonal "
            "model automatically, or leave out `seasonal_order` to select "
            "the seasonal one.",
        ),
    ],
    ids=["seasonal_order_without_order", "non_seasonal_with_period"],
)
def test_tool_plan_invalid_argument_when_arima_orders_cannot_be_fitted(
    tmp_path, estimator_kwargs, message
):
    """
    Test that `plan` answers `invalid_argument` on `estimator_kwargs`, with
    the message that says what to pass, for ARIMA orders skforecast cannot
    fit, instead of an `execution_failed` with the error of skforecast when
    the plan runs.
    """
    server, _, profile_id = _profiled(tmp_path)

    error = error_of(
        call(
            server,
            "plan",
            {
                "profile_id": profile_id,
                "steps": 6,
                "forecaster": "ForecasterStats",
                "estimator_kwargs": estimator_kwargs,
            },
        ),
        "plan",
    )

    assert error["code"] == "invalid_argument"
    assert error["field"] == "estimator_kwargs"
    assert error["message"] == message

