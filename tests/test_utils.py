# Unit test _utils

import re
import threading
import urllib.error
import warnings
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
import pandas as pd

from skforecast.model_selection import TimeSeriesFold

from skforecast_ai._utils import (
    _check_cv_matches_profile,
    _dialect_read,
    _check_evaluated_target,
    _check_holdout_target,
    _check_plan_matches_profile,
    _check_feature_name_collisions,
    _apply_interval_to_plan,
    _strip_code_blocks,
    _resolve_data_and_target,
    _resolve_inputs_with_profile,
    _validate_max_window_size,
    _validate_task_input,
    _data_path_of_run,
    _with_data_path,
    encoding_notes,
    profile_structure,
    same_period,
    structure_differences,
)
from skforecast_ai import _utils as utils_module
from skforecast_ai import ForecastingAssistant
from skforecast_ai.exceptions import (
    DataContentError,
    DataNotFoundError,
    InvalidInputError,
    SkforecastAIError,
)
from skforecast_ai.profiling import create_data_profile
from skforecast_ai.profiling.csv_dialect import (
    ENCODING_HINT,
    CsvSample,
    cp1252_note,
)
from skforecast_ai.profiling.data_profile import DAYFIRST_HINT
from skforecast_ai.schemas import DataProfile, ForecastPlan

from tests.fixtures_csv_dialect import df_dialect, df_dialect_monthly, write_cp1252

from tests.fixtures_assistant import (
    df_categorical_exog,
    df_day_first,
    df_multi_long,
    df_multi_wide,
    df_no_exog,
    df_no_sundays,
    df_range_index,
    df_single,
    series_single,
)
from tests.fixtures_datasets import df_h2o, df_h2o_text, df_items_sales_wide


# =============================================================================
# _strip_code_blocks
# =============================================================================
@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "Some text\n```python\nprint('hello')\n```\nMore text",
            "Some text\n"
            "(See `result.code` for the validated implementation.)\n"
            "More text",
        ),
        (
            "Intro\n```python\ncode1\n```\nMiddle\n```bash\ncode2\n```\nEnd",
            "Intro\n"
            "(See `result.code` for the validated implementation.)\n"
            "Middle\n"
            "(See `result.code` for the validated implementation.)\n"
            "End",
        ),
        (
            "Before\n```\nsome code\n```\nAfter",
            "Before\n"
            "(See `result.code` for the validated implementation.)\n"
            "After",
        ),
    ],
    ids=["single_block", "multiple_blocks", "no_language_specifier"],
)
def test_strip_code_blocks_output_when_code_blocks_present(text, expected):
    """
    Test that fenced code blocks are replaced with the pointer text.
    """
    result = _strip_code_blocks(text)
    assert result == expected


@pytest.mark.parametrize(
    "text",
    [
        "Just plain text without any code blocks.",
        "",
    ],
    ids=["plain_text", "empty_string"],
)
def test_strip_code_blocks_output_when_no_code_blocks(text):
    """
    Test that text without code blocks is returned unchanged.
    """
    result = _strip_code_blocks(text)
    assert result == text


# =============================================================================
# _resolve_data_and_target
# =============================================================================
def test_resolve_data_and_target_output_when_named_series():
    """
    Test that a named Series is framed and its name is used as the target.
    """
    index = pd.date_range("2020-01-01", periods=5, freq="D")
    series = pd.Series([1, 2, 3, 4, 5], index=index, name="sales")

    data, target = _resolve_data_and_target(series, target=None)

    assert isinstance(data, pd.DataFrame)
    assert target == "sales"
    assert list(data.columns) == ["sales"]
    pd.testing.assert_index_equal(data.index, index)


def test_resolve_data_and_target_output_when_named_series_matching_target():
    """
    Test that providing a target matching the Series name is accepted.
    """
    series = pd.Series([1, 2, 3], name="sales")

    data, target = _resolve_data_and_target(series, target="sales")

    assert target == "sales"
    assert list(data.columns) == ["sales"]


def test_resolve_data_and_target_warns_and_uses_y_when_series_unnamed():
    """
    Test that an unnamed Series triggers a warning and uses 'y' as target.
    """
    series = pd.Series([1, 2, 3])

    with pytest.warns(UserWarning, match="using 'y'"):
        data, target = _resolve_data_and_target(series, target=None)

    assert target == "y"
    assert list(data.columns) == ["y"]


def test_resolve_data_and_target_raises_when_target_mismatch_series_name():
    """
    Test that a target not matching the Series name raises ValueError.
    """
    series = pd.Series([1, 2, 3], name="sales")

    with pytest.raises(ValueError, match="must match the Series name"):
        _resolve_data_and_target(series, target="revenue")


def test_resolve_data_and_target_raises_when_dataframe_and_target_none():
    """
    Test that a DataFrame input with target=None raises ValueError.
    """
    df = pd.DataFrame({"sales": [1, 2, 3]})

    with pytest.raises(ValueError, match="`target` is required"):
        _resolve_data_and_target(df, target=None)


def test_resolve_data_and_target_output_when_dataframe_passthrough():
    """
    Test that a DataFrame input is returned unchanged with the given target.
    """
    df = pd.DataFrame({"sales": [1, 2, 3], "promo": [0, 1, 0]})

    data, target = _resolve_data_and_target(df, target="sales")

    assert target == "sales"
    pd.testing.assert_frame_equal(data, df)


@pytest.mark.parametrize(
    "path_type",
    [str, Path],
    ids=["str_path", "Path_object"],
)
def test_resolve_data_and_target_output_when_csv_path(tmp_path, path_type):
    """
    Test that a CSV file path (str or Path) is loaded into a DataFrame.
    """
    csv_path = tmp_path / "test_data.csv"
    df = pd.DataFrame({
        "date": ["2020-01-01", "2020-01-02", "2020-01-03"],
        "value": [10, 20, 30],
    })
    df.to_csv(csv_path, index=False)

    data, target = _resolve_data_and_target(path_type(csv_path), target="value")

    assert isinstance(data, pd.DataFrame)
    assert target == "value"
    assert "date" in data.columns
    assert "value" in data.columns
    assert len(data) == 3


@pytest.mark.parametrize(
    "path_type",
    [str, Path],
    ids=["str_path", "Path_object"],
)
def test_resolve_data_and_target_raises_when_csv_path_not_found(tmp_path, path_type):
    """
    Test that a clear FileNotFoundError is raised when the CSV path doesn't exist.
    """
    missing_path = tmp_path / "nonexistent.csv"
    with pytest.raises(FileNotFoundError, match="CSV file not found"):
        _resolve_data_and_target(path_type(missing_path), target="value")


def test_resolve_data_and_target_parses_date_column(tmp_path):
    """
    Test that a date column in a CSV is detected and parsed as datetime.
    """
    csv_path = tmp_path / "test_data.csv"
    df = pd.DataFrame({
        "date": ["2020-01-01", "2020-01-02", "2020-01-03"],
        "value": [10, 20, 30],
    })
    df.to_csv(csv_path, index=False)

    data, _ = _resolve_data_and_target(csv_path, target="value")

    assert pd.api.types.is_datetime64_any_dtype(data["date"])


def test_resolve_data_and_target_passes_date_column_to_csv_loader(tmp_path):
    """
    Test that `date_column` reaches the CSV loader: a column of dates with
    empty cells before the date column ('contract_end') is left as text
    with a warning without it, and without a warning with it.
    """
    df = df_h2o_text.copy()
    df.insert(0, "contract_end", df["date"])
    df.loc[list(range(10)), "contract_end"] = None
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    warn_msg = re.escape(
        "The dates of column 'contract_end' have 10 empty cell(s)"
    )
    with pytest.warns(UserWarning, match=warn_msg):
        data_without, _ = _resolve_data_and_target(csv_path, target="x")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        data_with, _ = _resolve_data_and_target(
                           data        = csv_path,
                           target      = "x",
                           date_column = "date",
                       )

    for data in (data_without, data_with):
        assert pd.api.types.is_string_dtype(data["contract_end"].dtype)
        assert pd.api.types.is_datetime64_any_dtype(data["date"])


def test_resolve_data_and_target_ValueError_when_csv_date_column_has_empty_cell(
    tmp_path
):
    """
    Test that the `date_column` of a CSV with an empty cell raises, without
    the advice to pass `date_column`.
    """
    df = df_h2o_text.copy()
    df.loc[100, "date"] = None
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' have 1 empty cell(s), at row position(s) "
        "100 (counting from 0, header excluded): every row needs a date. Fill "
        "in or drop those rows."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$"):
        _resolve_data_and_target(csv_path, target="x", date_column="date")


@pytest.mark.parametrize(
    "dayfirst, expected_dates, expected_format",
    [
        (True, ["2018-01-01", "2018-02-01", "2018-03-01"], "%d/%m/%Y"),
        (False, ["2018-01-01", "2018-01-02", "2018-01-03"], "%m/%d/%Y"),
    ],
    ids=["day_first", "month_first"],
)
def test_resolve_data_and_target_output_when_dayfirst_and_ambiguous_dates(
    tmp_path, dayfirst, expected_dates, expected_format
):
    """
    Test that `dayfirst` gives the order of the dates of a CSV whose dates
    all read in both (the first of every month, '01/02/2018'): day first
    reads the months of the year, month first the days of January. The
    format the file was read with is kept with its dialect.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)

    data, target = _resolve_data_and_target(
                       data     = csv_path,
                       target   = "y",
                       dayfirst = dayfirst,
                   )

    assert target == "y"
    assert data["date"].iloc[:3].tolist() == [
        pd.Timestamp(date) for date in expected_dates
    ]
    assert utils_module._READ_CSV_DIALECT.get() == (
        str(csv_path), ",", ".", None, expected_format, (), "utf-8"
    )


def test_resolve_data_and_target_InvalidInputError_when_dates_in_both_orders(
    tmp_path,
):
    """
    Test that dates of a CSV that read both day first and month first and
    are regular in both orders (three months, daily month first) are never
    guessed: without `dayfirst` the read raises with the code
    'data_unreadable', the field 'data' and the hint that names `dayfirst`.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.head(3).to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' read both day first and month first: no "
        "day is after the 12th, so '01/02/2018' may be '2018-02-01' or "
        "'2018-01-02', and both readings have a regular frequency ('MS' day "
        "first and 'D' month first), so the order is not guessed. Profile the "
        "file saying which it is, with `dayfirst`."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$") as exc_info:
        _resolve_data_and_target(data=csv_path, target="y", date_column="date")

    assert exc_info.value.code == "data_unreadable"
    assert exc_info.value.field == "data"
    assert exc_info.value.hint == DAYFIRST_HINT


@pytest.mark.parametrize(
    "date_format, expected_first_dates",
    [
        ("%d/%m/%Y", ["2018-01-01", "2018-02-01"]),
        ("%m/%d/%Y", ["2018-01-01", "2018-01-02"]),
    ],
    ids=["day_first", "month_first"],
)
def test_resolve_data_and_target_output_when_date_format_and_ambiguous_dates(
    tmp_path, date_format, expected_first_dates
):
    """
    Test that the format recorded by a profile of the data decides the order
    of the dates of a CSV that read in both, as `dayfirst` does.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)

    data, _ = _resolve_data_and_target(
                  data        = csv_path,
                  target      = "y",
                  date_format = date_format,
              )

    assert data["date"].iloc[:2].tolist() == [
        pd.Timestamp(date) for date in expected_first_dates
    ]
    assert utils_module._READ_CSV_DIALECT.get()[4] == date_format


def test_resolve_data_and_target_output_when_day_first_dates_tell_order(
    tmp_path,
):
    """
    Test that dates with a day after the 12th are read day first without
    `dayfirst` (only that order reads every date) and the file records the
    format '%d/%m/%Y', also when `dayfirst` says so; ISO 8601 dates record no
    format, whatever `dayfirst` says.
    """
    day_first_path = tmp_path / "day_first.csv"
    iso_path = tmp_path / "iso.csv"
    df_day_first.to_csv(day_first_path, index=False)
    df_single.to_csv(iso_path, index=False)

    data, _ = _resolve_data_and_target(day_first_path, target="y")
    recorded = utils_module._READ_CSV_DIALECT.get()[4]
    _resolve_data_and_target(day_first_path, target="y", dayfirst=True)
    recorded_given = utils_module._READ_CSV_DIALECT.get()[4]
    _resolve_data_and_target(iso_path, target="sales")
    recorded_iso = utils_module._READ_CSV_DIALECT.get()[4]
    _resolve_data_and_target(iso_path, target="sales", dayfirst=True)
    recorded_iso_given = utils_module._READ_CSV_DIALECT.get()[4]

    assert data["date"].iloc[[0, 1, -1]].tolist() == [
        pd.Timestamp("2020-12-03"),
        pd.Timestamp("2020-12-04"),
        pd.Timestamp("2021-01-31"),
    ]
    assert recorded == "%d/%m/%Y"
    assert recorded_given == "%d/%m/%Y"
    assert recorded_iso is None
    assert recorded_iso_given is None


def test_resolve_data_and_target_InvalidInputError_when_dayfirst_contradicts(
    tmp_path,
):
    """
    Test that `dayfirst=False` on dates that only read day first (a day
    after the 12th) raises with the field 'dayfirst', quoting a date that
    does not read month first.
    """
    csv_path = tmp_path / "day_first.csv"
    df_day_first.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "`dayfirst` is False, but the dates of column 'date' do not read month "
        "first: '13/12/2020' only reads day first. Leave `dayfirst` out to "
        "tell the order from the dates."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$") as exc_info:
        _resolve_data_and_target(
            data        = csv_path,
            target      = "y",
            date_column = "date",
            dayfirst    = False,
        )

    assert exc_info.value.field == "dayfirst"
    assert exc_info.value.hint == (
        "Leave `dayfirst` out, so the order is told from the dates."
    )


def test_resolve_data_and_target_keeps_date_notes_when_order_told_from_regularity(
    tmp_path,
):
    """
    Test that the dates of a CSV that read in both orders and are regular in
    only one (four years of monthly dates written day first) are read in it,
    and the note that says so is kept with the dialect of the file, for the
    profile.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)

    data, _ = _resolve_data_and_target(data=csv_path, target="y")

    assert data["date"].iloc[:2].tolist() == [
        pd.Timestamp("2018-01-01"), pd.Timestamp("2018-02-01")
    ]
    read = _dialect_read(str(csv_path))
    assert read.date_format == "%d/%m/%Y"
    assert len(read.notes) == 1
    assert read.notes[0].startswith(
        "The dates of column 'date' read both day first and month first (no "
        "day is after the 12th): they were read day first"
    )


