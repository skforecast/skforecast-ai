################################################################################
#                              Profile schemas                                 #
#                                                                              #
# Profile schemas: data description and forecaster-specific analysis           #
# This work by skforecast team is licensed under the Apache License 2.0        #
################################################################################

from __future__ import annotations
from typing import Annotated, ClassVar, Literal
import pandas as pd
from pydantic import BaseModel, Field, field_validator, model_validator
from .._display import DisplayMixin, render_profile
from .._validation import validate_frequency
from ..exceptions import InvalidInputError
from ._compat import PickleDefaultsMixin
from .explainable import ExplainableResult

class SeriesLengthInfo(BaseModel):
    """
    Per-series index range and observation count.

    Attributes
    ----------
    start : str, default None
        First timestamp of the series as a string (e.g. `'2020-01-01'`):
        its first row in long format, its first value in wide format. None
        when the index is not datetime.
    end : str, default None
        Last timestamp of the series as a string: its last row in long
        format, its last value in wide format. None when the index is not
        datetime.
    length : int
        Number of observations in the series: its rows in long format, the
        rows from its first to its last value in wide format.
    """

    start: str | None = None
    end: str | None = None
    length: int


def _resolve_observation_counts(
    series_lengths: dict[str, SeriesLengthInfo],
    frequency: str | None,
) -> tuple[int, int]:
    """
    Resolve the span index length and the total number of observations.

    Merges the two quantities the assistant needs from the per-series
    ranges: the length of the union datetime index that spans every
    series (used for lag, window, and cross-validation sizing) and the
    pooled total number of observations (used for estimator sizing).

    Parameters
    ----------
    series_lengths : dict
        Mapping of series name to its `SeriesLengthInfo`.
    frequency : str, default None
        Inferred pandas frequency string. When None, or when datetime
        bounds are missing, the span falls back to the longest individual
        series.

    Returns
    -------
    span_index_length : int
        Number of observations in the union index from the earliest start
        to the latest end at `frequency`.
    n_total_observations : int
        Sum of every series length.
    """
    infos = list(series_lengths.values())
    n_total_observations = sum(info.length for info in infos)

    starts = [info.start for info in infos if info.start is not None]
    ends = [info.end for info in infos if info.end is not None]
    if not starts or not ends or frequency is None:
        return max(info.length for info in infos), n_total_observations

    start = min(pd.Timestamp(s) for s in starts)
    end = max(pd.Timestamp(e) for e in ends)
    try:
        span_index_length = len(
            pd.date_range(start=start, end=end, freq=frequency)
        )
    except (ValueError, TypeError):
        span_index_length = max(info.length for info in infos)

    return span_index_length, n_total_observations


