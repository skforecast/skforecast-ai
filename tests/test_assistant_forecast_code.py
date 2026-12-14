# Unit test forecast_code ForecastingAssistant

import numpy as np
import pandas as pd
import re
import warnings

import pytest


from skforecast_ai import ForecastingAssistant
from skforecast_ai.exceptions import InvalidInputError
from skforecast_ai.schemas import CodeGenerationResult, PreprocessingStep

from tests.fixtures_csv_dialect import (
    df_dialect,
    df_dialect_cp1252_exog,
    df_dialect_thousands,
    write_cp1252,
    write_dialect,
    write_thousands,
)
from tests.fixtures_assistant import (
    df_day_first,
    df_day_first_exog,
    df_multi_long,
    df_multi_wide,
    df_no_exog,
    df_range_index,
    df_single,
)
from tests.fixtures_datasets import (
    df_h2o,
    df_h2o_daily,
)
from tests.fixtures_future_exog import data_long, exog_long


# =============================================================================
# Tests: forecast_code with pre-computed profile and plan
# =============================================================================
def test_forecast_code_with_profile_and_plan_when_single_series():
    """
    Test that forecast_code() with pre-computed profile and plan produces
    a valid Python script for single series.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    result = assistant.forecast_code(
        data=df_single, target="sales", steps=10, profile=profile, plan=plan
    )

    assert isinstance(result, CodeGenerationResult)
    assert isinstance(result.code, str)
    assert "import" in result.code
    assert "ForecasterRecursive" in result.code
    assert "fit" in result.code or "predict" in result.code


def test_forecast_code_with_profile_and_plan_when_multi_series():
    """
    Test that forecast_code() with pre-computed profile and plan produces
    code containing the multi-series forecaster class.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data=df_multi_long,
        target="value",
        date_column="date",
        series_id_column="series_id",
    )
    plan = assistant.plan(profile, steps=5)

    result = assistant.forecast_code(
        data=df_multi_long, target="value", steps=5, profile=profile, plan=plan
    )

    assert isinstance(result, CodeGenerationResult)
    assert "ForecasterRecursiveMultiSeries" in result.code


def test_forecast_code_with_profile_and_plan_when_statistical():
    """
    Test that forecast_code() with pre-computed profile and plan produces
    code for statistical models (ForecasterStats).
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(
        profile, steps=10, forecaster="ForecasterStats"
    )

    result = assistant.forecast_code(
        data=df_single, target="sales", steps=10, profile=profile, plan=plan
    )

    assert isinstance(result, CodeGenerationResult)
    assert "ForecasterStats" in result.code


def test_forecast_code_with_profile_and_plan_when_baseline():
    """
    Test that forecast_code() with pre-computed profile and plan produces
    code for the baseline (ForecasterEquivalentDate) without exogenous
    variables.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(
        profile, steps=10, forecaster="ForecasterEquivalentDate"
    )

    result = assistant.forecast_code(
        data=df_single, profile=profile, plan=plan
    )

    assert isinstance(result, CodeGenerationResult)
    assert "ForecasterEquivalentDate(" in result.code
    assert "offset    = 7," in result.code
    assert "exog" not in result.code


def test_forecast_code_with_profile_and_plan_contains_frequency():
    """
    Test that generated code includes the frequency assignment.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    result = assistant.forecast_code(
        data=df_single, target="sales", steps=10, profile=profile, plan=plan
    )

    assert "freq" in result.code.lower() or "asfreq" in result.code


# =============================================================================
# Tests: forecast_code: basic output
# =============================================================================
def test_forecast_code_output_when_single_series():
    """
    Test that forecast_code() returns a CodeGenerationResult with all
    fields populated for a single-series dataset.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_single, target="sales", date_column="date", steps=10
    )

    assert isinstance(result, CodeGenerationResult)
    assert isinstance(result.code, str)
    assert result.plan.steps == 10
    assert result.profile is not None
    assert "import" in result.code


def test_forecast_code_output_when_forecaster_selected():
    """
    Test that forecast_code() generates code for an explicitly selected
    forecaster.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_single,
        target="sales",
        date_column="date",
        steps=10,
        forecaster="ForecasterDirect",
    )

    assert result.plan.forecaster == "ForecasterDirect"
    assert "ForecasterDirect" in result.code


def test_forecast_code_output_when_no_exog():
    """
    Test that forecast_code() works correctly for data without exogenous
    variables.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_no_exog, target="sales", date_column="date", steps=10
    )

    assert isinstance(result, CodeGenerationResult)
    assert result.plan.use_exog is False


