# Unit test render_backtesting rendering

from datetime import timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from skforecast_ai.rendering.backtesting import (
    _format_initial_train_size,
    render_baseline_search,
    render_backtesting_baseline,
    render_backtesting_foundation,
    render_backtesting_multi_series,
    render_backtesting_multivariate,
    render_backtesting_single_series,
    render_backtesting_statistical,
)
from skforecast_ai.schemas import RenderedScript

from .fixtures_rendering import (
    cv_basic,
    cv_differentiation,
    plan_baseline,
    plan_baseline_with_intervals,
    plan_foundation,
    plan_foundation_method_without_interval,
    plan_foundation_numeric_covariates,
    plan_foundation_with_intervals,
    plan_foundation_with_median_bound,
    plan_multi_series,
    plan_multi_series_exog,
    plan_multivariate,
    plan_multi_series_with_intervals,
    plan_multivariate_with_intervals,
    plan_single_differentiation,
    plan_single_feature_overrides,
    plan_single_metric_override,
    plan_single_rmse,
    plan_single_recursive_no_exog,
    plan_statistical,
    plan_statistical_exog,
    plan_statistical_order,
    profile_multi_long,
    profile_multi_long_exog,
    profile_multi_wide,
    profile_multi_wide_exog,
    profile_single,
    profile_single_mixed_exog,
    profile_single_no_exog,
)