class DataProfile(PickleDefaultsMixin, BaseModel):
    """
    Profile of the input time series dataset.

    Attributes
    ----------
    data_format : str, default 'single'
        Layout of the dataset. One of `'single'`, `'wide'`, `'long'`.
    n_series : int
        Number of individual time series.
    series_lengths : dict
        Mapping of series name to its `SeriesLengthInfo` (start, end,
        and length). Always populated, including single series (keyed by
        the target name). A series of long format spans its own rows, and
        one of wide format the rows from its first to its last value (the
        missing values at both ends are dates it has not started or has
        ended on). The task-aware effective number of
        observations is derived from this mapping (span for
        `multi_series`, common length for `multivariate`, single length
        otherwise).
    span_index_length : int
        Length of the union datetime index spanning every series, from
        the earliest start to the latest end at `frequency`. Falls back
        to the longest individual series when datetime bounds or
        frequency are unavailable. Computed automatically from
        `series_lengths`, except for wide format when given: there it is
        the dates of the frame, from its first row to its last one, which
        every series shares.
    n_total_observations : int
        Pooled total number of observations across all series (the sum of
        every series length). Computed automatically from
        `series_lengths`.
    n_observations_display : int
        Task-agnostic observation count for display and summaries: the
        series length for a single series, `span_index_length` otherwise.
    time_zone : str, default None
        Name of the time zone of the dates (`'Europe/Madrid'`, `'UTC'`),
        or None when they have none or it cannot be rebuilt from its name.
        `start_date` is then written as local time, without its UTC
        offset, and the positions and the dates of a cross-validation
        strategy are counted on the local times of the data, which skip or
        repeat an hour at a daylight saving change.
    span_start_date : str, None
        First date of the span of `span_index_length`: `start_date`, or in
        long format the earliest first date of the series.
    dates_have_time : bool
        Whether the dates are written with their time of day, also at
        midnight: True when some date of the data has a time of day other
        than midnight (data finer than a day).
    target : str, list
        Name(s) of the target column(s). A single string for single
        series and long format. A list of strings for wide format where
        each element is a series column.
    target_dtype : str, default 'numeric'
        Data type category of the target column. One of `'numeric'`,
        `'categorical'`, `'other'`.
    target_stats : dict
        Mapping of target column (or series name) to a dict with keys
        `'min'`, `'max'`, `'mean'`, `'std'` computed on non-NaN
        values. Empty dict if no valid observations exist.
    missing_target : dict
        Mapping of target column (or series name) to count of NaN values.
        Only entries with at least one missing value are included.
    date_column : str, default None
        Name of the column containing timestamps.
    series_id_column : str, default None
        Name of the column identifying individual series.
    index_type : str
        Type of the DataFrame index. One of `'datetime'`, `'range'`,
        `'other'`.
    frequency : str, default None
        Inferred pandas frequency string (e.g. `'h'`, `'D'`, `'ME'`). In long
        format, the frequency shared by every series.
    frequency_is_set : bool, default False
        Whether the index already has a frequency set (`index.freq`). False
        when the rows were not in date order.
    index_is_monotonic : bool, default True
        Whether the input was in ascending date order (within each series,
        for long format). Rows out of order are sorted before profiling,
        with a note in `warnings`, so the other fields describe the sorted
        data.
    has_gaps : bool, default False
        Whether the datetime index has missing timestamps within its range
        (in long format, whether any series has them within its own range).
    closed_weekdays : list, default []
        Days of the week (0 for Monday) that every missing timestamp falls
        on, when the data (each series, in long format) never has a date on
        them, as a shop closed on Sundays: the days the note on missing
        timestamps names. Empty when no timestamp is missing, when one of
        them falls on a day of the week that has dates, or when the
        frequency is coarser than a day.
    has_duplicate_timestamps : bool, default False
        Whether some timestamps appear in several identical rows, which the
        generated code drops. Timestamps repeated with different values
        raise a `ValueError` during profiling.
    exog_columns : list
        Names of exogenous predictor columns.
    categorical_exog : list
        Subset of `exog_columns` that are categorical.
    missing_exog : dict
        Mapping of exogenous column name to count of missing values.
        Only columns with at least one missing value are included.
    unused_columns : list, default []
        Columns of the data that are neither the target, the date, the
        series id nor an exogenous variable: left out with `exog_columns`
        of `profile()`, or columns of data passed with a saved profile that
        does not name them. The generated script does not read them.
    data_path : str, default 'data.csv'
        Path to the source CSV file. Derived automatically during
        profiling: if the input is a file path, this stores it; if the
        input is a DataFrame, defaults to `'data.csv'`.
    csv_sep : str, default ','
        Separator of the fields of the CSV file of `data_path`: `','`,
        `';'` or a tabulator. Detected when the file is profiled, or given
        with `sep`; the generated script reads the file with it. `','` for
        data passed in memory.
    csv_decimal : str, default '.'
        Decimal mark of the CSV file of `data_path`: `'.'` or `','`, the
        latter only when `csv_sep` is not `','`. Detected when the file is
        profiled, or given with `decimal`; the generated script reads the
        file with it.
    csv_thousands : str, None, default None
        Thousands separator of the CSV file of `data_path`: `'.'`, only
        with `','` as `csv_decimal`, or None when its numbers have none.
        Detected when the file is profiled, or given with `thousands`; the
        generated script reads the file with it.
    csv_encoding : str, default 'utf-8'
        Encoding of the CSV file of `data_path`: `'utf-8'`, with or without
        a byte order mark, or `'cp1252'` (Windows-1252, the "CSV" that
        Excel saves on Windows) for a file that is not UTF-8, with a note
        in `warnings`, as that encoding cannot be checked. Detected every
        time the file is read; the generated script reads the file with
        `encoding='cp1252'`. `'utf-8'` for data passed in memory.
    date_format : str, None, default None
        Format the generated script reads the dates of `date_column` with
        (`pandas.to_datetime(..., format=date_format)`), or None when it
        reads them without one, as pandas guesses it from the first date:
        `'%d/%m/%Y'` and the like for dates written day first (which pandas
        reads month first unless told, whatever the first date), the order
        given with `dayfirst` for dates that read both day first and month
        first, and `'%Y%m%d'` for dates written as whole numbers
        (`20200131`).
    warnings : list
        Human-readable warnings generated during profiling.
    """

    # -- Structure / Format --
    data_format: Literal["single", "wide", "long"] = "single"
    n_series: int
    series_lengths: dict[str, SeriesLengthInfo]
    span_index_length: int = 0
    n_total_observations: int = 0

    # -- Target --
    target: str | list[str]
    target_dtype: Literal["numeric", "categorical", "other"] = "numeric"
    target_stats: dict[str, dict[str, float]] = Field(default_factory=dict)
    missing_target: dict[str, int] = Field(default_factory=dict)

    # -- Index / Time --
    date_column: str | None = None
    series_id_column: str | None = None
    index_type: Literal["datetime", "range", "other"]
    frequency: str | None = None
    frequency_is_set: bool = False
    index_is_monotonic: bool = True
    has_gaps: bool = False
    closed_weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(
        default_factory=list
    )
    has_duplicate_timestamps: bool = False

    # -- Exogenous --
    exog_columns: list[str] = Field(default_factory=list)
    categorical_exog: list[str] = Field(default_factory=list)
    missing_exog: dict[str, int] = Field(default_factory=dict)
    unused_columns: list[str] = Field(default_factory=list)

    # -- Source --
    data_path: str = "data.csv"
    csv_sep: Literal[",", ";", "\t"] = ","
    csv_decimal: Literal[".", ","] = "."
    csv_thousands: Literal["."] | None = None
    csv_encoding: Literal["utf-8", "cp1252"] = "utf-8"
    date_format: str | None = None

    # -- Train/test split --
    start_date: str | None = None
    time_zone: str | None = None

    # -- Diagnostics --
    warnings: list[str] = Field(default_factory=list)

    @field_validator("series_lengths", mode="before")
    @classmethod
    def _coerce_series_lengths(cls, value: object) -> object:
        """Coerce `int` values into `SeriesLengthInfo(length=int)`."""
        if isinstance(value, dict):
            return {
                key: ({"length": v} if isinstance(v, int) else v)
                for key, v in value.items()
            }
        return value

    @field_validator("frequency")
    @classmethod
    def _check_frequency(cls, value: str | None) -> str | None:
        """
        Check that `frequency` is a pandas frequency alias: it is written
        into the generated script, also from a profile loaded from JSON.
        """
        validate_frequency(value)
        return value

    @field_validator("date_format")
    @classmethod
    def _check_date_format(cls, value: str | None) -> str | None:
        """
        Check that `date_format` is a format of dates: it is written into the
        generated script, also from a profile loaded from JSON.
        """
        if value is not None and "%" not in value:
            raise InvalidInputError(
                f"`date_format` must be a format of dates such as '%d/%m/%Y', "
                f"got {value!r}.",
                field = "date_format",
            )
        return value

    @model_validator(mode="after")
    def _check_csv_dialect(self) -> "DataProfile":
        """
        Check that the decimal mark is not the separator, and that a
        thousands separator goes with `','` as decimal mark: the script would
        read every number with decimals as two fields, or drop the decimal
        mark of every number.
        """
        if self.csv_decimal == "," and self.csv_sep == ",":
            raise InvalidInputError(
                "`csv_decimal` cannot be ',' when `csv_sep` is ','.",
                field = "csv_decimal",
            )
        if self.csv_thousands is not None and self.csv_decimal != ",":
            raise InvalidInputError(
                f"`csv_thousands` cannot be {self.csv_thousands!r} when "
                f"`csv_decimal` is {self.csv_decimal!r}.",
                field = "csv_thousands",
            )
        return self

    @model_validator(mode="after")
    def _populate_observation_counts(self) -> "DataProfile":
        """
        Derive `span_index_length` and `n_total_observations`. The span of
        wide-format data is kept when given: its series, which can start
        and end on other rows, share the dates of the frame.
        """
        if self.series_lengths:
            span, total = _resolve_observation_counts(
                self.series_lengths, self.frequency
            )
            if not (self.data_format == "wide" and self.span_index_length):
                self.span_index_length = span
            self.n_total_observations = total
        return self

    @property
    def span_start_date(self) -> str | None:
        """
        First date of the span of the data, where `span_index_length`
        starts.

        It is `start_date`, except in long format, where `start_date` is
        the latest first date of the series and the span starts at the
        earliest one (the union index of the series). The earliest is
        taken only when `span_index_length` observations at `frequency`
        run from it to the last date of the series; otherwise (a span
        counted as the longest series, dates that mix time zones) it is
        `start_date`, as before.

        Returns
        -------
        span_start_date : str, None
            First date of the span, or None without dates.
        """
        if self.data_format != "long" or self.frequency is None:
            return self.start_date
        infos = list(self.series_lengths.values())
        try:
            starts = [pd.Timestamp(info.start) for info in infos if info.start]
            ends = [pd.Timestamp(info.end) for info in infos if info.end]
            if not starts or not ends:
                return self.start_date
            start, end = min(starts), max(ends)
            # The dates of the series carry the UTC offset of their day,
            # which differs across a daylight saving change: the span is
            # rebuilt in the zone and written as local time, as
            # `start_date` is.
            if self.time_zone is not None and start.tzinfo is not None:
                start = start.tz_convert(self.time_zone)
                end = end.tz_convert(self.time_zone)
            span = pd.date_range(start=start, end=end, freq=self.frequency)
            if self.time_zone is not None and start.tzinfo is not None:
                start = start.tz_localize(None)
        except (ValueError, TypeError):
            return self.start_date
        if len(span) != self.span_index_length:
            return self.start_date
        # Written as `start_date` is: the date alone at midnight, unless the
        # dates have a time of day.
        if start == start.normalize() and not self.dates_have_time:
            return str(start.date())
        return str(start)

    @property
    def dates_have_time(self) -> bool:
        """
        Whether the dates of the data are written with their time of day.

        True when some date has a time of day other than midnight, in local
        time for dates with a time zone (data finer than a day): every date
        the profile writes, and those derived from it (`span_start_date`,
        the `initial_train_size` of a strategy), then carries its time,
        also at midnight, where the date alone was read as a time that is
        missing. Read from the dates the profile writes, and from two dates
        rebuilt at `frequency` from `start_date` for a profile whose dates
        were written without it.

        Returns
        -------
        dates_have_time : bool
            False for dates all at midnight (a day or coarser) or without
            dates.
        """
        texts = [self.start_date] + [
            text
            for info in self.series_lengths.values()
            for text in (info.start, info.end)
        ]
        if any(text is not None and ":" in text for text in texts):
            return True
        if self.start_date is None or self.frequency is None:
            return False
        try:
            dates = pd.date_range(
                start=self.start_date, periods=2, freq=self.frequency
            )
        except (ValueError, TypeError):
            return False

        return bool((dates != dates.normalize()).any())

    @property
    def n_observations_display(self) -> int:
        """
        Task-agnostic observation count for display and summaries.

        Returns the series length for single-series data and the union
        span (`span_index_length`) for multi-series data.

        Returns
        -------
        n_observations : int
            Representative observation count for display.
        """
        if len(self.series_lengths) == 1:
            return next(iter(self.series_lengths.values())).length
        return self.span_index_length


