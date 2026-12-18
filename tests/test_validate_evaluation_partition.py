# Unit test validate_evaluation_partition

import re

import numpy as np
import pytest

from skforecast_ai import _last_window as last_window_module
from skforecast_ai._last_window import validate_evaluation_partition
from skforecast_ai.exceptions import (
    DataContentError,
    InvalidInputError,
    SkforecastAIError,
)

from tests.fixtures_last_window import (
    data_long,
    data_single,
    data_wide,
    data_wide_seven,
    in_evaluation,
    long_ending_early,
    plan_long_foundation_eval,
    plan_long_multiseries_eval,
    plan_single_direct,
    plan_single_lgbm_eval,
    plan_single_ridge,
    plan_single_ridge_eval,
    plan_wide_foundation_eval,
    plan_wide_multiseries_eval,
    plan_wide_seven_eval,
    plans_single_without_lags,
    profile_quietly,
    profile_long,
    profile_single,
    profile_wide,
    profile_wide_seven,
    with_missing,
    with_missing_long,
)
from skforecast_ai import ForecastingAssistant

from tests.fixtures_assistant import df_no_sundays_long

_END_MESSAGE = (
    "ForecasterRecursiveMultiSeries does not predict a series that ends before "
    "the others, and when no series has a value there it starts the forecast "
    "earlier, so the metrics would compare other dates. Choose another "
    "`test_size`, or fill in those values."
)
_READS_RIDGE = (
    "ForecasterRecursive with Ridge cannot use them, so the forecast cannot run: "
    "its predictions would be missing. "
    "Either they are filled in, or the plan uses an estimator that "
    "accepts missing values (such as 'RandomForestRegressor')."
)
_READS_LGBM = (
    "LGBMRegressor treats them as missing values; check that they are meant "
    "to be missing."
)


# =============================================================================
# Tests: training partition of a single series
# =============================================================================
@pytest.mark.parametrize(
    "positions, date",
    [([4], "2023-02-26"), ([8], "2023-02-22")],
    ids=["last_training_date", "read_by_lag_5"],
)
def test_validate_evaluation_partition_InvalidInputError_when_ridge_reads_missing(
    positions, date
):
    """
    Test that a missing value of the training partition that a lag reads
    raises with an estimator that does not tolerate it (Ridge), and that the
    last training date is not a final row: the error is the one of the values
    read by the lags, not the one that asks to drop final rows.
    """
    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        f"last ones before the dates it predicts), has missing values ('y': 1 "
        f"value(s), such as '{date}'). {_READS_RIDGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        validate_evaluation_partition(
            data    = with_missing(data_single, positions),
            profile = profile_single,
            plan    = plan_single_ridge_eval,
        )

    assert exc_info.value.field == "data"
    assert exc_info.value.code == "invalid_argument"


def test_validate_evaluation_partition_UserWarning_when_lightgbm_reads_missing():
    """
    Test that the same missing value only warns with an estimator that
    tolerates missing values (LGBMRegressor).
    """
    warn_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('y': 1 "
        f"value(s), such as '2023-02-26'). {_READS_LGBM}"
    )
    with pytest.warns(UserWarning, match=warn_msg):
        validate_evaluation_partition(
            data    = with_missing(data_single, [4]),
            profile = profile_single,
            plan    = plan_single_lgbm_eval,
        )


@pytest.mark.parametrize(
    "positions",
    [[], [2], [20]],
    ids=["clean", "test_split", "far_in_the_past"],
)
def test_validate_evaluation_partition_no_error_when_no_missing_value_is_read(
    positions
):
    """
    Test that nothing is raised or warned when the target is complete, when
    the missing value is in the test split (left for `_check_holdout_target`)
    or when no lag reads it.
    """
    result = validate_evaluation_partition(
        data    = with_missing(data_single, positions),
        profile = profile_single,
        plan    = plan_single_ridge_eval,
    )

    assert result is None