def test_forecast_code_output_when_interval_requested():
    """
    Test that forecast_code() includes interval logic when interval is
    specified.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_single,
        target="sales",
        date_column="date",
        steps=10,
        interval=[0.1, 0.9],
    )

    assert result.plan.interval == [0.1, 0.9]
    assert "interval" in result.code.lower() or "predict_interval" in result.code


# =============================================================================
# Tests: evaluation vs prediction mode
# =============================================================================
def test_forecast_code_prediction_mode_when_test_size_not_set():
    """
    Test that forecast_code() generates prediction-mode code by default
    (no test_size): no train/test split, no metrics, fit on the full data.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_no_exog, target="sales", date_column="date", steps=10
    )

    assert result.plan.end_train is None
    assert "# Train/test split" not in result.code
    assert "data_train" not in result.code
    assert "# Evaluate on test set" not in result.code


def test_forecast_code_evaluation_mode_when_test_size_set():
    """
    Test that forecast_code() generates evaluation-mode code when test_size
    is set: train/test split, metrics, and a concrete end_train date.
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_no_exog, target="sales", date_column="date", steps=10,
        test_size=10,
    )

    assert result.plan.end_train is not None
    assert "# Train/test split" in result.code
    assert "data_train" in result.code
    assert "# Evaluate on test set" in result.code


# =============================================================================
# Tests: exog argument (mirrors forecast, validation only)
# =============================================================================
def test_forecast_code_does_not_require_exog_in_prediction_mode():
    """
    Test that forecast_code() generates prediction-mode code for data with
    exogenous variables without requiring future `exog` (unlike forecast(),
    the script loads the future values from a CSV at run time).
    """
    assistant = ForecastingAssistant()
    result = assistant.forecast_code(
        data=df_single, target="sales", date_column="date", steps=10
    )

    assert result.plan.end_train is None
    assert "data_train" not in result.code
    assert "exog_future" in result.code


def test_forecast_code_output_when_data_has_final_rows_without_target():
    """
    Test that forecast_code() renders the script for data with final rows
    without a target value: only forecast(), which runs the script, checks
    the last values of the target.
    """
    future = pd.DataFrame({
        "date": pd.date_range("2023-04-11", periods=5, freq="D"),
        "sales": np.nan,
        "promo": 0.0,
    })
    data = pd.concat([df_single, future], ignore_index=True)

    result = ForecastingAssistant().forecast_code(
        data=data, target="sales", date_column="date", steps=5
    )

    assert isinstance(result, CodeGenerationResult)
    assert "predictions = forecaster.predict(" in result.code


def test_forecast_code_ValueError_when_test_size_and_exog_combined():
    """
    Test that forecast_code() rejects `test_size` and `exog` supplied
    together, mirroring forecast().
    """
    future_dates = pd.date_range("2023-04-11", periods=10, freq="D")
    exog = pd.DataFrame(
        {"promo": np.tile([0.0, 1.0], 5)}, index=future_dates
    )

    assistant = ForecastingAssistant()
    with pytest.raises(ValueError, match="only used for future prediction"):
        assistant.forecast_code(
            data=df_single, target="sales", date_column="date", steps=10,
            test_size=10, exog=exog,
        )


def test_forecast_code_ValueError_when_exog_without_exog_data():
    """
    Test that forecast_code() rejects future `exog` when the data has no
    exogenous variables, mirroring forecast().
    """
    future_dates = pd.date_range("2023-04-11", periods=10, freq="D")
    exog = pd.DataFrame(
        {"promo": np.tile([0.0, 1.0], 5)}, index=future_dates
    )

    assistant = ForecastingAssistant()
    with pytest.raises(ValueError, match="data contains no exogenous"):
        assistant.forecast_code(
            data=df_no_exog, target="sales", date_column="date", steps=10,
            exog=exog,
        )


@pytest.mark.parametrize("with_profile", [True, False], ids=["profile", "no_profile"])
def test_forecast_code_InvalidInputError_when_multiindex_level_unnamed(with_profile):
    """
    Test that forecast_code() rejects long-format data indexed by a
    MultiIndex with a level without a name, also with a profile of the same
    data with named levels, as forecast() does: the script it returns reads
    the levels by name from the frame saved with `to_csv()`, which writes an
    empty header for them.
    """
    assistant = ForecastingAssistant()
    data = df_multi_long.set_index(["series_id", "date"])
    kwargs = {"target": "value", "steps": 7}
    if with_profile:
        kwargs = {"profile": assistant.profile(data=data, target="value"), "steps": 7}
    err_msg = re.escape(
        "`data` is indexed by a MultiIndex with levels without a name "
        "(names ['series_id', None])."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast_code(
            data = data.rename_axis(["series_id", None]),
            **kwargs,
        )

    assert exc_info.value.field == "data"


def test_forecast_code_InvalidInputError_when_exog_multiindex_level_unnamed():
    """
    Test that forecast_code() rejects future exogenous variables indexed by a
    MultiIndex with a level without a name, as forecast() does.
    """
    exog = exog_long.set_index(["series", "date"]).rename_axis([None, None])
    err_msg = re.escape(
        "`exog` is indexed by a MultiIndex with levels without a name "
        "(names [None, None])."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        ForecastingAssistant().forecast_code(
            data   = data_long.set_index(["series", "date"]),
            target = "value",
            steps  = 7,
            exog   = exog,
        )

    assert exc_info.value.field == "exog"


# =============================================================================
# Tests: plan overrides
# =============================================================================
def test_forecast_code_output_when_interval_passed_with_plan():
    """
    Test that an `interval` passed alongside a pre-built plan replaces the
    plan's interval in the rendered script, so the script predicts the
    requested bounds.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    result = assistant.forecast_code(
        data=df_single,
        target="sales",
        steps=10,
        interval=[0.1, 0.9],
        profile=profile,
        plan=plan,
    )

    assert result.plan.interval == [0.1, 0.9]
    assert "predict_interval" in result.code


