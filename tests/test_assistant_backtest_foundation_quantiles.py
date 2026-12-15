# Unit test backtest (foundation model with an interval) ForecastingAssistant
# The foundation model runs with deterministic forecasts instead of its
# weights (`patch_fake_chronos`), so these tests need neither the backend
# package nor the network.

import pandas as pd
import pytest
from skforecast.model_selection import TimeSeriesFold

from skforecast_ai import ForecastingAssistant

from tests.fixtures_foundation_backtest import (
    df_foundation_multi_wide,
    df_foundation_single,
    patch_fake_chronos,
)

assistant = ForecastingAssistant()
cv = TimeSeriesFold(steps=5, initial_train_size=20, verbose=False)


def _backtest(data: pd.DataFrame, target: str | list[str], interval: list[float]):
    """
    Backtest the default foundation model with `interval`, 2 folds of 5
    steps.
    """
    profile = assistant.profile(data=data, target=target, date_column="date")
    plan = assistant.plan(
        profile    = profile,
        steps      = 5,
        forecaster = "ForecasterFoundation",
        interval   = interval,
    )

    return assistant.backtest(
        data          = data,
        target        = target,
        date_column   = "date",
        cv            = cv,
        profile       = profile,
        plan          = plan,
        show_progress = False,
    )


@pytest.mark.parametrize(
    "point_forecast_source, interval, expected_quantiles, expected_columns, "
    "expected_pred, expected_mae, expected_error_by_step, expected_coverage",
    [
        (
            "median_quantile",
            [0.1, 0.9],
            "    quantiles         = [0.1, 0.9],\n",
            ["level", "fold", "step", "y_true", "pred", "q_0.1", "q_0.9"],
            [30.5, 31.5],
            0.5,
            [0.5, 0.75, 0.0, 0.5, 0.75],
            1.0,
        ),
        (
            "same_call",
            [0.1, 0.9],
            "    quantiles         = [0.1, 0.9],\n",
            ["level", "fold", "step", "y_true", "pred", "q_0.1", "q_0.9"],
            [30.75, 31.75],
            0.45,
            [0.25, 0.75, 0.25, 0.25, 0.75],
            1.0,
        ),
        (
            "median_quantile",
            [0.5, 0.9],
            "    quantiles         = [0.5, 0.9],\n",
            ["level", "fold", "step", "y_true", "pred", "q_0.5", "q_0.9"],
            [30.5, 31.5],
            0.5,
            [0.5, 0.75, 0.0, 0.5, 0.75],
            0.8,
        ),
        (
            "same_call",
            [0.5, 0.9],
            "    quantiles         = [0.5, 0.9],\n",
            ["level", "fold", "step", "y_true", "pred", "q_0.5", "q_0.9"],
            [30.75, 31.75],
            0.45,
            [0.25, 0.75, 0.25, 0.25, 0.75],
            0.8,
        ),
    ],
    ids=[
        "median point forecast",
        "point forecast not the median",
        "median point forecast, 0.5 as bound",
        "point forecast not the median, 0.5 as bound",
    ],
)
def test_backtest_error_by_step_uses_pred_when_foundation_interval(
    monkeypatch,
    point_forecast_source,
    interval,
    expected_quantiles,
    expected_columns,
    expected_pred,
    expected_mae,
    expected_error_by_step,
    expected_coverage,
):
    """
    Test that the backtest of a foundation model with an interval asks only
    for the quantiles of its bounds, so the predictions have `pred` and
    those two quantiles, and that `error_by_step` is computed from `pred`,
    the point forecast skforecast scores in the metrics, also when it is
    not the median (an adapter with `point_forecast_source='same_call'`, as
    TabICL or TabPFN-TS) and when 0.5 is a bound of the interval. The
    interval metrics are computed with the two bounds.
    """
    patch_fake_chronos(monkeypatch, point_forecast_source)

    result = _backtest(df_foundation_single, "sales", interval)

    expected_error = pd.DataFrame({
        "step": [1, 2, 3, 4, 5],
        "mean_absolute_error": expected_error_by_step,
    })
    assert expected_quantiles in result.code
    assert list(result.predictions.columns) == expected_columns
    assert result.predictions["pred"].iloc[:2].tolist() == expected_pred
    assert result.metrics["mean_absolute_error"].iloc[0] == pytest.approx(expected_mae)
    pd.testing.assert_frame_equal(result.error_by_step, expected_error)
    assert result.error_by_step["mean_absolute_error"].mean() == pytest.approx(
        result.metrics["mean_absolute_error"].iloc[0]
    )
    assert result.metrics["coverage"].iloc[0] == expected_coverage


def test_backtest_error_by_step_uses_pred_when_foundation_interval_multi_series(
    monkeypatch,
):
    """
    Test that the backtest of a foundation model with an interval on several
    series computes `error_by_step` per series and step from `pred` when the
    point forecast is not the median, matching the metrics of each series,
    and that the description of the result summarizes `pred` by series.
    """
    patch_fake_chronos(monkeypatch, "same_call")

    result = _backtest(df_foundation_multi_wide, ["series_a", "series_b"], [0.1, 0.9])

    expected_error = pd.DataFrame({
        "level": ["series_a"] * 5 + ["series_b"] * 5,
        "step": [1, 2, 3, 4, 5] * 2,
        "mean_absolute_error": [
            0.25, 0.75, 0.25, 0.25, 0.75, 2.75, 4.25, 5.75, 8.25, 10.75
        ],
    })
    assert list(result.predictions.columns) == [
        "level", "fold", "step", "y_true", "pred", "q_0.1", "q_0.9"
    ]
    pd.testing.assert_frame_equal(result.error_by_step, expected_error)
    assert result.metrics["mean_absolute_error"].iloc[:2].tolist() == pytest.approx(
        [0.45, 6.35]
    )
    assert "Per-level summary of pred (all rows):" in result.describe()