@pytest.mark.parametrize(
    "plan, end_train, n_train, needed, reason, max_steps",
    [
        (
            plan_single_ridge, "2023-01-04", 4, 6,
            "more than its window size, 5", 54,
        ),
        (
            plan_single_direct, "2023-01-07", 7, 8,
            "its window size, 5, plus the 3 steps it is trained to predict", 27,
        ),
    ],
    ids=["recursive", "direct"],
)
def test_validate_evaluation_partition_InvalidInputError_when_training_partition_shorter_than_window(
    plan, end_train, n_train, needed, reason, max_steps
):
    """
    Test that a training partition too short to fit the forecaster (more
    observations than the window; for a direct forecaster, the window plus
    `steps`) is `insufficient_data` on `test_size`, with the longest horizon
    that fits in the 60 observations, instead of failing inside the script
    (V30).
    """
    err_msg = re.escape(
        f"The training partition of the evaluation, up to {end_train}, has "
        f"{n_train} observations, and {plan.forecaster} needs at least "
        f"{needed} ({reason}), so skforecast would fail. Evaluate a shorter "
        f"horizon (fewer `steps`, with `test_size` equal to them), fewer lags "
        f"or smaller window features."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        validate_evaluation_partition(
            data    = data_single,
            profile = profile_single,
            plan    = in_evaluation(plan, end_train),
        )

    assert exc_info.value.code == "insufficient_data"
    assert exc_info.value.field == "test_size"
    assert exc_info.value.hint == (
        f"Keeping the rest of the plan, at most {max_steps} `steps` fit: make a "
        f"plan with that horizon and pass the same number as `test_size`. "
        f"Otherwise use more data, fewer lags or smaller window features."
    )


def test_validate_evaluation_partition_no_check_when_plan_without_end_train():
    """
    Test that a plan in prediction mode (`end_train` is None) is not checked:
    the function returns before reading the data.
    """
    result = validate_evaluation_partition(
        data    = with_missing(data_single, [4]),
        profile = profile_single,
        plan    = plan_single_ridge,
    )

    assert result is None


def test_validate_evaluation_partition_no_error_when_end_train_has_other_time_zone():
    """
    Test that an `end_train` with a time zone on dates without one is not
    checked: the generated code fails on it with its own error.
    """
    plan = in_evaluation(plan_single_ridge, "2023-02-26 00:00:00+00:00")

    result = validate_evaluation_partition(
        data    = with_missing(data_single, [4]),
        profile = profile_single,
        plan    = plan,
    )

    assert result is None


def test_validate_evaluation_partition_InvalidInputError_when_dates_have_time_zone():
    """
    Test that `end_train`, written without a time zone, is read in the time
    zone of the dates: the missing value of the last training date is found.
    """
    data = data_single.copy()
    data["date"] = data["date"].dt.tz_localize("Europe/Madrid")
    profile = ForecastingAssistant().profile(
        data, target="y", date_column="date"
    ).data_profile
    data = with_missing(data, [4])

    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('y': 1 "
        f"value(s), such as '2023-02-26'). {_READS_RIDGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile,
            plan    = plan_single_ridge_eval,
        )


def test_validate_evaluation_partition_InvalidInputError_when_last_training_date_absent():
    """
    Test that a last training date missing from the data (a gap, not a NaN)
    is a missing value read by the lags: Ridge raises, and LGBMRegressor
    warns. A gap that no lag reads is accepted.
    """
    data = data_single[data_single["date"] != "2023-02-26"]

    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('y': 1 "
        f"value(s), such as '2023-02-26'). {_READS_RIDGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        validate_evaluation_partition(
            data    = data,
            profile = profile_single,
            plan    = plan_single_ridge_eval,
        )
    assert exc_info.value.field == "data"

    warn_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('y': 1 "
        f"value(s), such as '2023-02-26'). {_READS_LGBM}"
    )
    with pytest.warns(UserWarning, match=warn_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile_single,
            plan    = plan_single_lgbm_eval,
        )

    far = data_single[data_single["date"] != "2023-02-10"]
    result = validate_evaluation_partition(
        data    = far,
        profile = profile_single,
        plan    = plan_single_ridge_eval,
    )
    assert result is None


# =============================================================================
# Tests: ForecasterRecursiveMultiSeries
# =============================================================================
@pytest.mark.parametrize(
    "data, profile, plan",
    [
        (data_wide, profile_wide, plan_wide_multiseries_eval),
        (data_long, profile_long, plan_long_multiseries_eval),
    ],
    ids=["wide", "long"],
)
def test_validate_evaluation_partition_no_error_when_all_series_have_values(
    data, profile, plan
):
    """
    Test that complete series, with a value on the last training date and on
    the 7 test dates, are accepted.
    """
    result = validate_evaluation_partition(data=data, profile=profile, plan=plan)

    assert result is None


def test_validate_evaluation_partition_InvalidInputError_when_series_ends_early_wide():
    """
    Test that a series without a value on the last training date is named,
    with the field `test_size`, in wide format.
    """
    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1'. {_END_MESSAGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        validate_evaluation_partition(
            data    = with_missing(data_wide, [8], "item_1"),
            profile = profile_wide,
            plan    = plan_wide_multiseries_eval,
        )

    assert exc_info.value.field == "test_size"
    assert exc_info.value.code == "invalid_argument"