class FutureExogFile(BaseModel):
    """
    CSV file the generated script reads the future exogenous variables from,
    and how it is written.

    Future values read from a file (`exog_path` of the MCP server, `--exog`
    of the CLI) are read by the script from that same path, with the
    dialect detected when they were read, as the data are read with the
    one of the profile (`csv_sep`, `csv_decimal`, `csv_thousands`,
    `csv_encoding`). Future values passed in memory are read from
    `exog_future.csv`, the frame saved with `to_csv()`: `','`, `'.'`, no
    thousands separator and UTF-8. The script names each argument only when
    it is not the default of pandas.

    Attributes
    ----------
    path : str, default 'exog_future.csv'
        Path of the CSV file the script reads.
    sep : str, default ','
        Separator of the fields: `','`, `';'` or a tabulator.
    decimal : str, default '.'
        Decimal mark: `'.'` or `','`, the latter only when `sep` is not
        `','`.
    thousands : str, None, default None
        Thousands separator: `'.'`, only with `','` as `decimal`, or None
        when the numbers have none.
    encoding : str, default 'utf-8'
        Encoding of the file: `'utf-8'` or `'cp1252'`.
    date_format : str, None, default None
        Format the script reads the dates with (see
        `DataProfile.date_format`), the one of the future values and not
        the one of the data, or None when it reads them without one.
    date_column : str, None, default None
        Column of the file that holds the dates, the date column of the
        data when it has one, or None for `exog_future.csv` and for a file
        of data without dates. For data dated by their index, the script
        reads the dates from it.
    blank_rows : bool, default False
        Whether the file has rows made only of separators (a spreadsheet
        saved as CSV), which hold no date and no value: the script drops
        them, as they were dropped when the file was read.
    by_position : bool, default False
        Whether the rows of the file are the steps of the horizon in order,
        without a column of positions: future values of data without dates
        whose file has no index. The script numbers them from the position
        that follows the last row of the data. False reads the first column
        as the index (the dates, or the positions of data without dates).
    """

    model_config = {"frozen": True}

    path: str = "exog_future.csv"
    sep: Literal[",", ";", "\t"] = ","
    decimal: Literal[".", ","] = "."
    thousands: Literal["."] | None = None
    encoding: Literal["utf-8", "cp1252"] = "utf-8"
    date_format: str | None = None
    date_column: str | None = None
    blank_rows: bool = False
    by_position: bool = False

    @field_validator("date_format")
    @classmethod
    def _check_date_format(cls, value: str | None) -> str | None:
        """
        Check that `date_format` is a format of dates: it is written into the
        generated script.
        """
        if value is not None and "%" not in value:
            raise InvalidInputError(
                f"`date_format` must be a format of dates such as '%d/%m/%Y', "
                f"got {value!r}.",
                field = "exog",
            )
        return value

    @model_validator(mode="after")
    def _check_csv_dialect(self) -> "FutureExogFile":
        """
        Check that the decimal mark is not the separator, and that a
        thousands separator goes with `','` as decimal mark, as for the data.
        """
        if self.decimal == "," and self.sep == ",":
            raise InvalidInputError(
                "`decimal` cannot be ',' when `sep` is ','.",
                field = "exog",
            )
        if self.thousands is not None and self.decimal != ",":
            raise InvalidInputError(
                f"`thousands` cannot be {self.thousands!r} when `decimal` is "
                f"{self.decimal!r}.",
                field = "exog",
            )
        return self