def test_forecast_code_ValueError_when_window_features_differ_from_plan():
    """
    Test that forecast_code() rejects a `window_features` override that
    differs from the window features of the pre-built plan, naming the
    argument, because the planning stage that consumes it is skipped.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10)

    with pytest.raises(ValueError, match=re.escape("['window_features']")):
        assistant.forecast_code(
            data=df_single,
            target="sales",
            date_column="date",
            steps=10,
            window_features=[{"stats": ["mean"], "window_size": 3}],
            profile=profile,
            plan=plan,
        )


def test_forecast_code_ValueError_when_estimator_differs_from_plan():
    """
    Test that forecast_code() rejects an `estimator` override that differs
    from the estimator of the pre-built plan, and that the message points
    to `refine_plan()`.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10, estimator="Ridge")

    with pytest.raises(ValueError, match=re.escape("refine_plan()")):
        assistant.forecast_code(
            data=df_single,
            target="sales",
            steps=10,
            estimator="LGBMRegressor",
            profile=profile,
            plan=plan,
        )


def test_forecast_code_ValueError_when_data_conflicts_with_profile():
    """
    Test that forecast_code() checks supplied data against the supplied
    profile, so a dataset lacking the profile's target is reported before
    any script is rendered.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)

    with pytest.raises(ValueError, match=re.escape("column(s) ['sales']")):
        assistant.forecast_code(
            data=df_single.drop(columns=["sales"]), profile=profile, plan=plan
        )


def test_forecast_code_ValueError_when_steps_conflicts_with_plan():
    """
    Test that forecast_code() rejects a `steps` different from
    `plan.steps`, like forecast() does.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=7)

    with pytest.raises(ValueError, match="does not match `plan.steps`"):
        assistant.forecast_code(steps=3, profile=profile, plan=plan)


def test_forecast_code_ValueError_when_neither_steps_nor_plan():
    """
    Test that forecast_code() without `steps` and without a plan raises a
    clear ValueError.
    """
    assistant = ForecastingAssistant()

    with pytest.raises(ValueError, match="`steps` is required"):
        assistant.forecast_code(data=df_single, target="sales", date_column="date")