# =============================================================================
# Tests: render_backtesting_single_series: full script comparison
# =============================================================================
def test_render_backtesting_single_series_output_when_no_exog():
    """
    Test that render_backtesting_single_series produces the expected
    full script with TimeSeriesFold and backtesting_forecaster call.
    """
    result = render_backtesting_single_series(
        plan_single_recursive_no_exog, profile_single_no_exog, cv_basic
    )

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursive\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursive(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_backtesting_multi_series: full script comparison
# =============================================================================
def test_render_backtesting_multi_series_output_when_wide_format():
    """
    Test that render_backtesting_multi_series produces the expected
    full script with backtesting_forecaster_multiseries call.
    """
    result = render_backtesting_multi_series(plan_multi_series, profile_multi_wide, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data[['series_a', 'series_b']],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_backtesting_multivariate: full script comparison
# =============================================================================
def test_render_backtesting_multivariate_output_when_wide_format():
    """
    Test that render_backtesting_multivariate produces the expected full
    script with ForecasterDirectMultiVariate (level, steps) and the
    backtesting_forecaster_multiseries call.
    """
    result = render_backtesting_multivariate(plan_multivariate, profile_multi_wide, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data[['series_a', 'series_b']],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_backtesting_statistical: full script comparison
# =============================================================================
def test_render_backtesting_statistical_output_when_auto_arima():
    """
    Test that render_backtesting_statistical produces the expected
    full script with backtesting_stats call and freeze_params, and writes
    the CV that skforecast runs: a `refit=False` splitter becomes
    `refit=True` with a fixed training window.
    """
    result = render_backtesting_statistical(plan_statistical, profile_single_no_exog, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from skforecast.stats import Arima\n"
        "from skforecast.recursive import ForecasterStats\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_stats\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster (Auto-ARIMA)\n"
        "forecaster = ForecasterStats(\n"
        "    estimator = Arima(order=None, seasonal_order=None, m=7),\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = True,\n"
        "    fixed_train_size   = True,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_stats(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    freeze_params     = True,\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_statistical_output_when_categorical_exog():
    """
    Test that render_backtesting_statistical passes only the numeric
    exogenous columns to backtesting_stats and documents the exclusion
    of the categorical ones.
    """
    result = render_backtesting_statistical(
        plan_statistical_exog, profile_single_mixed_exog, cv_basic
    )

    assert isinstance(result, RenderedScript)

    script = result.full_script
    expected_exog_block = (
        "# Categorical exog excluded (holiday): statistical models only "
        "accept numeric exogenous variables\n"
        "exog_features = ['temp']\n"
    )

    assert expected_exog_block in script
    assert "exog              = data[exog_features]," in script
    assert "'holiday'" not in script


# =============================================================================
# Tests: render_backtesting_foundation: full script comparison
# =============================================================================
def test_render_backtesting_foundation_output_when_chronos():
    """
    Test that render_backtesting_foundation produces the expected
    full script with backtesting_foundation call.
    """
    result = render_backtesting_foundation(plan_foundation, profile_single_no_exog, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create foundation model (chronos-3-small)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'amazon/chronos-3-small',\n"
        "    context_length = 512,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_foundation_output_when_model_only_accepts_numeric_covariates():
    """
    Test that render_backtesting_foundation passes only the numeric exog,
    with a note on the excluded categorical ones, and the default context
    length of the adapter when the model only accepts numeric covariates.
    """
    result = render_backtesting_foundation(
        plan_foundation_numeric_covariates, profile_single_mixed_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Categorical exog excluded (holiday): 'google/timesfm-3.0-pytorch' only accepts numeric covariates\n"
        "exog_features = ['temp']\n"
        "\n"
        "# Create foundation model (timesfm-3.0-pytorch)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'google/timesfm-3.0-pytorch',\n"
        "    context_length = 2048,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    exog              = data[exog_features],\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_foundation_output_when_multi_series():
    """
    Test that render_backtesting_foundation passes wide multi-series data
    as a dict with one entry per series and no `levels`, so every series
    is backtested.
    """
    result = render_backtesting_foundation(
        plan_foundation, profile_multi_wide, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Reshape to dict format (one entry per series)\n"
        "series_dict = data[['series_a', 'series_b']].to_dict('series')\n"
        "\n"
        "# Create foundation model (chronos-3-small)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'amazon/chronos-3-small',\n"
        "    context_length = 512,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = series_dict,\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_foundation_output_when_interval():
    """
    Test that render_backtesting_foundation asks `backtesting_foundation`
    only for the two quantiles of the interval of the plan, without the
    median, and computes the error by step from `pred`, the point forecast
    that skforecast 0.28 returns with `quantiles` and uses in the metrics.
    """
    result = render_backtesting_foundation(
        plan_foundation_with_intervals, profile_single_no_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create foundation model (chronos-3-small)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'amazon/chronos-3-small',\n"
        "    context_length = 512,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    quantiles         = [0.1, 0.9],\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_foundation_output_when_interval_has_median_as_bound():
    """
    Test that render_backtesting_foundation passes an interval with 0.5 as
    a bound as it is, and computes the error by step per series from
    `pred`, not from `q_0.5`, which is a bound there.
    """
    result = render_backtesting_foundation(
        plan_foundation_with_median_bound, profile_multi_wide, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Reshape to dict format (one entry per series)\n"
        "series_dict = data[['series_a', 'series_b']].to_dict('series')\n"
        "\n"
        "# Create foundation model (chronos-3-small)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'amazon/chronos-3-small',\n"
        "    context_length = 512,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = series_dict,\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    quantiles         = [0.5, 0.9],\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


@pytest.mark.parametrize(
    "plan, expected",
    [
        (plan_foundation, None),
        (plan_foundation_with_intervals, "[0.1, 0.9]"),
        (plan_foundation_with_median_bound, "[0.5, 0.9]"),
        (plan_foundation_method_without_interval, "[0.1, 0.9]"),
    ],
    ids=["no interval", "interval", "median as bound", "method without interval"],
)
def test_render_backtesting_foundation_quantiles(plan, expected):
    """
    Test the quantiles that render_backtesting_foundation passes: none
    without `interval_method`, the bounds of the interval of the plan as
    they are, and [0.1, 0.9] for an `interval_method` without `interval`,
    as the forecast script. The median is never added, and the error by
    step always reads `pred`.
    """
    result = render_backtesting_foundation(plan, profile_single_no_exog, cv_basic)

    quantile_lines = [
        line for line in result.full_script.split("\n") if "quantiles" in line
    ]
    if expected is None:
        assert quantile_lines == []
    else:
        assert quantile_lines == [f"    quantiles         = {expected},"]
    assert "predictions['q_" not in result.full_script
    assert "    (predictions['y_true'] - predictions['pred'])" in result.full_script


def test_render_backtesting_foundation_output_when_multi_series_long_format_with_exog():
    """
    Test that render_backtesting_foundation reshapes long-format series and
    exogenous variables into dicts with one entry per series.
    """
    result = render_backtesting_foundation(
        plan_foundation_numeric_covariates, profile_multi_long_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict, reshape_exog_long_to_dict\n"
        "from skforecast.foundation import FoundationModel, ForecasterFoundation\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_foundation\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (one entry per series)\n"
        "series_dict = reshape_series_long_to_dict(\n"
        "    data      = data,\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    values    = 'value',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "exog_dict = reshape_exog_long_to_dict(\n"
        "    data      = data[['series_id', 'date', 'promo']],\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "# Create foundation model (timesfm-3.0-pytorch)\n"
        "estimator = FoundationModel(\n"
        "    model_id       = 'google/timesfm-3.0-pytorch',\n"
        "    context_length = 2048,\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterFoundation(estimator=estimator)\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_foundation(\n"
        "    forecaster        = forecaster,\n"
        "    series            = series_dict,\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    exog              = exog_dict,\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_backtesting_multi_series: long format
# =============================================================================
def test_render_backtesting_multi_series_output_when_long_format():
    """
    Test that render_backtesting_multi_series produces correct
    reshape_series_long_to_dict call for long-format data.
    """
    result = render_backtesting_multi_series(plan_multi_series, profile_multi_long, cv_basic)

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (required for backtesting multi-series)\n"
        "series_dict = reshape_series_long_to_dict(\n"
        "    data      = data,\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    values    = 'value',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = series_dict,\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_backtesting_multi_series: exog enabled
# =============================================================================
def test_render_backtesting_multi_series_output_when_wide_format_with_exog():
    """
    Test that render_backtesting_multi_series produces correct exog
    handling for wide-format data with exogenous variables.
    """
    result = render_backtesting_multi_series(
        plan_multi_series_exog, profile_multi_wide_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "exog_features = ['promo', 'holiday']\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data[['series_a', 'series_b']],\n"
        "    exog              = data[exog_features],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: backtesting does not require a train/test split boundary
# =============================================================================
def test_render_backtesting_single_series_output_when_no_end_train_needed():
    """
    Test that render_backtesting_single_series renders successfully without
    a train/test split boundary. Backtesting renderers use CV folds and do
    not emit `end_train`, so they never require it on the plan or profile.
    """
    result = render_backtesting_single_series(
        plan_single_recursive_no_exog, profile_single_no_exog, cv_basic
    )
    assert isinstance(result, RenderedScript)
    assert "end_train" not in result.core
    assert "cv = TimeSeriesFold(" in result.core


# =============================================================================
# Tests: render_backtesting_baseline: full script comparison
# =============================================================================
def test_render_backtesting_baseline_output_when_seasonal_naive():
    """
    Test that render_backtesting_baseline produces the expected full script
    with backtesting_forecaster and no exogenous variables.
    """
    result = render_backtesting_baseline(plan_baseline, profile_single, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from skforecast.recursive import ForecasterEquivalentDate\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster (baseline, seasonal naive)\n"
        "forecaster = ForecasterEquivalentDate(\n"
        "    offset    = 7,\n"
        "    n_offsets = 1,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_baseline_output_when_intervals_requested():
    """
    Test that render_backtesting_baseline passes the interval together with
    `interval_method='conformal'`, the only method the baseline supports.
    """
    result = render_backtesting_baseline(plan_baseline_with_intervals, profile_single_no_exog, cv_basic)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from skforecast.recursive import ForecasterEquivalentDate\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster (baseline, seasonal naive)\n"
        "forecaster = ForecasterEquivalentDate(\n"
        "    offset    = 7,\n"
        "    n_offsets = 1,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    interval          = [0.1, 0.9],\n"
        "    interval_method   = 'conformal',\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: _format_initial_train_size
# =============================================================================
@pytest.mark.parametrize(
    "initial_train_size, expected",
    [
        (80, "80"),
        (np.int64(80), "80"),
        ("2020-03-31", "'2020-03-31'"),
        (pd.Timestamp("2020-03-31"), "pd.Timestamp('2020-03-31 00:00:00')"),
        (
            pd.Timestamp("2020-03-31", tz="UTC"),
            "pd.Timestamp('2020-03-31 00:00:00+00:00')",
        ),
        (
            pd.Timestamp("2020-03-31").tz_localize(
                timezone(timedelta(hours=1), name="x') ; import os ; ('")
            ),
            "pd.Timestamp('2020-03-31 00:00:00+01:00')",
        ),
        (None, "None"),
        ("2020') ; import os ; x = ('", "\"2020') ; import os ; x = ('\""),
    ],
    ids=[
        "int",
        "numpy int",
        "date string",
        "Timestamp",
        "Timestamp with time zone",
        "Timestamp with a time zone name holding code",
        "None",
        "string with code",
    ],
)
def test_format_initial_train_size_output_when_different_types(
    initial_train_size, expected
):
    """
    Test that the `initial_train_size` of a TimeSeriesFold is written as a
    plain integer when it is one (numpy integers included), as a pandas
    Timestamp built from a string literal (the time zone as its offset, never
    its name), and with repr otherwise, so a string stays a string literal.
    """
    assert _format_initial_train_size(initial_train_size) == expected


# =============================================================================
# Tests: multi-series and multivariate backtesting: interval method
# =============================================================================
def test_render_backtesting_multi_series_output_when_wide_format_with_intervals():
    """
    Test that render_backtesting_multi_series passes the interval together
    with `interval_method='bootstrapping'`, the method of the plan, since
    skforecast defaults to conformal intervals in
    backtesting_forecaster_multiseries.
    """
    result = render_backtesting_multi_series(
        plan_multi_series_with_intervals, profile_multi_wide, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data[['series_a', 'series_b']],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    interval          = [0.1, 0.9],\n"
        "    interval_method   = 'bootstrapping',\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_multi_series_output_when_long_format_with_intervals():
    """
    Test that render_backtesting_multi_series passes `interval_method` with
    the interval for long-format data too, where the series are reshaped
    into a dict.
    """
    result = render_backtesting_multi_series(
        plan_multi_series_with_intervals, profile_multi_long, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (required for backtesting multi-series)\n"
        "series_dict = reshape_series_long_to_dict(\n"
        "    data      = data,\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    values    = 'value',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = series_dict,\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    interval          = [0.1, 0.9],\n"
        "    interval_method   = 'bootstrapping',\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_multivariate_output_when_wide_format_with_intervals():
    """
    Test that render_backtesting_multivariate passes the interval together
    with `interval_method='bootstrapping'`, the method of the plan.
    """
    result = render_backtesting_multivariate(
        plan_multivariate_with_intervals, profile_multi_wide, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster_multiseries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster_multiseries(\n"
        "    forecaster        = forecaster,\n"
        "    series            = data[['series_a', 'series_b']],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    interval          = [0.1, 0.9],\n"
        "    interval_method   = 'bootstrapping',\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon, per series\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby([predictions['level'], predictions['step']])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )
    assert result.full_script == expected


def test_render_backtesting_single_series_output_when_metric_override():
    """
    Test that the backtest of a plan whose metrics were chosen passes only
    those metrics to skforecast, in the order given.
    """
    result = render_backtesting_single_series(
        plan_single_metric_override, profile_single_no_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursive\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursive(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_squared_error', 'median_absolute_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )

    assert result.full_script == expected


def test_render_backtesting_single_series_output_when_metric_is_rmse():
    """
    Test that the backtest of a plan with `root_mean_squared_error` passes
    it to skforecast by name, as the other metrics, without importing it.
    """
    result = render_backtesting_single_series(
        plan_single_rmse, profile_single_no_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursive\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursive(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['root_mean_squared_error', 'mean_absolute_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )

    assert result.full_script == expected


def test_render_backtesting_single_series_output_when_differentiation():
    """
    Test that the backtest of a plan with a differentiation order writes
    it into the forecaster only: skforecast 0.27 takes it from the window
    of the forecaster and deprecates it in `TimeSeriesFold`, so the
    strategy is written without it, also when it carries one.
    """
    result = render_backtesting_single_series(
        plan_single_differentiation, profile_single_no_exog, cv_differentiation
    )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursive\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursive(\n"
        "    estimator       = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags            = 7,\n"
        "    differentiation = 1,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )

    assert result.full_script == expected


def test_render_backtesting_single_series_output_when_feature_overrides():
    """
    Test that the backtest of a plan with calendar features, target scaling
    and NaN handling chosen by the user writes them into the forecaster.
    """
    result = render_backtesting_single_series(
        plan_single_feature_overrides, profile_single_no_exog, cv_basic
    )

    expected = (
        "import pandas as pd\n"
        "from sklearn.linear_model import Ridge\n"
        "from skforecast.preprocessing import CalendarFeatures\n"
        "from skforecast.recursive import ForecasterRecursive\n"
        "from skforecast.model_selection import TimeSeriesFold, backtesting_forecaster\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "calendar_features = CalendarFeatures(\n"
        "    features = ['month', 'day_of_week'],\n"
        "    encoding = 'cyclical',\n"
        ")\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursive(\n"
        "    estimator          = Ridge(),\n"
        "    lags               = 7,\n"
        "    calendar_features  = calendar_features,\n"
        "    dropna_from_series = True,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Run backtesting\n"
        "metrics, predictions = backtesting_forecaster(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = True,\n"
        "    suppress_warnings = True,\n"
        ")\n"
        "\n"
        "print(metrics)\n"
        "print(predictions.head())\n"
        "\n"
        "# Mean absolute error by step of the horizon\n"
        "error_by_step = (\n"
        "    (predictions['y_true'] - predictions['pred'])\n"
        "    .abs()\n"
        "    .groupby(predictions['step'])\n"
        "    .mean()\n"
        "    .reset_index(name='mean_absolute_error')\n"
        ")\n"
        "print(error_by_step)"
    )

    assert result.full_script == expected


def test_render_backtesting_statistical_output_when_order_given():
    """
    Test that render_backtesting_statistical writes the same model as the
    forecast script when `estimator_kwargs` gives only `order`: a tuple,
    `seasonal_order=(0, 0, 0)` and the comment that says so.
    """
    result = render_backtesting_statistical(
        plan_statistical_order, profile_single_no_exog, cv_basic
    )

    expected = (
        'import pandas as pd\n'
        'from skforecast.stats import Arima\n'
        'from skforecast.recursive import ForecasterStats\n'
        'from skforecast.model_selection import TimeSeriesFold, backtesting_stats\n'
        '\n'
        '# Load data\n'
        "data = pd.read_csv('data.csv')\n"
        '\n'
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        'data = data.sort_index()\n'
        '\n'
        '# Create forecaster (ARIMA with the given order)\n'
        '# `seasonal_order` was not given, so the model has no seasonal component\n'
        'forecaster = ForecasterStats(\n'
        '    estimator = Arima(order=(1, 0, 0), seasonal_order=(0, 0, 0), m=7),\n'
        ')\n'
        '\n'
        '# Time series cross-validation configuration\n'
        'cv = TimeSeriesFold(\n'
        '    steps              = 10,\n'
        '    initial_train_size = 80,\n'
        '    refit              = True,\n'
        '    fixed_train_size   = True,\n'
        ')\n'
        '\n'
        '# Run backtesting\n'
        'metrics, predictions = backtesting_stats(\n'
        '    forecaster        = forecaster,\n'
        "    y                 = data['sales'],\n"
        '    cv                = cv,\n'
        "    metric            = ['mean_absolute_error', 'root_mean_squared_error', 'mean_absolute_scaled_error'],\n"
        '    freeze_params     = True,\n'
        "    n_jobs            = 'auto',\n"
        '    verbose           = False,\n'
        '    show_progress     = True,\n'
        '    suppress_warnings = True,\n'
        ')\n'
        '\n'
        'print(metrics)\n'
        'print(predictions.head())\n'
        '\n'
        '# Mean absolute error by step of the horizon\n'
        'error_by_step = (\n'
        "    (predictions['y_true'] - predictions['pred'])\n"
        '    .abs()\n'
        "    .groupby(predictions['step'])\n"
        '    .mean()\n'
        "    .reset_index(name='mean_absolute_error')\n"
        ')\n'
        'print(error_by_step)'
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_baseline_search
# =============================================================================
def test_render_baseline_search_output():
    """
    Test that render_baseline_search loads and prepares the data and writes
    the strategy as the script of the baseline does, and tries the
    configurations with grid_search_equivalent_date without refitting the
    best one.
    """
    result = render_baseline_search(
        plan       = plan_baseline,
        profile    = profile_single,
        cv         = cv_basic,
        param_grid = [
            {"alias": "Baseline (last value)", "offset": 1, "n_offsets": 1},
            {"alias": "Baseline (last week)", "offset": 7, "n_offsets": 1},
        ],
        metric     = "mean_absolute_error",
    )

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from skforecast.recursive import ForecasterEquivalentDate\n"
        "from skforecast.model_selection import TimeSeriesFold, grid_search_equivalent_date\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Create forecaster (baseline, seasonal naive)\n"
        "forecaster = ForecasterEquivalentDate(\n"
        "    offset    = 7,\n"
        "    n_offsets = 1,\n"
        ")\n"
        "\n"
        "# Time series cross-validation configuration\n"
        "cv = TimeSeriesFold(\n"
        "    steps              = 10,\n"
        "    initial_train_size = 80,\n"
        "    refit              = False,\n"
        ")\n"
        "\n"
        "# Try several baselines\n"
        "param_grid = [\n"
        "    {'alias': 'Baseline (last value)', 'offset': 1, 'n_offsets': 1},\n"
        "    {'alias': 'Baseline (last week)', 'offset': 7, 'n_offsets': 1},\n"
        "]\n"
        "results = grid_search_equivalent_date(\n"
        "    forecaster        = forecaster,\n"
        "    y                 = data['sales'],\n"
        "    cv                = cv,\n"
        "    param_grid        = param_grid,\n"
        "    metric            = 'mean_absolute_error',\n"
        "    return_best       = False,\n"
        "    n_jobs            = 'auto',\n"
        "    verbose           = False,\n"
        "    show_progress     = False,\n"
        "    suppress_warnings = True,\n"
        ")"
    )
    assert result.full_script == expected