def test_resolve_data_and_target_ignores_dayfirst_when_data_in_memory():
    """
    Test that `dayfirst` is ignored for data passed in memory, which is
    returned as it is (its text dates are not read here).
    """
    data, target = _resolve_data_and_target(
                       data     = df_dialect_monthly,
                       target   = "y",
                       dayfirst = True,
                   )

    assert data is df_dialect_monthly
    assert target == "y"


def test_dialect_read_output_when_file_was_read(tmp_path):
    """
    Test that the dialect of the last CSV read is its separator, decimal
    mark, thousands separator, the format of its dates, the notes on how it
    was read (none for UTF-8 when `dayfirst` gives the order) and its
    encoding, for the path it was recorded with, and None but for no notes
    for another path or for the placeholder of data passed in memory.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)

    _resolve_data_and_target(data=csv_path, target="y", dayfirst=True)

    assert _dialect_read(str(csv_path)) == (
        ",", ".", None, "%d/%m/%Y", (), "utf-8"
    )
    assert _dialect_read(str(tmp_path / "other.csv")) == (
        None, None, None, None, (), None
    )
    assert _dialect_read("data.csv") == (None, None, None, None, (), None)


# =============================================================================
# _resolve_inputs_with_profile
# =============================================================================
profile_single = ForecastingAssistant().profile(
    data=df_single, target="sales", date_column="date"
)


def test_resolve_inputs_with_profile_delegates_when_no_profile():
    """
    Test that without a profile the inputs are resolved as before, so a
    DataFrame still requires an explicit target.
    """
    data, target, date_column, series_id_column = _resolve_inputs_with_profile(
        df_single, "sales", "date", None, profile=None
    )
    assert target == "sales"
    assert date_column == "date"
    assert series_id_column is None
    assert data is df_single

    with pytest.raises(ValueError, match="`target` is required"):
        _resolve_inputs_with_profile(df_single, None, None, None, profile=None)


def test_resolve_inputs_with_profile_fills_missing_values_from_profile():
    """
    Test that target, date_column and series_id_column default to the
    values recorded in the profile when they are not given.
    """
    _, target, date_column, series_id_column = _resolve_inputs_with_profile(
        df_single, None, None, None, profile=profile_single
    )

    assert target == "sales"
    assert date_column == "date"
    assert series_id_column is None


def test_resolve_inputs_with_profile_accepts_matching_values():
    """
    Test that explicit values equal to the recorded ones are accepted.
    """
    _, target, date_column, _ = _resolve_inputs_with_profile(
        df_single, "sales", "date", None, profile=profile_single
    )

    assert target == "sales"
    assert date_column == "date"


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"target": "other"}, "`target` 'other' does not match the target"),
        ({"date_column": "other"}, "`date_column` 'other' does not match"),
        ({"series_id_column": "id"}, "`series_id_column` 'id' does not match"),
    ],
    ids=["target", "date_column", "series_id_column"],
)
def test_resolve_inputs_with_profile_raises_when_value_conflicts(kwargs, match):
    """
    Test that a value different from the one recorded in the profile
    raises ValueError instead of being silently ignored.
    """
    args = {"target": None, "date_column": None, "series_id_column": None}
    args.update(kwargs)

    with pytest.raises(ValueError, match=match):
        _resolve_inputs_with_profile(
            df_single,
            args["target"],
            args["date_column"],
            args["series_id_column"],
            profile=profile_single,
        )


def test_resolve_inputs_with_profile_raises_when_columns_missing_in_data():
    """
    Test that data lacking a column the profile was built from fails
    early with a readable message, rather than inside the executed script.
    """
    with pytest.raises(ValueError, match=re.escape("column(s) ['sales']")):
        _resolve_inputs_with_profile(
            df_single.drop(columns=["sales"]), None, None, None,
            profile=profile_single,
        )


@pytest.mark.parametrize(
    "ids, expected_ids",
    [
        (None, None),
        ({"store_a": 1, "store_b": 10}, {"store_a": "1", "store_b": "10"}),
    ],
    ids=["text_ids", "integer_ids"],
)
@pytest.mark.parametrize("with_profile", [False, True], ids=["no_profile", "profile"])
def test_resolve_inputs_with_profile_output_when_multiindex(
    with_profile, ids, expected_ids
):
    """
    Test that long-format data indexed by a (series_id, date) MultiIndex is
    returned with its levels as columns of the same name, as profiling reads
    them and as the script reads the frame saved with `to_csv()`, that
    integer ids of the level become text as the ids of a column do, and that
    the date and series id columns come from the levels without a profile
    and from the profile with one.
    """
    data = df_multi_long
    expected = df_multi_long[["series_id", "date", "value"]]
    if ids is not None:
        data = data.assign(series_id=data["series_id"].map(ids))
        expected = expected.assign(series_id=expected["series_id"].map(expected_ids))
    data = data.set_index(["series_id", "date"])
    profile = (
        ForecastingAssistant().profile(data=data, target="value")
        if with_profile
        else None
    )

    data_df, target, date_column, series_id_column = _resolve_inputs_with_profile(
        data, "value", None, None, profile=profile
    )

    pd.testing.assert_frame_equal(data_df, expected)
    assert target == "value"
    assert date_column == "date"
    assert series_id_column == "series_id"


def test_resolve_inputs_with_profile_output_when_series_input():
    """
    Test that a pandas Series takes its target from its name and that a
    name different from the profile's target is rejected.
    """
    profile = ForecastingAssistant().profile(data=series_single)

    _, target, _, _ = _resolve_inputs_with_profile(
        series_single, None, None, None, profile=profile
    )
    assert target == "sales"

    with pytest.raises(ValueError, match="does not match the target"):
        _resolve_inputs_with_profile(
            series_single.rename("other"), None, None, None, profile=profile
        )


# =============================================================================
# Task-aware observation-count helpers
# =============================================================================
def _make_profile(
    series_lengths, frequency="D", n_series=None, **long_format
):
    """
    Build a minimal DataProfile for task input validation tests; pass
    `data_format`, `date_column` and `series_id_column` for long format.
    """
    return DataProfile(
        n_series=n_series if n_series is not None else len(series_lengths),
        series_lengths=series_lengths,
        target="value",
        index_type="datetime",
        frequency=frequency,
        **long_format,
    )


@pytest.mark.parametrize(
    "task_type",
    ["single_series", "statistical", "baseline"],
)
def test_validate_task_input_raises_when_single_task_with_multiple_series(
    task_type,
):
    """
    Test _validate_task_input raises ValueError when a single-series task
    receives more than one series.
    """
    profile = _make_profile({"A": {"length": 100}, "B": {"length": 100}})
    with pytest.raises(ValueError, match="supports a single series only"):
        _validate_task_input(profile, task_type)


def test_validate_task_input_raises_when_multivariate_unequal_lengths():
    """
    Test _validate_task_input raises ValueError when a multivariate task
    receives series of different lengths.
    """
    profile = _make_profile({"A": {"length": 100}, "B": {"length": 80}})
    with pytest.raises(ValueError, match="same length"):
        _validate_task_input(profile, "multivariate")


def test_validate_task_input_passes_when_multivariate_wide_series_start_late():
    """
    Test _validate_task_input accepts a multivariate task on wide data whose
    series have different lengths: they share the rows of the frame, and a
    series that starts late only has missing values at its start, as before
    the profile counted each wide series from its first value.
    """
    profile = _make_profile(
        {"A": {"length": 100}, "B": {"length": 80}}, data_format="wide"
    )

    assert _validate_task_input(profile, "multivariate") is None


def test_validate_task_input_passes_when_valid():
    """
    Test _validate_task_input accepts compatible inputs (single-series
    task with one series; multivariate with equal lengths; foundation with
    one or several series, of equal or different lengths).
    """
    single = _make_profile({"value": {"length": 100}}, n_series=1)
    multivariate = _make_profile({"A": {"length": 100}, "B": {"length": 100}})
    uneven = _make_profile({"A": {"length": 100}, "B": {"length": 80}})

    assert _validate_task_input(single, "single_series") is None
    assert _validate_task_input(multivariate, "multivariate") is None
    assert _validate_task_input(single, "foundation") is None
    assert _validate_task_input(uneven, "foundation") is None


_LONG = {"data_format": "long", "series_id_column": "series"}


def test_validate_task_input_InvalidInputError_when_multivariate_long_format():
    """
    Test that ForecasterDirectMultiVariate is rejected on long-format data
    with several series: its script failed in every mode, with or without
    exogenous variables.
    """
    profile = _make_profile(
        {"A": {"length": 100}, "B": {"length": 100}},
        date_column="date", **_LONG,
    )

    err_msg = re.escape(
        "ForecasterDirectMultiVariate cannot forecast long-format data with "
        "several series. Use 'ForecasterRecursiveMultiSeries', or pass the "
        "series as columns (wide format) with `target` naming them."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _validate_task_input(profile, "multivariate")
    assert exc_info.value.field == "forecaster"


def test_validate_task_input_InvalidInputError_when_multivariate_long_format_single_series():
    """
    Test that ForecasterDirectMultiVariate is rejected on long-format data
    with a single series too: its level is the target column, which is not
    one of the series.
    """
    profile = _make_profile(
        {"A": {"length": 100}}, n_series=1, date_column="date", **_LONG,
    )

    err_msg = re.escape(
        "ForecasterDirectMultiVariate cannot forecast long-format data with a "
        "single series. Use a single-series forecaster (e.g. "
        "'ForecasterRecursive')."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _validate_task_input(profile, "multivariate")

    assert exc_info.value.field == "forecaster"


@pytest.mark.parametrize("task_type", ["multi_series", "foundation"])
def test_validate_task_input_InvalidInputError_when_long_format_without_date_column(
    task_type,
):
    """
    Test that long-format data with several series and no date column (dated
    by its index) is rejected for the forecasters that split it into series:
    the script read a 'datetime' column that does not exist.
    """
    profile = _make_profile(
        {"A": {"length": 100}, "B": {"length": 100}}, **_LONG
    )

    err_msg = re.escape(
        "Long-format data with several series needs its dates in a column, "
        "named by `date_column`, which the generated script reads to split the "
        "series. With the dates in the index, move them to a column with "
        "`data.reset_index()`."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _validate_task_input(profile, task_type)
    assert exc_info.value.field == "date_column"


def test_validate_task_input_passes_when_long_format_single_series_without_date_column():
    """
    Test that long-format data with a single series dated by its index is
    accepted: its script works.
    """
    profile = _make_profile({"A": {"length": 100}}, n_series=1, **_LONG)

    assert _validate_task_input(profile, "single_series") is None
    assert _validate_task_input(profile, "foundation") is None



@pytest.mark.parametrize(
    "task_type, forecaster",
    [
        ("multi_series", "ForecasterRecursiveMultiSeries"),
        ("multivariate", "ForecasterDirectMultiVariate"),
    ],
)
def test_validate_task_input_InvalidInputError_when_multi_series_task_with_single_series(
    task_type, forecaster
):
    """
    Test that a multi-series task (ForecasterRecursiveMultiSeries or
    ForecasterDirectMultiVariate) is rejected on single-format data with one
    series: its generated script always failed. The error points at the
    `forecaster` and says how to pass several series.
    """
    profile = _make_profile({"value": {"length": 100}}, n_series=1)

    err_msg = re.escape(
        f"{forecaster} forecasts several series, but the data has a single "
        f"series (target 'value'). Use a single-series forecaster "
        f"(e.g. 'ForecasterRecursive'), or pass several series: a list of "
        f"target columns, or `series_id_column` for long format."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _validate_task_input(profile, task_type)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "forecaster"


def test_validate_task_input_passes_when_multi_series_task_with_several_series():
    """
    Test that the multi-series tasks accept wide-format data with several
    series.
    """
    profile = _make_profile({"A": {"length": 100}, "B": {"length": 100}})

    assert _validate_task_input(profile, "multi_series") is None
    assert _validate_task_input(profile, "multivariate") is None


# =============================================================================
# _validate_max_window_size
# =============================================================================
@pytest.mark.parametrize(
    "lags, window_features",
    [
        (33, None),
        ([1, 2, 33], None),
        (None, [{"stats": ["mean"], "window_size": 33}]),
        ([1, 7], [{"stats": ["mean"], "window_size": 33}]),
    ],
    ids=lambda value: f"{value!r}",
)
def test_validate_max_window_size_passes_when_within_budget(lags, window_features):
    """
    Test that lags and window sizes spanning up to 33% of the observations
    (33 of 100) pass the data budget check.
    """
    assert _validate_max_window_size(lags, window_features, 100) is None


@pytest.mark.parametrize(
    "lags, window_features",
    [
        (34, None),
        ([1, 2, 34], None),
        (None, [{"stats": ["mean"], "window_size": 34}]),
    ],
    ids=lambda value: f"{value!r}",
)
def test_validate_max_window_size_ValueError_when_span_exceeds_budget(
    lags, window_features
):
    """
    Test that a lag or window size spanning more than 33% of the
    observations raises ValueError with the span and the maximum allowed.
    """
    err_msg = re.escape(
        "Explicit lags/window_features span up to 34 observations, exceeding "
        "the maximum of 33 (33% of 100 observations). Reduce the largest lag "
        "or window size."
    )
    with pytest.raises(ValueError, match=err_msg):
        _validate_max_window_size(lags, window_features, 100)


@pytest.mark.parametrize(
    "lags, window_features, expected_field",
    [
        (34, None, "lags"),
        ([1, 2, 34], [{"stats": ["mean"], "window_size": 7}], "lags"),
        (3, [{"stats": ["mean"], "window_size": 34}], "window_features"),
    ],
    ids=lambda value: f"{value!r}",
)
def test_validate_max_window_size_code_and_field_when_span_exceeds_budget(
    lags, window_features, expected_field
):
    """
    Test that a span longer than the data allows has the code
    'insufficient_data' and names as field the override with the largest
    span.
    """
    err_msg = re.escape(
        "Explicit lags/window_features span up to 34 observations, exceeding "
        "the maximum of 33 (33% of 100 observations). Reduce the largest lag "
        "or window size."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _validate_max_window_size(lags, window_features, 100)

    assert exc_info.value.code == "insufficient_data"
    assert exc_info.value.field == expected_field


def test_apply_interval_to_plan_uses_native_method_for_foundation_plan():
    """
    Test that applying an interval to a foundation plan without intervals
    selects the native interval method, extends the explanation, and leaves
    the original plan untouched, while a plan that already predicts the
    same interval is returned as is.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterFoundation")
    assert plan.interval is None

    updated = _apply_interval_to_plan(plan, [0.1, 0.9])

    assert updated.interval == [0.1, 0.9]
    assert updated.interval_method == "native"
    assert updated.explanation == f"{plan.explanation} Prediction intervals via native."
    assert plan.interval is None
    assert _apply_interval_to_plan(updated, [0.1, 0.9]) is updated


