# Fixtures for rendering module tests

from types import SimpleNamespace

from skforecast_ai.schemas import DataProfile, ForecastPlan, SeriesLengthInfo


# =============================================================================
# DataProfile fixtures
# =============================================================================

profile_single = DataProfile(
    data_format="single",
    n_series=1,
    series_lengths={"sales": 100},
    target="sales",
    target_dtype="numeric",
    target_stats={"sales": {"min": 10.0, "max": 200.0, "mean": 105.0, "std": 40.0}},
    date_column="date",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=["promo"],
    categorical_exog=[],
    data_path="data.csv",
)

profile_single_no_exog = DataProfile(
    data_format="single",
    n_series=1,
    series_lengths={"sales": 100},
    target="sales",
    target_dtype="numeric",
    target_stats={"sales": {"min": 10.0, "max": 200.0, "mean": 105.0, "std": 40.0}},
    date_column="date",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=[],
    categorical_exog=[],
    data_path="data.csv",
)

profile_single_mixed_exog = DataProfile(
    data_format="single",
    n_series=1,
    series_lengths={"sales": 100},
    target="sales",
    target_dtype="numeric",
    target_stats={"sales": {"min": 10.0, "max": 200.0, "mean": 105.0, "std": 40.0}},
    date_column="date",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=["temp", "holiday"],
    categorical_exog=["holiday"],
    data_path="data.csv",
)

profile_multi_wide = DataProfile(
    data_format="wide",
    n_series=2,
    series_lengths={"series_a": 100, "series_b": 100},
    target=["series_a", "series_b"],
    target_dtype="numeric",
    target_stats={
        "series_a": {"min": 5.0, "max": 150.0, "mean": 75.0, "std": 30.0},
        "series_b": {"min": 8.0, "max": 180.0, "mean": 90.0, "std": 35.0},
    },
    date_column="date",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=[],
    categorical_exog=[],
    data_path="data.csv",
)

# Wide data with a column the profile leaves out (`exog_columns=[]` of
# `profile()`, or data passed with a saved profile that does not name it).
profile_multi_wide_unused_columns = profile_multi_wide.model_copy(
    update={"unused_columns": ["temp"]}
)

# Single series whose profile leaves the categorical column out
# (`exog_columns=['temp']` of `profile()`).
profile_single_unused_columns = profile_single_mixed_exog.model_copy(
    update={
        "exog_columns": ["temp"],
        "categorical_exog": [],
        "unused_columns": ["holiday"],
    }
)

profile_multi_long = DataProfile(
    data_format="long",
    n_series=2,
    series_lengths={"store_a": 100, "store_b": 100},
    target="value",
    target_dtype="numeric",
    target_stats={
        "store_a": {"min": 5.0, "max": 150.0, "mean": 75.0, "std": 30.0},
        "store_b": {"min": 8.0, "max": 180.0, "mean": 90.0, "std": 35.0},
    },
    date_column="date",
    series_id_column="series_id",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=[],
    categorical_exog=[],
    data_path="data.csv",
)

# Profiles of data whose test dates can lack an observed value, so the
# script of an evaluation leaves them out of the metrics
# (`holdout_masks_missing`): a missing value of the target, of the first of two
# wide series, and two long series whose rows do not cover the same dates,
# which the profile counts neither as missing values nor as gaps.
profile_single_no_exog_missing = profile_single_no_exog.model_copy(
    update={"missing_target": {"sales": 3}}
)
profile_multi_wide_missing = profile_multi_wide.model_copy(
    update={"missing_target": {"series_a": 4}}
)
profile_multi_long_uneven = profile_multi_long.model_copy(
    update={
        "series_lengths": {
            "store_a": SeriesLengthInfo(
                start="2023-01-01", end="2023-04-10", length=100
            ),
            "store_b": SeriesLengthInfo(
                start="2023-01-01", end="2023-04-05", length=95
            ),
        },
    }
)