def test_forecast_code_output_when_received_plan_is_valid():
    """
    Test that a valid received plan is used as it is: the result refers to
    the object the caller passed.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_no_exog, target="sales", date_column="date")
    plan = assistant.plan(profile=profile, steps=5, estimator="Ridge")

    result = assistant.forecast_code(profile=profile, plan=plan)

    assert result.plan is plan


@pytest.mark.parametrize(
    "update",
    [
        {"steps": 5.0},
        {"preprocessing_steps": [
            {
                "action": "drop_duplicates",
                "reason": "Timestamps repeated in identical rows.",
                "code_snippet": "data = data[~data.index.duplicated(keep='first')]",
                "blocking": True,
            }
        ]},
    ],
    ids=["steps as an integral float", "preprocessing steps as dicts"],
)
def test_forecast_code_output_when_received_plan_holds_values_of_another_type(update):
    """
    Test that a received plan whose values validation converts to another
    type (set with `model_copy`) is replaced by the validated copy, so the
    script is rendered from the validated values.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_no_exog, target="sales", date_column="date")
    plan = assistant.plan(profile=profile, steps=5, estimator="Ridge").model_copy(
        update=update
    )

    result = assistant.forecast_code(profile=profile, plan=plan)

    assert result.plan is not plan
    assert type(result.plan.steps) is int
    assert all(
        isinstance(step, PreprocessingStep) for step in result.plan.preprocessing_steps
    )


# =============================================================================
# Tests: error code and field
# =============================================================================
def test_forecast_code_InvalidInputError_field_when_arguments_differ_from_plan():
    """
    Test that arguments that differ from a pre-built plan raise
    InvalidInputError with the first of them as field, the argument to omit.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=10, estimator="Ridge")

    err_msg = re.escape(
        "A pre-built `plan` was provided and the following argument(s) differ "
        "from what it holds: ['estimator', 'lags']. Omit them to use the plan "
        "as is, or refine the plan with `refine_plan()` first."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast_code(
            data      = df_single,
            target    = "sales",
            steps     = 10,
            estimator = "LGBMRegressor",
            lags      = 2,
            profile   = profile,
            plan      = plan,
        )

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "estimator"


def test_forecast_code_loads_data_path_when_saved_profile(tmp_path):
    """
    Test that forecast_code() with a saved profile and data given as
    another CSV path returns a script that loads the path given.
    """
    old_path = tmp_path / "old.csv"
    new_path = tmp_path / "new.csv"
    df_single.to_csv(old_path, index=False)
    df_single.to_csv(new_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=old_path, target="sales", date_column="date")

    result = assistant.forecast_code(
        data=new_path, steps=5, test_size=5, profile=profile
    )

    assert f"data = pd.read_csv({str(new_path)!r})" in result.code
    assert result.profile.data_profile.data_path == str(new_path)


# =============================================================================
# Tests: plan received for data of another structure
# =============================================================================
_PLAN_OF_ANOTHER_STRUCTURE = [
    (
        {"data": df_single, "target": "sales", "date_column": "date"},
        "monthly",
        "The plan was built for data of frequency 'MS', and the data has "
        "frequency 'D'. Build the plan from the profile of these data with "
        "`plan()`.",
        "plan",
    ),
    (
        {
            "data": df_multi_wide,
            "target": ["series_a", "series_b"],
            "date_column": "date",
        },
        "daily",
        "Task type 'single_series' supports a single series only, but the "
        "input contains 2 series (['series_a', 'series_b']). Use a "
        "multi-series forecaster (e.g. 'ForecasterRecursiveMultiSeries') or "
        "provide a single series.",
        "forecaster",
    ),
    (
        {"data": df_no_exog, "target": "sales", "date_column": "date"},
        "daily",
        "The plan uses exogenous variables and the data has none. Build the "
        "plan from the profile of these data with `plan()`.",
        "plan",
    ),
    (
        {"data": df_range_index, "target": "sales"},
        "no_frequency",
        "The plan has calendar features, which need dates, and the data has "
        "no datetime index. Build the plan from the profile of these data "
        "with `plan()`.",
        "plan",
    ),
]


def _plan_for(kind):
    """
    Return the plan of the case: one built for monthly data (h2o), or a
    daily one of df_single (edited to frequency None and without exog for
    the case of data without frequency).
    """
    assistant = ForecastingAssistant()
    if kind == "monthly":
        return assistant.plan(assistant.profile(data=df_h2o, target="x"), steps=5)
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5,
    )
    if kind == "no_frequency":
        plan = plan.model_copy(update={"frequency": None, "use_exog": False})
    return plan


@pytest.mark.parametrize(
    "data_kwargs, plan_kind, message, field",
    _PLAN_OF_ANOTHER_STRUCTURE,
    ids=["frequency", "task_type", "exog", "calendar_features"],
)
def test_forecast_code_InvalidInputError_when_plan_built_for_other_data(
    data_kwargs, plan_kind, message, field
):
    """
    Test that forecast_code() raises InvalidInputError when the plan was built for
    data of another frequency, shape, exogenous variables or index type
    than the data received.
    """
    assistant = ForecastingAssistant()

    with pytest.raises(InvalidInputError, match=re.escape(message)) as exc_info:
        assistant.forecast_code(steps=5, plan=_plan_for(plan_kind), **data_kwargs)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == field


def test_forecast_code_output_when_plan_carries_end_train_without_test_size():
    """
    Test that forecast_code() with a plan that carries the `end_train` of an
    evaluation and no `test_size` renders the evaluation script (train/test
    split) and keeps the plan, while forecast() raises in that case.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    split_date = str(df_single["date"].iloc[-6].date())
    plan = assistant.plan(profile, steps=5).model_copy(
        update={"end_train": split_date}
    )

    result = assistant.forecast_code(
        data=df_single, steps=5, profile=profile, plan=plan
    )

    assert result.plan.end_train == split_date
    assert "forecaster.fit(y=data_train['sales'], exog=data_train[exog_features])" in (
        result.code
    )
    assert "# Evaluate on test set" in result.code
    assert "mean_absolute_error(actual, predictions)" in result.code