def test_apply_interval_to_plan_ValueError_when_foundation_model_lacks_quantiles():
    """
    Test that applying an interval that the foundation model of the plan
    cannot predict raises ValueError, although the plan copy skips the
    schema validators.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(
        profile, steps=5, forecaster="ForecasterFoundation",
        estimator="google/timesfm-3.0-pytorch",
    )

    err_msg = re.escape(
        "'google/timesfm-3.0-pytorch' (TimesFM3Adapter) only predicts the "
        "quantile levels"
    )
    with pytest.raises(ValueError, match=err_msg):
        _apply_interval_to_plan(plan, [0.05, 0.95])


def test_apply_interval_to_plan_uses_conformal_for_baseline():
    """
    Test that applying an interval to a baseline plan selects the conformal
    method, the only one ForecasterEquivalentDate supports.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5, forecaster="ForecasterEquivalentDate")

    updated = _apply_interval_to_plan(plan, [0.1, 0.9])

    assert updated.interval == [0.1, 0.9]
    assert updated.interval_method == "conformal"


def _gapped_single_series(drop: list[int]) -> tuple[pd.DataFrame, DataProfile]:
    """Daily series of 100 days without the given positions, and its profile."""
    dates = pd.date_range("2023-01-01", periods=100, freq="D")
    data = pd.DataFrame(
        {"date": dates, "y": np.arange(100, dtype=float)}
    ).drop(index=drop).reset_index(drop=True)

    return data, create_data_profile(data, target="y", date_column="date")


# The message of a ForecasterStats backtest with a missing value on a date
# that a fold trains on: the dates, then the last training date.
_STATS_TRAINED = (
    "The target has {n} missing value(s) on dates that ForecasterStats trains "
    "on in this backtest ({dates}), counting the missing timestamps that "
    "asfreq() restores. skforecast refits it in every fold, each fold on the "
    "dates before its gap and its test dates, the last one up to {last}, and "
    "it cannot train on a missing value"
)