def test_validate_evaluation_partition_InvalidInputError_when_series_ends_early_long():
    """
    Test that a series without a value on the last training date is named in
    long format, whether its target is missing or its row is absent.
    """
    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1'. {_END_MESSAGE}"
    )
    absent = data_long.drop(
        index=data_long.index[
            (data_long["series"] == "item_1") & (data_long["date"] == "2012-04-22")
        ]
    )
    for data in (with_missing_long(data_long, "item_1", [8]), absent):
        with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
            validate_evaluation_partition(
                data    = data,
                profile = profile_long,
                plan    = plan_long_multiseries_eval,
            )

        assert exc_info.value.field == "test_size"


def test_validate_evaluation_partition_InvalidInputError_names_all_series_when_none_ends():
    """
    Test that every series is named when none has a value on the last training
    date, and that five are listed at most.
    """
    data = data_wide.copy()
    data.loc["2012-04-22"] = np.nan
    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1', 'item_2', 'item_3'. {_END_MESSAGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile_wide,
            plan    = plan_wide_multiseries_eval,
        )

    data = data_wide_seven.copy()
    data.loc["2023-02-22"] = np.nan
    err_msg = re.escape(
        "Some series have no value on the last training date (2023-02-22): "
        f"'s1', 's2', 's3', 's4', 's5' and 2 more. {_END_MESSAGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile_wide_seven,
            plan    = plan_wide_seven_eval,
        )


@pytest.mark.parametrize(
    "data, plan",
    [
        (with_missing(data_wide, [3], "item_2"), plan_wide_multiseries_eval),
        (with_missing_long(data_long, "item_2", [3, 5]),
         plan_long_multiseries_eval),
        (long_ending_early(data_long, "item_2", 3), plan_long_multiseries_eval),
        (with_missing(data_wide, list(range(1, 8)), "item_2"),
         plan_wide_multiseries_eval),
    ],
    ids=["wide", "long_missing", "long_ending_inside", "wide_without_test_values"],
)
def test_validate_evaluation_partition_no_error_when_test_split_missing(data, plan):
    """
    Test that test dates without a value of a series of
    ForecasterRecursiveMultiSeries are accepted, in wide and long format,
    whether the values are missing, the series ends inside the test split
    (long format, without rows) or has no value on any test date: the
    script leaves them out of the metrics of the series, as the backtesting
    of skforecast does.
    """
    result = validate_evaluation_partition(
        data=data, profile=profile_quietly(data), plan=plan
    )

    assert result is None


