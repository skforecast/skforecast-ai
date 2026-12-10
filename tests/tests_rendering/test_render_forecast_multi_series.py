# Unit test render_forecast_multi_series rendering

import pytest

from skforecast_ai.rendering import render_forecast_multi_series, render_forecast_multivariate
from skforecast_ai.schemas import FutureExogFile, RenderedScript

from .fixtures_rendering import (
    plan_multi_series,
    plan_multi_series_exog,
    plan_multivariate,
    profile_multi_long,
    profile_multi_long_exog,
    profile_multi_long_uneven,
    profile_multi_wide,
    profile_multi_wide_exog,
    profile_multi_wide_missing,
    profile_multi_wide_unused_columns,
)


# =============================================================================
# Tests: render_forecast_multi_series: full script comparison
# =============================================================================
def test_render_forecast_multi_series_output_when_wide_format():
    """
    Test that render_forecast_multi_series produces the expected full
    script for wide-format data with ForecasterRecursiveMultiSeries.
    """
    result = render_forecast_multi_series(plan_multi_series, profile_multi_wide)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
        "series_dict = data[['series_a', 'series_b']].to_dict('series')\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_dict_train = {k: v.loc[:end_train] for k, v in series_dict.items()}\n"
        "series_dict_test  = {k: v.loc[v.index > end_train] for k, v in series_dict.items()}\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=series_dict_train)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set (per series)\n"
        "metrics_list = []\n"
        "for series_name in series_dict_test:\n"
        "    actual = series_dict_test[series_name].iloc[:steps]\n"
        "    mask = predictions['level'] == series_name\n"
        "    pred = predictions.loc[mask, 'pred'].values\n"
        "    metrics_list.append({\n"
        '        "levels": series_name,\n'
        '        "mean_absolute_error": mean_absolute_error(actual, pred),\n'
        '        "root_mean_squared_error": root_mean_squared_error(actual, pred),\n'
        '        "mean_absolute_scaled_error": mean_absolute_scaled_error(\n'
        "            actual, pred, y_train=series_dict_train[series_name]\n"
        "        ),\n"
        "    })\n"
        "metrics_df = pd.DataFrame(metrics_list)\n"
        "print(metrics_df.to_string(index=False))\n"
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    assert result.full_script == expected


def test_render_forecast_multi_series_output_when_long_format():
    """
    Test that render_forecast_multi_series produces the expected full
    script for long-format data using reshape_series_long_to_dict.
    """
    result = render_forecast_multi_series(plan_multi_series, profile_multi_long)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
        "series_dict = reshape_series_long_to_dict(\n"
        "    data      = data,\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    values    = 'value',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_dict_train = {k: v.loc[:end_train] for k, v in series_dict.items()}\n"
        "series_dict_test  = {k: v.loc[v.index > end_train] for k, v in series_dict.items()}\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=series_dict_train)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set (per series)\n"
        "metrics_list = []\n"
        "for series_name in series_dict_test:\n"
        "    actual = series_dict_test[series_name].iloc[:steps]\n"
        "    mask = predictions['level'] == series_name\n"
        "    pred = predictions.loc[mask, 'pred'].values\n"
        "    metrics_list.append({\n"
        '        "levels": series_name,\n'
        '        "mean_absolute_error": mean_absolute_error(actual, pred),\n'
        '        "root_mean_squared_error": root_mean_squared_error(actual, pred),\n'
        '        "mean_absolute_scaled_error": mean_absolute_scaled_error(\n'
        "            actual, pred, y_train=series_dict_train[series_name]\n"
        "        ),\n"
        "    })\n"
        "metrics_df = pd.DataFrame(metrics_list)\n"
        "print(metrics_df.to_string(index=False))\n"
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_forecast_multivariate: full script comparison
# =============================================================================
def test_render_forecast_multivariate_output_when_wide_format():
    """
    Test that render_forecast_multivariate produces the expected full
    script for ForecasterDirectMultiVariate with level parameter.
    """
    result = render_forecast_multivariate(plan_multivariate, profile_multi_wide)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "data_train = data.loc[:end_train]\n"
        "data_test  = data.loc[data.index > end_train]\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=data_train)\n"
        "\n"
        "# Predict\n"
        "steps = 5\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set\n"
        "actual = data_test['series_a'].iloc[:steps]\n"
        "mae = mean_absolute_error(actual, predictions['pred'])\n"
        "rmse = root_mean_squared_error(actual, predictions['pred'])\n"
        "mase = mean_absolute_scaled_error(\n"
        "    y_true  = actual,\n"
        "    y_pred  = predictions['pred'],\n"
        "    y_train = data_train['series_a'],\n"
        ")\n"
        "\n"
        'print(f"MAE  : {mae:.4f}")\n'
        'print(f"RMSE : {rmse:.4f}")\n'
        'print(f"MASE : {mase:.4f}")\n'
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    assert result.full_script == expected