@pytest.mark.parametrize(
    "drop, cv_kwargs, n, dates, last, rest",
    [
        (
            [20], {"steps": 5, "initial_train_size": 70},
            1, "2023-01-21 00:00:00", "2023-04-05 00:00:00",
            ". Impute the target.",
        ),
        (
            [92], {"steps": 5, "initial_train_size": 70},
            1, "2023-04-03 00:00:00", "2023-04-05 00:00:00",
            ". Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-04-03 00:00:00.",
        ),
        (
            [70], {"steps": 5, "initial_train_size": 70, "gap": 2},
            1, "2023-03-12 00:00:00", "2023-04-05 00:00:00",
            ". Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-03-12 00:00:00.",
        ),
        (
            [94], {"steps": 5, "initial_train_size": 70, "gap": 2},
            1, "2023-04-05 00:00:00", "2023-04-05 00:00:00",
            ". Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-04-05 00:00:00.",
        ),
        (
            [75], {"steps": 5, "initial_train_size": 70, "fold_stride": 7},
            1, "2023-03-17 00:00:00", "2023-04-08 00:00:00",
            ". Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-03-17 00:00:00.",
        ),
        (
            [96], {"steps": 5, "initial_train_size": 70, "fold_stride": 3},
            1, "2023-04-07 00:00:00", "2023-04-07 00:00:00",
            ". Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-04-07 00:00:00.",
        ),
        (
            [52, 57, 62, 67, 72, 77, 97], {"steps": 5, "initial_train_size": 50},
            6,
            "2023-02-22 00:00:00, 2023-02-27 00:00:00, 2023-03-04 00:00:00, "
            "2023-03-09 00:00:00, 2023-03-14 00:00:00 and 1 more",
            "2023-04-05 00:00:00",
            "; the metrics leave out the 1 later test date without a value. "
            "Impute the target, or use a strategy whose last fold trains only "
            "on dates before 2023-02-22 00:00:00.",
        ),
    ],
    ids=[
        "initial training", "penultimate fold", "gap of the first fold",
        "last date before the gap of the last fold", "between folds",
        "overlapping folds", "more than five dates and one left out",
    ],
)
def test_check_evaluated_target_ValueError_when_forecaster_stats_trains_on_a_missing_value(
    drop, cv_kwargs, n, dates, last, rest
):
    """
    Test that with ForecasterStats, which skforecast refits in every fold on
    the dates before the gap and the test dates of the fold and which cannot
    train on a missing value, a missing value on a date that a fold trains
    on is rejected, whether it is in the initial training window, in a test
    fold before the last, in the gap of a fold before the last or between
    test folds. The message names the dates and the last training date,
    says that the metrics leave out the later test dates without a value
    only when there is one, and offers a strategy whose last fold trains
    before the first of them only when it is not in the initial training.
    """
    data, data_profile = _gapped_single_series(drop=drop)
    cv = TimeSeriesFold(**cv_kwargs, verbose=False)

    err_msg = re.escape(
        _STATS_TRAINED.format(n=n, dates=dates, last=last) + rest
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$") as exc_info:
        _check_evaluated_target(
            data         = data,
            data_profile = data_profile,
            cv           = cv,
            forecaster   = "ForecasterStats",
        )
    assert exc_info.value.field == "data"


@pytest.mark.parametrize(
    "drop, cv_kwargs",
    [
        ([97], {"steps": 5, "initial_train_size": 70}),
        ([96, 99], {"steps": 5, "initial_train_size": 70}),
        ([97], {"steps": 5, "initial_train_size": 70, "refit": False}),
        ([97], {"steps": 5, "initial_train_size": 70, "refit": True}),
        ([97], {"steps": 5, "initial_train_size": 70, "refit": 2}),
        ([95, 96], {"steps": 5, "initial_train_size": 70, "gap": 2}),
        ([97], {"steps": 5, "initial_train_size": 70, "fold_stride": 3}),
        ([96], {"steps": 6, "initial_train_size": 71}),
        (
            [97],
            {"steps": 6, "initial_train_size": 71, "allow_incomplete_fold": False},
        ),
    ],
    ids=[
        "last fold", "last fold and last date", "refit False", "refit True",
        "refit 2", "gap of the last fold", "overlapping folds",
        "incomplete last fold", "dates after the last fold",
    ],
)
def test_check_evaluated_target_output_when_forecaster_stats_and_missing_values_after_its_training(
    drop, cv_kwargs
):
    """
    Test that with ForecasterStats a missing value that no fold trains on
    is accepted: in the test dates of the last fold or its gap (which may
    also be test dates of earlier folds when they overlap), or after the
    last fold, whatever `refit` (skforecast refits it in every fold).
    skforecast leaves those dates out of the metrics.
    """
    data, data_profile = _gapped_single_series(drop=drop)
    cv = TimeSeriesFold(**cv_kwargs, verbose=False)

    assert _check_evaluated_target(
        data         = data,
        data_profile = data_profile,
        cv           = cv,
        forecaster   = "ForecasterStats",
    ) is None


def test_check_evaluated_target_ValueError_names_closed_days_with_forecaster_stats():
    """
    Test that with ForecasterStats the missing dates that a fold trains on
    and that all fall on days of the week without any value (a shop closed
    on Sundays) are reported with those days and the advice of filling them
    with 0 if the business is closed, after asking the user. The first is
    in the initial training window, so no strategy avoids them.
    """
    data_profile = create_data_profile(
        df_no_sundays, target="sales", date_column="date"
    )
    cv = TimeSeriesFold(steps=14, initial_train_size=320, verbose=False)

    err_msg = re.escape(
        _STATS_TRAINED.format(
            n     = 51,
            dates = (
                "2023-01-08 00:00:00, 2023-01-15 00:00:00, 2023-01-22 00:00:00, "
                "2023-01-29 00:00:00, 2023-02-05 00:00:00 and 46 more"
            ),
            last  = "2023-12-29 00:00:00",
        )
        + ". All of them fall on Sundays, when the target never has a value. If "
        "the business is closed on Sundays, fill them with 0 in the data, after "
        "asking the user; otherwise, impute the target."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$"):
        _check_evaluated_target(
            data         = df_no_sundays,
            data_profile = data_profile,
            cv           = cv,
            forecaster   = "ForecasterStats",
        )


def _holdout_plan(
    data: pd.DataFrame,
    target: str | list[str],
    steps: int,
    end_train: str,
    forecaster: str | None = None,
    date_column: str | None = "date",
) -> tuple[ForecastPlan, DataProfile]:
    """
    Plan of `forecaster` (the one of the rules when None) in evaluation mode,
    with `end_train` set, and the profile of `data`.
    """
    assistant = ForecastingAssistant()
    # The notes of profiling and planning data with missing values are not
    # what these tests check.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        profile = assistant.profile(data, target=target, date_column=date_column)
        plan = assistant.plan(
            profile, steps=steps,
            **({"forecaster": forecaster} if forecaster is not None else {}),
        )

    return (
        plan.model_copy(update={"end_train": end_train}),
        profile.data_profile,
    )


@pytest.mark.parametrize(
    "forecaster",
    [None, "ForecasterStats", "ForecasterEquivalentDate"],
    ids=lambda forecaster: str(forecaster),
)
def test_check_holdout_target_output_when_test_split_has_missing_values(
    forecaster
):
    """
    Test that missing timestamps in the test split of an evaluation-mode
    forecast are accepted while the split has values, also with
    ForecasterStats: the script leaves the dates without a value out of the
    metrics, and the model reads no test value.
    """
    data, _ = _gapped_single_series(drop=[96, 97])
    plan, data_profile = _holdout_plan(
        data, target="y", steps=5, end_train="2023-04-05", forecaster=forecaster
    )

    assert _check_holdout_target(
        data=data, data_profile=data_profile, plan=plan
    ) is None


def test_check_holdout_target_output_when_not_in_evaluation_mode():
    """
    Test that nothing is checked without `end_train` (a forecast of the
    future), even when no date after the training data has a value.
    """
    data, _ = _single_series_without_values(start=95)
    plan, data_profile = _holdout_plan(
        data, target="y", steps=5, end_train="2023-04-05"
    )
    plan = plan.model_copy(update={"end_train": None})

    assert _check_holdout_target(
        data=data, data_profile=data_profile, plan=plan
    ) is None


def test_check_holdout_target_DataContentError_when_test_split_has_no_value():
    """
    Test that a test split without any value of the target is reported with
    its dates before running, as a DataContentError on `test_size`: no metric
    can be computed on it, as skforecast raises in a backtest.
    """
    data, _ = _single_series_without_values(start=95)
    plan, data_profile = _holdout_plan(
        data, target="y", steps=5, end_train="2023-04-05"
    )

    err_msg = re.escape(
        "The target has no value on the 5 dates of the test split "
        "(2023-04-06 00:00:00, 2023-04-07 00:00:00, 2023-04-08 00:00:00, "
        "2023-04-09 00:00:00, 2023-04-10 00:00:00), counting the missing "
        "timestamps that asfreq() restores, so no metric can be computed. "
        "Choose a `test_size` whose test dates reach dates with values, or "
        "impute the target."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$") as exc_info:
        _check_holdout_target(data=data, data_profile=data_profile, plan=plan)

    assert (exc_info.value.code, exc_info.value.field) == (
        "invalid_argument", "test_size"
    )


def test_check_holdout_target_SkforecastAIError_when_script_has_no_mask(
    monkeypatch,
):
    """
    Test that a test date without a value of a single series, with a script
    that would not leave it out of the metrics, is an internal error raised
    before running: the profile of the data records its missing values, so
    it never happens unless the condition of the mask and the data disagree.
    """
    data, _ = _gapped_single_series(drop=[97])
    plan, data_profile = _holdout_plan(
        data, target="y", steps=5, end_train="2023-04-05"
    )
    monkeypatch.setattr(utils_module, "holdout_masks_missing", lambda *_: False)

    err_msg = re.escape(
        "The test split has dates without an observed value of the target "
        "(2023-04-08 00:00:00), and the script of the evaluation does not "
        "leave them out of the metrics: its profile does not record them. "
        "This is a bug of skforecast-ai; please report it."
    )
    with pytest.raises(SkforecastAIError, match=f"^{err_msg}$") as exc_info:
        _check_holdout_target(data=data, data_profile=data_profile, plan=plan)

    assert type(exc_info.value) is SkforecastAIError
    assert exc_info.value.code == "internal_error"


def _single_series_without_values(start: int) -> tuple[pd.DataFrame, DataProfile]:
    """
    Daily series of 100 days whose target has no value from position `start`
    on, and its profile.
    """
    dates = pd.date_range("2023-01-01", periods=100, freq="D")
    y = np.arange(100, dtype=float)
    y[start:] = np.nan
    data = pd.DataFrame({"date": dates, "y": y})

    return data, create_data_profile(data, target="y", date_column="date")


@pytest.mark.parametrize(
    "drop, initial_train_size",
    [
        ([85], 70),
        ([72, 77, 82, 87, 92, 97], 70),
        ([52, 57, 62, 67, 72, 77, 97], 50),
    ],
    ids=["one fold", "every fold", "more than five folds"],
)
def test_check_evaluated_target_output_when_test_folds_have_missing_values(
    drop, initial_train_size
):
    """
    Test that missing timestamps inside the test folds of a backtest are
    accepted while the folds have values: skforecast leaves the dates
    without a value out of the metrics of a single series.
    """
    data, data_profile = _gapped_single_series(drop=drop)
    cv = TimeSeriesFold(
        steps=5, initial_train_size=initial_train_size, verbose=False
    )

    assert _check_evaluated_target(data=data, data_profile=data_profile, cv=cv) is None


@pytest.mark.parametrize(
    "forecaster, steps",
    [(None, 5), ("ForecasterStats", 5), ("ForecasterStats", 30)],
    ids=["shared check", "ForecasterStats", "ForecasterStats, one fold"],
)
def test_check_evaluated_target_ValueError_when_test_folds_have_no_value(
    forecaster, steps
):
    """
    Test that test folds without any value of the target are reported with
    their dates before running, as a DataContentError on `data`: no metric
    can be computed on them. With ForecasterStats too, also when no fold
    trains on them (a single fold): its check of the training dates does
    not let them pass.
    """
    data, data_profile = _single_series_without_values(start=70)
    cv = TimeSeriesFold(steps=steps, initial_train_size=70, verbose=False)

    err_msg = re.escape(
        "The target has no value on the 30 dates of the test folds "
        "(2023-03-12 00:00:00, 2023-03-13 00:00:00, 2023-03-14 00:00:00, "
        "2023-03-15 00:00:00, 2023-03-16 00:00:00 and 25 more), counting the "
        "missing timestamps that asfreq() restores, so no metric can be "
        "computed. Choose an `initial_train_size` whose test folds reach dates "
        "with values, or impute the target."
    )
    with pytest.raises(ValueError, match=f"^{err_msg}$") as exc_info:
        _check_evaluated_target(
            data         = data,
            data_profile = data_profile,
            cv           = cv,
            forecaster   = forecaster,
        )

    # The class that tells a problem of the content of the data from an
    # argument to correct.
    assert type(exc_info.value) is DataContentError
    assert (exc_info.value.code, exc_info.value.field) == (
        "invalid_argument", "data"
    )


def test_check_holdout_target_DataContentError_names_closed_days():
    """
    Test that a test split whose dates, all without a value, fall on days of
    the week without any value (a shop closed on Sundays) is reported with
    those days and the advice of filling them with 0 if the business is
    closed, after asking the user, and that a test split with Sundays and
    values is accepted.
    """
    plan, data_profile = _holdout_plan(
        df_no_sundays, target="sales", steps=1, end_train="2023-12-16"
    )

    err_msg = re.escape(
        "The target has no value on the 1 date of the test split (2023-12-17 "
        "00:00:00), counting the missing timestamps that asfreq() restores, so "
        "no metric can be computed. All of them fall on Sundays, when the "
        "target never has a value. If the business is closed on Sundays, fill "
        "them with 0 in the data, after asking the user; otherwise, choose a "
        "`test_size` whose test dates reach dates with values."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$"):
        _check_holdout_target(
            data=df_no_sundays, data_profile=data_profile, plan=plan
        )

    plan = plan.model_copy(update={"steps": 14})
    assert _check_holdout_target(
        data=df_no_sundays, data_profile=data_profile, plan=plan
    ) is None

    cv = TimeSeriesFold(steps=14, initial_train_size=320, verbose=False)
    assert _check_evaluated_target(
        data=df_no_sundays, data_profile=data_profile, cv=cv
    ) is None


def test_check_holdout_target_DataContentError_when_a_gap_falls_on_an_open_day():
    """
    Test that a shop closed on Sundays whose test split, without any value,
    also holds a Monday gets the message without the closed days: not every
    missing date falls on them.
    """
    data = df_no_sundays.drop(index=[300]).reset_index(drop=True)
    plan, data_profile = _holdout_plan(
        data, target="sales", steps=2, end_train="2023-12-16"
    )

    err_msg = re.escape(
        "The target has no value on the 2 dates of the test split (2023-12-17 "
        "00:00:00, 2023-12-18 00:00:00), counting the missing timestamps that "
        "asfreq() restores, so no metric can be computed. Choose a `test_size` "
        "whose test dates reach dates with values, or impute the target."
    )
    with pytest.raises(DataContentError, match=f"^{err_msg}$"):
        _check_holdout_target(data=data, data_profile=data_profile, plan=plan)


def test_check_evaluated_target_output_when_gap_only_in_training():
    """
    Test that a missing timestamp before the first test fold is accepted:
    the forecaster handles it in training and no metric is computed on it.
    """
    data, data_profile = _gapped_single_series(drop=[20, 21])
    cv = TimeSeriesFold(steps=5, initial_train_size=70, verbose=False)

    assert _check_evaluated_target(data=data, data_profile=data_profile, cv=cv) is None


def test_check_holdout_target_checks_the_level_of_direct_multivariate(
    monkeypatch,
):
    """
    Test that the test split of ForecasterDirectMultiVariate is checked on its
    level, the first target column: a level without any test value raises, a
    level with some test values passes, a test value missing in another
    series does not count, and a test date of the level without a value with
    a script without the mask is an internal error. A plan of several series
    of another forecaster is not checked here.
    """
    data = df_items_sales_wide.copy()
    data.loc["2012-04-23":, "item_1"] = np.nan
    plan, data_profile = _holdout_plan(
        data, target=["item_1", "item_2", "item_3"], steps=7,
        end_train="2012-04-22", forecaster="ForecasterDirectMultiVariate",
        date_column=None,
    )

    err_msg = re.escape(
        "The target has no value on the 7 dates of the test split "
        "(2012-04-23 00:00:00, 2012-04-24 00:00:00, 2012-04-25 00:00:00, "
        "2012-04-26 00:00:00, 2012-04-27 00:00:00 and 2 more)"
    )
    with pytest.raises(DataContentError, match=err_msg):
        _check_holdout_target(data=data, data_profile=data_profile, plan=plan)

    level_last = data[["item_2", "item_3", "item_1"]]
    plan_last, profile_last = _holdout_plan(
        level_last, target=["item_2", "item_3", "item_1"], steps=7,
        end_train="2012-04-22", forecaster="ForecasterDirectMultiVariate",
        date_column=None,
    )
    assert _check_holdout_target(
        data=level_last, data_profile=profile_last, plan=plan_last
    ) is None

    partial = df_items_sales_wide.copy()
    partial.loc["2012-04-25", "item_1"] = np.nan
    plan, data_profile = _holdout_plan(
        partial, target=["item_1", "item_2", "item_3"], steps=7,
        end_train="2012-04-22", forecaster="ForecasterDirectMultiVariate",
        date_column=None,
    )
    assert _check_holdout_target(
        data=partial, data_profile=data_profile, plan=plan
    ) is None

    multiseries = plan.model_copy(
        update={"forecaster": "ForecasterRecursiveMultiSeries"}
    )
    assert _check_holdout_target(
        data=data, data_profile=data_profile, plan=multiseries
    ) is None

    monkeypatch.setattr(utils_module, "holdout_masks_missing", lambda *_: False)
    with pytest.raises(SkforecastAIError) as exc_info:
        _check_holdout_target(data=partial, data_profile=data_profile, plan=plan)
    assert exc_info.value.code == "internal_error"


@pytest.mark.parametrize("tz", ["UTC", "Europe/Madrid"])
def test_check_holdout_target_DataContentError_with_time_zone(tz):
    """
    Test that the test split of a tz-aware index is found with an `end_train`
    written without the time zone (it raised `TypeError: Invalid comparison`):
    a test split without values is reported with the dates in that zone,
    and one with a missing timestamp and values is accepted.
    """
    data, _ = _single_series_without_values(start=95)
    data["date"] = data["date"].dt.tz_localize(tz)
    offset = "+00:00" if tz == "UTC" else "+02:00"
    plan, data_profile = _holdout_plan(
        data, target="y", steps=5, end_train="2023-04-05"
    )

    err_msg = re.escape(
        f"The target has no value on the 5 dates of the test split "
        f"(2023-04-06 00:00:00{offset}, "
    )
    with pytest.raises(DataContentError, match=err_msg):
        _check_holdout_target(data=data, data_profile=data_profile, plan=plan)

    gapped, _ = _gapped_single_series(drop=[97])
    gapped["date"] = gapped["date"].dt.tz_localize(tz)
    plan, data_profile = _holdout_plan(
        gapped, target="y", steps=5, end_train="2023-04-05"
    )
    assert _check_holdout_target(
        data=gapped, data_profile=data_profile, plan=plan
    ) is None


def test_check_evaluated_target_ValueError_when_cv_dates_lack_the_time_zone():
    """
    Test that a `TimeSeriesFold` whose date has no time zone, on a tz-aware
    index, is checked: skforecast reads the date in the time zone of the
    index, so test folds without any value are reported.
    """
    data, _ = _single_series_without_values(start=70)
    data["date"] = data["date"].dt.tz_localize("UTC")
    data_profile = create_data_profile(data, target="y", date_column="date")
    cv = TimeSeriesFold(
        steps=5, initial_train_size="2023-03-12", verbose=False
    )

    err_msg = re.escape(
        "The target has no value on the 29 dates of the test folds "
        "(2023-03-13 00:00:00+00:00, "
    )
    with pytest.raises(DataContentError, match=err_msg):
        _check_evaluated_target(data=data, data_profile=data_profile, cv=cv)


@pytest.mark.parametrize(
    "initial_train_size",
    ["2023-03-12 00:00:00+00:00", "not a date"],
    ids=["date with time zone", "not a date"],
)
def test_check_evaluated_target_output_when_cv_date_cannot_be_placed(
    initial_train_size
):
    """
    Test that a `TimeSeriesFold` whose date skforecast cannot place on the
    index (a date with a time zone on an index without one, a text that is
    not a date) is not checked: the validation of the strategy reports it,
    not a bare ValueError from the check.
    """
    data, data_profile = _gapped_single_series(drop=[85])
    cv = TimeSeriesFold(
        steps=5, initial_train_size=initial_train_size, verbose=False
    )

    assert _check_evaluated_target(
        data=data, data_profile=data_profile, cv=cv
    ) is None


@pytest.mark.parametrize(
    "error, expected_code",
    [
        (urllib.error.URLError("unreachable"), "data_not_found"),
        (pd.errors.ParserError("bad row"), "data_unreadable"),
    ],
    ids=["unreachable", "not_a_csv"],
)
def test_resolve_data_and_target_code_when_url_cannot_be_read(
    monkeypatch, error, expected_code
):
    """
    Test that a URL that cannot be read raises DataNotFoundError (a
    FileNotFoundError) with the code 'data_not_found' when it cannot be
    reached, and 'data_unreadable' when it was downloaded but is not a CSV.
    """

    def _read_csv(*args, **kwargs):
        raise error

    monkeypatch.setattr(pd, "read_csv", _read_csv)
    # A ParserError makes the start of the file be downloaded to tell its
    # dialect; the test must not reach the network.
    monkeypatch.setattr(utils_module, "read_url_sample", lambda url: None)

    err_msg = re.escape(
        f"Could not read CSV from URL: 'https://example.com/a.csv'. {error}"
    )
    with pytest.raises(DataNotFoundError, match=err_msg) as exc_info:
        _resolve_data_and_target("https://example.com/a.csv", "y")

    assert exc_info.value.code == expected_code
    assert exc_info.value.field == "data"


def test_resolve_inputs_with_profile_ValueError_when_csv_date_column_has_empty_cell(
    tmp_path
):
    """
    Test that a profile reused on a CSV whose date column (the one of the
    profile) has an empty cell raises, even when a later column holds
    complete dates, instead of leaving the dates as text for the generated
    script to fail on.
    """
    df = df_h2o_text.copy()
    df["period_end"] = (
        pd.to_datetime(df["date"]) + pd.offsets.MonthEnd(0)
    ).dt.strftime("%Y-%m-%d")
    clean_path = tmp_path / "clean.csv"
    df.to_csv(clean_path, index=False)
    profile = ForecastingAssistant().profile(data=clean_path, target="x")
    df.loc[100, "date"] = None
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "The dates of column 'date' have 1 empty cell(s), at row position(s) "
        "100 (counting from 0, header excluded): every row needs a date. Fill "
        "in or drop those rows."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$"):
        _resolve_inputs_with_profile(csv_path, None, None, None, profile=profile)


def test_resolve_data_and_target_passes_date_column_to_loader_of_url(monkeypatch):
    """
    Test that `date_column` reaches the CSV loader also for a URL: the named
    column with an empty cell raises, without the advice to pass
    `date_column`.
    """
    df = df_h2o_text.copy()
    df.loc[100, "date"] = None
    monkeypatch.setattr(pd, "read_csv", lambda *args, **kwargs: df.copy())

    err_msg = re.escape(
        "The dates of column 'date' have 1 empty cell(s), at row position(s) "
        "100 (counting from 0, header excluded): every row needs a date. Fill "
        "in or drop those rows."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$"):
        _resolve_data_and_target(
            data        = "https://example.com/data.csv",
            target      = "x",
            date_column = "date",
        )


def test_resolve_inputs_with_profile_passes_date_column_when_no_profile(tmp_path):
    """
    Test that, without a profile, `date_column` reaches the CSV loader: a
    column of dates with empty cells before it is left as text without a
    warning.
    """
    df = df_h2o_text.copy()
    df.insert(0, "contract_end", df["date"])
    df.loc[list(range(10)), "contract_end"] = None
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        data, _, date_column, _ = _resolve_inputs_with_profile(
            csv_path, "x", "date", None, profile=None
        )

    assert date_column == "date"
    assert pd.api.types.is_string_dtype(data["contract_end"].dtype)
    assert pd.api.types.is_datetime64_any_dtype(data["date"])


def test_resolve_inputs_with_profile_ValueError_when_date_column_conflicts(tmp_path):
    """
    Test that a `date_column` that does not match the profile raises the
    mismatch error, as the CSV loader checks the date column of the profile
    (here complete), not the one passed.
    """
    clean_path = tmp_path / "clean.csv"
    df_h2o_text.to_csv(clean_path, index=False)
    profile = ForecastingAssistant().profile(data=clean_path, target="x")
    df = df_h2o_text.copy()
    df["period_end"] = df["date"]
    df.loc[100, "period_end"] = None
    csv_path = tmp_path / "data.csv"
    df.to_csv(csv_path, index=False)

    err_msg = re.escape(
        "`date_column` 'period_end' does not match the value recorded in "
        "`profile` ('date'). Pass the value the profile was built with, or "
        "omit it."
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        _resolve_inputs_with_profile(
            csv_path, None, "period_end", None, profile=profile
        )


def test_resolve_inputs_with_profile_DataNotFoundError_before_date_column_conflict(
    tmp_path
):
    """
    Test that a missing CSV is reported before a `date_column` that does not
    match the profile.
    """
    clean_path = tmp_path / "clean.csv"
    df_h2o_text.to_csv(clean_path, index=False)
    profile = ForecastingAssistant().profile(data=clean_path, target="x")

    err_msg = re.escape("CSV file not found: '")
    with pytest.raises(DataNotFoundError, match=err_msg):
        _resolve_inputs_with_profile(
            tmp_path / "missing.csv", None, "other", None, profile=profile
        )


@pytest.mark.parametrize(
    "dayfirst, expected_dates, expected_format",
    [
        (True, ["2018-01-01", "2018-02-01", "2018-03-01"], "%d/%m/%Y"),
        (False, ["2018-01-01", "2018-01-02", "2018-01-03"], "%m/%d/%Y"),
    ],
    ids=["day_first", "month_first"],
)
def test_resolve_inputs_with_profile_output_when_profile_built_with_dayfirst(
    tmp_path, dayfirst, expected_dates, expected_format
):
    """
    Test that a CSV whose dates all read in both orders (the first of every
    month) is read with the format of a profile built with `dayfirst`, which
    raised without a profile, and the format is kept with the dialect.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)
    profile = ForecastingAssistant().profile(
        data=csv_path, target="y", dayfirst=dayfirst
    )

    data, target, date_column, series_id_column = _resolve_inputs_with_profile(
        csv_path, None, None, None, profile=profile
    )

    assert profile.data_profile.date_format == expected_format
    assert (target, date_column, series_id_column) == ("y", "date", None)
    assert data["date"].iloc[:3].tolist() == [
        pd.Timestamp(date) for date in expected_dates
    ]
    assert utils_module._READ_CSV_DIALECT.get()[4] == expected_format


def test_resolve_inputs_with_profile_output_when_dates_tell_their_order(tmp_path):
    """
    Test that the format of the profile decides the order only for dates that
    read in both: a file whose dates have a day after the 12th is read day
    first, although the profile was built month first.
    """
    monthly_path = tmp_path / "monthly.csv"
    day_first_path = tmp_path / "day_first.csv"
    df_dialect_monthly.to_csv(monthly_path, index=False)
    df_day_first.to_csv(day_first_path, index=False)
    profile = ForecastingAssistant().profile(
        data=monthly_path, target="y", dayfirst=False
    )

    data, _, _, _ = _resolve_inputs_with_profile(
        day_first_path, None, None, None, profile=profile
    )

    assert profile.data_profile.date_format == "%m/%d/%Y"
    assert data["date"].iloc[[0, -1]].tolist() == [
        pd.Timestamp("2020-12-03"),
        pd.Timestamp("2021-01-31"),
    ]
    assert utils_module._READ_CSV_DIALECT.get()[4] == "%d/%m/%Y"


# =============================================================================
# Tests: _with_data_path
# =============================================================================
@pytest.mark.parametrize(
    "data, expected_path, same_object",
    [
        (df_single, "data.csv", True),
        ("data.csv", "./data.csv", False),
        ("other.csv", "other.csv", False),
        (Path("dir") / "other.csv", str(Path("dir") / "other.csv"), False),
        ("https://example.com/sales.csv", "https://example.com/sales.csv", False),
    ],
    ids=["dataframe", "placeholder name", "other path", "Path", "URL"],
)
def test_with_data_path_output(data, expected_path, same_object):
    """
    Test that `_with_data_path` records a path or URL in a copy of the
    profile, and returns the same profile for a DataFrame on a profile of
    data in memory, never changing the profile passed. A real file named
    as the placeholder is recorded as './data.csv'.
    """
    profile = ForecastingAssistant().profile(
        data=df_single, target="sales", date_column="date"
    )

    result = _with_data_path(profile, data)

    assert result.data_profile.data_path == expected_path
    assert (result is profile) is same_object
    assert profile.data_profile.data_path == "data.csv"
    assert result.model_dump(exclude={"data_profile"}) == profile.model_dump(
        exclude={"data_profile"}
    )


def test_with_data_path_output_when_dataframe_and_profile_of_file(tmp_path):
    """
    Test that a DataFrame with a profile saved from a file records the
    placeholder, so the script never loads that file instead of the data
    that ran; within `_data_path_of_run` (the candidates of compare(), run
    on the DataFrame read from a path), it records the path of the run.
    """
    csv_path = tmp_path / "sales.csv"
    df_single.to_csv(csv_path, index=False)
    profile = ForecastingAssistant().profile(
        data=csv_path, target="sales", date_column="date"
    )

    in_memory = _with_data_path(profile, df_single)
    with _data_path_of_run("run.csv"):
        in_run = _with_data_path(profile, df_single)

    assert in_memory.data_profile.data_path == "data.csv"
    assert in_run.data_profile.data_path == "run.csv"
    assert _with_data_path(profile, None) is profile
    assert profile.data_profile.data_path == str(csv_path)


def _with_date_format(profile, date_format):
    """Return `profile` recording `date_format`, as a saved profile may."""
    data_profile = profile.data_profile.model_copy(
        update={"date_format": date_format}
    )
    return profile.model_copy(update={"data_profile": data_profile})


@pytest.mark.parametrize(
    "dayfirst, expected_format",
    [(True, "%d/%m/%Y"), (False, "%m/%d/%Y")],
    ids=["day_first", "month_first"],
)
def test_with_data_path_output_date_format_of_csv_read(
    tmp_path, dayfirst, expected_format
):
    """
    Test that the profile records the format the CSV file was read with
    (`dayfirst` decides the order of dates that read in both), whatever it
    recorded before, without changing the profile passed.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)
    assistant = ForecastingAssistant()
    profile = _with_date_format(
        assistant.profile(data=csv_path, target="y", dayfirst=True), None
    )
    _resolve_data_and_target(data=csv_path, target="y", dayfirst=dayfirst)

    result = _with_data_path(profile, str(csv_path))

    assert result.data_profile.date_format == expected_format
    assert result.data_profile.data_path == str(csv_path)
    assert profile.data_profile.date_format is None


def test_with_data_path_output_date_notes_of_csv_read(tmp_path):
    """
    Test that the notes on how the dates of the CSV file were read (an order
    told from their regularity) go into the warnings of the profile, first,
    when the profile was built from the DataFrame read and lacks them, and
    are not repeated when it has them.
    """
    csv_path = tmp_path / "monthly.csv"
    df_dialect_monthly.to_csv(csv_path, index=False)
    data, _ = _resolve_data_and_target(data=csv_path, target="y")
    profile = ForecastingAssistant().profile(data=data, target="y")
    note = _dialect_read(str(csv_path)).notes[0]

    result = _with_data_path(profile, str(csv_path))
    again = _with_data_path(result, str(csv_path))

    assert note not in profile.data_profile.warnings
    assert result.data_profile.warnings == [note, *profile.data_profile.warnings]
    assert again.data_profile.warnings == result.data_profile.warnings


@pytest.mark.parametrize(
    "encoding, field, expected",
    [
        ("utf-8", "data", []),
        ("cp1252", "data", [cp1252_note()]),
        ("cp1252", "exog", [cp1252_note("exog")]),
    ],
    ids=["utf-8", "cp1252", "cp1252 of exog"],
)
def test_encoding_notes_output(encoding, field, expected):
    """
    Test that a file read as cp1252 has the note on its encoding, the one of
    its field, and a UTF-8 file none.
    """
    assert encoding_notes(encoding, field) == expected


def test_with_data_path_output_encoding_of_csv_read(tmp_path):
    """
    Test that the encoding of a CSV file read as cp1252 is recorded with its
    dialect, with its note first in the warnings, when the profile was built
    from the DataFrame read, and that data passed in memory record UTF-8.
    """
    csv_path = write_cp1252(tmp_path)
    data, _ = _resolve_data_and_target(data=csv_path, target="año")
    profile = ForecastingAssistant().profile(data=data, target="año")

    result = _with_data_path(profile, csv_path)
    in_memory = _with_data_path(result, data)

    assert profile.data_profile.csv_encoding == "utf-8"
    assert result.data_profile.csv_encoding == "cp1252"
    assert (result.data_profile.csv_sep, result.data_profile.csv_decimal) == (
        ";", ","
    )
    assert result.data_profile.warnings[0] == cp1252_note()
    assert in_memory.data_profile.csv_encoding == "utf-8"


@pytest.mark.parametrize(
    "data, profile_format, expected_format",
    [
        (df_day_first, None, "%d/%m/%Y"),
        (df_day_first, "%m/%d/%Y", "%d/%m/%Y"),
        (df_dialect_monthly, "%d/%m/%Y", "%d/%m/%Y"),
        (df_dialect_monthly, "%m/%d/%Y", "%m/%d/%Y"),
        (
            df_day_first.assign(
                date=pd.to_datetime(df_day_first["date"], format="%d/%m/%Y")
            ),
            "%d/%m/%Y",
            None,
        ),
        (df_single, "%d/%m/%Y", None),
    ],
    ids=["text_day_first", "text_day_first_profile_month_first",
         "text_ambiguous_profile_day_first", "text_ambiguous_profile_month_first",
         "datetime_dates_profile_day_first", "datetime_dates_of_df_single"],
)
def test_with_data_path_output_date_format_of_dataframe(
    data, profile_format, expected_format
):
    """
    Test that, for a DataFrame passed in memory, the profile records the
    format of its own dates, on which the script runs: the format of its text
    (the profile decides only dates that read in both orders) and none for
    dates already parsed, whatever the profile passed says.
    """
    profile = _with_date_format(profile_single, profile_format)

    result = _with_data_path(profile, data)

    assert result.data_profile.date_format == expected_format
    assert result.data_profile.data_path == "data.csv"
    assert profile.data_profile.date_format == profile_format


def test_apply_interval_to_plan_does_not_share_lists():
    """
    Test that the plan with the new interval does not share its lists
    (`warnings`, `forecaster_kwargs`) with the plan passed: changing one
    changed the other.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    plan = assistant.plan(profile, steps=5)
    plan.warnings.append("A warning.")

    new_plan = _apply_interval_to_plan(plan, [0.1, 0.9])
    new_plan.warnings.append("Another warning.")

    assert plan.warnings == ["A warning."]
    assert new_plan.warnings == ["A warning.", "Another warning."]
    assert new_plan.forecaster_kwargs is not plan.forecaster_kwargs


# =============================================================================
# _check_feature_name_collisions
# =============================================================================
_assistant = ForecastingAssistant()
_COLLISION_HINT = (
    "Rename the exogenous columns named like lags ('lag_1') or window "
    "features ('roll_mean_7')."
)
_WINDOW_FEATURES = [{"stats": ["mean"], "window_size": 3}]

# plan() runs the check itself, so the plans are built on data without the
# clash and the exogenous columns of the profile are replaced afterwards.
_profile_single = _assistant.profile(
    data=df_single, target="sales", date_column="date"
)
_profile_wide = _assistant.profile(
    data=df_multi_wide.assign(promo=1.0),
    target=["series_a", "series_b"],
    date_column="date",
)


def _with_exog(profile, exog_columns):
    """Return the data profile with `exog_columns` as its exogenous columns."""
    return profile.data_profile.model_copy(update={"exog_columns": exog_columns})


@pytest.mark.parametrize("forecaster", ["ForecasterRecursive", "ForecasterDirect"])
@pytest.mark.parametrize("name", ["lag_1", "lag_2", "roll_mean_3"])
def test_check_feature_name_collisions_InvalidInputError_when_exog_named_like_predictor(
    name, forecaster
):
    """
    Test that an exogenous column named like a lag ('lag_k') or a window
    feature ('roll_mean_3') is rejected for the single-series forecasters,
    with `data` as field and a hint: skforecast fails with duplicated
    feature names.
    """
    plan = _assistant.plan(
        _profile_single, steps=3, forecaster=forecaster, lags=[1, 2],
        window_features=_WINDOW_FEATURES,
    )
    data_profile = _with_exog(_profile_single, ["promo", name])

    err_msg = re.escape(
        f"Exogenous column(s) '{name}' have the name of a predictor that "
        f"{forecaster} creates (a lag or a window feature), so the script "
        f"would fail with duplicated feature names. Rename them in the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_feature_name_collisions(plan, data_profile)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "data"
    assert exc_info.value.hint == _COLLISION_HINT


def test_check_feature_name_collisions_lists_at_most_five_columns():
    """
    Test that the message names the first 5 clashing columns only.
    """
    plan = _assistant.plan(
        _profile_single, steps=3, lags=[1, 2, 3, 4, 5, 6, 7],
        window_features=_WINDOW_FEATURES,
    )
    names = [f"lag_{lag}" for lag in range(1, 8)]
    data_profile = _with_exog(_profile_single, names)

    err_msg = re.escape(
        "Exogenous column(s) 'lag_1', 'lag_2', 'lag_3', 'lag_4', 'lag_5' and "
        "2 more have the name of a predictor"
    )
    with pytest.raises(InvalidInputError, match=err_msg):
        _check_feature_name_collisions(plan, data_profile)


def test_check_feature_name_collisions_passes_when_exog_does_not_clash():
    """
    Test that an exogenous column that is not the name of a lag created by
    the plan (lag_5 with lags [1, 2]), nor of a window feature (a rolling
    std when only the mean is created, a rolling mean of another window)
    passes.
    """
    plan = _assistant.plan(
        _profile_single, steps=3, lags=[1, 2], window_features=_WINDOW_FEATURES,
    )
    data_profile = _with_exog(
        _profile_single, ["promo", "lag_5", "roll_std_3", "roll_mean_7"]
    )

    assert _check_feature_name_collisions(plan, data_profile) is None


def test_check_feature_name_collisions_InvalidInputError_when_multivariate_exog_has_series_prefix():
    """
    Test that for ForecasterDirectMultiVariate the names created are
    prefixed with each series ('series_a_lag_1'), and those are rejected.
    """
    plan = _assistant.plan(
        _profile_wide, steps=3, forecaster="ForecasterDirectMultiVariate",
        lags=[1, 2], window_features=_WINDOW_FEATURES,
    )
    data_profile = _with_exog(_profile_wide, ["promo", "series_b_roll_mean_3"])

    err_msg = re.escape(
        "Exogenous column(s) 'series_b_roll_mean_3' have the name of a "
        "predictor that ForecasterDirectMultiVariate creates (a lag or a "
        "window feature), so the script would fail with duplicated feature "
        "names. Rename them in the data."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_feature_name_collisions(plan, data_profile)

    assert exc_info.value.field == "data"


def test_check_feature_name_collisions_passes_when_multivariate_exog_has_no_prefix():
    """
    Test that, for ForecasterDirectMultiVariate, an exogenous column named
    'lag_1' (without the series prefix) does not clash, whereas it does for
    ForecasterRecursiveMultiSeries, which does not prefix the names.
    """
    data_profile = _with_exog(_profile_wide, ["promo", "lag_1"])
    multivariate = _assistant.plan(
        _profile_wide, steps=3, forecaster="ForecasterDirectMultiVariate",
        lags=[1, 2], window_features=_WINDOW_FEATURES,
    )
    multi_series = _assistant.plan(
        _profile_wide, steps=3, forecaster="ForecasterRecursiveMultiSeries",
        lags=[1, 2], window_features=_WINDOW_FEATURES,
    )

    assert _check_feature_name_collisions(multivariate, data_profile) is None
    err_msg = re.escape("Exogenous column(s) 'lag_1' have the name of a predictor")
    with pytest.raises(InvalidInputError, match=err_msg):
        _check_feature_name_collisions(multi_series, data_profile)


@pytest.mark.parametrize(
    "forecaster",
    ["ForecasterStats", "ForecasterFoundation", "ForecasterEquivalentDate"],
)
def test_check_feature_name_collisions_passes_when_forecaster_has_no_lags(forecaster):
    """
    Test that the plans of the statistical, foundation and baseline
    forecasters, which create no lags nor window features, are not checked.
    """
    plan = _assistant.plan(_profile_single, steps=3, forecaster=forecaster)
    data_profile = _with_exog(_profile_single, ["lag_1", "roll_mean_3"])

    assert _check_feature_name_collisions(plan, data_profile) is None


def test_check_feature_name_collisions_passes_when_plan_does_not_use_exog():
    """
    Test that a plan with `use_exog` False is not checked: the exogenous
    columns never reach the forecaster.
    """
    plan = _assistant.plan(
        _profile_single, steps=3, lags=[1, 2], window_features=_WINDOW_FEATURES,
    ).model_copy(update={"use_exog": False})
    data_profile = _with_exog(_profile_single, ["lag_1"])

    assert _check_feature_name_collisions(plan, data_profile) is None


def test_check_feature_name_collisions_passes_when_data_has_no_exog():
    """
    Test that data without exogenous columns is not checked.
    """
    profile = _assistant.profile(data=df_no_exog, target="sales", date_column="date")
    plan = _assistant.plan(profile, steps=3)

    assert _check_feature_name_collisions(plan, profile.data_profile) is None


# =============================================================================
# profile_structure
# =============================================================================
@pytest.mark.parametrize(
    "kwargs, data, expected",
    [
        (
            {"target": "sales", "date_column": "date"},
            df_categorical_exog,
            {
                "data_format": "single",
                "target": "sales",
                "date_column": "date",
                "series_id_column": None,
                "index_type": "datetime",
                "frequency": "D",
                "exog_columns": ["promo", "weekday"],
                "categorical_exog": ["weekday"],
            },
        ),
        (
            {"target": ["series_b", "series_a"], "date_column": "date"},
            df_multi_wide,
            {
                "data_format": "wide",
                "target": ["series_a", "series_b"],
                "date_column": "date",
                "series_id_column": None,
                "index_type": "datetime",
                "frequency": "D",
                "exog_columns": [],
                "categorical_exog": [],
            },
        ),
        (
            {
                "target": "value",
                "date_column": "date",
                "series_id_column": "series_id",
            },
            df_multi_long,
            {
                "data_format": "long",
                "target": "value",
                "date_column": "date",
                "series_id_column": "series_id",
                "index_type": "datetime",
                "frequency": "D",
                "exog_columns": [],
                "categorical_exog": [],
            },
        ),
        (
            {"target": "x"},
            df_h2o,
            {
                "data_format": "single",
                "target": "x",
                "date_column": None,
                "series_id_column": None,
                "index_type": "datetime",
                "frequency": "MS",
                "exog_columns": [],
                "categorical_exog": [],
            },
        ),
    ],
    ids=["single_categorical_exog", "wide", "long", "index_dates"],
)
def test_profile_structure_output(kwargs, data, expected):
    """
    Test that profile_structure() returns the documented structural fields
    (format, target, sorted series, date and series id columns, index type,
    frequency and exogenous columns) of the profile.
    """
    profile = ForecastingAssistant().profile(data=data, **kwargs)

    assert profile_structure(profile.data_profile) == expected


def test_profile_structure_ignores_values_and_length_of_the_data():
    """
    Test that two profiles of the same structure but different observations
    (values, length) have the same structure.
    """
    assistant = ForecastingAssistant()
    full = assistant.profile(data=df_single, target="sales", date_column="date")
    short = assistant.profile(
        data=df_single.iloc[:60].assign(sales=lambda d: d["sales"] * 2.0),
        target="sales",
        date_column="date",
    )

    assert profile_structure(full.data_profile) == profile_structure(
        short.data_profile
    )


# =============================================================================
# structure_differences
# =============================================================================
def test_structure_differences_output_when_profiles_differ():
    """
    Test that structure_differences() lists each differing field as
    `'name: first != second'`, in the order of the structure, and nothing
    for the fields that match.
    """
    assistant = ForecastingAssistant()
    single = assistant.profile(data=df_h2o, target="x").data_profile
    wide = assistant.profile(
        data=df_multi_wide, target=["series_a", "series_b"], date_column="date"
    ).data_profile

    assert structure_differences(single, wide) == [
        "data_format: 'single' != 'wide'",
        "target: 'x' != ['series_a', 'series_b']",
        "date_column: None != 'date'",
        "frequency: 'MS' != 'D'",
    ]


def test_structure_differences_output_when_profiles_have_same_structure():
    """
    Test that structure_differences() returns an empty list when the
    structure matches (the same data, or the same data shorter).
    """
    assistant = ForecastingAssistant()
    full = assistant.profile(data=df_single, target="sales", date_column="date")
    short = assistant.profile(
        data=df_single.iloc[:60], target="sales", date_column="date"
    )

    assert structure_differences(full.data_profile, full.data_profile) == []
    assert structure_differences(full.data_profile, short.data_profile) == []


@pytest.mark.parametrize(
    "first, second, expected",
    [
        ("MS", "ME", True),
        ("W-SUN", "W-MON", True),
        ("QS-JAN", "QE-DEC", True),
        ("YS", "YE-DEC", True),
        ("D", "D", True),
        (None, None, True),
        ("MS", "2MS", False),
        ("MS", "QS-JAN", False),
        ("D", "B", False),
        ("s", "ms", False),
        ("MS", None, False),
    ],
)
def test_same_period_output(first, second, expected):
    """
    Test that same_period() tells apart the period of two frequencies and
    not the date their observations are stamped with.
    """
    assert same_period(first, second) is expected
    assert same_period(second, first) is expected


def test_structure_differences_output_when_same_period_or_series_change():
    """
    Test that structure_differences() returns an empty list for monthly
    data stamped on another day of the month, and for long format data with
    one more series: both are profiled again, not rejected.
    """
    assistant = ForecastingAssistant()
    month_start = assistant.profile(data=df_h2o, target="x").data_profile
    data = df_h2o.copy()
    data.index = data.index + pd.offsets.MonthEnd(0)
    month_end = assistant.profile(data=data, target="x").data_profile
    long_arguments = {
        "target": "value", "date_column": "date", "series_id_column": "series_id"
    }
    two = assistant.profile(data=df_multi_long, **long_arguments).data_profile
    three = assistant.profile(
        data=pd.concat([
            df_multi_long,
            df_multi_long[df_multi_long["series_id"] == "store_a"].assign(
                series_id="store_c"
            ),
        ]),
        **long_arguments,
    ).data_profile

    assert month_end.frequency == "ME"
    assert structure_differences(month_start, month_end) == []
    assert structure_differences(two, three) == []


def test_structure_differences_cuts_lists_at_five_items():
    """
    Test that a list of more than 5 items (series, target) is cut at 5 with
    its length, and a list of at most 5 is shown whole.
    """
    assistant = ForecastingAssistant()
    index = pd.date_range("2023-01-01", periods=30, freq="D")
    targets_7 = [f"s{i}" for i in range(7)]
    targets_8 = [f"s{i}" for i in range(8)]
    seven = assistant.profile(
        data=pd.DataFrame({"date": index, **{t: range(30) for t in targets_7}}),
        target=targets_7,
        date_column="date",
    ).data_profile
    eight = assistant.profile(
        data=pd.DataFrame({"date": index, **{t: range(30) for t in targets_8}}),
        target=targets_8,
        date_column="date",
    ).data_profile
    five = assistant.profile(
        data=pd.DataFrame({"date": index, **{t: range(30) for t in targets_7[:5]}}),
        target=targets_7[:5],
        date_column="date",
    ).data_profile

    first_five = "['s0', 's1', 's2', 's3', 's4']"
    assert structure_differences(seven, eight) == [
        f"target: {first_five} (first 5 of 7) != {first_five} (first 5 of 8)",
    ]
    assert structure_differences(five, seven) == [
        f"target: {first_five} != {first_five} (first 5 of 7)",
    ]


# =============================================================================
# _check_plan_matches_profile
# =============================================================================
def test_check_plan_matches_profile_passes_when_plan_built_for_the_profile():
    """
    Test that _check_plan_matches_profile() accepts a plan built from the
    same profile, and from a profile of the same structure with fewer
    observations.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    short = assistant.profile(
        data=df_single.iloc[:60], target="sales", date_column="date"
    )
    plan = assistant.plan(profile, steps=5)

    assert _check_plan_matches_profile(plan, profile.data_profile) is None
    assert _check_plan_matches_profile(plan, short.data_profile) is None


def test_check_plan_matches_profile_InvalidInputError_when_frequency_differs():
    """
    Test that a plan built for monthly data used with daily data raises
    InvalidInputError with the field 'plan'.
    """
    assistant = ForecastingAssistant()
    h2o_profile = assistant.profile(data=df_h2o, target="x")
    plan = assistant.plan(h2o_profile, steps=5)
    profile = assistant.profile(data=df_single, target="sales", date_column="date")

    err_msg = re.escape(
        "The plan was built for data of frequency 'MS', and the data has "
        "frequency 'D'. Build the plan from the profile of these data with "
        "`plan()`."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_plan_matches_profile(plan, profile.data_profile)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "plan"


def test_check_plan_matches_profile_output_when_same_period():
    """
    Test that a plan built for monthly data stamped on the first day of the
    month ('MS') is accepted for data stamped on the last ('ME').
    """
    assistant = ForecastingAssistant()
    plan = assistant.plan(assistant.profile(data=df_h2o, target="x"), steps=5)
    data = df_h2o.copy()
    data.index = data.index + pd.offsets.MonthEnd(0)
    profile = assistant.profile(data=data, target="x")

    assert plan.frequency == "MS"
    assert _check_plan_matches_profile(plan, profile.data_profile) is None


def test_check_plan_matches_profile_InvalidInputError_when_task_type_does_not_fit_data():
    """
    Test that a single-series plan used with wide multi-series data of the
    same frequency raises the task type error of _validate_task_input().
    """
    assistant = ForecastingAssistant()
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5,
    )
    profile = assistant.profile(
        data=df_multi_wide, target=["series_a", "series_b"], date_column="date"
    )

    err_msg = re.escape(
        "Task type 'single_series' supports a single series only, but the "
        "input contains 2 series (['series_a', 'series_b']). Use a "
        "multi-series forecaster (e.g. 'ForecasterRecursiveMultiSeries') or "
        "provide a single series."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_plan_matches_profile(plan, profile.data_profile)

    assert exc_info.value.field == "forecaster"


def test_check_plan_matches_profile_InvalidInputError_when_plan_uses_exog_and_data_has_none():
    """
    Test that a plan with exogenous variables used with data that has none
    raises InvalidInputError with the field 'plan'.
    """
    assistant = ForecastingAssistant()
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5,
    )
    profile = assistant.profile(data=df_no_exog, target="sales", date_column="date")
    assert plan.use_exog is True

    err_msg = re.escape(
        "The plan uses exogenous variables and the data has none. Build the "
        "plan from the profile of these data with `plan()`."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_plan_matches_profile(plan, profile.data_profile)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "plan"


def test_check_plan_matches_profile_InvalidInputError_when_calendar_features_without_datetime_index():
    """
    Test that a plan with calendar features used with data without a
    datetime index raises InvalidInputError with the field 'plan'. The plan
    is a daily one edited to the frequency of the data (None).
    """
    assistant = ForecastingAssistant()
    plan = assistant.plan(
        assistant.profile(data=df_single, target="sales", date_column="date"),
        steps=5,
    )
    plan = plan.model_copy(update={"frequency": None, "use_exog": False})
    profile = assistant.profile(data=df_range_index, target="sales")
    assert profile.data_profile.index_type == "range"
    assert plan.forecaster_kwargs["calendar_features"]

    err_msg = re.escape(
        "The plan has calendar features, which need dates, and the data has "
        "no datetime index. Build the plan from the profile of these data "
        "with `plan()`."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_plan_matches_profile(plan, profile.data_profile)

    assert exc_info.value.field == "plan"


# =============================================================================
# _check_cv_matches_profile
# =============================================================================
def test_check_cv_matches_profile_passes_when_structure_matches():
    """
    Test that _check_cv_matches_profile() accepts a CVResult for the same
    data, and for the same data shorter.
    """
    assistant = ForecastingAssistant()
    profile = assistant.profile(data=df_single, target="sales", date_column="date")
    short = assistant.profile(
        data=df_single.iloc[:60], target="sales", date_column="date"
    )
    cv = assistant.create_cv(profile, assistant.plan(profile, steps=5))

    assert _check_cv_matches_profile(cv, profile.data_profile) is None
    assert _check_cv_matches_profile(cv, short.data_profile) is None


def test_check_cv_matches_profile_InvalidInputError_when_structure_differs():
    """
    Test that a CVResult created for single-series monthly data used with
    wide multi-series daily data raises InvalidInputError with the field
    'cv', listing the fields that differ.
    """
    assistant = ForecastingAssistant()
    h2o_profile = assistant.profile(data=df_h2o, target="x")
    cv = assistant.create_cv(h2o_profile, assistant.plan(h2o_profile, steps=5))
    profile = assistant.profile(
        data=df_multi_wide, target=["series_a", "series_b"], date_column="date"
    )

    err_msg = re.escape(
        "The CVResult was created for data of another structure "
        "(data_format: 'single' != 'wide'; "
        "target: 'x' != ['series_a', 'series_b']; "
        "date_column: None != 'date'; "
        "frequency: 'MS' != 'D'). Create the strategy from the profile of "
        "these data with `create_cv()`, or pass its TimeSeriesFold "
        "(`cv.cv`)."
    )
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _check_cv_matches_profile(cv, profile.data_profile)

    assert exc_info.value.code == "invalid_argument"
    assert exc_info.value.field == "cv"


def _fake_read_csv(monkeypatch, frames: list) -> list:
    """
    Replace `pd.read_csv` by a fake that returns the next frame of `frames`
    for each call and records its arguments.
    """
    calls = []

    def read_csv(*args, **kwargs):
        calls.append((args, kwargs))
        return frames[len(calls) - 1].copy()

    monkeypatch.setattr(pd, "read_csv", read_csv)

    return calls


def test_resolve_data_and_target_reads_url_with_semicolon_in_two_steps(monkeypatch):
    """
    Test that a URL whose default read has a ';' in a column name downloads
    the start of the file to tell its dialect and is read again with
    `sep=';'` and `decimal=','`.
    """
    url = "https://example.com/eu.csv"
    one_column = pd.DataFrame({"date;y": ["2020-01-01;1,5", "2020-01-02;2,5"]})
    two_columns = pd.DataFrame({"date": ["2020-01-01", "2020-01-02"], "y": [1.5, 2.5]})
    calls = _fake_read_csv(monkeypatch, [one_column, two_columns])
    sampled = []

    def read_url_sample(value):
        sampled.append(value)
        return CsvSample("date;y\n2020-01-01;1,5\n2020-01-02;2,5\n", "utf-8")

    monkeypatch.setattr(utils_module, "read_url_sample", read_url_sample)

    data, target = _resolve_data_and_target(url, "y")

    assert sampled == [url]
    assert calls == [((url,), {}), ((url,), {"sep": ";", "decimal": ","})]
    assert list(data.columns) == ["date", "y"]
    assert data["y"].tolist() == [1.5, 2.5]
    assert target == "y"


def test_resolve_data_and_target_reads_url_once_when_it_is_a_comma_file(monkeypatch):
    """
    Test that a URL whose columns hold no ';' or tabulator is read once with
    `pd.read_csv(url)` and its start is not downloaded again.
    """
    url = "https://example.com/us.csv"
    frame = pd.DataFrame({"date": ["2020-01-01", "2020-01-02"], "y": [1.5, 2.5]})
    calls = _fake_read_csv(monkeypatch, [frame])

    def read_url_sample(value):
        raise AssertionError("the start of the file must not be downloaded")

    monkeypatch.setattr(utils_module, "read_url_sample", read_url_sample)

    data, _ = _resolve_data_and_target(url, "y")

    assert calls == [((url,), {})]
    assert data["y"].tolist() == [1.5, 2.5]


def test_resolve_data_and_target_reads_url_once_when_start_cannot_be_downloaded(
    monkeypatch,
):
    """
    Test that a URL with a ';' in a column name whose start cannot be
    downloaded keeps the first read, as before.
    """
    url = "https://example.com/eu.csv"
    frame = pd.DataFrame({"date;y": ["2020-01-01;1,5"]})
    calls = _fake_read_csv(monkeypatch, [frame])
    monkeypatch.setattr(utils_module, "read_url_sample", lambda value: None)

    data, _ = _resolve_data_and_target(url, "date;y")

    assert calls == [((url,), {})]
    assert list(data.columns) == ["date;y"]


@pytest.mark.parametrize(
    "frame, message",
    [
        (
            pd.DataFrame(
                {"date": [1.0, 2.0], "y": [None, None]},
                index=pd.Index(["2020-01-01", "2020-02-01"]),
            ),
            "its header has 2 fields and its first row 3",
        ),
        (
            pd.DataFrame(
                {"date": ["2020-01-01"], "y": [1.0], "Unnamed: 2": [None]}
            ),
            "column 'Unnamed: 2' has no name in the header and no values",
        ),
    ],
    ids=["separator at the end of every row", "column without name and values"],
)
def test_resolve_data_and_target_InvalidInputError_when_url_rows_longer_than_header(
    monkeypatch, frame, message
):
    """
    Test that a URL whose first row has more fields than its header, or with
    a column without name and values, raises with the code 'data_unreadable',
    as a local file does.
    """
    url = "https://example.com/a.csv"
    _fake_read_csv(monkeypatch, [frame])

    with pytest.raises(InvalidInputError, match=re.escape(message)) as exc_info:
        _resolve_data_and_target(url, "y")

    assert exc_info.value.code == "data_unreadable"
    assert exc_info.value.field == "data"


def test_resolve_data_and_target_reads_url_with_given_sep(monkeypatch):
    """
    Test that a URL read with a `sep` given reads once with the dialect, the
    decimal mark being detected from the start of the file.
    """
    url = "https://example.com/eu.csv"
    frame = pd.DataFrame({"date": ["2020-01-01"], "y": [1.5]})
    calls = _fake_read_csv(monkeypatch, [frame])
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date;y\n2020-01-01;1,5\n", "utf-8"
        ),
    )

    _resolve_data_and_target(url, "y", sep=";")

    assert calls == [((url,), {"sep": ";", "decimal": ","})]


def test_resolve_data_and_target_InvalidInputError_when_url_dialect_is_ambiguous(
    monkeypatch,
):
    """
    Test that a URL whose dialect cannot be told raises the InvalidInputError
    of the dialect with the code 'data_unreadable' and the field 'data', not
    the error of a URL that cannot be read.
    """
    url = "https://example.com/eu.csv"
    frame = pd.DataFrame({"date;y,x": ["2020-01-01;1,5"]})
    _fake_read_csv(monkeypatch, [frame])
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date;y,x\n2020-01-01;1,5\n2020-01-02;2,5\n", "utf-8"
        ),
    )

    err_msg = re.escape(
        f"The separator of the CSV file '{url}' cannot be told: its header "
        f"reads with ',' (2 columns) and ';' (2 columns)."
    )
    with pytest.raises(InvalidInputError, match=err_msg + "$") as exc_info:
        _resolve_data_and_target(url, "y")

    assert not isinstance(exc_info.value, DataNotFoundError)
    assert exc_info.value.code == "data_unreadable"
    assert exc_info.value.field == "data"


@pytest.mark.parametrize(
    "sep, decimal, field",
    [("x", None, "sep"), (None, "x", "decimal"), (",", ",", "decimal")],
)
def test_resolve_data_and_target_InvalidInputError_when_sep_or_decimal_not_valid(
    sep, decimal, field
):
    """
    Test that an invalid `sep` or `decimal` raises before any file is read,
    for a path, a URL and data in memory.
    """
    for data in ("data.csv", "https://example.com/a.csv", df_h2o_text):
        with pytest.raises(InvalidInputError) as exc_info:
            _resolve_data_and_target(data, "x", sep=sep, decimal=decimal)
        assert exc_info.value.field == field



def test_resolve_data_and_target_reads_url_when_comma_read_cannot_parse(monkeypatch):
    """
    Test that a URL whose rows cannot be read with ',' (a ';' file with
    different numbers of decimal commas per row) downloads the start of the
    file to tell its dialect and is read with `sep=';'` and `decimal=','`.
    """
    url = "https://example.com/ragged.csv"
    frame = pd.DataFrame({"date": ["2020-01-01", "2020-01-02"], "y": [1.5, 2.0]})
    calls = []

    def read_csv(*args, **kwargs):
        calls.append((args, kwargs))
        if not kwargs:
            raise pd.errors.ParserError("Expected 2 fields in line 4, saw 3")
        return frame.copy()

    monkeypatch.setattr(pd, "read_csv", read_csv)
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date;y;x\n2020-01-01;1,5;2\n2020-01-02;2;2,5\n", "utf-8"
        ),
    )

    data, _ = _resolve_data_and_target(url, "y")

    assert calls == [((url,), {}), ((url,), {"sep": ";", "decimal": ","})]
    assert data["y"].tolist() == [1.5, 2.0]


def test_resolve_data_and_target_DataNotFoundError_when_comma_url_cannot_parse(
    monkeypatch,
):
    """
    Test that a URL of a ',' file that pandas cannot read still raises a
    DataNotFoundError with the code 'data_unreadable' and the reason of
    pandas, after its start told no other dialect.
    """
    url = "https://example.com/bad.csv"

    def read_csv(*args, **kwargs):
        raise pd.errors.ParserError("Expected 2 fields in line 3, saw 4")

    monkeypatch.setattr(pd, "read_csv", read_csv)
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date,y\n2020-01-01,1\n2020-01-02,2,3,4\n", "utf-8"
        ),
    )

    err_msg = re.escape(
        f"Could not read CSV from URL: '{url}'. Expected 2 fields in line 3, "
        f"saw 4"
    )
    with pytest.raises(DataNotFoundError, match="^" + err_msg + "$") as exc_info:
        _resolve_data_and_target(url, "y")

    assert exc_info.value.code == "data_unreadable"