@pytest.mark.parametrize(
    "data, plan, missing",
    [
        (with_missing(data_wide, [3], "item_2"), plan_wide_multiseries_eval,
         "1 value(s), such as '2012-04-27'"),
        (with_missing_long(data_long, "item_2", [3]), plan_long_multiseries_eval,
         "1 value(s), such as '2012-04-27'"),
        (long_ending_early(data_long, "item_2", 3), plan_long_multiseries_eval,
         "3 value(s), such as '2012-04-27', '2012-04-28', '2012-04-29'"),
    ],
    ids=["wide", "long_missing", "long_ending_inside"],
)
def test_validate_evaluation_partition_SkforecastAIError_when_script_has_no_mask(
    data, plan, missing, monkeypatch
):
    """
    Test that a test date without a value of a series, with a script that
    would not leave it out of the metrics, is an internal error raised
    before running, in wide and long format (also for a long series whose
    rows end inside the test split, which the profile counts neither as a
    missing value nor as a missing timestamp): the profile of the data
    records them, so it never happens unless the condition of the mask and
    the data disagree.
    """
    monkeypatch.setattr(last_window_module, "holdout_masks_missing", lambda *_: False)

    err_msg = re.escape(
        f"The test split has dates without an observed value ('item_2': "
        f"{missing}), and the script of the evaluation does not leave them out "
        f"of the metrics: its profile does not record them. This is a bug of "
        f"skforecast-ai; please report it."
    )
    with pytest.raises(SkforecastAIError, match=f"^{err_msg}$") as exc_info:
        validate_evaluation_partition(
            data=data, profile=profile_quietly(data), plan=plan
        )

    assert type(exc_info.value) is SkforecastAIError
    assert exc_info.value.code == "internal_error"


def test_validate_evaluation_partition_SkforecastAIError_lists_five_series_at_most(
    monkeypatch,
):
    """
    Test that the internal error of a script without the mask lists five
    series at most.
    """
    data = data_wide_seven.copy()
    data.iloc[-3] = np.nan
    monkeypatch.setattr(last_window_module, "holdout_masks_missing", lambda *_: False)

    err_msg = re.escape(
        "The test split has dates without an observed value ("
        + "; ".join(
            f"'s{number}': 1 value(s), such as '2023-02-27'"
            for number in range(1, 6)
        )
        + "; and 2 more series), and the script of the evaluation does not "
        "leave them out of the metrics"
    )
    with pytest.raises(SkforecastAIError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile_quietly(data),
            plan    = plan_wide_seven_eval,
        )