# =============================================================================
# Tests: data against a saved profile
# =============================================================================
def test_forecast_code_output_when_data_have_more_rows_than_profile():
    """
    Test that forecast_code() with data that extend the saved profile (192
    rows in the profile, 204 in the data) returns the new profile with the
    note, and a script of the same shape as the one of the saved profile.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o.iloc[:192], target="x")

    result = assistant.forecast_code(data=df_h2o, profile=profile, steps=3)
    saved_result = assistant.forecast_code(
        data=df_h2o.iloc[:192], profile=profile, steps=3
    )

    assert result.profile.data_profile.n_total_observations == 204
    assert result.profile.data_profile.warnings == [
        "The data differ in their values from the profile passed (changed: "
        "series_lengths, span_index_length, n_total_observations, "
        "target_stats): the profile was computed again from these data."
    ]
    assert saved_result.profile.data_profile.warnings == []
    assert result.code == saved_result.code


def test_forecast_code_output_when_data_equal_to_profile():
    """
    Test that forecast_code() with data equal to the saved profile returns
    the profile unchanged, without a note.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")

    result = assistant.forecast_code(data=df_h2o, profile=profile, steps=3)

    assert result.profile.data_profile == profile.data_profile
    assert result.profile.data_profile.warnings == []


def test_forecast_code_output_when_same_data_in_another_csv_file(tmp_path):
    """
    Test that forecast_code() given a saved profile of a CSV file and a copy
    of that file under another path keeps the profile (the path is not a
    difference of values): no note is added, and the profile and the script
    record the path passed.
    """
    first_path = tmp_path / "first.csv"
    copy_path = tmp_path / "copy.csv"
    df_single.to_csv(first_path, index=False)
    df_single.to_csv(copy_path, index=False)
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data=first_path, target="sales", date_column="date"
    )

    result = assistant.forecast_code(data=copy_path, profile=profile, steps=3)

    assert result.profile.data_profile.warnings == profile.data_profile.warnings
    assert result.profile.data_profile.data_path == str(copy_path)
    assert result.profile.data_profile.model_dump(
        exclude={"data_path"}
    ) == profile.data_profile.model_dump(exclude={"data_path"})
    assert f"data = pd.read_csv({str(copy_path)!r})" in result.code