def test_resolve_data_and_target_reads_url_with_thousands_detected(monkeypatch):
    """
    Test that a URL of a ';' file whose start has '870' next to '1.020' is
    read again with ',' as decimal mark and '.' as thousands separator, and
    that the dialect recorded for the script names the thousands separator.
    """
    url = "https://example.com/eu.csv"
    one_column = pd.DataFrame({"date;y": ["2020-01-01;870", "2020-02-01;1.020"]})
    two_columns = pd.DataFrame({"date": ["2020-01-01", "2020-02-01"], "y": [870, 1020]})
    calls = _fake_read_csv(monkeypatch, [one_column, two_columns])
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date;y\n2020-01-01;870\n2020-02-01;1.020\n", "utf-8"
        ),
    )

    data, _ = _resolve_data_and_target(url, "y")

    assert calls == [
        ((url,), {}),
        (
            (url,),
            {"sep": ";", "decimal": ",", "thousands": ".", "dtype": {"date": str}},
        ),
    ]
    assert data["y"].tolist() == [870, 1020]
    assert utils_module._READ_CSV_DIALECT.get() == (
        url, ";", ",", ".", None, (), "utf-8"
    )


def test_resolve_data_and_target_reads_url_with_thousands_given(monkeypatch):
    """
    Test that a `thousands` given for a URL skips the read with ',' and '.'
    and reads the file once with ',' as decimal mark.
    """
    url = "https://example.com/eu.csv"
    frame = pd.DataFrame({"date": ["2020-01-01", "2020-02-01"], "y": [1870, 1020]})
    calls = _fake_read_csv(monkeypatch, [frame])
    monkeypatch.setattr(
        utils_module,
        "read_url_sample",
        lambda value: CsvSample(
            "date;y\n2020-01-01;1.870\n2020-02-01;1.020\n", "utf-8"
        ),
    )

    data, _ = _resolve_data_and_target(url, "y", thousands=".")

    assert calls == [
        (
            (url,),
            {"sep": ";", "decimal": ",", "thousands": ".", "dtype": {"date": str}},
        )
    ]
    assert data["y"].tolist() == [1870, 1020]