# =============================================================================
# Tests: render_forecast_multi_series: exog enabled
# =============================================================================
def test_render_forecast_multi_series_output_when_wide_format_with_exog():
    """
    Test that render_forecast_multi_series produces correct exog handling
    for wide-format data with exogenous variables.
    """
    result = render_forecast_multi_series(plan_multi_series_exog, profile_multi_wide_exog)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
        "series_dict = data[['series_a', 'series_b']].to_dict('series')\n"
        "\n"
        "exog = data[['promo', 'holiday']]\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_dict_train = {k: v.loc[:end_train] for k, v in series_dict.items()}\n"
        "series_dict_test  = {k: v.loc[v.index > end_train] for k, v in series_dict.items()}\n"
        "exog_train = exog.loc[:end_train]\n"
        "exog_test  = exog.loc[exog.index > end_train]\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=series_dict_train, exog=exog_train)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps, exog=exog_test)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set (per series)\n"
        "metrics_list = []\n"
        "for series_name in series_dict_test:\n"
        "    actual = series_dict_test[series_name].iloc[:steps]\n"
        "    mask = predictions['level'] == series_name\n"
        "    pred = predictions.loc[mask, 'pred'].values\n"
        "    metrics_list.append({\n"
        '        "levels": series_name,\n'
        '        "mean_absolute_error": mean_absolute_error(actual, pred),\n'
        '        "root_mean_squared_error": root_mean_squared_error(actual, pred),\n'
        '        "mean_absolute_scaled_error": mean_absolute_scaled_error(\n'
        "            actual, pred, y_train=series_dict_train[series_name]\n"
        "        ),\n"
        "    })\n"
        "metrics_df = pd.DataFrame(metrics_list)\n"
        "print(metrics_df.to_string(index=False))\n"
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and provide future exogenous values covering the forecast horizon.\n"
    )
    assert result.full_script == expected


def test_render_forecast_multi_series_output_when_long_format_with_exog():
    """
    Test that render_forecast_multi_series produces correct reshape_exog_long_to_dict
    handling for long-format data with exogenous variables.
    """
    result = render_forecast_multi_series(plan_multi_series_exog, profile_multi_long_exog)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict, reshape_exog_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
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
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_dict_train = {k: v.loc[:end_train] for k, v in series_dict.items()}\n"
        "series_dict_test  = {k: v.loc[v.index > end_train] for k, v in series_dict.items()}\n"
        "exog_dict_train = {k: v.loc[:end_train] for k, v in exog_dict.items()}\n"
        "exog_dict_test  = {k: v.loc[v.index > end_train] for k, v in exog_dict.items()}\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=series_dict_train, exog=exog_dict_train)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps, exog=exog_dict_test)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set (per series)\n"
        "metrics_list = []\n"
        "for series_name in series_dict_test:\n"
        "    actual = series_dict_test[series_name].iloc[:steps]\n"
        "    mask = predictions['level'] == series_name\n"
        "    pred = predictions.loc[mask, 'pred'].values\n"
        "    metrics_list.append({\n"
        '        "levels": series_name,\n'
        '        "mean_absolute_error": mean_absolute_error(actual, pred),\n'
        '        "root_mean_squared_error": root_mean_squared_error(actual, pred),\n'
        '        "mean_absolute_scaled_error": mean_absolute_scaled_error(\n'
        "            actual, pred, y_train=series_dict_train[series_name]\n"
        "        ),\n"
        "    })\n"
        "metrics_df = pd.DataFrame(metrics_list)\n"
        "print(metrics_df.to_string(index=False))\n"
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and provide future exogenous values covering the forecast horizon.\n"
    )
    assert result.full_script == expected


