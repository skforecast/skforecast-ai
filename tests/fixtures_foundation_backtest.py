# Fixtures for the backtest of a foundation model without its weights
# The Chronos-3 adapter of skforecast is replaced by deterministic forecasts,
# so the generated script runs `backtesting_foundation` without the backend
# package, the weights or the network.

import inspect

import numpy as np
import pandas as pd
import pytest

_dates = pd.date_range("2023-01-01", periods=30, freq="D")
_t = np.arange(30, dtype=float)

# A trend with a small pattern of period 3 (and 4), so the fake forecast
# (last value of the context plus the step) has a small error that changes
# with the step.
df_foundation_single = pd.DataFrame({
    "date":  _dates,
    "sales": 10.0 + _t + 0.5 * (_t % 3),
})

df_foundation_multi_wide = pd.DataFrame({
    "date":     _dates,
    "series_a": 10.0 + _t + 0.5 * (_t % 3),
    "series_b": 50.0 - _t + 0.5 * (_t % 4),
})

# Offset of the point forecast from the median for an adapter whose point
# forecast is not the median, as TabICL, Nori or TabPFN-TS with
# `point_estimate` 'mean' or 'mode'.
POINT_OFFSET = 0.25

# Width of the fake quantiles: quantile q is the median plus
# `QUANTILE_SPREAD * (q - 0.5)`, wide enough for the intervals to cover the
# observed values, so no `IntervalCoverageWarning` is raised.
QUANTILE_SPREAD = 40.0

# Arguments of `predict` in the adapter contract of skforecast 0.28.
_ADAPTER_PREDICT_ARGUMENTS = [
    "self", "steps", "context", "context_exog", "exog", "quantiles"
]


def _fake_predict(self, steps, context, context_exog, exog, quantiles):
    """
    Deterministic forecasts in the format of `_AdapterBase.predict`: for each
    series, the median is the last value of its context plus the step, and
    quantile q is the median plus `QUANTILE_SPREAD * (q - 0.5)`. With
    `point_forecast_source = 'same_call'`, the point forecast comes first
    and is the median plus `POINT_OFFSET`.
    """
    predictions = {}
    for name, series in context.items():
        median = float(series.iloc[-1]) + np.arange(1, steps + 1, dtype=float)
        if quantiles is None:
            predictions[name] = median[:, None]
            continue
        columns = [median + QUANTILE_SPREAD * (q - 0.5) for q in quantiles]
        if type(self).point_forecast_source == "same_call":
            columns = [median + POINT_OFFSET, *columns]
        predictions[name] = np.column_stack(columns)

    return predictions


def patch_fake_chronos(monkeypatch, point_forecast_source: str) -> None:
    """
    Run the default foundation model, Chronos-3, with deterministic
    forecasts instead of its weights.

    It depends on a private contract of skforecast 0.28
    (`skforecast.foundation._adapters._chronos3.Chronos3Adapter`, a subclass
    of `_AdapterBase`), and patches only two of its attributes:

    - `predict(self, steps, context, context_exog, exog, quantiles)`, which
      returns, for each series, an array of shape `(steps, 1)` without
      `quantiles`, `(steps, n_quantiles)` with them, and
      `(steps, 1 + n_quantiles)`, the point forecast first, when
      `point_forecast_source` is `'same_call'`. The real `predict` loads
      the weights, so the fake never loads them nor reaches the network,
      also with `chronos-forecasting` installed.
    - `point_forecast_source`, the class attribute that tells
      `FoundationModel` where the point forecast comes from:
      `'median_quantile'` (Chronos) takes the median, which it asks the
      adapter for when the quantiles lack it; `'same_call'` (TabICL,
      TabPFN-TS) takes the first column.

    A failure here after a change of `skforecast/foundation` means that
    contract changed upstream, not that skforecast-ai did. It also replaces
    `skforecast_ai._foundation.foundation_backend_installed`, so the
    backtest runs whether `chronos-forecasting` is installed or not.

    Parameters
    ----------
    monkeypatch : pytest MonkeyPatch
        Fixture of the test, which undoes the patches after it.
    point_forecast_source : str
        `'median_quantile'` or `'same_call'`.

    Returns
    -------
    None
    """
    from skforecast.foundation._adapters._chronos3 import Chronos3Adapter

    arguments = list(inspect.signature(Chronos3Adapter.predict).parameters)
    if arguments != _ADAPTER_PREDICT_ARGUMENTS:
        pytest.fail(
            f"The adapter contract of skforecast changed upstream: "
            f"`Chronos3Adapter.predict` takes {arguments}, the fake expects "
            f"{_ADAPTER_PREDICT_ARGUMENTS}."
        )
    monkeypatch.setattr(Chronos3Adapter, "predict", _fake_predict)
    monkeypatch.setattr(
        Chronos3Adapter, "point_forecast_source", point_forecast_source
    )
    monkeypatch.setattr(
        "skforecast_ai._foundation.foundation_backend_installed", lambda info: True
    )