profile_multi_wide_exog = DataProfile(
    data_format="wide",
    n_series=2,
    series_lengths={"series_a": 100, "series_b": 100},
    target=["series_a", "series_b"],
    target_dtype="numeric",
    target_stats={
        "series_a": {"min": 5.0, "max": 150.0, "mean": 75.0, "std": 30.0},
        "series_b": {"min": 8.0, "max": 180.0, "mean": 90.0, "std": 35.0},
    },
    date_column="date",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=["promo", "holiday"],
    categorical_exog=["holiday"],
    data_path="data.csv",
)

profile_multi_long_exog = DataProfile(
    data_format="long",
    n_series=2,
    series_lengths={"store_a": 100, "store_b": 100},
    target="value",
    target_dtype="numeric",
    target_stats={
        "store_a": {"min": 5.0, "max": 150.0, "mean": 75.0, "std": 30.0},
        "store_b": {"min": 8.0, "max": 180.0, "mean": 90.0, "std": 35.0},
    },
    date_column="date",
    series_id_column="series_id",
    index_type="datetime",
    frequency="D",
    frequency_is_set=False,
    exog_columns=["promo"],
    categorical_exog=[],
    data_path="data.csv",
)


# =============================================================================
# ForecastPlan fixtures
# =============================================================================
#
# The train/test split boundary now lives on the plan via ``end_train``.
# Fixtures below carry a concrete ``end_train`` so they render/execute in
# EVALUATION mode (split + metrics). Prediction-mode fixtures with
# ``end_train=None`` are defined further down.
# =============================================================================

plan_single_recursive = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train="2023-03-12",
    explanation="Single series recursive forecasting with LightGBM.",
)

plan_single_recursive_no_exog = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Single series recursive forecasting without exogenous.",
)

# The metrics chosen with `plan(metric=[...])`: only those are computed.
plan_single_metric_override = plan_single_recursive_no_exog.model_copy(
    update={
        "metric": "mean_squared_error",
        "metrics_to_compute": ["mean_squared_error", "median_absolute_error"],
        "overridden_fields": ["metric"],
    }
)

# `plan(metric=[...])` with `root_mean_squared_error`, which skforecast's
# backtesting does not take by name.
plan_single_rmse = plan_single_recursive_no_exog.model_copy(
    update={
        "metric": "root_mean_squared_error",
        "metrics_to_compute": ["root_mean_squared_error", "mean_absolute_error"],
        "overridden_fields": ["metric"],
    }
)

# `plan(use_exog=False)` on data with exogenous columns.
plan_single_without_exog = plan_single_recursive.model_copy(
    update={"use_exog": False, "overridden_fields": ["use_exog"]}
)

# `plan(differentiation=1)`: the target is differenced before training.
plan_single_differentiation = plan_single_recursive_no_exog.model_copy(
    update={
        "forecaster_kwargs": {"lags": 7, "differentiation": 1},
        "overridden_fields": ["differentiation"],
    }
)

# `plan(estimator='Ridge', calendar_features=['month', 'day_of_week'],
# target_transformer='none', dropna_from_series=True)`.
plan_single_feature_overrides = plan_single_recursive_no_exog.model_copy(
    update={
        "estimator": "Ridge",
        "forecaster_kwargs": {
            "lags": 7,
            "calendar_features": {
                "features": ["month", "day_of_week"],
                "encoding": "cyclical",
            },
            "dropna_from_series": True,
        },
        "overridden_fields": [
            "estimator", "calendar_features", "target_transformer",
            "dropna_from_series",
        ],
    }
)

plan_single_direct = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterDirect",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=5,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Single series direct forecasting.",
)

plan_single_with_intervals = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="bootstrapping",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Single series with prediction intervals.",
)

plan_single_with_window_features = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={
        "lags": 7,
        "window_features": [{"stats": ["mean", "std"], "window_size": 7}],
    },
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Single series with rolling window features.",
)

plan_single_with_transformer_y = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7, "transformer_y": "StandardScaler"},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Single series with transformer_y.",
)