def test_validate_evaluation_partition_DataContentError_when_no_series_has_test_values():
    """
    Test that a test split without a value in any series is rejected with its
    dates and the field `test_size`: no metric can be computed, as
    skforecast raises in a backtest.
    """
    data = data_wide_seven.copy()
    data.iloc[-7:] = np.nan

    err_msg = re.escape(
        "No series has an observed value on the 7 dates of the test split "
        "('2023-02-23', '2023-02-24', '2023-02-25', '2023-02-26', '2023-02-27' "
        "and 2 more), counting the missing timestamps, so no metric can be "
        "computed. Choose a `test_size` whose test dates reach dates with "
        "values, or impute the target."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$") as exc_info:
        validate_evaluation_partition(
            data    = data,
            profile = profile_quietly(data),
            plan    = plan_wide_seven_eval,
        )

    assert (exc_info.value.code, exc_info.value.field) == (
        "invalid_argument", "test_size"
    )


def test_validate_evaluation_partition_DataContentError_names_closed_days():
    """
    Test that a test split without a value in any series whose dates all
    fall on days of the week without any value in the series (two shops
    closed on Sundays) is reported with those days and the advice of filling
    them with 0 if the business is closed, after asking the user.
    """
    assistant = ForecastingAssistant()
    kwargs = {"target": "sales", "date_column": "date", "series_id_column": "shop"}
    profile = assistant.profile(df_no_sundays_long, **kwargs)
    plan = in_evaluation(
        assistant.plan(
            profile,
            steps      = 1,
            forecaster = "ForecasterRecursiveMultiSeries",
            estimator  = "Ridge",
            lags       = [1, 7],
        ),
        "2023-12-16",
    )

    err_msg = re.escape(
        "No series has an observed value on the 1 date of the test split "
        "('2023-12-17'), counting the missing timestamps, so no metric can be "
        "computed. All of them fall on Sundays, when those series never have a "
        "value. If the business is closed on Sundays, fill them with 0 in the "
        "data, after asking the user; otherwise, choose a `test_size` whose "
        "test dates reach dates with values."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$"):
        validate_evaluation_partition(
            data=df_no_sundays_long, profile=profile.data_profile, plan=plan
        )


def test_validate_evaluation_partition_InvalidInputError_series_end_before_test_split():
    """
    Test that the series that end early are reported before the missing values
    of the test split.
    """
    data = with_missing(with_missing(data_wide, [3], "item_2"), [8], "item_1")
    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1'. {_END_MESSAGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile_wide,
            plan    = plan_wide_multiseries_eval,
        )


def test_validate_evaluation_partition_no_error_when_series_without_values_up_to_end():
    """
    Test that a series without any value up to the end of training is left to
    `validate_series_lengths`, which names it with its own message.
    """
    data = data_wide.copy()
    data["item_3"] = data["item_3"].where(data.index > "2012-04-22")

    result = validate_evaluation_partition(
        data    = data,
        profile = profile_wide,
        plan    = plan_wide_multiseries_eval,
    )

    assert result is None


def test_validate_evaluation_partition_InvalidInputError_when_multiseries_reads_missing():
    """
    Test that the missing values that the lags of a multiseries forecaster
    read in the training partition raise as in prediction mode.
    """
    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values "
        "('item_1': 1 value(s), such as '2012-04-21'). "
        "ForecasterRecursiveMultiSeries with Ridge cannot use them, so the "
        "forecast cannot run: its predictions would be missing. "
        "Either they are filled in, or the plan uses an estimator that "
        "accepts missing values (such as 'LGBMRegressor')."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = with_missing(data_wide, [9], "item_1"),
            profile = profile_wide,
            plan    = plan_wide_multiseries_eval,
        )