def test_resolve_data_and_target_reads_url_again_when_text_column_has_thousands(
    monkeypatch,
):
    """
    Test that a URL read with the `sep` ';' and `decimal` ',' given, whose
    column is text because it holds '1.705', is read again with '.' as
    thousands separator.
    """
    url = "https://example.com/eu.csv"
    text = pd.DataFrame({"date": ["2020-01-01", "2020-02-01"], "y": ["1.705", "1.870"]})
    numbers = pd.DataFrame({"date": ["2020-01-01", "2020-02-01"], "y": [1705, 1870]})
    calls = _fake_read_csv(monkeypatch, [text, numbers])

    data, _ = _resolve_data_and_target(url, "y", sep=";", decimal=",")

    assert calls == [
        ((url,), {"sep": ";", "decimal": ","}),
        (
            (url,),
            {"sep": ";", "decimal": ",", "thousands": ".", "dtype": {"date": str}},
        ),
    ]
    assert data["y"].tolist() == [1705, 1870]


@pytest.mark.parametrize(
    "kwargs, field, message",
    [
        (
            {"thousands": "."},
            "thousands",
            "`thousands` cannot be '.' when `sep` is ',': '.' separates the "
            "thousands where ',' is the decimal mark, which cannot also "
            "separate the fields.",
        ),
        (
            {"decimal": ","},
            "decimal",
            "`decimal` cannot be ',' when `sep` is ',': the same character "
            "would separate the fields and the decimals.",
        ),
    ],
    ids=["thousands", "decimal comma"],
)
def test_resolve_data_and_target_InvalidInputError_when_no_url_sample_and_sep_misfit(
    monkeypatch, kwargs, field, message
):
    """
    Test that a URL read although its start could not be downloaded (the
    separator is then ',') is rejected when the thousands separator or the
    decimal mark given does not fit that separator.
    """
    url = "https://example.com/eu.csv"
    frame = pd.DataFrame({"date": ["2020-01-01"], "y": [1.0]})
    _fake_read_csv(monkeypatch, [frame])
    monkeypatch.setattr(utils_module, "read_url_sample", lambda value: None)

    err_msg = "^" + re.escape(message) + "$"
    with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
        _resolve_data_and_target(url, "y", **kwargs)

    assert not isinstance(exc_info.value, DataNotFoundError)
    assert exc_info.value.field == field


