# Changelog

All significant changes to this project are documented in this release file.

| Legend                                                     |                                       |
|:-----------------------------------------------------------|:--------------------------------------|
| <span class="badge text-bg-feature">Feature</span>         | New feature                           |
| <span class="badge text-bg-enhancement">Enhancement</span> | Improvement in existing functionality |
| <span class="badge text-bg-api-change">API Change</span>   | Changes in the API                    |
| <span class="badge text-bg-danger">Fix</span>              | Bug fix                               |
| <span class="badge text-bg-docs">Docs</span>               | Documentation improvement             |


## 0.7.0 <small>In development</small> { id="0.7.0" }

The main changes in this release are:

+ <span class="badge text-bg-feature">Feature</span> With the MCP server, coding agents can read the 17 skills of skforecast to answer questions about forecasting and to write skforecast code for what the server does not do, such as a hyperparameter search. See [The server, the skills or both][mcp-guide-skills] ([#196](https://github.com/skforecast/skforecast-ai/pull/196), [#197](https://github.com/skforecast/skforecast-ai/pull/197), [#199](https://github.com/skforecast/skforecast-ai/pull/199), [#200](https://github.com/skforecast/skforecast-ai/pull/200), [#201](https://github.com/skforecast/skforecast-ai/pull/201), [#204](https://github.com/skforecast/skforecast-ai/pull/204)).

+ <span class="badge text-bg-feature">Feature</span> An extension installs the MCP server in the Claude desktop application with a double click, without uv or Python, on a Mac with Apple silicon or Windows on x64. See the [MCP server guide][mcp-guide] ([#193](https://github.com/skforecast/skforecast-ai/pull/193)).

+ <span class="badge text-bg-enhancement">Enhancement</span> [<code>ForecastingAssistant.compare()</code>][assistant] chooses its baseline among up to four on the same folds, so beating it means more: the last value, the last short and long cycles (the day and the week for hourly data) or the mean of several cycles ([#203](https://github.com/skforecast/skforecast-ai/pull/203)).

+ <span class="badge text-bg-danger">Fix</span> On a Mac without Homebrew, the MCP server and the `skforecast-ai` command run LightGBM without installing anything else. Your own scripts and notebooks still need `brew install libomp`. See the [MCP server guide][mcp-guide] ([#185](https://github.com/skforecast/skforecast-ai/pull/185)).

+ <span class="badge text-bg-danger">Fix</span> Data with a multiplied frequency under a day (`'15min'`, `'30min'`, `'2h'`...) gets the `month` calendar feature from two years of history, as hourly data already did ([#184](https://github.com/skforecast/skforecast-ai/pull/184)).

!!! warning "Before upgrading"

    Some results change with this version, without any change in your code:

    + `plan()`, `forecast()`, `backtest()` and `compare()`: with a frequency such as `'15min'`, `'30min'` or `'2h'` and two years of data or more, machine learning forecasters also use `month`, so the plan, the script and the predictions differ. To keep the previous features, pass `calendar_features` without `month` (in `compare()`, in the config of each candidate). See **Fixed**.

    + `compare()`: the baseline can be another one, with less error, so fewer candidates may beat it. Its row is no longer called `'Baseline (seasonal naive)'` or `'Baseline (naive)'`: read the name from `baseline_name`. To keep the previous one, pass `("seasonal naive", {"forecaster": "ForecasterEquivalentDate"})` as one more of the `candidates`. See **Changed**.


**Added**

+ MCP server: the agent can read the 17 skills of skforecast to answer questions and to write skforecast code for what the server does not do. They come with the new tool `get_skill`, which also gives the skill of the server, with the plugin of Claude Code and, from Claude Code 2.1.331, with a server added by hand (`--no-skills` leaves them out). The `mcp` extra requires `mcp[skills]>=2.4.1`. See [The server, the skills or both][mcp-guide-skills] ([#196](https://github.com/skforecast/skforecast-ai/pull/196), [#197](https://github.com/skforecast/skforecast-ai/pull/197), [#199](https://github.com/skforecast/skforecast-ai/pull/199), [#200](https://github.com/skforecast/skforecast-ai/pull/200), [#201](https://github.com/skforecast/skforecast-ai/pull/201), [#204](https://github.com/skforecast/skforecast-ai/pull/204)).

+ MCP server: its instructions and its skill tell the agent how to forecast data that is in a database or a warehouse: ask you first, export the query straight to a CSV file inside `--allow-dir` without reading the rows, and check that none was cut. The user guide has a new section with examples for BigQuery, Snowflake and PostgreSQL. See [Data in a warehouse][mcp-guide-warehouse] ([#192](https://github.com/skforecast/skforecast-ai/pull/192)).

+ MCP server: an extension for the Claude desktop application, on a Mac with Apple silicon or Windows on x64, installs the server with a double click, without uv or Python. It includes Chronos-3 and XGBoost, and writes the results to a folder next to your data. See the [MCP server guide][mcp-guide] ([#193](https://github.com/skforecast/skforecast-ai/pull/193)).

+ MCP server: `backtest`, `compare` and `forecast` with `test_size` carry a new `ObservedExogNotice` when a model uses exogenous variables. It names the columns and says that the error was measured with their actual values, so it only holds if you will know them when you forecast. See the [MCP API][mcp] ([#186](https://github.com/skforecast/skforecast-ai/pull/186)).

+ MCP server: `uvx "skforecast-ai-mcp[foundation]"` starts the server with the backend of Chronos-3, so `compare` includes it. It is optional because it installs PyTorch. See [Foundation models and licenses][mcp-guide-foundation].


**Changed**

+ [<code>ForecastingAssistant.compare()</code>][assistant] tries up to four baselines on the folds of the comparison and shows only the one with the lowest error. The name of its row says what it repeats, such as `'Baseline (last week)'`, and the summary says which ones were tried and counts it as one of the configurations. Names that start with `'Baseline ('` are now reserved for it, unless `baseline=False` ([#200](https://github.com/skforecast/skforecast-ai/pull/200), [#203](https://github.com/skforecast/skforecast-ai/pull/203)).

+ MCP server: the agent compares all the recommended models, Chronos-3 included, unless you name others or find the full comparison too expensive, and it has to tell you which ones it leaves out ([#205](https://github.com/skforecast/skforecast-ai/pull/205)).

+ MCP server: the description of `compare` tells the agent that a request for a hyperparameter or grid search is no reason to run it: it has to say that the server does not search and go on with skforecast code. See the [MCP API][mcp] ([#191](https://github.com/skforecast/skforecast-ai/pull/191), [#199](https://github.com/skforecast/skforecast-ai/pull/199)).

+ MCP server: when a forecast needs future values of the exogenous variables, the agent may write by itself official holidays and what the date alone gives, such as the weekend, in a new file and telling you. Any other future value still has to come from you ([#199](https://github.com/skforecast/skforecast-ai/pull/199)).

+ The [MCP server guide][mcp-guide] explains how to connect opencode and the ChatGPT desktop app ([#194](https://github.com/skforecast/skforecast-ai/pull/194)).


**Fixed**

+ On a Mac without the libomp of Homebrew, everything that trained LightGBM failed with an `OSError`, and `compare` ranked the baseline first. The MCP server and every `skforecast-ai` command now use the copy that scikit-learn installs, which also stops the crash of LightGBM together with PyTorch. Scripts and notebooks run with your own Python are not covered: they need `brew install libomp`, as the `hint` of the error of `backtest` and `forecast` now says. See the [MCP server guide][mcp-guide] ([#185](https://github.com/skforecast/skforecast-ai/pull/185)).

+ [<code>ForecastingAssistant.plan()</code>][assistant] added `month` to data under a day only with far more than two years when the frequency had a multiplier (60 years at `'30min'`). The plan, script and predictions of those series change; pass `calendar_features` without `month` to keep the previous ones ([#184](https://github.com/skforecast/skforecast-ai/pull/184)).

+ MCP server: when `compare` left out Chronos-3 or XGBoost because its package is not installed, the notice only gave a `pip install` command, which does nothing for a server started with `uvx`. It now gives the `--with` option of `uvx` too, for all the packages at once, and tells the agent to pass the command on to you. See the [MCP API][mcp] ([#186](https://github.com/skforecast/skforecast-ai/pull/186), [#187](https://github.com/skforecast/skforecast-ai/pull/187)).

+ MCP server: on a Mac, a CSV file inside `--allow-dir` was rejected with `path_not_allowed` when the path of the directory had accents or `ñ`, for example a folder chosen in the Claude app. It affected `data_path` and `exog_path`. See the [MCP server guide][mcp-guide] ([#188](https://github.com/skforecast/skforecast-ai/pull/188)).

+ MCP server: its instructions were longer than the 4,096 characters Claude Code keeps, so without the skill the agent did not get the last rules, such as what the server does not do. They now fit with an `--allow-dir` path of up to 250 characters, and the most important rules go first. See the [MCP server guide][mcp-guide] ([#190](https://github.com/skforecast/skforecast-ai/pull/190)).

+ The skills of skforecast that [<code>ForecastingAssistant.ask()</code>][assistant] reads were wrong about missing values: they said that every forecaster rejects them by default and that series of different lengths need `dropna_from_series=True`. They now match skforecast 0.28.0, and include a complete script from the data file to the forecast ([#198](https://github.com/skforecast/skforecast-ai/pull/198)).

+ In a project managed with uv, `uv add skforecast-ai` could install a beta of numba that does not work with NumPy 2.6, released on 2026-12-28. ARIMA then failed with `module 'numpy' has no attribute 'row_stack'`, and `compare` ranked the other models without it. Installs with `pip` or `uvx` were not affected ([#205](https://github.com/skforecast/skforecast-ai/pull/205)).


## 0.6.0 <small>Dec 18, 2026</small> { id="0.6.0" }

The main changes in this release are:

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.backtest()</code>][assistant] gives the mean absolute error by step of the horizon (`error_by_step`, by series with several), computed by its script and stated in its summary, so the growth of the error with the horizon is visible without reading the predictions ([#157](https://github.com/skforecast/skforecast-ai/pull/157)).

+ <span class="badge text-bg-feature">Feature</span> The foundation models new in skforecast 0.28.0, **Chronos-3** of Amazon, TimeH2O of H2O.ai, ChakraTS of YHat Labs and ci-proto of Continuous Intelligence, can be the `estimator` of a `ForecasterFoundation` plan. The MCP server runs Chronos-3 and ci-proto by default and the other two with `--allow-model` ([#158](https://github.com/skforecast/skforecast-ai/pull/158), [#173](https://github.com/skforecast/skforecast-ai/pull/173)).

+ <span class="badge text-bg-enhancement">Enhancement</span> skforecast-ai works with pandas 3, the version a new environment gets with skforecast 0.28, with the same plans and predictions as with pandas 2.3, which is still supported ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ <span class="badge text-bg-api-change">API Change</span> The default model of `ForecasterFoundation` is Chronos-3 small (`amazon/chronos-3-small`) instead of Chronos-2 small: more accurate in the benchmark of skforecast, and slower. Update its backend with `pip install -U "skforecast-ai[foundation]"` ([#174](https://github.com/skforecast/skforecast-ai/pull/174)).

+ <span class="badge text-bg-api-change">API Change</span> skforecast-ai requires `skforecast>=0.28.0` and Python 3.11 or later: with Python 3.10, pip keeps installing 0.5.0 ([#151](https://github.com/skforecast/skforecast-ai/pull/151)).

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.forecast()</code>][assistant] with `test_size` measures the test dates that have a value of the target and leaves out those without one, as `backtest()` does, instead of raising `DataContentError` ([#162](https://github.com/skforecast/skforecast-ai/pull/162)).

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.plan()</code>][assistant] with `ForecasterStats` fits the `order` given in `estimator_kwargs`, which was ignored: the model was selected automatically ([#170](https://github.com/skforecast/skforecast-ai/pull/170)).

!!! warning "Before upgrading"

    skforecast 0.28.0 and Python 3.11 are the minimum versions: installing skforecast-ai 0.6.0 upgrades skforecast, and several of the changes below come from it.

    Some results change with this version, without any change in your code:

    + `ForecasterFoundation` without an `estimator`, also in `compare()` without `candidates`: the model is Chronos-3 small, so the predictions change. It rounds the forecasts of integer series and clips at 0 those of series without negative values. It needs `chronos-forecasting>=3.0`: with an older version, `compare()` leaves it out with a `MissingBackendWarning`. To keep the previous model, pass `estimator="autogluon/chronos-2-small"`.

    + The generated scripts change, with the same predictions: dates written as whole numbers (`20200131`) are converted to text before they are read.

    + The backtest scripts end with the mean absolute error by step of the horizon (`error_by_step`). The metrics and predictions are the same.

    + `backtest()` and `compare()` of a `ForecasterFoundation` plan with an interval: the predictions have the point forecast `pred` and the two quantiles of the interval, without `q_0.5` unless it is a bound.

    + `create_cv()` with data finer than a day: a default `initial_train_size` at midnight is written with its time (`'2012-12-07 00:00:00'`), in `cv_config` and in the script, as are `start_date` and `series_lengths` of the profile. The folds are the same.

    + `forecast()` with `test_size` on data with missing values or missing timestamps, or with series that do not cover the same dates: the script leaves the test dates without a value out of the metrics, which end with `n_evaluated`. The values of the metrics are the same.

    + `ForecasterStats` with an `order` in `estimator_kwargs`: the model fitted is the one asked for, no longer the one selected automatically, so its predictions and metrics change. Without `seasonal_order` it has no seasonal component; pass `seasonal_order` for one.

    And some code needs to be updated:

    + `backtest()` and `compare()` of a `ForecasterFoundation` plan raise `CostNotConfirmedError` above 500 inference windows (one per series and fold) instead of 2000. Pass `confirm_cost=True` (`--confirm-cost` in the CLI) to run them as they are.

    See **Added**, **Changed** and **Fixed**.


**Added**

+ [<code>ForecastingAssistant.backtest()</code>][assistant] gives the mean absolute error by step of the horizon, by series with several: the script computes it from the predictions, the result carries it in `error_by_step`, the summary and the CLI show it, and the `backtest` tool of the MCP server writes it to a file. See [Results][results] ([#157](https://github.com/skforecast/skforecast-ai/pull/157)).

+ Compatibility with pandas 3, the version a new environment gets with skforecast 0.28. skforecast-ai 0.5.0 could be installed with it and failed: daily data were profiled with frequency `'86400ms'`, text exogenous variables were read as numbers... pandas 2.3 is still supported, with the same plans and predictions ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ The TimeH2O models of H2O.ai (`h2oai/timeh2o-v1`, `h2oai/timeh2o-v1-tiny`), ChakraTS of YHat Labs (`yhatlabs/ChakraTS-OS-10M`) and ci-proto of Continuous Intelligence (`ContinuousIntelligence/ci-proto`), new in skforecast 0.28.0, can be the `estimator` of a `ForecasterFoundation` plan. The MCP server runs ci-proto by default; TimeH2O (non-commercial license, gated weights) and ChakraTS (non-commercial license, account of its provider) need `--allow-model`. See the [MCP server guide][mcp-guide] ([skforecast#1563](https://github.com/skforecast/skforecast/pull/1563), [skforecast#1581](https://github.com/skforecast/skforecast/pull/1581), [skforecast#1582](https://github.com/skforecast/skforecast/pull/1582), [#158](https://github.com/skforecast/skforecast-ai/pull/158)).

+ The Chronos-3 models of Amazon (`amazon/chronos-3-small` and four more sizes), new in skforecast 0.28.0, can be the `estimator` of a `ForecasterFoundation` plan, and the MCP server runs them by default. They need `pip install -U "chronos-forecasting>=3.0"`, which also runs Chronos-2 ([skforecast#1613](https://github.com/skforecast/skforecast/pull/1613), [#173](https://github.com/skforecast/skforecast-ai/pull/173)).

+ New `PredictionDatesWarning` of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` when skforecast 0.28 dates predictions at times that are not in the data (daily data in a time zone, in a fold that crosses a daylight saving time change), which leaves them out of the metrics. The warning and the summary count them and say how to evaluate them. See [Exceptions][exceptions] ([skforecast#1556](https://github.com/skforecast/skforecast/pull/1556), [#158](https://github.com/skforecast/skforecast-ai/pull/158)).


**Changed**

*Data and profiles*

+ With pandas 3, four outputs follow pandas: quarterly data that start in January have frequency `'QS-JAN'` instead of `'QS-OCT'` (from pandas 3.1; same plan), the predictions of a CSV file are dated in `datetime64[us]` instead of `datetime64[ns]`, a missing `estimator` or `error` in the table of [<code>ForecastingAssistant.compare()</code>][assistant] is `NaN` instead of `None`, and dates with a time zone name pandas 3 does not read (`'CET'`) raise `InvalidInputError`, where pandas 2.3 drops the zone ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ With data finer than a day, the dates of a [<code>DataProfile</code>][profiles] (`start_date`, `series_lengths`) and the default `initial_train_size` of [<code>ForecastingAssistant.create_cv()</code>][assistant] carry the time also at midnight (`'2012-12-07 00:00:00'`), in `cv_config`, the script and what `ask()` reads, which took the date alone for a missing time. Daily data and the folds are unchanged; a date you pass is kept as written ([#163](https://github.com/skforecast/skforecast-ai/pull/163)).

*Foundation models*

+ The default foundation model is `amazon/chronos-3-small` instead of `autogluon/chronos-2-small`, as skforecast recommends. In its benchmark the error is 9% lower on average over 32 cases, and each forecast takes about 5 times longer on a CPU. The `foundation` extra requires `chronos-forecasting>=3.0` ([#174](https://github.com/skforecast/skforecast-ai/pull/174)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` ask for `confirm_cost` above 500 inference windows of a foundation model (one per series and fold) instead of 2000, which is still about a minute on a CPU with the new default model ([#174](https://github.com/skforecast/skforecast-ai/pull/174)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` of a `ForecasterFoundation` plan with an interval ask skforecast only for the two quantiles of the interval: the predictions have `pred`, the point forecast that skforecast 0.28 scores, followed by the bounds (`q_0.1`, `q_0.9`), instead of `q_0.1`, `q_0.5` and `q_0.9`. Read the point forecast from `pred`: with TabICL, Nori or TabPFN-TS it may not be the median ([#169](https://github.com/skforecast/skforecast-ai/pull/169)).

*Generated scripts*

+ The generated scripts convert dates written as whole numbers (`20200131`) to text before reading them with their format (`data['date'] = data['date'].astype(str)`), since pandas 3.1 deprecates reading whole numbers with a format. The predictions are the same ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

*LLM layer*

+ The summaries that `ask()` and coding agents read are more precise: [<code>ForecastingAssistant.compare()</code>][assistant] says which period the baseline repeats, a backtest of one series with missing values says when no test date lacks one, the plan and `create_cv()` state as conditions what a missing value changes (a test date without a value, a prediction an estimator cannot make), and a profile with missing values says what a plan with its recommended estimator would do with them ([#157](https://github.com/skforecast/skforecast-ai/pull/157), [#163](https://github.com/skforecast/skforecast-ai/pull/163), [#165](https://github.com/skforecast/skforecast-ai/pull/165)).

+ [<code>ForecastingAssistant.ask()</code>][assistant] answers from the skills of skforecast 0.28.0, which cover its four new foundation models. The skill of the foundation models goes with the reference of the models the question is about (that of the plan, those it names) instead of all 15, and `answer.skills` lists the files sent. A question on several topics gets up to 28,000 tokens of skills instead of 20,000. See [Skills][skills] ([#158](https://github.com/skforecast/skforecast-ai/pull/158), [#159](https://github.com/skforecast/skforecast-ai/pull/159), [#174](https://github.com/skforecast/skforecast-ai/pull/174)).

+ [<code>ForecastingAssistant.ask()</code>][assistant] can quote a fact about the library from its skills (a default, a limit), saying that it comes from the documentation, where it used to say the value was not available. The values of your data and results still come only from the context ([#160](https://github.com/skforecast/skforecast-ai/pull/160)).

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] with a `prompt` that gives the end of the initial training as a date sets `initial_train_size` to that date, the last one of the training, instead of a number of observations counted by the LLM, which could be wrong without any error ([#165](https://github.com/skforecast/skforecast-ai/pull/165)).

*MCP server*

+ MCP server: the description of `describe_object` says when to use it instead of `get_code` or `get_failure` and that an id the server no longer keeps is `unknown_id`, and that of `plan` says that each call creates a new plan ([#164](https://github.com/skforecast/skforecast-ai/pull/164)).

*Dependencies*

+ skforecast-ai now requires `skforecast>=0.28.0` and Python 3.11 or later: with Python 3.10, pip keeps installing 0.5.0. The minimum versions of numpy, pandas, scipy and statsmodels rise to those of skforecast 0.28 (2.0, 2.3, 1.13 and 0.14.6), and installing skforecast-ai 0.6.0 upgrades them if they are older ([#151](https://github.com/skforecast/skforecast-ai/pull/151)).


**Fixed**

+ [<code>ForecastingAssistant.forecast()</code>][assistant] with `test_size` raised `DataContentError` when a test date had no value of the target, which `backtest()` leaves out of its metrics. It now measures the dates with a value: the metrics end with `n_evaluated`, and the result, the CLI and the MCP server name the test dates and series left out. See [Results][results] ([#162](https://github.com/skforecast/skforecast-ai/pull/162)).

+ Fixed an issue in [<code>ForecastingAssistant.forecast()</code>][assistant] with `exog` where daily data in a time zone with daylight saving time, whose last date is the day of a change, accepted no future values: the dates to forecast were expected 24 hours after the last date (at 01:00 or 23:00) instead of at midnight, as skforecast dates them ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ Fixed an issue in [<code>ForecastingAssistant.forecast()</code>][assistant] where long-format `exog` passed in memory with its dates as whole numbers (`20200131`) raised an error about rows missing for the dates to forecast. The error now says that the dates are whole numbers and how to convert them ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ A text exogenous variable of dtype `string` in data passed in memory was read as numeric, and the run failed with `could not convert string to float`. It is now categorical, as text of dtype `object` ([#152](https://github.com/skforecast/skforecast-ai/pull/152)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` of `ForecasterStats` rejected any missing target value in the test folds, and raised `IndexError` when one was only on a date the folds train on (the initial training window, say). They now reject only the dates that a fold trains on, naming them, and leave the others (the last test fold and its gap) out of the metrics ([#168](https://github.com/skforecast/skforecast-ai/pull/168)).

+ Fixed an issue in [<code>ForecastingAssistant.plan()</code>][assistant] with `ForecasterStats` where the `order` of `estimator_kwargs` was ignored (the model was selected automatically) and, with skforecast 0.28, `forecast()` failed with an error of `Arima`. The given `order` is now fitted, with no seasonal component unless `seasonal_order` is given. Orders skforecast cannot fit, such as `seasonal_order` without `order` or without a seasonal period, raise `InvalidInputError` saying what to pass ([#170](https://github.com/skforecast/skforecast-ai/pull/170), [#171](https://github.com/skforecast/skforecast-ai/pull/171)).

+ Fixed an issue in [<code>ForecastingAssistant.plan()</code>][assistant] with `ForecasterFoundation` where, with dates missing from the data, the plan said that the model cannot predict from them and that `forecast()` and `backtest()` raise. Both run: the plan now says that the model accepts them ([#178](https://github.com/skforecast/skforecast-ai/pull/178)).

+ Fixed an issue in [<code>ForecastingAssistant.ask()</code>][assistant] where a question naming TiRex, T0, Nori, TS-ICL or Timestral did not load the skill of the foundation models unless the plan already used one, so the answer came without their documentation. Every foundation model of skforecast is now recognised by name, the three new ones included. See [Skills][skills] ([#158](https://github.com/skforecast/skforecast-ai/pull/158)).

+ Fixed an issue in the [CLI][cli] where `ask`, `check-llm --test-call`, `refine-plan --prompt` and `backtest --prompt` printed the Logfire banner of pydantic-ai 2.62 or later on stderr, in a terminal or under a coding agent. The Python API leaves it to `pydantic_ai.BANNER_ENABLED` ([#155](https://github.com/skforecast/skforecast-ai/pull/155)).


## 0.5.0 <small>Nov 11, 2026</small> { id="0.5.0" }

The main changes in this release are:

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.profile()</code>][assistant] reads CSV files as the spreadsheets of most of Europe write them: dates written day first, `.` between thousands and files saved as cp1252, with the new arguments `dayfirst` and `thousands` for the files that do not tell. See the [CLI guide][cli-guide] ([#86](https://github.com/skforecast/skforecast-ai/pull/86), [#96](https://github.com/skforecast/skforecast-ai/pull/96), [#97](https://github.com/skforecast/skforecast-ai/pull/97)).

+ <span class="badge text-bg-feature">Feature</span> The predictions of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` carry the `step` of the horizon and the observed value `y_true`, and their metrics the number of points measured (`n_evaluated`) and, with a prediction interval, its coverage and mean width. A new `IntervalCoverageWarning` says when the interval covers clearly less than its nominal level ([#112](https://github.com/skforecast/skforecast-ai/pull/112), [#137](https://github.com/skforecast/skforecast-ai/pull/137)).

+ <span class="badge text-bg-feature">Feature</span> The Timestral models of Mistral AI and TiRex-2 of NX-AI, new in skforecast 0.27.0, can be the `estimator` of a `ForecasterFoundation` plan ([#140](https://github.com/skforecast/skforecast-ai/pull/140)).

+ <span class="badge text-bg-enhancement">Enhancement</span> Missing values are checked before anything runs, with advice that works for the estimator of the plan: [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` name the folds, series and columns at fault instead of failing inside the script, and a single series with missing target values inside the test folds is measured on the dates with a value ([#105](https://github.com/skforecast/skforecast-ai/pull/105), [#119](https://github.com/skforecast/skforecast-ai/pull/119), [#123](https://github.com/skforecast/skforecast-ai/pull/123), [#139](https://github.com/skforecast/skforecast-ai/pull/139)).

+ <span class="badge text-bg-enhancement">Enhancement</span> MCP server: the description of each tool says where it goes in the workflow, and new notices tell the agent when a forecast comes from a plan that was never measured, when the estimator is not the recommended one and when an interval covers less than its nominal level. See the [MCP server reference][mcp] ([#109](https://github.com/skforecast/skforecast-ai/pull/109), [#110](https://github.com/skforecast/skforecast-ai/pull/110), [#112](https://github.com/skforecast/skforecast-ai/pull/112), [#126](https://github.com/skforecast/skforecast-ai/pull/126)).

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` stop before an expensive run (above 50 estimator fits, or 2000 inference windows of a foundation model) with a `CostNotConfirmedError` that states its cost, until `confirm_cost=True` (`--confirm-cost` in the CLI) confirms it. The MCP server asks agents for the number of that cost ([#113](https://github.com/skforecast/skforecast-ai/pull/113)).

+ <span class="badge text-bg-api-change">API Change</span> The default metrics of [<code>ForecastingAssistant.plan()</code>][assistant] have RMSE (`root_mean_squared_error`) instead of MSE, and the metrics of `forecast()` with `test_size` name their columns as those of `backtest()` (`mean_absolute_error` instead of `MAE`) ([#114](https://github.com/skforecast/skforecast-ai/pull/114), [#117](https://github.com/skforecast/skforecast-ai/pull/117)).

+ <span class="badge text-bg-api-change">API Change</span> skforecast-ai now requires `skforecast>=0.27.0`. The strategy of [<code>ForecastingAssistant.create_cv()</code>][assistant] no longer carries the differentiation order of its plan, so one strategy serves plans of any order ([#106](https://github.com/skforecast/skforecast-ai/pull/106), [#115](https://github.com/skforecast/skforecast-ai/pull/115)).

+ <span class="badge text-bg-danger">Fix</span> Three wrong results, fixed with skforecast 0.27: `ForecasterStats` returned the 95 % interval whatever the `interval`, [<code>ForecastingAssistant.compare()</code>][assistant] of several series could rank candidates with different lags in the wrong order by MASE, and a TabICL or TabPFN-TS forecast used exogenous columns that had no future values ([#112](https://github.com/skforecast/skforecast-ai/pull/112), [#143](https://github.com/skforecast/skforecast-ai/pull/143), [skforecast#1479](https://github.com/skforecast/skforecast/pull/1479)).

+ <span class="badge text-bg-danger">Fix</span> Several series: long-format data with numeric series ids or a `(series_id, date)` MultiIndex failed in every run, and [<code>ForecastingAssistant.backtest()</code>][assistant] left out, without a warning, the series that no fold or only some folds could forecast ([#90](https://github.com/skforecast/skforecast-ai/pull/90), [#91](https://github.com/skforecast/skforecast-ai/pull/91), [#103](https://github.com/skforecast/skforecast-ai/pull/103), [#123](https://github.com/skforecast/skforecast-ai/pull/123)).

!!! warning "Before upgrading"

    skforecast 0.27.0 is the minimum version of skforecast: installing skforecast-ai 0.5.0 upgrades it, and several of the changes below come from it.

    Some results change with this version, without any change in your code:

    + `plan()`: the default metrics have `root_mean_squared_error` instead of `mean_squared_error` (pass it in `metric` to keep it) and leave MAPE out for a target at or around zero. The estimator can change with `ForecasterDirectMultiVariate` (`Ridge` where it was `LGBMRegressor`) and with wide data whose series start or end with missing values; pass `estimator` to keep the previous one.
    + `backtest()` and `compare()`: the predictions have the columns `step` and `y_true` (`level, fold, step, y_true, pred, ...`) and the metrics end with `n_evaluated`, also a column of the table of `compare()`. With several series, the predictions are missing at the dates without an observed value.
    + `backtest()` and `compare()`: MASE and RMSSE take other values, scaled the same way for every candidate, so with several series the winner of `compare()` can change.
    + `backtest()` and `compare()` of `ForecasterStats`: with a strategy that refits, the metrics change from the second fold and the run is faster, since the model selected in the first fit is kept; with an interval other than 95 %, the bounds are those of that interval.
    + `backtest()` and `compare()` of a single series with missing target values inside the test folds run, measured on the dates with a value, instead of raising (except with `ForecasterStats`).
    + `backtest()` raises for a series that no fold forecasts, which it left out before, and, with an estimator that does not accept missing values, for a missing exogenous value that a test fold reads. A candidate of `compare()` that hits one of them fails and is ranked last, with that error.
    + `compare()` without `candidates` on the strategy of a plan with `use_exog=False`: every candidate leaves the exogenous variables out, so the ranking can change.
    + `forecast()` of several series in wide format: the rows of the predictions follow the order of the columns of the data instead of the alphabetical order, with the same values.
    + `forecast()` of a TabICL or TabPFN-TS plan with future exogenous values for only some columns or some series gives other predictions, without the columns that have no future values.
    + `forecast()` with `test_size` on data in a time zone with daylight saving time ends the training an hour later, at the right date, when the test set starts after the spring change: other predictions and metrics.
    + The generated scripts change, with the same predictions: the series ids of long data are read as text, the dates that write the day and the month as numbers are read with their format, and future exogenous values given as a file are read from that file by its path instead of `exog_future.csv`.
    + MCP server: `cost.n_fits` of the `compare` tool counts the trainings of all its candidates instead of those of the shared strategy.

    And some code needs to be updated:

    + `backtest()` and `compare()` of an expensive run (above 50 estimator fits, or 2000 inference windows) raise `CostNotConfirmedError` before running instead of warning with `LongTrainingWarning`. Pass `confirm_cost=True` (`--confirm-cost` in the CLI); the tools of the MCP server take the number of the cost in `confirm_cost`.
    + `create_cv()`: `cv_config` (also that of the results of `backtest()` and `compare()`) and the JSON of `CVResult.cv` have no `differentiation`. Read the order from the plan, `plan.forecaster_kwargs['differentiation']`.
    + `profile()` raises `data_unreadable` where it guessed before: for a `.` that can be a decimal mark or a thousands separator (pass `decimal` or `thousands`) and for dates that read both day first and month first when their regularity does not tell (pass `dayfirst`). A MultiIndex with a level without a name raises `InvalidInputError`: name the levels.
    + `forecast()` with `test_size`: `ForecastResult.metrics` names its columns as `backtest()` does, `mean_absolute_error` instead of `MAE`..., and the series in `levels` instead of `series`, a column a single series no longer has.
    + `plan()` raises `InvalidInputError` for an unknown key of an entry of `window_features`, which it ignored, and for a value of `estimator_kwargs` that the estimator rejects, which failed when the plan ran.
    + `compare()`: a candidate that fails with an error of skforecast-ai has `CandidateFailure.error_type` `'InvalidInputError'` (or another class of `skforecast_ai.exceptions`) instead of `'ValueError'`, and a candidate cannot be named `'Strategy plan'`.
    + `--exog` of the CLI reads the dates of the file from the date column of the data: name that column as in the data.
    + MCP server: `get_failure` with the id of a comparison requires `candidate`, and `create_cv` rejects `fixed_train_size` with `refit` false or null.

    See **Added**, **Changed** and **Fixed**.


**Added**

*Data and profiles*

+ New argument `thousands` of [<code>ForecastingAssistant.profile()</code>][assistant] (`--thousands` in the CLI, `thousands` in the `profile` tool of the MCP server), recorded as `DataProfile.csv_thousands` and passed to `pd.read_csv` by the generated script. See the [CLI guide][cli-guide] ([#86](https://github.com/skforecast/skforecast-ai/pull/86)).

+ New argument `dayfirst` of [<code>ForecastingAssistant.profile()</code>][assistant] (`--dayfirst` or `--monthfirst` in the CLI, `dayfirst` in the MCP server) for text dates that read both day first and month first. The profile records the format of the dates as `DataProfile.date_format`. See the [CLI guide][cli-guide] ([#96](https://github.com/skforecast/skforecast-ai/pull/96)).

+ New attribute `closed_weekdays` of [<code>DataProfile</code>][profiles]: the days of the week on which every missing timestamp falls when the data never has a date on them (a shop closed on Sundays). The warning of `create_cv()` gives the advice of the closed days only then ([#119](https://github.com/skforecast/skforecast-ai/pull/119)).

*Plans and overrides*

+ New metric `root_mean_squared_error` (RMSE, in the units of the target) for `metric` of [<code>ForecastingAssistant.plan()</code>][assistant], `refine_plan()`, `forecast()` and `compare()`, `--metric` in the CLI and the MCP server, whose `MetricUnitNotice` gives its unit ([#114](https://github.com/skforecast/skforecast-ai/pull/114)).

*Forecasting*

+ [<code>ForecastingAssistant.forecast()</code>][assistant] and `forecast_code()` take the path of a CSV file in `exog`, read as the data are read (date column, series ids, separator), and the script reads that file by its path. The `forecast-code` command of the [CLI][cli] gains `--exog`, as `forecast` has. See the [CLI guide][cli-guide] ([#99](https://github.com/skforecast/skforecast-ai/pull/99), [#125](https://github.com/skforecast/skforecast-ai/pull/125)).

*Backtesting and comparison*

+ New argument `confirm_cost` of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` (`--confirm-cost` in the CLI, `confirm_cost` in the tools of the MCP server) and new error `CostNotConfirmedError` (`cost_not_confirmed` in the MCP server), raised before an expensive run that it does not confirm. See **Changed** and the [MCP server reference][mcp] ([#113](https://github.com/skforecast/skforecast-ai/pull/113)).

+ New attribute `cost` of the [<code>ComparisonResult</code>][results] of [<code>ForecastingAssistant.compare()</code>][assistant]: the trainings, estimator fits and inference windows of each candidate and of all of them together, the baseline included, counted before any candidate runs ([#108](https://github.com/skforecast/skforecast-ai/pull/108), [#113](https://github.com/skforecast/skforecast-ai/pull/113)).

+ New `IntervalCoverageWarning` of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` when the prediction interval covers clearly less than its nominal level (more than two binomial standard errors and 5 points below it), naming the series or the candidates; an `IntervalCoverageNotice` in the MCP server. See [Exceptions][exceptions] ([#112](https://github.com/skforecast/skforecast-ai/pull/112)).

+ New `FoldsLeftOutWarning` of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` when a series was not forecast in some test folds where it has values (one that starts late, with `refit`), so its metrics and the average across series use fewer folds, which went unnoticed before; a notice in the MCP server. See [Exceptions][exceptions] ([#123](https://github.com/skforecast/skforecast-ai/pull/123)).

*Foundation models*

+ The Timestral models of Mistral AI (`mistralai/Timestral-5M` to `-209M`) and TiRex-2 of NX-AI (`NX-AI/TiRex-2`), new in skforecast 0.27.0, can be the `estimator` of a `ForecasterFoundation` plan. The MCP server runs TiRex-2 (Apache-2.0) by default, and Timestral, whose license gives no rights to companies above USD 20 million of monthly revenue, only with `--allow-model mistralai/Timestral`. See the [MCP server guide][mcp-guide] ([skforecast#1454](https://github.com/skforecast/skforecast/pull/1454), [skforecast#1463](https://github.com/skforecast/skforecast/pull/1463), [#140](https://github.com/skforecast/skforecast-ai/pull/140)).

*MCP server*

+ The `forecast` tool adds an `UnmeasuredPlanNotice` to a forecast of the future when no `backtest`, `compare` or `forecast` with `test_size` of the server measured its plan, so an agent does not present it as reliable or give it the accuracy of another plan. See the [MCP server reference][mcp] ([#109](https://github.com/skforecast/skforecast-ai/pull/109)).

+ The `backtest` and `forecast` tools carry an `EstimatorNotRecommendedNotice` when the estimator of the plan was chosen instead of the one the rules recommend for its forecaster (after a `MissingValuesNotice`, say). It names both and asks the agent to tell the user. See the [MCP server reference][mcp] ([#110](https://github.com/skforecast/skforecast-ai/pull/110)).


**Changed**

*Data and profiles*

+ In wide-format data, each series of `DataProfile.series_lengths` spans the dates from its first to its last value, as in long format, instead of the whole frame. `n_total_observations`, which sizes the estimator, follows them, so the plan of series that start or end with missing values may choose another estimator ([#103](https://github.com/skforecast/skforecast-ai/pull/103)).

+ The methods that take a saved profile read the file it was built from with its separator, decimal mark and thousands separator, so what was given to [<code>ForecastingAssistant.profile()</code>][assistant] holds for them; another file is still read as it is written ([#86](https://github.com/skforecast/skforecast-ai/pull/86)).

+ Two errors about the data name the problem: a target with numbers written with a thousands separator or `%` (`10,025.1`, `12.5%`) raises a `DataContentError` that names that format, and the error of [<code>ForecastingAssistant.plan()</code>][assistant] for dates without a regular frequency describes their spacing instead of asking for ISO 8601 dates ([#86](https://github.com/skforecast/skforecast-ai/pull/86), [#96](https://github.com/skforecast/skforecast-ai/pull/96)).

*Plans and overrides*

+ The default metrics of [<code>ForecastingAssistant.plan()</code>][assistant] have RMSE (`root_mean_squared_error`, in the units of the target) instead of MSE, in squared units: MAE, RMSE and MASE, plus MAPE away from zero. The generated scripts and the metrics of every result change; the metric that ranks and chooses does not ([#117](https://github.com/skforecast/skforecast-ai/pull/117)).

*Forecasting*

+ The metrics of [<code>ForecastingAssistant.forecast()</code>][assistant] with `test_size` have the columns of those of `backtest()`, in [<code>ForecastResult</code>][results], the CLI and the MCP server: the names of the metrics (`mean_absolute_error` instead of `MAE`...) and `levels` instead of `series`, which a single series no longer has. Its description says that they come from a hold-out evaluation, not from a forecast of the future ([#109](https://github.com/skforecast/skforecast-ai/pull/109), [#114](https://github.com/skforecast/skforecast-ai/pull/114)).

+ The predictions of [<code>ForecastingAssistant.forecast()</code>][assistant] of several series in wide format follow the order of the columns of the data, where they followed the alphabetical order of the series: skforecast 0.27 keeps the order in which the series are given. The values are the same ([skforecast#1435](https://github.com/skforecast/skforecast/pull/1435), [#123](https://github.com/skforecast/skforecast-ai/pull/123)).

*Backtesting and comparison*

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` raise `CostNotConfirmedError` before an expensive run (above 50 estimator fits, or 2000 inference windows; for `compare()`, all its candidates together) instead of warning once it started; the error states the cost and the changes that lower it. Pass `confirm_cost=True` to run it. The MCP server takes only the number of the cost, which `create_cv` and the error give. See the [CLI guide][cli-guide] ([#113](https://github.com/skforecast/skforecast-ai/pull/113)).

+ The predictions of [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` carry the `step` of the horizon and the observed value `y_true` of skforecast 0.27, and their metrics end with `n_evaluated`, the number of points each row is measured on, which the table of `compare()` shows without ranking by it. `y_true` holds values of your data, so `ask()` sends them only with `send_data_to_llm=True`. See [LLM configuration][llm-config] ([#137](https://github.com/skforecast/skforecast-ai/pull/137)).

+ With a prediction interval, the summary of [<code>ForecastingAssistant.backtest()</code>][assistant] (and what `ask()` and the MCP server read) gives, by series, the coverage and the mean width that skforecast measures (`coverage`, `interval_width`) next to the nominal coverage, and the table of `compare()` adds both columns without changing the ranking ([#112](https://github.com/skforecast/skforecast-ai/pull/112)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` of a single series run when a test fold has missing target values, which they rejected: skforecast 0.27 leaves those dates out of the metrics, and the explanation of `backtest()` counts them. They still raise with ForecasterStats, which cannot train on them, and when no test date has a value; `forecast()` with `test_size` still rejects them ([#139](https://github.com/skforecast/skforecast-ai/pull/139)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` with an estimator that accepts missing values warn, without failing, when a test fold reads a missing exogenous value, naming the columns and the dates, as `forecast()` does with the future values (a notice in the MCP server) ([#123](https://github.com/skforecast/skforecast-ai/pull/123)).

+ The errors and warnings about missing values name the estimator that the rules choose for the data (`RandomForestRegressor` below 250 observations, `LGBMRegressor` from 250) instead of always `LGBMRegressor`, put first the advice of a business closed on the missing weekdays, and say where the value is: the test folds that hold it in [<code>ForecastingAssistant.backtest()</code>][assistant], the last window in `forecast()` ([#105](https://github.com/skforecast/skforecast-ai/pull/105), [#130](https://github.com/skforecast/skforecast-ai/pull/130), [#131](https://github.com/skforecast/skforecast-ai/pull/131)).

+ The strategy of [<code>ForecastingAssistant.create_cv()</code>][assistant] no longer carries the differentiation order of its plan, which skforecast 0.27 takes from the forecaster: the backtesting scripts build `TimeSeriesFold` without `differentiation`, `cv_config` and the JSON of `CVResult.cv` lose that key, and one strategy serves plans of any order, so `compare()` runs every candidate on it. The predictions are the same ([#115](https://github.com/skforecast/skforecast-ai/pull/115)).

+ The description of a cross-validation strategy, in [<code>ForecastingAssistant.create_cv()</code>][assistant], `backtest()`, `compare()`, the context of `ask()` and the MCP server, says how many steps the last fold has when it is shorter than the horizon: `6 folds (the last one has only 2 steps)`. The configuration of the strategy (`cv_config`) adds `last_fold_steps` then ([#130](https://github.com/skforecast/skforecast-ai/pull/130), [#133](https://github.com/skforecast/skforecast-ai/pull/133)).

+ [<code>ForecastingAssistant.compare()</code>][assistant] builds the plans of all the candidates before any of them runs: their warnings come first, and a candidate whose plan cannot be built, or that fails a check `backtest()` makes before running (a series that no fold forecasts, a missing value that a fold reads), fails then and is not counted in the cost ([#113](https://github.com/skforecast/skforecast-ai/pull/113), [#123](https://github.com/skforecast/skforecast-ai/pull/123)).

+ A candidate of [<code>ForecastingAssistant.compare()</code>][assistant] that fails with an error of skforecast-ai is named by its class (`InvalidInputError`) in `CandidateFailure.error_type`, the table, the warnings and `AllCandidatesFailedError`, instead of the built-in class it derives from (`ValueError`). The MCP server now sends its message, and `get_failure` with the id of a comparison requires `candidate` ([#121](https://github.com/skforecast/skforecast-ai/pull/121)).

*Statistical models*

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` of ForecasterStats with a strategy that refits give other metrics from the second fold, and run faster: skforecast 0.27 keeps the model that the automatic `Arima` selected in the first fit, which the scripts already asked for with `freeze_params=True` ([skforecast#1425](https://github.com/skforecast/skforecast/pull/1425), [#116](https://github.com/skforecast/skforecast-ai/pull/116)).

*Generated scripts*

+ The scripts of long-format data read the column of series ids as text (`dtype={'store': str}` in `pd.read_csv`) and turn the ids into text before the reshape, also those of the future exogenous variables. The predictions are the same; future exogenous variables with integer ids now match the same ids of the data written as text ([#90](https://github.com/skforecast/skforecast-ai/pull/90)).

+ The scripts read the dates with their format when they write the day and the month as numbers or are whole numbers such as `20200131` (`format='%d/%m/%Y'`), and the future exogenous values with their own. With `.` between thousands, the date column is read as text. The predictions are the same ([#96](https://github.com/skforecast/skforecast-ai/pull/96)).

*LLM layer*

+ [<code>ForecastingAssistant.ask()</code>][assistant] quotes MAPE as the fraction the metrics give, never as a percentage, and the `MetricUnitNotice` of the MCP server gives the unit of sMAPE, already a percentage from 0 to 200. The context of `ask()` also names the metrics a backtesting script computes and says that the horizon of a plan (`steps`) is the user's ([#104](https://github.com/skforecast/skforecast-ai/pull/104), [#128](https://github.com/skforecast/skforecast-ai/pull/128)).

+ The skills of [<code>ForecastingAssistant.ask()</code>][assistant] are chosen within the room that a window of 32,768 tokens leaves after the context, counting the API reference only with `include_reference=True`. A skill that does not fit whole is sent as its `SKILL.md` alone, recorded as `'<name>/SKILL.md'` in `AskResult.skills`, and `baseline-forecasting` is no longer loaded with several series. See [Skills][skills] ([#137](https://github.com/skforecast/skforecast-ai/pull/137), [#141](https://github.com/skforecast/skforecast-ai/pull/141)).

*MCP server*

+ The description of each tool says where it goes in the workflow: which id it takes, which tool takes the id it returns and which tool to use instead when the two can be confused. The skill is shorter, says that a coverage measured on few values is a rough check, and the `model_not_allowed` hint tells the agent to stop until the user chooses. See the [MCP server reference][mcp] ([#126](https://github.com/skforecast/skforecast-ai/pull/126), [#130](https://github.com/skforecast/skforecast-ai/pull/130)).

+ The `CostNotice` of `create_cv` and the `cost_not_confirmed` error give the estimator fits of each cheaper strategy: `refit=false` and the smallest integer `refit` at or below 50 fits, counted as the cost of the run is. See the [MCP server reference][mcp] ([#130](https://github.com/skforecast/skforecast-ai/pull/130)).

*CLI*

+ `--exog` of the `forecast` and `forecast-code` commands of the [CLI][cli] reads the dates of the file from the date column of the data, as `exog_path` of the MCP server does: a file whose dates are in a column named otherwise (`fecha` for `date`), which was read before, raises an error naming its columns. Name that column as in the data ([#125](https://github.com/skforecast/skforecast-ai/pull/125)).

*Dependencies*

+ skforecast-ai now requires `skforecast>=0.27.0`, whose fixes it relies on instead of working around them ([#106](https://github.com/skforecast/skforecast-ai/pull/106)).


**Fixed**

*Data and profiles*

+ Fixed an issue in [<code>ForecastingAssistant.profile()</code>][assistant] and the MCP server where a CSV file whose first row has more fields than its header (a separator at the end of every row) gave a target without values or a profile with the dates as an exogenous variable. It now raises `data_unreadable`, as does a column without name and values ([#85](https://github.com/skforecast/skforecast-ai/pull/85)).

+ In CSV files separated by `;` or tabulators, `.` between thousands was read as a decimal mark without a warning (`1.020` as 1.02), and `1.705,11` failed as a target that is not numeric. It is now read as thousands separator when the file says so; otherwise [<code>ForecastingAssistant.profile()</code>][assistant] raises `data_unreadable` and asks for `thousands` or `decimal` ([#86](https://github.com/skforecast/skforecast-ai/pull/86)).

+ Dates written day first (`31/01/2024`, the Excel of most of Europe) were read month first or rejected, and dates written as whole numbers (`20200131`) were taken for an exogenous variable. [<code>ForecastingAssistant.profile()</code>][assistant] now reads them day first when a day after the 12th says so or, when no date tells, in the only order with a regular frequency, with a note in `DataProfile.warnings`; otherwise it asks for `dayfirst` ([#96](https://github.com/skforecast/skforecast-ai/pull/96)).

+ CSV files that are not UTF-8, as Excel saves them on Windows, raised `data_unreadable` when a header or a category held an `ñ` or an accent. [<code>ForecastingAssistant.profile()</code>][assistant] now reads them as cp1252, recorded as `DataProfile.csv_encoding` with a note in `DataProfile.warnings`, and the generated script passes `encoding='cp1252'`. UTF-16 files still raise `data_unreadable`, asking for UTF-8 ([#97](https://github.com/skforecast/skforecast-ai/pull/97)).

+ [<code>ForecastingAssistant.profile()</code>][assistant] found no frequency in daily data with regular or frequent gaps (a shop closed on Sundays, a day in four missing at random), so `plan()` rejected them. It now infers `'D'` (`'B'` for business days), also in long-format data, and warns about the missing dates, naming the weekdays they always fall on ([#98](https://github.com/skforecast/skforecast-ai/pull/98)).

+ Fixed an issue with long-format data whose series ids are numbers (`001`, `1`, `10`), where every backtest, forecast and comparison failed with `KeyError: 1` and [<code>ForecastingAssistant.profile()</code>][assistant] dropped the leading zeros. The ids are now kept as written; integer ids of a DataFrame become text, so its series are ordered as text (`1`, `10`, `2`) ([#90](https://github.com/skforecast/skforecast-ai/pull/90)).

+ Fixed an issue with long-format data indexed by a `(series_id, date)` MultiIndex, where [<code>ForecastingAssistant.forecast()</code>][assistant], `backtest()` and `compare()` raised `ForecastExecutionError`, and `profile()` raised `KeyError` when the levels had no names. A MultiIndex that is not two levels named with text now raises `InvalidInputError` in every method, with a hint ([#91](https://github.com/skforecast/skforecast-ai/pull/91), [#94](https://github.com/skforecast/skforecast-ai/pull/94)).

+ Fixed an issue in [<code>ForecastingAssistant.profile()</code>][assistant] (and the `profile` command and MCP tool) where `target` as a list was accepted with `series_id_column`, which was ignored or gave a misleading error about repeated timestamps, or with a repeated column, profiled as two series. Both now raise `InvalidInputError` naming the argument ([#100](https://github.com/skforecast/skforecast-ai/pull/100)).

+ [<code>ForecastingAssistant.profile()</code>][assistant] gave no warning for numbers written as text in an exogenous column (`12%`, `-` for a missing value), used then as a categorical variable, nor for its missing values below a rate of 20 %. Both now add a warning naming the column (a `DataProfileWarning` notice in the MCP server) ([#95](https://github.com/skforecast/skforecast-ai/pull/95)).

*Plans and overrides*

+ [<code>ForecastingAssistant.plan()</code>][assistant], `refine_plan()` and `compare()` accepted arguments that were ignored or failed when the plan ran: an unknown key of an entry of `window_features` (`min_periods`), a value of `estimator_kwargs` that the estimator rejects (`alpha='abc'` for `Ridge`), `mean_squared_log_error` on a target at or below -1 and a repeated metric. They now raise before anything runs (`invalid_argument` in the MCP server) ([#117](https://github.com/skforecast/skforecast-ai/pull/117), [#121](https://github.com/skforecast/skforecast-ai/pull/121), [#125](https://github.com/skforecast/skforecast-ai/pull/125), [#137](https://github.com/skforecast/skforecast-ai/pull/137)).

+ Fixed an issue in [<code>ForecastingAssistant.plan()</code>][assistant] and `refine_plan()` where `ForecasterDirectMultiVariate` got the estimator chosen for the series pooled (`LGBMRegressor` from 250 observations), which on few dates per step predicted a constant. The rule now counts the dates the series share, and the explanation says so ([#102](https://github.com/skforecast/skforecast-ai/pull/102)).

+ Fixed an issue in [<code>ForecastingAssistant.plan()</code>][assistant] where the default metrics of a target that crosses zero (profits, temperatures) included MAPE, which reached values such as 3e13. MAPE is now left out when any series touches or crosses zero, and the explanation says why; asked for in `metric`, it comes with a warning ([#104](https://github.com/skforecast/skforecast-ai/pull/104), [#117](https://github.com/skforecast/skforecast-ai/pull/117)).

+ Fixed an issue in [<code>ForecastingAssistant.refine_plan()</code>][assistant] where switching to `ForecasterStats`, `ForecasterFoundation` or the baseline dropped the differentiation, calendar features and target transformer without a warning, as a new `estimator` did with the `estimator_kwargs` of the previous one. A `PlanEditsDiscardedWarning` (a notice in the MCP server) now names what is left out and who chose it ([#107](https://github.com/skforecast/skforecast-ai/pull/107), [#118](https://github.com/skforecast/skforecast-ai/pull/118)).

+ An estimator whose package is not installed (XGBoost, CatBoost) was only reported when the plan ran, and [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates` on several series ran `XGBRegressor`, which no extra installs, and failed. `plan()` now warns with `MissingBackendWarning` (a notice in the MCP server, whose `missing_dependency` error says how to install it), and `compare()` leaves that candidate out with the same warning ([#124](https://github.com/skforecast/skforecast-ai/pull/124)).

+ A plan with `use_exog=False` was not followed everywhere: [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates` on its strategy ran the candidates with the exogenous variables, so the winner needed their future values, and `describe()`, the context of `ask()` and the notices of the MCP server carried the warnings about the exogenous columns. Both leave them out now ([#118](https://github.com/skforecast/skforecast-ai/pull/118), [#130](https://github.com/skforecast/skforecast-ai/pull/130)).

*Forecasting*

+ The script of a forecast with future exogenous values read from a file (`exog_path` of the MCP server, `--exog` of the CLI) read `exog_future.csv` from its working directory as `to_csv()` writes it, so it failed outside the session. It now reads that file by its path with its separator, decimal mark, encoding and date format. See the [MCP server guide][mcp-guide] ([#99](https://github.com/skforecast/skforecast-ai/pull/99)).

+ [<code>ForecastingAssistant.forecast()</code>][assistant] of data without dates (a RangeIndex) with future exogenous values from a file failed, as the first column of the file was read as its dates. The rows of the file are now the steps of the horizon in order, and positions that do not follow the data raise a clear error ([#125](https://github.com/skforecast/skforecast-ai/pull/125)).

+ [<code>ForecastingAssistant.forecast()</code>][assistant] with `test_size` as a date with a time zone (`'2024-04-09T00:00:00Z'`) raised `TypeError` (an `internal_error` in the MCP server). It is now placed on the dates in their zone, or raises `InvalidInputError` when the data has none. On data in a zone with daylight saving time, the test set no longer starts an hour early after the change ([#121](https://github.com/skforecast/skforecast-ai/pull/121)).

+ [<code>ForecastingAssistant.forecast()</code>][assistant] with a `test_size` that leaves fewer observations to train on than the window of the forecaster, and `create_cv()` without `initial_train_size` for a plan whose `steps` are half the data or more, failed inside the script or with an error about an argument that was never passed. Both now raise `insufficient_data` before running, with the longest horizon that fits ([#121](https://github.com/skforecast/skforecast-ai/pull/121)).

+ [<code>ForecastingAssistant.forecast()</code>][assistant] of a TabICL or TabPFN-TS plan whose future exogenous values lacked some columns, or some series, still fed the model the history of those columns, although a warning said they were ignored: the predictions were wrong. Fixed by skforecast 0.27 ([skforecast#1479](https://github.com/skforecast/skforecast/pull/1479)).

*Backtesting and comparison*

+ Fixed an issue in [<code>ForecastingAssistant.backtest()</code>][assistant] with ForecasterRecursiveMultiSeries, or a `ForecasterFoundation` model on several series, where a series that no fold could forecast (too short for the window, starting late, ending before the folds, or without usable values before every fold) was left out of the predictions and of the average across series without a warning. It now raises `InvalidInputError` naming those series, and a candidate of `compare()` fails with it ([#103](https://github.com/skforecast/skforecast-ai/pull/103), [#105](https://github.com/skforecast/skforecast-ai/pull/105), [#123](https://github.com/skforecast/skforecast-ai/pull/123)).

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `forecast()` failed inside the script when missing values left a fold without training rows ("All samples have been removed due to NaNs") or, with an estimator that does not accept them, when a test fold read a missing exogenous value ("Input contains NaN"); with several series those predictions were left out of the metrics without a warning. They now raise `DataContentError` before running, naming the columns, series and dates ([#105](https://github.com/skforecast/skforecast-ai/pull/105), [#119](https://github.com/skforecast/skforecast-ai/pull/119)).

+ The advice on missing values was wrong in places: [<code>ForecastingAssistant.create_cv()</code>][assistant] and the MCP server promised that an estimator that accepts them let every fold of `backtest()` run, and `plan()` proposed `dropna_from_series` for missing exogenous values. They now say only what works, and `create_cv()` also warns with the differentiation and for exogenous values ([#105](https://github.com/skforecast/skforecast-ai/pull/105)).

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] gave no warning of prediction intervals estimated from too few residuals with ForecasterRecursiveMultiSeries or ForecasterDirectMultiVariate, as it does with a single series. It now counts the rows of each series in the first training window, also when a series starts later, and names the series with fewer than 100 ([#101](https://github.com/skforecast/skforecast-ai/pull/101), [#103](https://github.com/skforecast/skforecast-ai/pull/103)).

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] accepted `skip_folds` for a `ForecasterStats` plan, whose backtest then failed inside the script. It now raises `InvalidInputError` naming `skip_folds` (`invalid_argument` in the MCP server), and `compare()` without `candidates` leaves `ForecasterStats` out of a strategy with `skip_folds`, with a warning ([#118](https://github.com/skforecast/skforecast-ai/pull/118)).

+ [<code>ForecastingAssistant.compare()</code>][assistant] applied the threshold of a long training (50 estimator fits) to each candidate, so candidates cheap one by one ran 78 fits without a warning. It now applies it to all the candidates together, before any of them runs, and states the total and what each candidate adds ([#108](https://github.com/skforecast/skforecast-ai/pull/108), [#113](https://github.com/skforecast/skforecast-ai/pull/113)).

+ Fixed an issue in [<code>ForecastingAssistant.compare()</code>][assistant] with `candidates` and the `CVResult` of a refined plan, where that plan was not compared without saying so, and a candidate could take the name `'Strategy plan'`. The text of the strategy now names the candidate that runs that plan or, with a `UserWarning`, says it was not compared; `'Strategy plan'` is reserved ([#123](https://github.com/skforecast/skforecast-ai/pull/123), [#130](https://github.com/skforecast/skforecast-ai/pull/130)).

+ With several series, [<code>ForecastingAssistant.compare()</code>][assistant] could rank candidates with different lags in the wrong order by MASE, their default metric, because the scale of MASE and RMSSE depended on the lags. With skforecast 0.27 it is the one-step naive forecast over the observations known at each prediction, as `ask()` and the MCP server now describe it ([#143](https://github.com/skforecast/skforecast-ai/pull/143)).

+ `ForecasterStats` with an interval other than 95 % (`[0.1, 0.9]`, say) returned the 95 % interval in [<code>ForecastingAssistant.forecast()</code>][assistant], `backtest()` and `compare()`. Fixed by skforecast 0.27 ([skforecast#1416](https://github.com/skforecast/skforecast/pull/1416), [#112](https://github.com/skforecast/skforecast-ai/pull/112)).

*Generated scripts*

+ The script of data without dates passed in memory printed a pandas `UserWarning` ("Could not infer format") when run, as it read the positions saved by `to_csv()` with `parse_dates=True`. It now reads them as they are; the predictions are the same ([#125](https://github.com/skforecast/skforecast-ai/pull/125)).

*CLI*

+ On Windows, `--output` of the [CLI][cli] wrote the script in the encoding of the system, so a script with a column named outside ASCII (`año`) failed with a `SyntaxError`. Scripts, JSON outputs and the configuration file are now written in UTF-8 ([#148](https://github.com/skforecast/skforecast-ai/pull/148)).

*LLM layer*

+ [<code>ForecastingAssistant.refine_plan()</code>][assistant] and `create_cv()` with a `prompt` fell back to the deterministic result, with a warning, when the LLM was Claude Sonnet 5.5 or Opus 5.5 and pydantic-ai was older than 2.52, which forced a `tool_choice` those models reject. The `llm` extra now requires pydantic-ai 2.52 or later ([#129](https://github.com/skforecast/skforecast-ai/pull/129)).

*MCP server*

+ `cost.n_fits` of `compare` was the trainings of the shared strategy, not of the comparison; it is now the total, like `estimator_fits`. The `CostNotice` of `create_cv` offered `refit` also where it lowers nothing (ForecasterStats, foundation models, a strategy that trains once); it now names only the changes that lower the cost. See the [MCP server reference][mcp] ([#108](https://github.com/skforecast/skforecast-ai/pull/108)).

+ The `create_cv` tool accepted `fixed_train_size` with `refit` false or null, with a warning, while its description said it was an error. It now rejects it (`invalid_argument`); the Python API still warns, as skforecast accepts it. See the [MCP server reference][mcp] ([#118](https://github.com/skforecast/skforecast-ai/pull/118)).

+ The `FutureExogNotice` asked for the future values of categorical columns that `ForecasterStats` or a foundation model without categorical covariates does not read, which `forecast` then rejected in the file of a foundation model. It now names only the columns the model reads ([#118](https://github.com/skforecast/skforecast-ai/pull/118)).

+ The first `get_code` held every other call while a long run was going, and the requirements of the script of a strategy for a foundation model listed its backend, which that script does not load. A backend given with a version (`tabpfn-time-series>=1.3`) is now pinned to the installed version as the other packages are, keeping its extras (`tfc-t0[torch]==0.6.1`) ([#124](https://github.com/skforecast/skforecast-ai/pull/124), [#145](https://github.com/skforecast/skforecast-ai/pull/145)).


## 0.4.2 <small>Oct 12, 2026</small> { id="0.4.2" }

The main changes in this release are:

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates`, on the strategy of a refined plan, ranks that plan as the row `'Strategy plan'`, and its summary says how many configurations beat the baseline ([#71](https://github.com/skforecast/skforecast-ai/pull/71)).

!!! warning "Before upgrading"

    Some results change with this version, without any change in your code:

    + `compare()` without `candidates`, on a `CVResult` created for a plan that is none of the candidates of the profile, has one more row, `'Strategy plan'`, which runs that plan. Pass `candidates` to choose the rows.
    + `compare()`: the sentence of `explanation` about the baseline counts the configurations that beat it instead of those that do not, so code that parses that text must be updated.


**Added**

+ New field `strategy_plan_name` of [`ComparisonResult`][results]: the row of the comparison that runs the plan the strategy of `create_cv()` was created for, or None ([#71](https://github.com/skforecast/skforecast-ai/pull/71)).


**Changed**

+ The first start of the MCP server fits in the 30 seconds Claude Code waits: the server connects before loading pandas, scikit-learn and skforecast, which it loads in the background (7 seconds instead of 39 on macOS with an empty `uvx` cache; the first tool waits for that loading, about 30 seconds the first time). `import skforecast_ai` no longer loads them either. See [MCP server for coding agents][mcp-guide] ([#72](https://github.com/skforecast/skforecast-ai/pull/72)).

+ The MCP server is listed in the MCP gallery of VS Code, and its install button opens that entry, with logo and README, and installs the latest version pinned in `args`. Where the gallery is turned off, it installs the server as before. See [MCP server for coding agents][mcp-guide] ([#87](https://github.com/skforecast/skforecast-ai/pull/87), [#88](https://github.com/skforecast/skforecast-ai/pull/88)).

+ Dependencies: statsmodels 0.15 is allowed (`statsmodels>=0.13.2,<0.16`, as in skforecast), the minimum pandas is 2.2, the one skforecast 0.26 already required, and numpy, scikit-learn and scipy are declared as direct dependencies, with the minimum versions of skforecast.


**Fixed**

+ CSV files separated by `;` or tabulators, with `,` as decimal mark (what a spreadsheet exports in most of Europe), failed with a target column not found. The Python API, the CLI and the MCP server now detect the separator and the decimal mark (or take them as `sep` and `decimal` of [<code>ForecastingAssistant.profile()</code>][assistant]), the generated script reads the file with them, and the MCP server also accepts `.tsv` and `.csv.gz` files. See the [CLI guide][cli-guide] ([#74](https://github.com/skforecast/skforecast-ai/pull/74)).

+ [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates`, on the strategy of a plan refined with another estimator, lags or window features, did not run that plan. It now runs as the row `'Strategy plan'`, and the summary names that row and counts the configurations that beat the baseline, not those that do not ([#71](https://github.com/skforecast/skforecast-ai/pull/71)).

+ [<code>ForecastingAssistant.compare()</code>][assistant]: when the two best configurations have the same value of the ranking metric, the summary says they are tied instead of "0.0% ahead" ([#71](https://github.com/skforecast/skforecast-ai/pull/71)).

+ The `cost` of `create_cv` in the MCP server, for a `compare` without `candidates`, counted forecasters that `compare` does not run (the multivariate one with several series) and only one of the estimators it compares when a single forecaster is left. It now counts the candidates that `compare` runs, the plan of the strategy included. See [MCP server for coding agents][mcp-guide] ([#71](https://github.com/skforecast/skforecast-ai/pull/71)).

+ `pip install "skforecast-ai[llm]"` did not install the Groq client, so a `groq:` model failed with an `ImportError` unless the `groq` extra was installed too. The `llm` extra now includes it, as the installation guide says.


## 0.4.1 <small>Oct 9, 2026</small> { id="0.4.1" }

The main changes in this release are:

+ <span class="badge text-bg-enhancement">Enhancement</span> New option `--allow-project-dir` of `skforecast-ai mcp`, which the plugin of Claude Code now uses: the server reads the project of the session from the environment and does not start in the home directory. See [MCP server for coding agents][mcp-guide].


**Added**

+ New option `--allow-project-dir` of `skforecast-ai mcp`, in place of `--allow-dir`: the allowed directory is the project of the session, read from the environment variable `CLAUDE_PROJECT_DIR` that Claude Code sets. The server stops if it is not set, or if it is the home directory or the root of a disk. See [MCP server for coding agents][mcp-guide] ([#61](https://github.com/skforecast/skforecast-ai/pull/61)).


**Changed**

+ The plugin of Claude Code starts the server with `uvx skforecast-ai-mcp==<version> --allow-project-dir`. It reads the same project as before, but no longer starts when Claude Code is opened in the home directory or in the root of a disk: open it in the folder of the project ([#61](https://github.com/skforecast/skforecast-ai/pull/61)).


**Fixed**


## 0.4.0 <small>Oct 9, 2026</small> { id="0.4.0" }

The main changes in this release are:

+ <span class="badge text-bg-feature">Feature</span> New MCP server, so coding agents (Claude Code, Cursor and other MCP clients) can run the deterministic workflow as tools: profile a CSV file, plan, backtest, compare and forecast, each result with the script that produced it. It installs as a Claude Code plugin or with the new `mcp` extra. See [MCP server for coding agents][mcp-guide] ([#35](https://github.com/skforecast/skforecast-ai/pull/35), [#36](https://github.com/skforecast/skforecast-ai/pull/36))

+ <span class="badge text-bg-feature">Feature</span> New keyword-only arguments in [<code>ForecastingAssistant.plan()</code>][assistant] and the methods that build a plan choose a decision instead of the rules (`metric`, `use_exog`, `differentiation`, `calendar_features`, `target_transformer`, `dropna_from_series`), and `exog_columns` in `profile()` chooses the exogenous columns. The CLI takes the same options. ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.compare()</code>][assistant] adds a seasonal naive baseline (`ForecasterEquivalentDate`) to the leaderboard and says whether the best configuration beats it. `'ForecasterEquivalentDate'` can also be chosen as `forecaster`. ([#27](https://github.com/skforecast/skforecast-ai/pull/27))

+ <span class="badge text-bg-feature">Feature</span> `ForecasterFoundation` forecasts several series and follows what skforecast declares for the chosen model (context length, exogenous variables, quantiles) instead of assuming Chronos-2. The new `foundation` extra installs the backend of Chronos-2. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

+ <span class="badge text-bg-feature">Feature</span> Every error derives from the new `SkforecastAIError`, with a stable `code`, the argument at fault in `field` and, for some, a remedy in `hint`, so a program can react to it without parsing the message. See [Exceptions and warnings][exceptions] ([#32](https://github.com/skforecast/skforecast-ai/pull/32))

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.create_cv()</code>][assistant] trains the forecaster once by default (`refit=False`) instead of refitting it in every fold, so the metrics of `backtest()` and `compare()` with the default strategy change. Pass `refit=True` to keep the previous behavior. ([#33](https://github.com/skforecast/skforecast-ai/pull/33))

+ <span class="badge text-bg-api-change">API Change</span> Arguments and plans that were ignored, or that failed inside the generated script, now raise before anything runs: invalid arguments of `plan()`, a `ForecastPlan` edited by hand or loaded from JSON that the scripts do not support, and a plan or a profile that does not match the data. ([#31](https://github.com/skforecast/skforecast-ai/pull/31), [#33](https://github.com/skforecast/skforecast-ai/pull/33), [#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ <span class="badge text-bg-api-change">API Change</span> skforecast-ai now requires `skforecast>=0.26.0`, and `lightgbm` is a dependency.

+ <span class="badge text-bg-danger">Fix</span> `forecast()` and `backtest()` check the data before running (dates, missing values, future exogenous variables) and raise `InvalidInputError` naming the rows, where they failed inside the script or returned missing or shifted predictions without an error. ([#32](https://github.com/skforecast/skforecast-ai/pull/32), [#37](https://github.com/skforecast/skforecast-ai/pull/37), [#43](https://github.com/skforecast/skforecast-ai/pull/43), [#47](https://github.com/skforecast/skforecast-ai/pull/47))

+ <span class="badge text-bg-danger">Fix</span> A crafted value in a plan or a profile loaded from JSON, or in a column name of a CSV, could inject code into the generated script that `forecast()` and `backtest()` execute. No value can run as code any longer. ([#31](https://github.com/skforecast/skforecast-ai/pull/31))

!!! warning "Before upgrading"

    Some results change with this version, without any change in your code:

    + `create_cv()`, `backtest()` and `compare()`: the default strategy trains the forecaster once instead of refitting it in every fold, so the metrics change. Pass `refit=True` to keep the previous behavior.
    + `compare()`: the leaderboard has one more row, the baseline (`baseline=False` leaves it out), and with several series it compares `ForecasterRecursiveMultiSeries` against `ForecasterFoundation` by default (pass `candidates` to compare the estimators as before).
    + `ForecasterStats` (Auto-ARIMA): predictions and metrics change for quarterly data and for multiplied frequencies such as `'2MS'` or `'3h'`, which now get a seasonal period.
    + `backtest()` and `compare()` with an `interval` on several series: the bounds change, because they are now estimated by bootstrapping, as in `forecast()`.
    + `forecast()` with a `ForecasterFoundation` plan and an `interval` returns the `pred`, `lower_bound` and `upper_bound` columns instead of one `q_*` column per quantile.
    + `ForecasterDirectMultiVariate` plans that do not use the exogenous columns: predictions change, because those columns are no longer fitted as series.
    + `profile()`: rows that are not in date order and day-first text dates are read as the generated script reads them, which can change the lags and the predictions.

    And some code needs to be updated: arguments that were ignored now raise, the `estimator` of a `ForecasterFoundation` plan is the Hugging Face model ID, `forecast()` in evaluation mode needs a test set of exactly `steps` observations, the `result` keyword of `ask()` is removed and the minimum version of skforecast is 0.26.0. See **Changed**.


**Added**

*Plans and overrides*

+ New keyword-only arguments `metric`, `use_exog`, `differentiation`, `calendar_features`, `target_transformer` and `dropna_from_series` in [<code>ForecastingAssistant.plan()</code>][assistant], `refine_plan()`, `forecast()`, `backtest()` and their `*_code()` methods choose a decision instead of the rules; all but `metric` are also keys of the candidates of `compare()`. A value the data or the forecaster cannot apply raises `ValueError`. `backtest()` and `backtest_code()` also take `lags` and `window_features`. ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ New keyword-only `exog_columns` argument in [<code>ForecastingAssistant.profile()</code>][assistant] chooses the exogenous columns (an empty list for none) instead of using every column that is not the target, the date or the series id. The others are listed in the new `DataProfile.unused_columns`, and neither the plan nor the script uses them. ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ `ForecastPlan.overridden_fields` names the decisions you made instead of the rules, and `ForecastPlan.warnings` holds the text of the warnings that [<code>ForecastingAssistant.plan()</code>][assistant] emits, so both travel with the plan, its JSON and the results built from it. `refine_plan()` warns with the new `PlanEditsDiscardedWarning` when it does not keep values edited by hand in the plan. ([#34](https://github.com/skforecast/skforecast-ai/pull/34), [#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ `'ForecasterEquivalentDate'` can be chosen as `forecaster` in [<code>ForecastingAssistant.plan()</code>][assistant], every method that builds a plan and the CLI `--forecaster`. Its plan has the task type `'baseline'`, an `offset` chosen as for the baseline of `compare()`, no estimator or features, and conformal prediction intervals. ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#37](https://github.com/skforecast/skforecast-ai/pull/37))

*Backtesting and comparison*

+ [<code>ForecastingAssistant.compare()</code>][assistant] adds a baseline to the leaderboard: a seasonal naive `ForecasterEquivalentDate` that repeats the value observed one seasonal period earlier, or the last observed value when the data has no usable seasonality. Its row is identified by `ComparisonResult.baseline_name`, and the explanation says whether the best configuration beats it. It is not added in some cases, such as multi-series data or a target with missing values. Pass `baseline=False` (`--no-baseline` in the CLI) to keep the previous output. ([#27](https://github.com/skforecast/skforecast-ai/pull/27))

+ The cross-validation explanation of [<code>ForecastingAssistant.create_cv()</code>][assistant], `backtest()` and `compare()` states the cost of the backtest: how many times the forecaster is trained (`cv_config['n_fits']`) or, for `ForecasterFoundation`, how many inference windows it runs (`cv_config['inference_windows']`). `backtest()` and `compare()` warn with skforecast's `LongTrainingWarning` above 50 estimator fits or 2000 windows, and `compare()` without `candidates` leaves out the alternatives above 500 fits; pass them in `candidates` to run them anyway. ([#33](https://github.com/skforecast/skforecast-ai/pull/33), [#43](https://github.com/skforecast/skforecast-ai/pull/43))

+ The result of [<code>ForecastingAssistant.create_cv()</code>][assistant] says where each value of the strategy comes from: `overridden_fields`, `fields_without_effect`, `llm_configured` and `defaults_explanation`. `backtest()` and `compare()` carry the same under `cv_` names when they receive that result. ([#45](https://github.com/skforecast/skforecast-ai/pull/45))

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] warns when a plan with prediction intervals estimated from residuals gets a strategy whose first training window leaves fewer than 100 rows to train on, which makes the intervals too narrow. Its error for a strategy with fewer than 2 folds carries a `hint` with the ways out. ([#47](https://github.com/skforecast/skforecast-ai/pull/47))

+ [<code>ForecastingAssistant.compare()</code>][assistant] accepts a `progress_callback`, called with a `CompareProgress` when each candidate starts and ends, to report progress outside a notebook. An exception it raises stops the comparison before the next candidate, so it can also cancel a long comparison. ([#34](https://github.com/skforecast/skforecast-ai/pull/34))

*Foundation models*

+ `ForecasterFoundation` forecasts several series, in wide and long format. `backtest()` reports the metrics per series and aggregated, [<code>ForecastingAssistant.compare()</code>][assistant] ranks it together with `ForecasterRecursiveMultiSeries` on the average across series, and Chronos-2 can share information across series with `estimator_kwargs={'cross_learning': True}`. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

+ New `foundation` extra (`pip install "skforecast-ai[foundation]"`) with the backend of Chronos-2, the default foundation model. When it is not installed, [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates` leaves `ForecasterFoundation` out with the new `MissingBackendWarning` instead of running a candidate that fails. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

+ `ForecasterFoundation` plans follow what skforecast declares for the chosen model instead of assuming Chronos-2: its default `context_length`, whether it accepts exogenous variables (and categorical ones) and the quantiles it predicts. An `interval` the model cannot predict raises `ValueError` when the plan is built, and the explanation says how much history the model reads and when its weights have a restrictive license, are gated or need an account with their provider. ([#29](https://github.com/skforecast/skforecast-ai/pull/29), [#41](https://github.com/skforecast/skforecast-ai/pull/41))

*Results and explanations*

+ New `describe()` method on every result that `ask()` accepts, `ForecastingProfile` included. It returns, without an LLM, a plain-text description of the result, with the predictions summarized instead of listed and a length that does not grow with the number of series. See [Results][results] ([#33](https://github.com/skforecast/skforecast-ai/pull/33), [#34](https://github.com/skforecast/skforecast-ai/pull/34))

+ The explanation of a `ForecasterDirectMultiVariate` plan names the series it predicts, the first one of `target`. ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

*Errors and warnings*

+ Every error of skforecast-ai derives from the new `SkforecastAIError`, with a stable `code`, the argument at fault in `field` and, for some, a remedy in `hint`, so a program can react to it without parsing the message. Invalid inputs raise `InvalidInputError`, `InvalidInputTypeError`, `DataNotFoundError` or `DataContentError`, which are still a `ValueError`, a `TypeError` or a `FileNotFoundError` with the same messages. See [Exceptions and warnings][exceptions] ([#32](https://github.com/skforecast/skforecast-ai/pull/32), [#37](https://github.com/skforecast/skforecast-ai/pull/37), [#47](https://github.com/skforecast/skforecast-ai/pull/47))

*LLM layer*

+ Better answers from [<code>ForecastingAssistant.ask()</code>][assistant]. The skills and `llms-base.txt` are synced from skforecast 0.26.x, and the skills are chosen by the plan being asked about (statistical models, baselines, foundation models). What the LLM receives lists the decisions you made instead of the rules and the warnings of the plan, so the answers no longer present a chosen value as a recommendation, and it points to `backtest()` and `compare()` to measure accuracy or choose between models. ([#28](https://github.com/skforecast/skforecast-ai/pull/28), [#41](https://github.com/skforecast/skforecast-ai/pull/41), [#46](https://github.com/skforecast/skforecast-ai/pull/46))

*MCP server*

+ New MCP server (`skforecast-ai mcp`, extra `mcp`), so coding agents can profile a CSV file, plan, backtest, compare and forecast as tools, each result with the script that produced it. In Claude Code it installs as a plugin. It never returns rows of your data, only reads CSV files inside `--allow-dir` and, unless `--allow-model` names another, only runs the foundation models whose license does not restrict commercial use. See [MCP server for coding agents][mcp-guide] and the [reference][mcp] ([#35](https://github.com/skforecast/skforecast-ai/pull/35), [#36](https://github.com/skforecast/skforecast-ai/pull/36))

*CLI*

+ The commands `plan`, `refine-plan`, `forecast`, `backtest`, `forecast-code` and `backtest-code` take the new overrides (`--metric`, `--use-exog`, `--differentiation`, `--calendar-features`, `--target-transformer`, `--dropna-from-series`), with `auto` to go back to the rule when refining a saved plan, and `profile` and `plan` take `--exog-columns`. `forecast` and `backtest` also take `--lags` and `--window-features`. See the [CLI guide][cli-guide] ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ `python -m skforecast_ai` runs the CLI, like the `skforecast-ai` command. ([#36](https://github.com/skforecast/skforecast-ai/pull/36))


**Changed**

*Plans and overrides*

+ [<code>ForecastingAssistant.plan()</code>][assistant] and every method that builds a plan raise `ValueError` before rendering the script: an unsupported estimator, an `estimator_kwargs` name the estimator does not accept, an `interval` that is not `[lower, upper]` quantiles, a `steps` that is not an integer of at least 1, and dates without an inferable frequency. So do `lags` or `window_features` passed for `ForecasterStats`, `ForecasterFoundation` or `ForecasterEquivalentDate`, which do not use them (the first two ignored them silently). ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#31](https://github.com/skforecast/skforecast-ai/pull/31))

+ A `ForecastPlan` built by hand or loaded from JSON raises `ValidationError` for what the generated scripts do not support: a `forecaster` that is not supported or does not match `task_type`, a forecaster argument or a blocking preprocessing step that `plan()` does not generate, or an `interval` without an `interval_method`. `forecast()`, `backtest()`, their `*_code()` methods and `ask()` validate a received plan, and a `DataProfile` whose `frequency` is not a pandas alias raises too. Plans saved with 0.3.1 load unchanged. ([#31](https://github.com/skforecast/skforecast-ai/pull/31), [#33](https://github.com/skforecast/skforecast-ai/pull/33))

+ A `plan` passed to [<code>ForecastingAssistant.forecast()</code>][assistant], `backtest()` or their `*_code()` methods, and a `profile` passed with `data` to them or to `compare()`, are checked against the data: another frequency or shape, or exogenous variables the data does not have, raise `ValueError` instead of running with lags and features that do not fit. Data with new rows or series run with a refreshed profile, noted in `DataProfile.warnings`; call `profile()` and `plan()` again for data of another structure. ([#37](https://github.com/skforecast/skforecast-ai/pull/37), [#41](https://github.com/skforecast/skforecast-ai/pull/41))

*Forecasting*

+ [<code>ForecastingAssistant.forecast()</code>][assistant] and `forecast_code()` in evaluation mode raise `ValueError` unless the test set holds exactly `steps` observations. A longer test set was scored on its first `steps` rows without saying so, and a shorter one failed inside the script. Use `backtest()` to evaluate over a longer period.

+ [<code>ForecastingAssistant.forecast()</code>][assistant] without `test_size`, given a plan that carries the `end_train` of an evaluation, raises `ValueError` instead of evaluating the same dates again: pass `test_size`, or `plan.model_copy(update={'end_train': None})` to forecast the future. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*Backtesting and comparison*

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] trains the forecaster once by default (`refit=False`, the skforecast default) instead of refitting it in every fold, which could take an hour instead of seconds on two years of hourly data. The metrics of `backtest()` and `compare()` with the default strategy change; pass `refit=True` (`--refit` in the CLI) to keep the previous behavior. `ForecasterStats`, which skforecast refits in every fold anyway, now trains on a window of fixed size by default, so its metrics change too. ([#33](https://github.com/skforecast/skforecast-ai/pull/33))

+ With several series, [<code>ForecastingAssistant.compare()</code>][assistant] without `candidates` compares `ForecasterRecursiveMultiSeries` against `ForecasterFoundation` (Chronos-2), as it does on a single series, instead of the estimators of `ForecasterRecursiveMultiSeries`. Pass `candidates` to compare the estimators as before. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `backtest_code()` given the `CVResult` of `create_cv()` without a `plan` or model arguments run the plan of that `CVResult` instead of a new default one. A `CVResult` created for data of another structure raises `ValueError`. Pass `cv=cv_result.cv` to backtest a new default plan as before. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] raises `ValueError` when `skip_folds` names folds that do not exist, which were ignored. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*Foundation models*

+ The `estimator` of a `ForecasterFoundation` plan is the Hugging Face model ID (default `'autogluon/chronos-2-small'`) instead of the `'Chronos-2'` label, for example `estimator='google/timesfm-3.0-pytorch'`. An ID that no skforecast adapter serves, `'Chronos-2'` included, raises `ValueError`. ([#29](https://github.com/skforecast/skforecast-ai/pull/29), [#31](https://github.com/skforecast/skforecast-ai/pull/31))

+ [<code>ForecastingAssistant.forecast()</code>][assistant] with a `ForecasterFoundation` plan and an `interval` returns the `pred`, `lower_bound` and `upper_bound` columns of the other forecasters instead of one `q_*` column per quantile. `backtest()` keeps the quantile columns. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

*Statistical models*

+ Auto-ARIMA (`ForecasterStats`) now gets a seasonal period for more frequencies: the anchored ones pandas infers for quarterly data (`'QS-OCT'`, `'QE-DEC'`: 4) and the multiplied ones whose cycle is a whole number of steps from 2 to 12 (`'2MS'`: 6, `'3h'`: 8). Its predictions, its metrics and the winner of [<code>ForecastingAssistant.compare()</code>][assistant] can change on such data. For a longer cycle, ask for it with `estimator_kwargs={'m': 26}` in `plan()`. ([#37](https://github.com/skforecast/skforecast-ai/pull/37), [#43](https://github.com/skforecast/skforecast-ai/pull/43))

*Data and profiles*

+ A `date_column` that does not hold dates raises `ValueError` instead of being used as an exogenous variable, and so does a `series_id_column` that is also the target or the date column in [<code>ForecastingAssistant.profile()</code>][assistant]. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*LLM layer*

+ The `result` keyword of [<code>ForecastingAssistant.ask()</code>][assistant], deprecated in 0.3.0, is removed and raises `TypeError`: pass the object to explain as `context` (`ask(prompt, context=result)`). ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*CLI*

+ The commands that take `--from-plan` exit with code 1 when `--steps` differs from the steps of the plan, which was ignored: omit it, or change the horizon with `refine-plan --steps`. `--format` exits with code 2 for a value the command does not accept, which printed the default output. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ Clearer `--help` texts: `--interval` takes quantiles, what `--base-url` means for each provider, the fields a `--candidates` config accepts, and the help of `ask --send-data-to-llm` no longer describes it as permission to send raw data, which the CLI never sends. ([#28](https://github.com/skforecast/skforecast-ai/pull/28))

*Performance*

+ Faster on large long-format data, with the same results: [<code>ForecastingAssistant.profile()</code>][assistant] takes about 15 % less on 913,000 rows of 500 series, and the methods that receive data with a saved profile profile the same data once per assistant instead of on every call (`backtest_code()` from 1.7 s to 0.15 s). ([#42](https://github.com/skforecast/skforecast-ai/pull/42))

*Dependencies*

+ skforecast-ai now requires `skforecast>=0.26.0`, and `lightgbm` is a dependency: `LGBMRegressor` is the recommended estimator from 250 observations, so a clean install failed on the default plan with an `ImportError` inside the script.

*Documentation*

+ New documentation home page, and new animations in the [Agentic forecasting][agentic-guide] user guide: what reaches the LLM and how its suggestions are validated, how `create_cv()` and `backtest()` [validate the way you deploy][agentic-guide-backtesting], and how `compare()` [picks the model by measured performance][agentic-guide-compare]. ([#28](https://github.com/skforecast/skforecast-ai/pull/28), [#36](https://github.com/skforecast/skforecast-ai/pull/36))

+ The Quick start section is reorganized into [Installation](../quick-start/how-to-install.md), [Your first forecast](../quick-start/first-forecast.ipynb), now a notebook with its outputs, and the new [Ask the assistant](../quick-start/ask-the-assistant.md). [Using the CLI][cli-guide] is rewritten as a shorter guide organized by task, and the [API reference][assistant] opens with a table of the methods of `ForecastingAssistant`. ([#28](https://github.com/skforecast/skforecast-ai/pull/28))


**Fixed**

*Data and profiles*

+ [<code>ForecastingAssistant.profile()</code>][assistant] reads rows that are not in date order sorted, as the generated script does, and says so in `DataProfile.warnings`: descending dates gave a script that failed, and shuffled rows gave other lags and predictions without any warning. A timestamp with several rows of different values raises `ValueError` suggesting the column to pass as `series_id_column`, instead of silently keeping the first one. ([#32](https://github.com/skforecast/skforecast-ai/pull/32), [#47](https://github.com/skforecast/skforecast-ai/pull/47))

+ Text dates, in a CSV or in a `date_column`, are read as the generated script reads them, so for day-first dates such as `13/01/2012` the profile, the lags and `forecast()` now match the script. Dates written in more than one format, and a date column with empty cells or mixed UTC offsets, raise `InvalidInputError` naming the column, where the script failed or the dates silently became an exogenous variable. ([#32](https://github.com/skforecast/skforecast-ai/pull/32))

+ [<code>ForecastingAssistant.profile()</code>][assistant] infers the frequency despite missing timestamps, which left it unknown and made every forecaster fail with "`y` has a pandas DatetimeIndex without a frequency". For long-format data it reads the frequency and the missing timestamps of every series, not only of the first one: series of different frequencies raise `InvalidInputError`, where the generated script resampled them without an error. ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#32](https://github.com/skforecast/skforecast-ai/pull/32))

+ A profile, a plan or a result saved with `pickle` by an earlier version loads with the fields added since, where reading one of them raised `AttributeError`. ([#45](https://github.com/skforecast/skforecast-ai/pull/45))

*Plans and overrides*

+ [<code>ForecastingAssistant.plan()</code>][assistant] and every method that builds a plan raise `InvalidInputError` for plans whose generated script always failed: `ForecasterDirectMultiVariate` on long-format data with several series, a multi-series forecaster on a single series, and an exogenous column named like a lag or a window feature (such as `lag_1`). ([#32](https://github.com/skforecast/skforecast-ai/pull/32))

+ [<code>ForecastingAssistant.plan()</code>][assistant] leaves out the calendar features whose columns already exist among the exogenous variables (for example `month` or `hour`), which made `forecast()` and `backtest()` fail with "Duplicated feature names detected". The data column is used instead, and the plan explanation names the skipped features.

+ [<code>ForecastingAssistant.refine_plan()</code>][assistant] no longer carries over values that do not apply to the refined plan: switching forecaster family re-derives the estimator, lags and window features (an ML plan refined with `forecaster="ForecasterStats"` kept `Ridge`), and a new `estimator` drops the previous `estimator_kwargs`. With an LLM, a suggestion of lags or window features that a check of the plan rejects is discarded with a `UserWarning`. ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ Plans with missing values drop rows only when the estimator cannot handle them. The missing timestamps restored by `asfreq()` now count as missing values, so a `Ridge` plan drops those rows instead of failing with "Input X contains NaN", and `RandomForestRegressor` is treated as NaN-tolerant, as it is since scikit-learn 1.4. ([#27](https://github.com/skforecast/skforecast-ai/pull/27))

+ `estimator_kwargs` with numpy values (for example taken from `np.logspace`) made `forecast()`, `backtest()` and `compare()` fail with `NameError: name 'np' is not defined`, and the plan could not be saved as JSON. They are now stored as the Python values they hold.

+ The script of a `ForecasterDirectMultiVariate` plan that does not use the exogenous columns fitted them as series too. It now fits only the target series, so its predictions change. ([#41](https://github.com/skforecast/skforecast-ai/pull/41))

+ Infinite values of the target, an `estimator_kwargs` name that the ARIMA model of `ForecasterStats` does not accept, a foundation model whose backend package is not installed and a `context_length` that is not a positive integer raise before the generated script runs, where it failed inside it. [<code>ForecastingAssistant.profile()</code>][assistant] of a target that is almost all infinite no longer raises a `ValueError` that did not say why. ([#37](https://github.com/skforecast/skforecast-ai/pull/37), [#41](https://github.com/skforecast/skforecast-ai/pull/41))

*Forecasting*

+ [<code>ForecastingAssistant.forecast()</code>][assistant] checks the future `exog` and the end of the target before running: missing or misdated rows, final rows without a target value and missing values that the predictions read raise `InvalidInputError`, where they gave missing, shifted or wrong predictions without an error. What LightGBM and the other tolerant estimators can read gives a warning instead. A plan with `use_exog=False` no longer requires a future `exog`. ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#32](https://github.com/skforecast/skforecast-ai/pull/32))

+ In evaluation mode (`test_size`), [<code>ForecastingAssistant.forecast()</code>][assistant] checks the training partition as in prediction mode, where a missing value read by the lags, or a series without data at the split, failed inside the script or scored shifted predictions. For data recorded within the day, a training set that ended at midnight no longer includes that whole day, and with long-format series that start on different dates the split no longer falls after the data. ([#37](https://github.com/skforecast/skforecast-ai/pull/37), [#41](https://github.com/skforecast/skforecast-ai/pull/41), [#43](https://github.com/skforecast/skforecast-ai/pull/43))

+ [<code>ForecastingAssistant.forecast()</code>][assistant] in evaluation mode computes the same eight regression metrics as backtesting; it left out, without saying so, any other than MAE, MSE, MASE and MAPE. `compare()` raises `ValueError` before running any candidate for a metric it cannot rank, a metric listed twice or an invalid `interval`, instead of failing every candidate. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*Backtesting and comparison*

+ [<code>ForecastingAssistant.backtest()</code>][assistant] raises `InvalidInputError` before running where the script failed inside skforecast: a missing target value that a lag or a test fold reads ("Input contains NaN"), a series with fewer values than its lags read, a first training window shorter than the forecaster needs, or a direct forecaster backtested with a `gap`. `create_cv()` warns when it builds such a strategy, and each candidate of `compare()` reports the same message. ([#27](https://github.com/skforecast/skforecast-ai/pull/27), [#37](https://github.com/skforecast/skforecast-ai/pull/37), [#41](https://github.com/skforecast/skforecast-ai/pull/41), [#43](https://github.com/skforecast/skforecast-ai/pull/43), [#47](https://github.com/skforecast/skforecast-ai/pull/47))

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `backtest_code()` failed with "Cannot compare tz-naive and tz-aware timestamps" when the dates of the data have a time zone and `initial_train_size` is a date without one (the default of `create_cv()`), and raised `TypeError` for a `TimeSeriesFold` whose `initial_train_size` is a pandas Timestamp. The date is now read in the time zone of the data, kept in the new `DataProfile.time_zone`.

+ [<code>ForecastingAssistant.backtest()</code>][assistant] and `compare()` with an `interval` on several series computed conformal prediction intervals for `ForecasterRecursiveMultiSeries` and `ForecasterDirectMultiVariate`, while the plan and `forecast()` use bootstrapping. They now use bootstrapping too, so the bounds of these backtests change; the point predictions and the metrics do not. ([#33](https://github.com/skforecast/skforecast-ai/pull/33))

+ With `refit=False` or an integer `refit`, the backtesting script, `cv_config` and explanation of a `ForecasterStats` plan said that it was trained once (or every n folds) on a growing window, while skforecast refits ARIMA models in every fold. They now state what runs, and [<code>ForecastingAssistant.create_cv()</code>][assistant] warns with skforecast's `IgnoredArgumentWarning` when a `refit` or `fixed_train_size` passed for it does not run; the metrics do not change. ([#33](https://github.com/skforecast/skforecast-ai/pull/33))

+ [<code>ForecastingAssistant.create_cv()</code>][assistant] with a `prompt` could return a strategy whose first training window was too short for the forecaster of the plan, which failed in `backtest()`. A suggestion below the minimum the plan needs is now retried, falling back to the deterministic defaults after three attempts. ([#45](https://github.com/skforecast/skforecast-ai/pull/45))

*Generated scripts*

+ A crafted value could inject code into the generated script, which `forecast()` and `backtest()` execute: a field of a plan or of a profile loaded from JSON, a foundation model ID or a column name of a CSV. A name that must come from a fixed set raises `ValueError` when the script is rendered, and any other value is written as a quoted literal. A column name with a quote no longer gives a script that fails with `SyntaxError`. ([#31](https://github.com/skforecast/skforecast-ai/pull/31))

+ [<code>ForecastingAssistant.forecast()</code>][assistant], `backtest()` and `compare()` given a CSV path returned a script that loaded `'data.csv'` instead of that file. The script now loads the CSV path or URL passed, also in `forecast_code()`, `backtest_code()` and the CLI. ([#34](https://github.com/skforecast/skforecast-ai/pull/34))

+ The generated script, run as a file, did not read the data as `forecast()` does in two cases: data without dates, where it failed, and long-format data with exogenous variables, where the dates of `exog_future.csv` were read as text and it gave other predictions. It now reads them the same way. ([#34](https://github.com/skforecast/skforecast-ai/pull/34))

*Errors and warnings*

+ Invalid inputs that raised an error of pandas, skforecast or Python (`KeyError`, `AttributeError`, "could not convert string to float", a `ParserError`) now raise `InvalidInputError`, still a `ValueError`, naming the argument at fault: a `series_id_column` that does not exist, a target with text values, a CSV file that cannot be read... See [Exceptions and warnings][exceptions] ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ A generated script that does not compile raises `ForecastExecutionError` in `forecast()` and `backtest()`, like a script that fails while it runs, instead of a bare `SyntaxError`. `ForecastExecutionError` has two new attributes, `failed_line` and `failed_statement`: the line of `generated_code` where the error was raised and the statement that holds it. ([#31](https://github.com/skforecast/skforecast-ai/pull/31))

+ [<code>ForecastingAssistant.forecast()</code>][assistant] did not show the warnings that skforecast emits while the generated script runs, such as `MissingValuesWarning` when the estimator is trained with missing values. They are now shown once it ends, and your warning filters still decide which ones. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*LLM layer*

+ Without the API key of the provider, [<code>ForecastingAssistant.ask()</code>][assistant], `refine_plan(prompt=...)` and `create_cv(prompt=...)` raised a `UserError` of pydantic-ai. `ask()` now raises `LLMCallError`, and the other two return the deterministic result with a `UserWarning`, as when the call fails. ([#46](https://github.com/skforecast/skforecast-ai/pull/46))

+ [<code>ForecastingAssistant.ask()</code>][assistant] about the result of `backtest_code()` was told that the script trains on all the data and forecasts the future, without metrics. It now receives it as a backtest, with its cross-validation strategy and number of folds, like the result of `backtest()`. ([#34](https://github.com/skforecast/skforecast-ai/pull/34))

+ Two explanations were wrong, and `ask()` repeated them. The explanation of [<code>ForecastingAssistant.compare()</code>][assistant] said that multi-series candidates were ranked by the metric "pooled across series", when it is averaged across series, and the plan explanation said "NaN rows kept (NaN-tolerant estimator)" even when no value was missing. ([#29](https://github.com/skforecast/skforecast-ai/pull/29))

+ A profile or a plan loaded from JSON, or a column name of the data, could add or close sections of what [<code>ForecastingAssistant.ask()</code>][assistant] sends to the LLM through a line break or a tag. Those texts are now escaped. ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

*CLI*

+ Errors and warnings go to standard error instead of standard output, where they broke the JSON of `--format json` for a program reading it. With `--format json` an error is a JSON object `{"error": {"code", "message", "field", "hint"}}`, and an error that has a remedy prints it as `Tip: ...` after the message. See [Using the CLI][cli-guide] ([#37](https://github.com/skforecast/skforecast-ai/pull/37))

+ `skforecast-ai config set` no longer accepts `output.format`. No command read it, so the setting had no effect. `config show` lists it, and any other unknown key found in the file, as ignored. ([#28](https://github.com/skforecast/skforecast-ai/pull/28))


## 0.3.1 <small>Sep 11, 2026</small> { id="0.3.1" }


**Added**

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.check_llm()</code>][assistant] and the `check-llm` CLI command report how the LLM configuration resolves before any workflow runs: provider and model, where the credentials come from and whether the environment variable is set, what `base_url` means for the provider, whether the extras are installed and, for Ollama, whether the server answers. With `test_call=True` (`--test-call`) a one-line prompt is sent to the model. The result is an [`LLMCheckResult`][results] with an `ok` field; the CLI exits with code 1 when a check fails. Credential values are never shown.

+ <span class="badge text-bg-enhancement">Enhancement</span> New user guide [Configuring the LLM][llm-config]: model strings, credentials per provider, the meaning of `base_url`, local models with Ollama, OpenAI-compatible endpoints, what is sent to the LLM, and troubleshooting. The quick start, the installation page, the CLI reference and the notebooks link to it, and the examples use the same set of model names throughout.

+ <span class="badge text-bg-docs">Docs</span> New API page for the exceptions and warnings the package exports, a user guide on the skills `ask()` sends to the LLM (which exist, how they are selected, how to pick them with `skills=` and `--skills`, and how they follow the Agent Skills standard), and an "Under the hood" section in the first forecast guide showing `profile()`, `plan()`, `forecast_code()` and `forecast()` chained step by step.


**Fixed**

+ <span class="badge text-bg-danger">Fix</span> `base_url` is honoured for `openai:` and for any prefix that is not built in when no `api_key` is given: the assistant builds an OpenAI-compatible client at that endpoint (local servers accept the placeholder key pydantic-ai sends when `OPENAI_API_KEY` is unset). Previously the endpoint was silently dropped and the bare provider string went to pydantic-ai.

+ <span class="badge text-bg-danger">Fix</span> The docstring of `send_data_to_llm` described the flag as permission to send raw input data. Input data is never sent; the flag acknowledges that the predictions and metrics of a result passed to `ask()` are sent, and silences `DataSentToLLMWarning`. The docstring now says so.


## 0.3.0 <small>Sep 11, 2026</small> { id="0.3.0" }


**Added**

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.ask()</code>][assistant] can explain a generated script (`CodeGenerationResult`, from `forecast_code()` and `backtest_code()`) and a cross-validation strategy (`CVResult`) before anything is executed. Neither carries data values, so they never trigger `DataSentToLLMWarning`.

+ <span class="badge text-bg-feature">Feature</span> Every result (`ForecastResult`, `BacktestResult`, `ComparisonResult`, `CodeGenerationResult`, `CVResult`) serializes to JSON with `model_dump(mode="json")` and `model_dump_json()`; DataFrames become lists of row records. The JSON output of the CLI commands is exactly this dump.

+ <span class="badge text-bg-enhancement">Enhancement</span> [<code>ForecastingAssistant.ask()</code>][assistant] sends a richer context to the LLM: date range and target statistics, missing values, significant lags, the suggested features, a summary of the generated script, and per-series statistics of the predictions for multi-series results. Answers are better grounded and questions about one series can be answered.


**Changed**

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.create_cv()</code>][assistant] returns a [`CVResult`][results] instead of a `(TimeSeriesFold, str)` tuple: the splitter is `result.cv`, the explanation `result.explanation`, and the result also carries `cv_config` (with `n_folds`), a `code` snippet and the `profile` and `plan` it came from. `backtest()`, `backtest_code()` and `compare()` accept it directly as `cv`. Unpacking it as before raises a `TypeError` that points to the new attributes.

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.ask()</code>][assistant] takes the object to explain as a single `context` argument (a `ForecastingProfile`, optionally with `plan=`, or any result). It no longer profiles or plans on its own, so the `data`, `target`, `date_column`, `series_id_column`, `profile` and `steps` arguments are removed: call `profile()` or `plan()` first and pass the object. `result=` keeps working as a deprecated alias until 0.4.0. The `ask` CLI command gains `--from-profile`.

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.ask()</code>][assistant] raises `LLMCallError` when the call to the LLM fails, with the provider exception available as `original_error`. Previously it returned an answer starting with `[LLM unavailable]`, which a pipeline could mistake for a real one. `refine_plan()` and `create_cv()` keep falling back to their deterministic output with a warning.

+ <span class="badge text-bg-api-change">API Change</span> Arguments already recorded in a `profile` or `plan` become optional: with `profile`, `target`, `date_column` and `series_id_column` default to the profile's values in `forecast()`, `forecast_code()`, `backtest()`, `backtest_code()` and `compare()`; with `plan`, `steps` defaults to `plan.steps` in `forecast()` and `forecast_code()`. A value that conflicts with the profile or plan raises `ValueError` instead of being silently ignored. The same rule applies to `forecaster`, `estimator`, `estimator_kwargs`, `lags` and `window_features` passed alongside a `plan`, which previously only emitted `IgnoredArgumentWarning`. `interval` is the exception: as a prediction-time option, it replaces the interval of a pre-built plan (`forecast(plan=best_plan, interval=[0.1, 0.9])` now produces the bounds), and None keeps the plan's intervals.

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.compare()</code>][assistant] no longer ranks multi-series forecasters (scored on the average across all series) against multivariate forecasters (scored on the single series they predict): mixing them in `candidates` raises `ValueError`. For multi-series data the automatic candidates compare the estimators of `ForecasterRecursiveMultiSeries` instead (rows named `ForecasterRecursiveMultiSeries+<estimator>`).

+ <span class="badge text-bg-enhancement">Enhancement</span> The overrides of `refine_plan()` and the candidate configurations of `compare()` are typed (`RefinePlanOverrides` and `CandidateConfig` in `skforecast_ai.schemas`), so editors autocomplete the accepted keys. Behaviour is unchanged.

+ <span class="badge text-bg-enhancement">Enhancement</span> The LLM suggestions of [<code>ForecastingAssistant.refine_plan()</code>][assistant] (lags, window features) and [<code>ForecastingAssistant.create_cv()</code>][assistant] (fold parameters) are validated by the Pydantic output schema and by the same checks the explicit arguments go through. An invalid suggestion is sent back to the model with the concrete error and, if it persists, the deterministic result is used with a `UserWarning`; previously a malformed suggestion could crash `refine_plan()` or surface a pandas error from `create_cv()`. The agents' instructions state the constraints (positive unique lags, ISO dates within the dataset range) and the CV agent receives the first and last date of the series.

+ <span class="badge text-bg-enhancement">Enhancement</span> CLI: `--initial-train-size` accepts an ISO date marking the end of the initial training set, and `--lags auto` / `--window-features auto` re-run the deterministic selection when refining a saved plan (`refine-plan`, `backtest-code --from-plan`, `forecast-code --from-plan`).


**Fixed**

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.plan()</code>][assistant], `refine_plan()`, `compare()` and the CLI `--lags` option reject invalid lag specifications with a `ValueError` (`0`, an empty list, non-positive or non-integer values, booleans, duplicates) instead of passing them to skforecast, where an empty list silently trained without lag features and duplicates produced repeated features. `window_features` entries that repeat the same statistic with the same window size are rejected for the same reason.

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.create_cv()</code>][assistant] accepts a `pandas Timestamp` as `initial_train_size` (documented but previously failing) and raises a clear `ValueError` naming `initial_train_size` when a date string cannot be parsed or when the dataset has no datetime index with a known frequency. Previously the date was located on a fabricated daily index or a raw pandas error surfaced. The same check protects `backtest()` and `compare()` when given a date-based `TimeSeriesFold`.

+ <span class="badge text-bg-danger">Fix</span> CLI: `--no-refit`, `--fixed-train-size` and `--gap 0` had no effect in `backtest`, `backtest-code` and `compare` because they matched the declared default and were dropped. The six cross-validation options are now forwarded to `create_cv()` only when passed, and the assistant decides the rest.

+ <span class="badge text-bg-danger">Fix</span> The script produced by [<code>ForecastingAssistant.backtest_code()</code>][assistant] loads the data from the CSV path it was given, as `forecast_code()` already did. Previously it always read `data.csv`. `backtest_code()` also accepts `data=None` when `profile` and `plan` are given, so the CLI command `backtest-code --from-plan` renders the script without `DATA`, as `forecast-code` does.

+ <span class="badge text-bg-danger">Fix</span> CLI: `forecast-code` and `backtest-code` apply the modeling flags given alongside `--from-plan` (`--estimator`, `--interval`, `--lags`, ...) on top of the saved plan, as `forecast` and `backtest` already did, instead of ignoring them. The confirmation messages of `--output-code` and `--output-predictions` go to stderr, so `--format json` output stays parseable when both are combined.

+ <span class="badge text-bg-danger">Fix</span> `BacktestResult.explanation` for a multi-series backtest reported a value matching no row of the metrics table (a mean over the per-series and aggregate rows). It now reports the `average` row and says so.

+ <span class="badge text-bg-danger">Fix</span> [<code>ForecastingAssistant.refine_plan()</code>][assistant] keeps the `llm_refined_fields` marks of the fields it does not override, so LLM-suggested lags stay flagged after refining another field.


## 0.2.0 <small>Aug 3, 2026</small> { id="0.2.0" }


**Added**

+ <span class="badge text-bg-feature">Feature</span> [<code>ForecastingAssistant.compare()</code>][assistant] backtests several forecaster/estimator configurations with the same cross-validation strategy and returns a metric-ranked `ComparisonResult` leaderboard. Each successful candidate is available in `candidates`, a name-keyed mapping of `BacktestResult` ordered best to worst, and the winning configuration is exposed as `best_name` / `best_candidate` for direct reuse. A matching `compare` CLI command reports the leaderboard and supports `--candidates`, `--metric`, `--from-profile`, and `--output-code`.


**Changed**

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.ask()</code>][assistant] now accepts a single `result` parameter in place of the previous `forecast_result` and `backtest_result` parameters. Update calls from `ask(forecast_result=...)` / `ask(backtest_result=...)` to `ask(result=...)`. Any `ExplainableResult` is accepted, including `ForecastResult`, `BacktestResult`, and `ComparisonResult`.


**Fixed**

+ <span class="badge text-bg-api-change">API Change</span> [<code>ForecastingAssistant.ask()</code>][assistant] now treats a supplied `result` as the single source of truth. Previously an explicit `profile` or `plan` took precedence over the result's own while the context and code still came from the result, so the returned artifacts could describe different states. `data`, `target`, `date_column`, `series_id_column`, `profile`, `plan`, and `steps` are now ignored with an `IgnoredArgumentWarning` when `result` is provided.



## 0.1.0 <small>Jul 13, 2026</small> { id="0.1.0" }

First public release. `skforecast-ai` wraps the [`skforecast`](https://skforecast.org/) engine in a deterministic, rule-based assistant that profiles the data, selects a model, evaluates it, and returns the forecast together with the exact, runnable script that produced it. An optional LLM layer explains the decisions without ever changing them.

!!! note "Maturity"
    The underlying forecasting *engine* ([`skforecast`](https://github.com/skforecast/skforecast)) is mature and production-grade. The `skforecast-ai` assistant layer is at `0.1.0`, so its public API may still change.

**Added**

+ [`ForecastingAssistant`][assistant]: the main entry point, covering the full workflow: `profile()`, `plan()`, `refine_plan()`, `forecast()` / `forecast_code()`, `create_cv()`, `backtest()` / `backtest_code()`, and `ask()`.
+ [Typer-based CLI][cli] mirroring the programmatic API, with persistent [configuration][config].


<!-- Links to API Reference -->
[assistant]: ../api/assistant.md
[cli]: ../api/cli.md
[exceptions]: ../api/exceptions.md
[mcp]: ../api/mcp.md
[mcp-guide]: ../user-guides/mcp-server.md
[mcp-guide-foundation]: ../user-guides/mcp-server.md#foundation-models-and-licenses
[mcp-guide-skills]: ../user-guides/mcp-server.md#the-server-the-skills-or-both
[mcp-guide-warehouse]: ../user-guides/mcp-server.md#data-in-a-warehouse
[cli-guide]: ../user-guides/cli-usage.md
[config]: ../user-guides/cli-usage.md#configuration
[llm-config]: ../user-guides/llm-configuration.md
[skills]: ../user-guides/skills.md
[agentic-guide]: ../user-guides/agentic-forecasting.ipynb#what-is-skforecast-ai
[agentic-guide-backtesting]: ../user-guides/agentic-forecasting.ipynb#backtesting
[agentic-guide-compare]: ../user-guides/agentic-forecasting.ipynb#comparing-forecaster-configurations

<!-- schemas -->
[results]: ../api/schemas/results.md
[plans]: ../api/schemas/plans.md
[profiles]: ../api/schemas/profiles.md
