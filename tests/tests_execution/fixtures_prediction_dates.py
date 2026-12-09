# Fixtures for the prediction dates tests (execution/prediction_dates)
#
# Predictions shaped like those of the backtesting of skforecast 0.28: daily
# data at 01:00 in Europe/Madrid, two folds of three steps. The second fold
# follows the daylight saving time change of 2025-03-30, and skforecast dates
# its predictions at 02:00, one hour after the dates of the data: their
# `step` and `y_true` are missing.

import numpy as np
import pandas as pd


_dates_in_data = pd.date_range(
    "2025-03-28 01:00", periods=6, freq="D", tz="Europe/Madrid"
)
_dates_shifted = _dates_in_data[:3].append(
    _dates_in_data[3:] + pd.Timedelta(hours=1)
)

# Every prediction is dated at a date of the data
predictions_in_data = pd.DataFrame(
    {
        "fold": [0, 0, 0, 1, 1, 1],
        "step": [1, 2, 3, 1, 2, 3],
        "y_true": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0],
        "pred": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5],
    },
    index=_dates_in_data,
)

# The same, with a date of the data whose target has no value: the `step`
# is there, only `y_true` is missing
predictions_without_value = predictions_in_data.assign(
    y_true=[10.0, np.nan, 12.0, 13.0, 14.0, 15.0]
)

# The three predictions of the second fold are dated at 02:00
predictions_shifted = pd.DataFrame(
    {
        "fold": [0, 0, 0, 1, 1, 1],
        "step": [1.0, 2.0, 3.0, np.nan, np.nan, np.nan],
        "y_true": [10.0, 11.0, 12.0, np.nan, np.nan, np.nan],
        "pred": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5],
    },
    index=_dates_shifted,
)

# Only the last prediction is
predictions_shifted_one = pd.DataFrame(
    {
        "fold": [0, 0, 0, 1, 1, 1],
        "step": [1.0, 2.0, 3.0, 1.0, 2.0, np.nan],
        "y_true": [10.0, 11.0, 12.0, 13.0, 14.0, np.nan],
        "pred": [10.5, 11.5, 12.5, 13.5, 14.5, 15.5],
    },
    index=_dates_in_data[:5].append(_dates_shifted[5:]),
)

# Two series (a `level` column): the three predictions of the second fold of
# each one
predictions_shifted_multi = pd.concat([
    predictions_shifted.assign(level="a"),
    predictions_shifted.assign(level="b"),
])[["level", "fold", "step", "y_true", "pred"]]

# Dates without time zone, and in UTC, that are not in the data
predictions_shifted_naive = predictions_shifted.set_axis(
    _dates_shifted.tz_localize(None)
)
predictions_shifted_utc = predictions_shifted.set_axis(
    _dates_shifted.tz_convert("UTC")
)

# Predictions of skforecast 0.26 or earlier: no `step` nor `y_true`
predictions_without_step = predictions_in_data[["fold", "pred"]]