plan_single_with_transformer_exog = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7, "transformer_exog": "StandardScaler"},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train="2023-03-12",
    explanation="Single series with transformer_exog.",
)

plan_multi_series = ForecastPlan(
    task_type="multi_series",
    forecaster="ForecasterRecursiveMultiSeries",
    forecaster_kwargs={"lags": 7, "encoding": "ordinal"},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multi-series forecasting with global model.",
)

plan_multi_series_exog = ForecastPlan(
    task_type="multi_series",
    forecaster="ForecasterRecursiveMultiSeries",
    forecaster_kwargs={"lags": 7, "encoding": "ordinal"},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train="2023-03-12",
    explanation="Multi-series forecasting with exogenous variables.",
)

plan_multi_series_with_transformer_series = ForecastPlan(
    task_type="multi_series",
    forecaster="ForecasterRecursiveMultiSeries",
    forecaster_kwargs={
        "lags": 7,
        "encoding": "ordinal",
        "transformer_series": "StandardScaler",
    },
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multi-series with transformer_series.",
)

plan_multi_series_with_window_features = ForecastPlan(
    task_type="multi_series",
    forecaster="ForecasterRecursiveMultiSeries",
    forecaster_kwargs={
        "lags": 7,
        "encoding": "ordinal",
        "window_features": [{"stats": ["mean"], "window_size": 7}],
    },
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multi-series with window features.",
)

plan_multivariate = ForecastPlan(
    task_type="multivariate",
    forecaster="ForecasterDirectMultiVariate",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=5,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multivariate forecasting.",
)

plan_multi_series_with_intervals = ForecastPlan(
    task_type="multi_series",
    forecaster="ForecasterRecursiveMultiSeries",
    forecaster_kwargs={"lags": 7, "encoding": "ordinal"},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="bootstrapping",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multi-series forecasting with bootstrapped intervals.",
)

plan_multivariate_with_intervals = ForecastPlan(
    task_type="multivariate",
    forecaster="ForecasterDirectMultiVariate",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=5,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="bootstrapping",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Multivariate forecasting with bootstrapped intervals.",
)

plan_statistical = ForecastPlan(
    task_type="statistical",
    forecaster="ForecasterStats",
    forecaster_kwargs={},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Auto-ARIMA statistical forecasting.",
)

plan_statistical_exog = ForecastPlan(
    task_type="statistical",
    forecaster="ForecasterStats",
    forecaster_kwargs={},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train="2023-03-12",
    explanation="Auto-ARIMA statistical forecasting with exogenous variables.",
)

plan_statistical_with_intervals = ForecastPlan(
    task_type="statistical",
    forecaster="ForecasterStats",
    forecaster_kwargs={},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="native",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Auto-ARIMA with prediction intervals.",
)

# A given `order` (a list, as JSON gives it) without `seasonal_order`: the
# script writes `seasonal_order=(0, 0, 0)`.
plan_statistical_order = ForecastPlan(
    task_type="statistical",
    forecaster="ForecasterStats",
    forecaster_kwargs={},
    estimator=None,
    estimator_kwargs={"order": [1, 0, 0]},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="ARIMA with the given order.",
)

# Both orders given, one as a tuple and one as a list.
plan_statistical_orders = ForecastPlan(
    task_type="statistical",
    forecaster="ForecasterStats",
    forecaster_kwargs={},
    estimator=None,
    estimator_kwargs={"order": (2, 1, 1), "seasonal_order": [1, 0, 0]},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="ARIMA with both orders given.",
)

plan_foundation = ForecastPlan(
    task_type="foundation",
    forecaster="ForecasterFoundation",
    forecaster_kwargs={},
    estimator="autogluon/chronos-2-small",
    estimator_kwargs={"context_length": 512},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Foundation model forecasting with Chronos-2.",
)

plan_foundation_with_intervals = ForecastPlan(
    task_type="foundation",
    forecaster="ForecasterFoundation",
    forecaster_kwargs={},
    estimator="autogluon/chronos-2-small",
    estimator_kwargs={"context_length": 512},
    steps=10,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="native",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Foundation model with quantile predictions.",
)