def test_render_forecast_multi_series_output_when_long_format_with_exog_prediction_mode():
    """
    Test that in prediction mode with long-format data the future exogenous
    variables read from `exog_future.csv` get their dates parsed like the
    data before they are reshaped into one frame per series.
    """
    plan = plan_multi_series_exog.model_copy(update={"end_train": None})
    result = render_forecast_multi_series(plan, profile_multi_long_exog)

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict, reshape_exog_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "# Load future exogenous variables covering the forecast horizon\n"
        "exog_future = pd.read_csv('exog_future.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "exog_future['series_id'] = exog_future['series_id'].map(str, na_action='ignore')\n"
        "exog_future['date'] = pd.to_datetime(exog_future['date'])\n"
        "exog_future = exog_future.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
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
        "# Reshape future exogenous variables to dict format\n"
        "exog_future_dict = reshape_exog_long_to_dict(\n"
        "    data      = exog_future[['series_id', 'date', 'promo']],\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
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
        "# Fit\n"
        "forecaster.fit(series=series_dict, exog=exog_dict)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps, exog=exog_future_dict)\n"
        "print(predictions)\n"
    )
    assert result.full_script == expected


@pytest.mark.parametrize(
    "exog_date_format, exog_format_arg",
    [(None, ""), ("%m/%d/%Y", ", format='%m/%d/%Y'")],
    ids=["exog in iso", "exog month first"],
)
def test_render_forecast_multi_series_output_when_long_format_with_date_format(
    exog_date_format, exog_format_arg
):
    """
    Test that in prediction mode with long-format data whose dates are
    written day first the dates of the data are read with the format the
    profile records, those of `exog_future.csv` with their own format
    (that of `exog_file`), and that nothing else of the script changes.
    """
    plan = plan_multi_series_exog.model_copy(update={"end_train": None})
    profile = profile_multi_long_exog.model_copy(update={"date_format": "%d/%m/%Y"})
    result = render_forecast_multi_series(
                 plan, profile, exog_file=FutureExogFile(date_format=exog_date_format)
             )

    expected = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict, reshape_exog_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "# Load future exogenous variables covering the forecast horizon\n"
        "exog_future = pd.read_csv('exog_future.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'], format='%d/%m/%Y')\n"
        "data = data.sort_values('date')\n"
        "\n"
        "exog_future['series_id'] = exog_future['series_id'].map(str, na_action='ignore')\n"
        f"exog_future['date'] = pd.to_datetime(exog_future['date']"
        f"{exog_format_arg})\n"
        "exog_future = exog_future.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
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
        "# Reshape future exogenous variables to dict format\n"
        "exog_future_dict = reshape_exog_long_to_dict(\n"
        "    data      = exog_future[['series_id', 'date', 'promo']],\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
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
        "# Fit\n"
        "forecaster.fit(series=series_dict, exog=exog_dict)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps, exog=exog_future_dict)\n"
        "print(predictions)\n"
    )
    assert result.full_script == expected