def test_validate_evaluation_partition_InvalidInputError_when_dates_have_time_zone_multiseries():
    """
    Test that the checks of a multiseries forecaster read `end_train` in the
    time zone of a tz-aware index.
    """
    data = data_wide.copy()
    data.index = data.index.tz_localize("Europe/Madrid")
    profile = ForecastingAssistant().profile(
        data, target=list(data.columns)
    ).data_profile
    data = with_missing(data, [8], "item_1")

    err_msg = re.escape(
        "Some series have no value on the last training date (2012-04-22): "
        f"'item_1'. {_END_MESSAGE}"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        validate_evaluation_partition(
            data    = data,
            profile = profile,
            plan    = plan_wide_multiseries_eval,
        )


# =============================================================================
# Tests: ForecasterFoundation on several series
# =============================================================================
@pytest.mark.parametrize(
    "data, profile, plan",
    [
        (
            with_missing(data_wide, list(range(1, 11)), "item_2"),
            profile_wide, plan_wide_foundation_eval,
        ),
        (
            long_ending_early(data_long, "item_2", 10),
            profile_long, plan_long_foundation_eval,
        ),
    ],
    ids=["wide", "long"],
)
def test_validate_evaluation_partition_no_error_when_foundation_series_ends_early(
    data, profile, plan
):
    """
    Test that a series that ends before the test split (its last value is
    on 2012-04-19, the test dates go from 2012-04-23 to 2012-04-29) is
    accepted for a ForecasterFoundation plan, in wide format (missing
    values) and in long format (no rows): the script measures it on no
    test date, with missing metrics and `n_evaluated` 0, as the
    backtesting of skforecast does.
    """
    result = validate_evaluation_partition(
        data=data, profile=profile_quietly(data), plan=plan
    )

    assert result is None


@pytest.mark.parametrize(
    "data, plan",
    [
        (with_missing(data_wide, [1, 2, 3], "item_2"), plan_wide_foundation_eval),
        (with_missing_long(data_long, "item_2", [1, 2, 3]),
         plan_long_foundation_eval),
        (long_ending_early(data_long, "item_2", 3), plan_long_foundation_eval),
    ],
    ids=["wide", "long_missing", "long_absent"],
)
def test_validate_evaluation_partition_no_error_when_foundation_test_split_missing(
    data, plan
):
    """
    Test that a series of a ForecasterFoundation plan without a value on
    some test dates (the last 3) is accepted, whether the values are missing
    or the series ends inside the test split: the script leaves them out of
    the metrics of the series.
    """
    result = validate_evaluation_partition(
        data=data, profile=profile_quietly(data), plan=plan
    )

    assert result is None


@pytest.mark.parametrize(
    "data, profile, plan",
    [
        (data_wide, profile_wide, plan_wide_foundation_eval),
        (data_long, profile_long, plan_long_foundation_eval),
        (
            with_missing(data_wide, [8, 9], "item_1"),
            profile_wide, plan_wide_foundation_eval,
        ),
        (
            with_missing_long(data_long, "item_1", [8, 9]),
            profile_long, plan_long_foundation_eval,
        ),
        (
            data_long.drop(
                index=data_long.index[
                    (data_long["series"] == "item_1")
                    & (data_long["date"] == "2012-04-22")
                ]
            ),
            profile_long, plan_long_foundation_eval,
        ),
    ],
    ids=[
        "wide_complete", "long_complete", "wide_missing", "long_missing",
        "long_absent",
    ],
)
def test_validate_evaluation_partition_no_error_when_foundation_training_has_missing(
    data, profile, plan
):
    """
    Test that a ForecasterFoundation plan is accepted with complete series
    and with a series without a value on the last training date
    (2012-04-22), which ForecasterRecursiveMultiSeries rejects: the model
    takes the missing values of the training partition as they are and
    predicts the test dates.
    """
    result = validate_evaluation_partition(data=data, profile=profile, plan=plan)

    assert result is None


def test_validate_evaluation_partition_no_check_when_foundation_single_series():
    """
    Test that a ForecasterFoundation plan on a single series is not checked
    here (forecast() checks its test dates with `_check_holdout_target`).
    """
    plan = in_evaluation(plans_single_without_lags["foundation"], "2023-02-26")

    result = validate_evaluation_partition(
        data    = with_missing(data_single, [2]),
        profile = profile_single,
        plan    = plan,
    )

    assert result is None


def test_validate_evaluation_partition_DataContentError_when_lag_reads_missing():
    """
    Test that the error for a missing value of the training partition that
    a lag reads is a DataContentError, the class that tells a problem of
    the content of the data from an argument to correct, with the code and
    the field of an InvalidInputError.
    """
    err_msg = re.escape(
        "The last window of the target, the values the forecast starts from (the "
        "last ones before the dates it predicts), has missing values ('y': 1 "
        "value(s), such as '2023-02-26'). ForecasterRecursive with Ridge "
        "cannot use them, so the forecast cannot run: "
        "its predictions would be missing. Either they "
        "are filled in, or the plan uses an estimator that accepts missing "
        "values (such as 'RandomForestRegressor')."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        validate_evaluation_partition(
            data    = with_missing(data_single, [4]),
            profile = profile_single,
            plan    = plan_single_ridge_eval,
        )

    assert type(exc_info.value) is DataContentError
    assert (exc_info.value.code, exc_info.value.field) == (
        "invalid_argument", "data"
    )