@pytest.mark.parametrize(
    "data, differences",
    [
        (df_h2o_daily, "(frequency: 'MS' != 'D')"),
    ],
    ids=["frequency"],
)
def test_forecast_code_InvalidInputError_when_data_have_other_structure_than_profile(
    data, differences
):
    """
    Test that forecast_code() raises InvalidInputError with the field
    'profile' when the data have another frequency
    than the saved profile.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_h2o, target="x")

    err_msg = re.escape(
        f"The data do not have the structure of the profile passed {differences}: "
        f"profile these data and build the plan from that profile."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        assistant.forecast_code(data=data, profile=profile, steps=3)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "profile"


def test_forecast_code_output_when_metric_given():
    """
    Test that forecast_code() builds its plan with `metric`, so the script
    of an evaluation computes only the metrics chosen.
    """
    assistant = ForecastingAssistant()

    result = assistant.forecast_code(
        data=df_no_exog, target="sales", date_column="date", steps=5,
        test_size=5, metric="mean_squared_error",
    )

    assert result.plan.metrics_to_compute == ["mean_squared_error"]
    assert "from sklearn.metrics import mean_squared_error\n" in result.code
    assert "mean_absolute_error" not in result.code


def test_forecast_code_output_when_use_exog_false():
    """
    Test that forecast_code() builds its plan with `use_exog=False`, whose
    prediction script does not load future exogenous values.
    """
    assistant = ForecastingAssistant()

    result = assistant.forecast_code(
        data=df_single, target="sales", date_column="date", steps=5,
        use_exog=False,
    )

    assert result.plan.use_exog is False
    assert "exog_future.csv" not in result.code


def test_forecast_code_reads_csv_with_the_dialect_of_the_file(tmp_path):
    """
    Test that forecast_code() on a CSV with ';' and a decimal comma returns a
    script that reads it with `sep=';', decimal=','`, and one that names no
    `sep` for a comma CSV.
    """
    path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
    comma_path = tmp_path / "us.csv"
    df_dialect.to_csv(comma_path, index=False)
    assistant = ForecastingAssistant()

    result = assistant.forecast_code(data=path, target="y", steps=3)
    comma = assistant.forecast_code(data=comma_path, target="y", steps=3)

    assert f"data = pd.read_csv({path!r}, sep=';', decimal=',')\n" in result.code
    assert f"data = pd.read_csv({str(comma_path)!r})\n" in comma.code
    assert "sep=" not in comma.code
    assert "decimal=" not in comma.code
    assert result.profile.data_profile.csv_sep == ";"
    assert result.profile.data_profile.csv_decimal == ","


def test_forecast_code_reads_file_with_the_dialect_of_a_saved_profile(tmp_path):
    """
    Test that a profile built with an explicit `sep` is used to read a file
    whose separator cannot be told otherwise (a header that reads with ','
    and with ';'), and the script reads it with that dialect.
    """
    path = tmp_path / "ambiguous.csv"
    df_dialect.rename(columns={"y": "y,x"}).to_csv(
        path, sep=";", decimal=",", index=False
    )
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=path, target="y,x", sep=";")

    with pytest.raises(InvalidInputError, match="cannot be told"):
        assistant.forecast_code(data=path, target="y,x", steps=3)
    result = assistant.forecast_code(data=path, profile=profile, steps=3)

    assert f"data = pd.read_csv({str(path)!r}, sep=';', decimal=',')\n" in result.code
    assert result.profile.data_profile.csv_sep == ";"
    assert result.profile.data_profile.csv_decimal == ","


def test_forecast_code_detects_the_dialect_when_saved_profile_is_of_a_comma_file(
    tmp_path,
):
    """
    Test that a profile built from a file written with ',' (as every profile
    saved with 0.4.1) used with the same data written with ';' and decimal
    ',' detects the dialect of the file given, and the script reads that
    file with it.
    """
    comma_path = tmp_path / "comma.csv"
    df_dialect.to_csv(comma_path, index=False)
    path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=comma_path, target="y")

    result = assistant.forecast_code(data=path, profile=profile, steps=3)

    assert f"data = pd.read_csv({str(path)!r}, sep=';', decimal=',')\n" in result.code
    assert profile.data_profile.csv_sep == ","
    assert result.profile.data_profile.csv_sep == ";"
    assert result.profile.data_profile.csv_decimal == ","


def test_forecast_code_detects_the_dialect_when_profile_was_built_from_a_dataframe(
    tmp_path,
):
    """
    Test that a profile built from a DataFrame (no file, default dialect)
    used with a ';' file detects the dialect of the file and the script
    reads it with it.
    """
    path = write_dialect(tmp_path, df_dialect, "semicolon_comma")
    assistant = ForecastingAssistant()
    profile = assistant.profile(
        data=df_dialect.assign(date=pd.to_datetime(df_dialect["date"])),
        target="y",
    )

    result = assistant.forecast_code(data=path, profile=profile, steps=3)

    assert profile.data_profile.csv_sep == ","
    assert f"data = pd.read_csv({path!r}, sep=';', decimal=',')\n" in result.code
    assert result.profile.data_profile.csv_sep == ";"
    assert result.profile.data_profile.csv_decimal == ","


def test_forecast_code_reads_csv_with_the_thousands_separator_of_the_file(tmp_path):
    """
    Test that forecast_code() on a ';' file with '.' between thousands
    returns a script that reads it with `thousands='.'` and a profile that
    records it.
    """
    path = write_thousands(tmp_path, df_dialect_thousands)

    result = ForecastingAssistant().forecast_code(data=path, target="y", steps=3)

    assert (
        f"data = pd.read_csv({path!r}, sep=';', decimal=',', thousands='.', "
        f"dtype={{'date': str}})\n"
        in result.code
    )
    assert result.profile.data_profile.csv_thousands == "."


def test_forecast_code_reads_file_with_the_thousands_of_a_saved_profile(tmp_path):
    """
    Test that a profile built with an explicit `thousands` is used to read a
    file whose thousands separator cannot be told otherwise, and the script
    reads it with it; one built with `decimal` '.' reads it with three
    decimals and names no thousands.
    """
    path = tmp_path / "thousands.csv"
    dates = pd.date_range("2020-01-01", periods=24, freq="MS").strftime("%Y-%m-%d")
    path.write_text(
        "date;y\n" + "".join(
            f"{date};{1 + i % 3}.{100 + i}\n" for i, date in enumerate(dates)
        )
    )
    assistant = ForecastingAssistant()
    with_thousands = assistant.profile(data=path, target="y", thousands=".")
    with_decimals = assistant.profile(data=path, target="y", decimal=".")

    err_msg = re.escape(
        f"The thousands separator of the CSV file '{path}' cannot be told: its "
        f"numbers with a '.' (such as '1.100') read both as thousands and as "
        f"numbers with three decimals."
    )
    with pytest.raises(InvalidInputError, match="^" + err_msg + "$"):
        assistant.forecast_code(data=path, target="y", steps=3)
    result = assistant.forecast_code(data=path, profile=with_thousands, steps=3)
    decimals = assistant.forecast_code(data=path, profile=with_decimals, steps=3)

    assert (
        f"data = pd.read_csv({str(path)!r}, sep=';', decimal=',', thousands='.', "
        f"dtype={{'date': str}})\n"
        in result.code
    )
    assert result.profile.data_profile.csv_thousands == "."
    assert f"data = pd.read_csv({str(path)!r}, sep=';', decimal='.')\n" in decimals.code
    assert decimals.profile.data_profile.csv_thousands is None


def test_forecast_code_reads_the_file_of_a_saved_profile_with_its_dialect(tmp_path):
    """
    Test that a profile built with `decimal='.'` from a file whose column
    of whole numbers and '1.250' would be read as thousands keeps reading
    that file with '.' as decimal mark, while another file with the same
    values is read as it is written.
    """
    dates = pd.date_range("2020-01-01", periods=40, freq="D").strftime("%Y-%m-%d")
    text = "date;y\n" + "".join(
        f"{date};{value}\n"
        for date, value in zip(dates, ["2", "1.250", "3", "4.125"] * 10)
    )
    path = tmp_path / "mixed.csv"
    path.write_text(text)
    other = tmp_path / "copy.csv"
    other.write_text(text)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=path, target="y", decimal=".")

    result = assistant.forecast_code(data=path, profile=profile, steps=3)
    copy = assistant.forecast_code(data=other, profile=profile, steps=3)

    assert profile.data_profile.target_stats["y"]["max"] == 4.125
    assert f"data = pd.read_csv({str(path)!r}, sep=';', decimal='.')\n" in result.code
    assert result.profile.data_profile.csv_thousands is None
    assert (
        f"data = pd.read_csv({str(other)!r}, sep=';', decimal=',', thousands='.', "
        f"dtype={{'date': str}})\n"
        in copy.code
    )


@pytest.mark.parametrize(
    "exog_written, exog_format_arg",
    [("%Y-%m-%d", ""), ("%d/%m/%Y", ", format='%d/%m/%Y'")],
    ids=["exog in iso by to_csv", "exog day first"],
)
def test_forecast_code_reads_future_exog_with_its_own_format(
    tmp_path, exog_written, exog_format_arg
):
    """
    Test that forecast_code() with the path of a file of future exogenous
    values renders the script forecast() runs: the dates of the data day
    first, and those of the file with its own format, none for ISO 8601 as `to_csv()` writes them, and the order of
    the data for a horizon written day first that reads both ways.
    """
    csv_path = tmp_path / "data.csv"
    df_day_first.to_csv(csv_path, index=False)
    exog_path = tmp_path / "exog.csv"
    dates = pd.to_datetime(df_day_first_exog["date"], format="%d/%m/%Y")
    df_day_first_exog.assign(date=dates.dt.strftime(exog_written)).to_csv(
        exog_path, index=False
    )
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="y", date_column="date")

    code = assistant.forecast_code(
        data=csv_path, profile=profile, steps=7, exog=exog_path
    ).code
    executed = assistant.forecast(
        data=csv_path, profile=profile, steps=7, exog=exog_path
    )

    assert code == executed.code
    assert (
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n" in code
    )
    assert (
        f"exog_future['date'] = pd.to_datetime(exog_future['date']"
        f"{exog_format_arg})\n" in code
    )


@pytest.mark.parametrize(
    "exog_encoding, encoding_arg",
    [("cp1252", ", encoding='cp1252'"), ("utf-8", "")],
    ids=["exog in cp1252", "exog in utf-8"],
)
def test_forecast_code_reads_csv_and_future_exog_in_their_own_encoding(
    tmp_path, exog_encoding, encoding_arg
):
    """
    Test that forecast_code() of a CSV file in cp1252 (the CSV that Excel
    saves on Windows) with the path of a file of future values renders the
    script forecast() runs: the data read with `encoding='cp1252'`, and the
    file of the future values by its path, in its own encoding, none for
    UTF-8.
    """
    csv_path = write_cp1252(tmp_path)
    exog_path = tmp_path / "exog.csv"
    df_dialect_cp1252_exog.to_csv(exog_path, index=False, encoding=exog_encoding)
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="año")
    with warnings.catch_warnings():
        # The note on cp1252 is tested with load_exog.
        warnings.simplefilter("ignore", UserWarning)
        code = assistant.forecast_code(
            data=csv_path, profile=profile, steps=10, exog=exog_path,
            estimator="Ridge",
        ).code
        executed = assistant.forecast(
            data=csv_path, profile=profile, steps=10, exog=exog_path,
            estimator="Ridge",
        )

    assert code == executed.code
    assert (
        f"data = pd.read_csv({csv_path!r}, sep=';', decimal=',', "
        f"encoding='cp1252')\n" in code
    )
    assert f"exog_future = pd.read_csv({str(exog_path)!r}{encoding_arg})\n" in code


@pytest.mark.parametrize("with_data", [True, False], ids=["data", "profile only"])
def test_forecast_code_output_when_data_without_dates_and_exog_path(
    tmp_path, with_data
):
    """
    Test that forecast_code() of data without dates with the path of a file
    of future values renders the script forecast() runs: the file read by
    its path, its rows numbered from the position after the last row of
    the data. With only the profile (no data), the file is read for how it
    is written, which the script needs.
    """
    data = df_single[["sales", "promo"]].reset_index(drop=True)
    csv_path = tmp_path / "datos.csv"
    data.to_csv(csv_path, index=False)
    exog_path = tmp_path / "futuro.csv"
    pd.DataFrame({"promo": [0.0, 1.0, 0.0, 1.0, 0.0]}).to_csv(
        exog_path, index=False
    )
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=csv_path, target="sales")

    code = assistant.forecast_code(
        data=csv_path if with_data else None, profile=profile, steps=5,
        exog=exog_path,
    ).code
    executed = assistant.forecast(
        data=csv_path, profile=profile, steps=5, exog=exog_path
    )

    assert code == executed.code
    assert (
        f"exog_future = pd.read_csv({str(exog_path)!r})\n"
        "exog_future.index = pd.RangeIndex(data.index[-1] + 1, "
        "data.index[-1] + 1 + len(exog_future))\n" in code
    )


def test_forecast_code_output_when_arima_order_given():
    """
    Test that forecast_code() writes the ARIMA model the plan asks for when
    `estimator_kwargs` gives only `order` (a list, as the CLI and the MCP
    server give it): the order as a tuple, `seasonal_order=(0, 0, 0)` and
    the comment that says it was not given.
    """
    assistant = ForecastingAssistant()

    code = assistant.forecast_code(
        data=df_h2o, target="x", steps=6, forecaster="ForecasterStats",
        estimator_kwargs={"order": [1, 0, 0]},
    ).code

    assert (
        "# Create forecaster (ARIMA with the given order)\n"
        "# `seasonal_order` was not given, so the model has no seasonal "
        "component\n"
        "forecaster = ForecasterStats(\n"
        "    estimator = Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0), m=12),\n"
        ")\n"
    ) in code