@pytest.mark.parametrize(
    "profile",
    [profile_multi_wide_exog, profile_multi_wide_unused_columns],
    ids=["exog not used", "columns left out"],
)
def test_render_forecast_multivariate_output_when_exog_not_used(profile):
    """
    Test that a multivariate plan on wide data with other columns than the
    series (exogenous columns the plan does not use, or columns the profile
    leaves out) fits only the target series, in evaluation and in
    prediction mode.
    """
    evaluation = render_forecast_multivariate(plan_multivariate, profile)
    prediction = render_forecast_multivariate(
        plan_multivariate.model_copy(update={"end_train": None}),
        profile,
    )

    expected_evaluation = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_cols = ['series_a', 'series_b']\n"
        "data_train = data.loc[:end_train]\n"
        "data_test  = data.loc[data.index > end_train]\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=data_train[series_cols])\n"
        "\n"
        "# Predict\n"
        "steps = 5\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set\n"
        "actual = data_test['series_a'].iloc[:steps]\n"
        "mae = mean_absolute_error(actual, predictions['pred'])\n"
        "rmse = root_mean_squared_error(actual, predictions['pred'])\n"
        "mase = mean_absolute_scaled_error(\n"
        "    y_true  = actual,\n"
        "    y_pred  = predictions['pred'],\n"
        "    y_train = data_train['series_a'],\n"
        ")\n"
        "\n"
        'print(f"MAE  : {mae:.4f}")\n'
        'print(f"RMSE : {rmse:.4f}")\n'
        'print(f"MASE : {mase:.4f}")\n'
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    expected_prediction = (
        "import pandas as pd\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "series_cols = ['series_a', 'series_b']\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=data[series_cols])\n"
        "\n"
        "# Predict\n"
        "steps = 5\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
    )

    assert evaluation.full_script == expected_evaluation
    assert prediction.full_script == expected_prediction


# =============================================================================
# Tests: render_forecast_multi_series and render_forecast_multivariate: metrics without the test dates lacking a value
# =============================================================================
def test_render_forecast_multi_series_output_when_series_cover_different_dates():
    """
    Test that render_forecast_multi_series produces the expected full script for
    a multi-series forecaster in evaluation mode when the series of a long
    format dataset end on different dates: each series is measured on the test
    dates it has, with n_evaluated in the last column.
    """
    result = render_forecast_multi_series(plan_multi_series, profile_multi_long_uneven)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.preprocessing import reshape_series_long_to_dict\n"
        "from skforecast.recursive import ForecasterRecursiveMultiSeries\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv', dtype={'series_id': str})\n"
        "\n"
        "data['series_id'] = data['series_id'].map(str, na_action='ignore')\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.sort_values('date')\n"
        "\n"
        "# Reshape to dict format (optimal for ForecasterRecursiveMultiSeries)\n"
        "series_dict = reshape_series_long_to_dict(\n"
        "    data      = data,\n"
        "    series_id = 'series_id',\n"
        "    index     = 'date',\n"
        "    values    = 'value',\n"
        "    freq      = 'D',\n"
        ")\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "series_dict_train = {k: v.loc[:end_train] for k, v in series_dict.items()}\n"
        "series_dict_test  = {k: v.loc[v.index > end_train] for k, v in series_dict.items()}\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterRecursiveMultiSeries(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    lags      = 7,\n"
        "    encoding  = 'ordinal',\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=series_dict_train)\n"
        "\n"
        "# Predict\n"
        "steps = 10\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set (per series), leaving out the dates without an observed value\n"
        "metrics_list = []\n"
        "for series_name in series_dict_test:\n"
        "    mask = predictions['level'] == series_name\n"
        "    pred = predictions.loc[mask, 'pred']\n"
        "    actual = series_dict_test[series_name].reindex(pred.index)\n"
        "    evaluated = actual.notna().to_numpy()\n"
        "    actual, pred = actual[evaluated], pred[evaluated]\n"
        '    row = {"levels": series_name}\n'
        "    if evaluated.any():\n"
        "        row.update({\n"
        '            "mean_absolute_error": mean_absolute_error(actual, pred),\n'
        '            "root_mean_squared_error": root_mean_squared_error(actual, pred),\n'
        '            "mean_absolute_scaled_error": mean_absolute_scaled_error(\n'
        "                actual, pred, y_train=series_dict_train[series_name]\n"
        "            ),\n"
        "        })\n"
        '    row["n_evaluated"] = int(evaluated.sum())\n'
        "    metrics_list.append(row)\n"
        "columns = [\n"
        '    "levels",\n'
        '    "mean_absolute_error",\n'
        '    "root_mean_squared_error",\n'
        '    "mean_absolute_scaled_error",\n'
        '    "n_evaluated",\n'
        "]\n"
        "metrics_df = pd.DataFrame(metrics_list, columns=columns)\n"
        "print(metrics_df.to_string(index=False))\n"
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    assert result.full_script == expected