@contextmanager
def _served(directory):
    """
    Serve the files of `directory` over HTTP on the local machine while the
    block runs, and give the URL of the directory.
    """

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(directory), **kwargs)

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{http.server_address[1]}"
    finally:
        http.shutdown()
        http.server_close()


@pytest.mark.parametrize(
    "sep, decimal, kwargs",
    [
        (",", ".", {}),
        (";", ",", {}),
        (";", ",", {"sep": ";", "decimal": ","}),
    ],
    ids=["comma", "semicolon", "dialect given"],
)
def test_resolve_data_and_target_reads_url_of_cp1252_file(
    tmp_path, sep, decimal, kwargs
):
    """
    Test that a URL of a CSV file in cp1252 (the CSV that Excel saves on
    Windows) is read as cp1252, also with its dialect given (a file read
    again with the dialect of its profile), and that the encoding and its
    note are recorded with the dialect for the script.
    """
    write_cp1252(tmp_path, name="excel.csv", sep=sep, decimal=decimal)

    with _served(tmp_path) as root:
        url = f"{root}/excel.csv"
        data, target = _resolve_data_and_target(url, "año", **kwargs)

    assert target == "año"
    assert data.columns.tolist() == ["fecha", "año", "zona"]
    assert data["zona"].tolist()[:2] == ["Cádiz", "Peñíscola"]
    assert utils_module._READ_CSV_DIALECT.get() == (
        url, sep, decimal, None, "%d/%m/%Y", (cp1252_note(),), "cp1252"
    )


def test_resolve_data_and_target_InvalidInputError_when_url_is_utf16(tmp_path):
    """
    Test that a URL of a CSV file in UTF-16 raises an InvalidInputError with
    the code 'data_unreadable' and the hint that asks for a copy in UTF-8,
    instead of being read as cp1252.
    """
    df_dialect.to_csv(tmp_path / "unicode.csv", index=False, encoding="utf-16")

    with _served(tmp_path) as root:
        url = f"{root}/unicode.csv"
        err_msg = re.escape(
            f"The CSV file '{url}' could not be read: it is written in UTF-16"
        )
        with pytest.raises(InvalidInputError, match=err_msg) as exc_info:
            _resolve_data_and_target(url, "y")

    assert exc_info.value.code == "data_unreadable"
    assert exc_info.value.hint == ENCODING_HINT