# An interval with the median as its lower bound: `q_0.5` is a bound of the
# backtest predictions, not the point forecast, which is `pred`.
plan_foundation_with_median_bound = plan_foundation_with_intervals.model_copy(
    update={"interval": [0.5, 0.9]}
)

# An `interval_method` without `interval` (a plan written by hand): the
# scripts predict the interval [0.1, 0.9].
plan_foundation_method_without_interval = plan_foundation_with_intervals.model_copy(
    update={"interval": None}
)

plan_foundation_numeric_covariates = ForecastPlan(
    task_type="foundation",
    forecaster="ForecasterFoundation",
    forecaster_kwargs={},
    estimator="google/timesfm-3.0-pytorch",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train="2023-03-12",
    explanation="Foundation model that only accepts numeric covariates.",
)

plan_baseline = ForecastPlan(
    task_type="baseline",
    forecaster="ForecasterEquivalentDate",
    forecaster_kwargs={"offset": 7, "n_offsets": 1},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Seasonal naive baseline.",
)

plan_baseline_naive = ForecastPlan(
    task_type="baseline",
    forecaster="ForecasterEquivalentDate",
    forecaster_kwargs={"offset": 1, "n_offsets": 1},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Naive baseline.",
)

plan_baseline_with_intervals = ForecastPlan(
    task_type="baseline",
    forecaster="ForecasterEquivalentDate",
    forecaster_kwargs={"offset": 7, "n_offsets": 1},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    interval=[0.1, 0.9],
    interval_method="conformal",
    use_exog=False,
    end_train="2023-03-12",
    explanation="Seasonal naive baseline with conformal intervals.",
)

plan_baseline_no_end_train = ForecastPlan(
    task_type="baseline",
    forecaster="ForecasterEquivalentDate",
    forecaster_kwargs={"offset": 7, "n_offsets": 1},
    estimator=None,
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train=None,
    explanation="Seasonal naive baseline (prediction mode).",
)


# =============================================================================
# Prediction-mode ForecastPlan fixtures (end_train=None)
# =============================================================================
#
# With ``end_train=None`` the renderers emit prediction-mode code: no
# train/test split, fit on the full data, and no metrics section.
# =============================================================================

plan_single_no_end_train = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=False,
    end_train=None,
    explanation="Single series recursive forecasting (prediction mode).",
)

plan_single_predict_exog = ForecastPlan(
    task_type="single_series",
    forecaster="ForecasterRecursive",
    forecaster_kwargs={"lags": 7},
    estimator="LGBMRegressor",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train=None,
    explanation="Single series with exog (prediction mode).",
)

plan_foundation_numeric_covariates_no_end_train = ForecastPlan(
    task_type="foundation",
    forecaster="ForecasterFoundation",
    forecaster_kwargs={},
    estimator="google/timesfm-3.0-pytorch",
    estimator_kwargs={},
    steps=10,
    frequency="D",
    use_exog=True,
    end_train=None,
    explanation="Foundation model with numeric covariates (prediction mode).",
)


# =============================================================================
# CV mock for backtesting tests
# =============================================================================

cv_basic = SimpleNamespace(
    steps=10,
    initial_train_size=80,
    refit=False,
    fixed_train_size=False,
    gap=0,
    fold_stride=None,
    skip_folds=None,
    allow_incomplete_fold=True,
)

# A strategy that still carries a differentiation order, as `create_cv()`
# built it for a plan with `differentiation=1` before skforecast 0.27 (a
# result saved then, or a `TimeSeriesFold` built by hand).
cv_differentiation = SimpleNamespace(**{**vars(cv_basic), "differentiation": 1})

# Foundation plan in prediction mode with exogenous variables.
plan_foundation_exog_no_end_train = plan_foundation.model_copy(
    update={"end_train": None, "use_exog": True}
)