def test_render_forecast_multivariate_output_when_level_has_missing_values():
    """
    Test that render_forecast_multivariate produces the expected full script for
    a direct multivariate forecaster in evaluation mode when its level has
    missing values: the metrics leave out the test dates without an observed
    value.
    """
    result = render_forecast_multivariate(plan_multivariate, profile_multi_wide_missing)

    assert isinstance(result, RenderedScript)

    expected = (
        "import pandas as pd\n"
        "from sklearn.metrics import mean_absolute_error, root_mean_squared_error\n"
        "from skforecast.metrics import mean_absolute_scaled_error\n"
        "from lightgbm import LGBMRegressor\n"
        "from skforecast.direct import ForecasterDirectMultiVariate\n"
        "\n"
        "# Load data\n"
        "data = pd.read_csv('data.csv')\n"
        "\n"
        "data['date'] = pd.to_datetime(data['date'])\n"
        "data = data.set_index('date')\n"
        "data = data.asfreq('D')\n"
        "data = data.sort_index()\n"
        "\n"
        "# Train/test split\n"
        "end_train = '2023-03-12'  # last training date, adjust to change the split point\n"
        "data_train = data.loc[:end_train]\n"
        "data_test  = data.loc[data.index > end_train]\n"
        "\n"
        "# Create forecaster\n"
        "forecaster = ForecasterDirectMultiVariate(\n"
        "    estimator = LGBMRegressor(random_state=123, verbose=-1),\n"
        "    level     = 'series_a',\n"
        "    steps     = 5,\n"
        "    lags      = 7,\n"
        ")\n"
        "\n"
        "# Fit\n"
        "forecaster.fit(series=data_train)\n"
        "\n"
        "# Predict\n"
        "steps = 5\n"
        "predictions = forecaster.predict(steps=steps)\n"
        "print(predictions)\n"
        "\n"
        "# Evaluate on test set, leaving out the dates without an observed value\n"
        "actual = data_test['series_a'].iloc[:steps]\n"
        "evaluated = actual.notna().to_numpy()\n"
        "n_evaluated = int(evaluated.sum())\n"
        "actual = actual[evaluated]\n"
        "pred = predictions['pred'][evaluated]\n"
        "mae = mean_absolute_error(actual, pred)\n"
        "rmse = root_mean_squared_error(actual, pred)\n"
        "mase = mean_absolute_scaled_error(\n"
        "    y_true  = actual,\n"
        "    y_pred  = pred,\n"
        "    y_train = data_train['series_a'],\n"
        ")\n"
        "\n"
        'print(f"MAE  : {mae:.4f}")\n'
        'print(f"RMSE : {rmse:.4f}")\n'
        'print(f"MASE : {mase:.4f}")\n'
        'print(f"Dates evaluated: {n_evaluated} of {len(evaluated)}")\n'
        "\n"
        "# NOTE: This script uses a train/test split for demonstration purposes.\n"
        "# For production forecasting, retrain with all available data\n"
        "# and call predict() on the desired horizon.\n"
    )
    assert result.full_script == expected