class SeriesPacf(BaseModel):
    """
    PACF-significant lags for a single series.

    Attributes
    ----------
    series_id : str
        Name of the series (target column for single/wide, series id for
        long format).
    n_observations : int
        Number of non-NaN observations in the series (all NaNs, edge and
        interior, are excluded by the count). Used as the sample size for
        the PACF significance test. Not the raw column length.
    lags : list of int
        Significant lags retained by Benjamini-Hochberg FDR correction
        and the minimum effect-size floor, ordered by descending `|PACF|`
        (importance order, not ascending index).
    pacf_abs : list of float
        Absolute PACF magnitude aligned element-wise with `lags`
        (same order).
    """

    series_id: str
    n_observations: int
    lags: list[int] = Field(default_factory=list)
    pacf_abs: list[float] = Field(default_factory=list)


class ForecastingProfile(
    PickleDefaultsMixin, DisplayMixin, ExplainableResult, BaseModel
):
    """
    High-level profile of the forecasting problem.

    Combines the dataset profile with the *coarse* modeling decisions:
    which forecaster family to use, which estimator to pair with it,
    and the alternative candidates the user could switch to. Detailed
    configuration (lags, metric, intervals, NaN handling, preprocessing)
    is left to `ForecastPlan`.

    Attributes
    ----------
    data_profile : DataProfile
        Profile of the input dataset (independent of the forecasting
        decisions).
    task_type : str
        Forecasting task category implied by the selected forecaster.
        One of `'single_series'`, `'multi_series'`, `'multivariate'`,
        `'statistical'`, `'foundation'`.
    forecaster : str
        Selected skforecast forecaster class name.
    forecaster_candidates : list
        Ordered list of compatible forecaster class names. The first
        item is the preferred default.
    estimator : str, default None
        Selected estimator: a scikit-learn compatible estimator name,
        `'Arima'` for statistical tasks, or the Hugging Face model ID of
        the foundation model for foundation tasks. `None` for the
        baseline, which has no estimator.
    estimator_candidates : list
        Ordered list of compatible estimator names. Empty for the
        baseline.
    series_pacf : list of SeriesPacf
        Per-series PACF-significant lags (the forecaster-invariant lag
        primitive). Empty for statistical and foundation tasks. The
        final lag set is derived in `plan()` by aggregating these
        primitives for the chosen forecaster.
    window_features : list of dict, default None
        Window feature configurations (dicts with keys `'stats'` and
        `'window_size'`). Computed eagerly at profile time as they are
        forecaster-invariant. None when the series is too short or the
        task is statistical/foundation.
    calendar_features : list of str, default None
        Recommended calendar feature names (a subset of those supported
        by `skforecast.preprocessing.CalendarFeatures`). Computed eagerly
        at profile time as they depend only on the index frequency and
        series length. None when the frequency is unknown, the series is
        too short, the frequency has no sub-period seasonality, or the
        task is statistical/foundation. The encoding is chosen later in
        `plan()` based on the resolved estimator.
    explanation : str
        Human-readable explanation of why this forecaster + estimator
        combination was chosen.
    """

    _explanation_title: ClassVar[str] = "Profile Explanation"

    data_profile: DataProfile
    task_type: Literal[
        "single_series",
        "multi_series",
        "multivariate",
        "statistical",
        "foundation",
    ]
    forecaster: str
    forecaster_candidates: list[str] = Field(default_factory=list)
    estimator: str | None = None
    estimator_candidates: list[str] = Field(default_factory=list)
    series_pacf: list[SeriesPacf] = Field(default_factory=list)
    window_features: list[dict] | None = None
    calendar_features: list[str] | None = None
    explanation: str

    def _rich_body(self, console, options):
        yield render_profile(self)

    def _build_llm_context(
        self,
        *,
        send_data: bool,
        for_describe: bool = False,
        send_observed: bool = False,
    ):
        """
        Describe the profile to the LLM.

        Lets a profile be passed to `ForecastingAssistant.ask()` as
        `context` on its own, before any plan exists.

        Parameters
        ----------
        send_data : bool
            Whether raw data values may be included. Has no effect here:
            a profile holds summary statistics only. The parameter is part
            of the `ExplainableResult` interface.
        for_describe : bool, default False
            Whether the context is built for `describe()`, which leaves out
            the sentences addressed to the LLM of `ask()`.
        send_observed : bool, default False
            Whether values of the dataset may be included. Has no effect
            here, for the same reason. The parameter is part of the
            `ExplainableResult` interface.

        Returns
        -------
        context : LLMContext
            Context block covering the dataset and the profile decisions.
        """

        # Deferred imports: `results` and `llm.context` import this module.
        from ..llm.context import build_context_message
        from .results import LLMContext

        return LLMContext(
            text                = build_context_message(
                                      profile      = self,
                                      for_describe = for_describe,
                                  ),
            profile             = self,
            sends_result_values = False,
        )
