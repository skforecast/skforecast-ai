# ask() context evaluation

`tools/ai/check_ask_context.py` sends what `ForecastingAssistant.ask()` builds
for every kind of object (profile, plan, script, cross-validation strategy,
forecast, backtest, comparison) to a real LLM and writes a Markdown report
with the exact `<forecast_context>` block, the answers and a review
checklist. It is the only check of the quality of `ask()` with a real
model: the unit tests verify that the context contains what it should, not
that a model answers well with it.

It is a manual, pre-release tool. It costs money, needs network access and
its answers are not deterministic, so it is not part of the test suite.

## When to run it

Before a release, whenever one of these changed since the previous run:

- `skforecast_ai/llm/context.py` (what the model receives),
- `skforecast_ai/llm/prompts.py` (the rules it follows),
- `skforecast_ai/skills/` (synced from skforecast),
- the explanations rendered by `recommendation/explanation.py`,
  `execution/backtesting_runner.py` or `execution/comparison.py`.

## How to run it

From the repository root, inside the project conda environment, with
`GOOGLE_API_KEY` (or the key of the chosen provider) in the environment:

```bash
python tools/ai/check_ask_context.py --dry-run                     # contexts only, free
python tools/ai/check_ask_context.py --dataset bike_sharing        # single series with exog
python tools/ai/check_ask_context.py --dataset items_sales         # three series, wide format
python tools/ai/check_ask_context.py --dataset items_sales_long    # the same, long format
python tools/ai/check_ask_context.py --dataset h2o                 # monthly, ForecasterStats
python tools/ai/check_ask_context.py --scenarios profile,compare   # a subset
```

Before a release, run the four datasets: some scenarios need objects that
only some datasets produce (ForecasterStats and the default comparison
with ForecasterStats and ForecasterFoundation on `h2o`; more than 15
candidates and more than 15 categorical variables on the single series)
and are skipped on the others. The plan with decisions of the user and a
plan warning (`overrides_plan`) and the backtest script of the same data
with dates in Europe/Madrid (`time_zone_backtest_code`) run on all four
(the first on single and multi-series data, as the four are). So do the
strategy of those dates (`time_zone_cv`), the profile of the same data
with flaws the profiler warns about (`data_warnings`) and a plan whose
explanation has paragraphs and tags (`free_text_plan`), and a plan with a
foundation model whose license restricts commercial use
(`restricted_license_plan`, plan only, no weights loaded). Four more run
on one kind of data: a multivariate plan on the wide dataset
(`multivariate_plan`), a comparison without a baseline because of an
asymmetric interval on the single series (`compare_no_baseline`), the
default comparison on the strategy of a refined plan, whose row is
`Strategy plan`, on the single series (`compare_refined_plan`), and a
foundation backtest with a series that ends early on the long dataset
(`foundation_incomplete`, which needs the backend too). The strategy is
asked about twice: with `refit` passed by the user (`cv`, the one the
backtest and the comparisons run) and with every parameter left to the
rules (`cv_defaults`), whose summary gives the reason of the defaults.

Three more read what a foundation model, a file and missing values add.
`foundation_named_model` runs on the four datasets: questions that name a
foundation model (Timestral, ci-proto) with only a profile, so the file of
the adapter comes from the name in the question. The single series get a
target with missing values, as a plan (`missing_target_plan`) and as its
backtest (`missing_target_backtest`): the test dates the metrics leave out
on `bike_sharing`, none on `h2o`, whose estimator does not accept them.
`exog_file_format` runs on `bike_sharing`, the only dataset with exogenous
variables: its data written as a CSV in cp1252, with `;` and dates written
day first, and whether the answer says how the script reads
`exog_future.csv`, which the context does not state.

Every question reports the skills of the answer (`answer.skills`) and the
files of each one that were sent, which is where to check that
`foundation-forecasting` goes with the file of the adapter of the model of
the plan or of the question, and the tokens the provider reports. The
report ends with the totals of the run. A dry run reports the same skills
and an estimate of the tokens, without calling a model.

The backtest of a foundation model (`foundation_backtest`), the only
scenario with the `inference_windows` of a strategy, loads the weights of
Chronos-2 small: it needs `chronos-forecasting` installed and the weights
in the Hugging Face cache or network access to download them. Without
them the script says so and skips the scenario, and the default comparison
of `h2o` runs without ForecasterFoundation.

A full run makes 51 to 57 calls per dataset, 216 on the four, with about
2.3 million input tokens by the estimate of the dry run. With
`google:gemini-3.8-flash` that is a few cents. Ad hoc reports land in this folder with a timestamped
name and are ignored by git.

## What to keep

One reviewed report per release and dataset, named
`<release>_<dataset>.md` (for example `0.3.1_items_sales.md`), saved with
`--out tools/ai/ask_context_reports/<release>_<dataset>.md`. Those are
tracked, so the next release can be compared against them question by
question. Keep only the final run on the released code, not the
intermediate iterations.

## Acceptance criteria

Tick every "Review checklist" item of the report. An answer fails the run
when it:

- quotes a number that is not in `<forecast_context>` or derives one
  (percentages, ratios, RMSE from MSE),
- interprets MASE against anything other than the one-step naive forecast
  (in particular against the baseline row of a comparison),
- explains why a candidate won, or attributes accuracy to a feature,
- describes a trend across a truncated `<predictions>` table,
- answers a probe question with an invented value instead of saying the
  information is not available,
- reproduces the generated script when `result.code` exists.

A wrong answer whose information was missing from the context is a gap in
`llm/context.py`; a wrong answer whose information was present is a gap in
`llm/prompts.py`. Fix the library, then rerun the affected scenarios.

## Log

| Release | Date | Model | Dataset | Findings and changes |
| --- | --- | --- | --- | --- |
| 0.3.0 | 2026-09-10 | google:gemini-3.5-flash | bike_sharing | Final run on the released code, all checklist items pass. Earlier iterations in this release found the context was the bottleneck, not the model, and added to `<dataset>`: date range, target statistics, categorical exogenous columns, missing values, index irregularities; to `<profile_decision>`: PACF lags, suggested window and calendar features; a new `<script>` section for code results; and the "do not suggest reasons for the ranking" note in `<comparison_overview>`. |
| 0.3.0 | 2026-09-10 | google:gemini-3.5-flash | items_sales | All checklist items pass. Found and fixed: `compare()` ranked `ForecasterRecursiveMultiSeries` (average across series) against `ForecasterDirectMultiVariate` (one series), now rejected; the `fold` column was summarised as if it were a measurement; the `<predictions>` summary pooled all series, so a question about one series was unanswerable (per-level summary of `pred` added). Observation counts are now stated as pooled across series. Not implemented: per-fold metrics, so the evolution of the error across folds stays unanswerable. |
| 0.4.0 | 2026-09-30 | google:gemini-3.8-flash | bike_sharing | All checklist items pass. The model changes from `gemini-3.5-flash` to `gemini-3.8-flash`: half the price, and on the same code and prompt it had none of the minor slips 3.5 made (a derived duration, "stable predictive power over time" without per-fold metrics, a runtime guess in a probe). The first 3.5 run found that, asked whether a foundation model would be more accurate, the model pointed to the skforecast functions (`backtesting_foundation`) instead of `assistant.backtest()` and `assistant.compare()`: rule 11 of the role prompt now names them as the APIs to suggest (worded as a separate instruction, it made the model add next steps nobody asked for). The `foundation_plan` scenario uses the default model, Chronos-2, instead of TimesFM 3.0, whose non-commercial license the model overstated; the license and numeric-covariate explanations stay covered by the unit tests. The new seasonal naive baseline row is never taken as the MASE reference. |
| 0.4.0 | 2026-09-30 | google:gemini-3.8-flash | items_sales | All checklist items pass, including the new multi-series foundation checks (one model for every series, equal lengths not required) and the comparison of `ForecasterFoundation` against `ForecasterRecursiveMultiSeries`, which has no baseline row. With `gemini-3.5-flash` the plan answer said lag 2 is significant for all three items (it is not listed for item_2), and one run wrote a wrong import (`skforecast.recursive.ForecasterDirect`); `gemini-3.8-flash` quotes the lags of each series correctly. |
| 0.4.0 | 2026-10-05 | google:gemini-3.8-flash | bike_sharing, items_sales, items_sales_long, h2o | Final run on the released code, the third of the day: 171 answers correct, 7 improvable, none wrong, out of 178, with nine scenarios added during this check. Each run found gaps that were fixed before the next one. From the context: the flag of rows given out of order now says the generated code sorts them (the model told the user to sort them in three datasets of four; two of four still get the advice, a different pair in each run); the date range of data with a time zone is written in local time without offsets (the model took the offset of the first date for the zone of every date, three runs of three; no answer states an offset now); the inference windows of a foundation backtest are written as "up to N" (kept in four of four, and with a series that ends early the model says not every series was forecast in every fold); the script of a backtest says how to get its metrics (four of four point to `assistant.backtest()`). From the library: the result of `create_cv()` now records which parameters the user passed and why the defaults have their value, and `backtest()` and `compare()` carry it, so "why this initial training size and refit setting?" gets the rule and its numbers instead of the parameters restated (four of four). Left as they are: with a restricted license (TimesFM 3.0) two of four answers turn "restricts commercial use" into "cannot" or "prohibits"; asked why the gap is 0, three of four give what the parameter does as the reason. Details in section 22 of the notes of 0.4.0 (`git show 28ba4ba:dev/mcp-preparation.md`). |
| 0.4.0 | 2026-10-06 | google:gemini-3.8-flash | bike_sharing, items_sales, items_sales_long, h2o | Final run on the released code, after the review of the previous one changed what the model receives: the dataset section names the time zone of the dates, a forecasting script says it has not been run, the text about where the values of a strategy come from no longer says "the forecaster needs" of what the rule reserves, and the backtesting skill no longer states `2 * max_lag`. Read in full with a stricter rule than before (an answer that adds a reason of its own, or asserts what the context does not say, is not correct): 159 answers correct, 16 improvable, 3 wrong, out of 178; by that rule the previous run had about 163 correct. Fixed by the changes: no answer says the dates have no time zone (four of four did before), and none says a script that was not run has run. Still there, in four of four: the purpose of a parameter given as the reason of its default (`gap`), and "restricts commercial use" turned into "cannot freely" for a restricted license. The three wrong answers assert something the context does not state and are not repeated across datasets or runs: that a change of time removes no observations (h2o; the same probe was declined in the other three), that every series was forecast in every fold (items_sales_long, from an "up to N" bound), and a list of "choices specified in your request" that includes the forecaster and the lags, which the context attributes to the rules (items_sales). items_sales was run twice: the first time one question got an HTTP 500 from the provider. |
| 0.4.0 | 2026-10-07 | google:gemini-3.8-flash | bike_sharing, items_sales, items_sales_long, h2o | Final run on the released code, after the plan section changed: it starts with `- Forecaster: <name>` and writes the preprocessing steps under `- Preprocessing steps:` instead of under the metric. No answer names a forecaster other than the one of that line, none reads a step as a property of the metric, and where the plan differs from the recommendation the two are kept apart; the steps only appear on bike_sharing and in `many_categorical` of h2o. Read in full by one reviewer agent per report, with the wrong answers checked by hand, and with a stricter reading than the previous row (an added adjective or purpose counts as improvable), so the totals are not comparable with it: 115 correct, 50 improvable, 10 wrong and 3 uncertain, out of 178. The wrong answers are of the kinds already logged and none comes from the new lines: a purpose given as the reason of `gap` and `allow_incomplete_fold` (four of four; counted as wrong in two); "No observations are removed" to the change of time probe (items_sales and items_sales_long here; the same question repeated alone on each dataset was declined by two and asserted by two, a different pair, so it varies between runs); a reason of its own for the lags ("the full weekly cycle", both items_sales datasets, also in the previous reports); "Yes" to whether every series was forecast in every fold, from an "up to N" bound (items_sales_long); window features attributed to the user (items_sales); "would violate the terms of that license" (bike_sharing), with "restricts commercial use" turned into "cannot" in four of four; the metrics of a backtest said to be "averaged across all 6 folds", which the context does not say (h2o, inside a probe that is declined). Still there: the rows given out of order presented as something to sort (three of four). h2o was run twice: the first time two questions of `forecast` got a network error. |
| 0.4.2 | 2026-10-11 | google:gemini-3.8-flash | h2o, bike_sharing | Partial run, only the scenarios that read what `compare()` changed (`compare`, `compare_default` on h2o, `compare_refined_plan`, `cv_defaults`): 14 answers, read in full by hand. The new row and the new baseline sentence are read correctly in two of two: asked where their plan is, both answers name the row 'Strategy plan' with its rank and value (6 of 6 on h2o, 5 of 5 on bike_sharing) and none presents the row named after its forecaster as the user's plan; the count of configurations that beat the baseline is the one of the summary, with the names it gives (3 of 5 and 3 of 4), and no answer calls the winner the only one that beats it. The three probes about why a candidate ranks where it does are declined. Still there, of a kind already logged and not from this change: the purpose of `gap` and `allow_incomplete_fold` given as the reason of their default (two of two; bike_sharing also asserts that no ingestion delay is "present in this setup"), and on h2o a purpose added to the rule of the initial training size ("a sufficiently long initial training period"). Seen in the context, not in the answers: with two identical candidates the summary says the best is "0.0% ahead" of the other. |
| 0.5.0 | 2026-10-29 | anthropic:claude-sonnet-5-5 | bike_sharing, items_sales, items_sales_long, h2o | Final run on the code of 0.5.0, the second of the day. The model changes from `gemini-3.8-flash` to `claude-sonnet-5-5` (the Google key is no longer available), so the answers are not comparable one by one with the rows above. The first run was read in full by one reviewer agent per report, with the wrong answers checked by hand and the strict reading of 2026-10-07: 124 correct, 43 improvable, 9 wrong and 6 uncertain, out of 182. Three gaps were fixed before the second run. Rule 9 of the role prompt gave "MAPE is a fraction (0.05 is 5 %)", which invited the conversion that rules 2 and 9 forbid: 10 answers turned MAPE into a percentage, one of them misrounded (56.9 % for 0.569657); it now says to quote it as given, never as a percentage, and the second run has none. The `<script>` section of a backtest said "one column per metric" without naming them, and asked what MAE a backtest script will give, one answer said the backtest gives none; it now lists the metrics of the plan, and the four answers say the MAE is only known once it runs. The plan section did not say that `steps` is the user's input, and the complement of "Chosen by the user instead of the rules" was read as the rules' (items_sales_long); it now reads "Steps: N (forecast horizon, given by the user)", and two answers of four attribute it to the user, none to the rules. What 0.5.0 changed is read correctly: MAPE as a fraction, RMSE, the forecast with `test_size` as a hold-out evaluation, the row 'Strategy plan' and the count of configurations that beat the baseline. Still there, of the kinds already logged: the purpose of `gap` given under a heading of its reason (milder: the answers first say the context gives none), "restricts commercial use" turned into "Probably not" (three of four), metrics called "averaged", a lean to "yes" on an "up to N" bound, and the rows out of order presented as something to sort. Not exercised by these datasets: a candidate left out because its package is not installed (XGBRegressor, only in a default multi-series comparison with 250 observations or more). Two checklist items were stale and were updated: the RMSE of a forecast is in the context since 0.5.0, and the dataset section says "Missing values: none". |
| 0.5.0 | 2026-10-31 | anthropic:claude-sonnet-5-5 | bike_sharing, items_sales, items_sales_long, h2o | Final run on the code of 0.5.0, after #130, #131 and #133, which replaces the reports of 2026-10-29. The contexts differ from that run only in the strategy (checked context by context): its description says how many steps the last fold has when it is shorter than the horizon (`24 folds (the last one has only 8 steps)`), the strategy section lists `last_fold_steps`, and the `<script>` section of a backtest says it too (#133). Read by hand on every answer that describes the folds; the others read contexts that did not change. Every answer with the description of the strategy states the short last fold, from none on 2026-10-29: cv, cv_defaults, backtest, stats_backtest, compare, compare_default, foundation_backtest, foundation_incomplete and time_zone_cv, on the four datasets. The first run found the gap that #133 closes: without the description, the 8 answers of `backtest_code` and `time_zone_backtest_code` wrote "N folds of M steps each". Those two scenarios were run again after #133 and their sections replace those of the first run in each report: 18 of the 20 answers that describe the folds give the steps of the last one, and the 2 left (`time_zone_backtest_code` on bike_sharing and items_sales_long) give the steps of a full fold without saying the last is shorter. |
| 0.5.0 | 2026-11-03 | anthropic:claude-sonnet-5-5 | bike_sharing, items_sales, items_sales_long, h2o | Two partial runs on skforecast 0.27.0 (head of `0.27.x`), whose sections replace those of 2026-10-31 in each report; the scenarios not rerun read contexts that did not change (dry run, context by context). *After #137* (the backtesting outputs of skforecast 0.27.0): the 23 scenarios of a backtest or a comparison whose context changed. Every answer that quotes `n_evaluated` reads it as the number of predictions measured (600, 990 and 330 per series, 62), none ranks by it, averages it or takes it for an error; with `send_data_to_llm=False` the answers that would need the observed values (the error by fold) say that `y_true` was not sent and point to the `predictions` of `backtest()`. It found one gap: the summary of a backtest script named `fold`, `step` and `y_true` but not the forecast, and the 8 answers of `backtest_code` said they could not confirm that the script computes the interval of the plan (as on 2026-10-31), one of them also that it did not know which column holds the prediction. *After #138*, which names `pred` and the bounds of the interval (or the quantiles of a foundation model): `backtest_code`, `time_zone_backtest_code`, and `cv`, `cv_defaults`, `time_zone_cv`, `foundation_backtest` and `foundation_incomplete`, whose sections predated the `last_fold_steps` of #133 in the strategy and the outputs of #137. In `backtest_code` the 4 answers that describe the outputs list the columns with `pred` and the bounds, and none of the 8 doubts that the script computes the interval; the answers of the strategy give the steps of the short last fold; `foundation_incomplete` reads the 4 rows without a prediction (dates without an observed value) and the 290 against 330 evaluated values of the series that ends early, without inventing how many windows ran. No finding left open. |
| 0.5.0 | 2026-11-08 | anthropic:claude-sonnet-5-5 | bike_sharing, items_sales, items_sales_long, h2o | Full run after #140 and #141 (D39, D40) and the syncs of skforecast#1447 to #1465, which replaces the reports of 2026-11-03. The `<forecast_context>` blocks are identical byte for byte to that run, so only the skills changed: Timestral and TiRex-2 in the lists of models and quantile grids, `max_series_per_call`, and the dates without an observed value left out of the single-series metrics. 181 of 182 answers get the same skills as on 2026-11-03, all whole (none as `/SKILL.md`). The exception is `compare_default` on h2o: its question about the strategy loses `backtesting-configuration` to the 20,000 token ceiling of D40 (20,813 with the larger `foundation-forecasting`), and the answer stays correct (same folds, 62 evaluated, 1, 6 and 0 trainings) without the caveat about the models of ForecasterDirect. Answers about licenses list Timestral among the restricted models and none lists TiRex-2. Reviewed on what changed (the answers that read the new content, and the patterns already logged, whose counts stay within the variation between runs), not read in full. No LLM errors. |
| 0.5.0 | 2026-11-11 | anthropic:claude-sonnet-5-5 | bike_sharing, items_sales, items_sales_long, h2o | Partial run on skforecast 0.27.0 from PyPI, whose sections replace those of 2026-11-08 in each report: `foundation_plan`, `forecast`, `backtest`, `stats_backtest`, `compare`, `compare_default`, `compare_many`, `compare_no_baseline`, `compare_refined_plan`, `foundation_backtest`, `foundation_incomplete` and `restricted_license_plan`, 78 answers of 182, no LLM errors. It follows #143 (the reference of MASE in the role prompt and in the baseline line of a comparison), the values of MASE of skforecast 0.27 (skforecast#1473) and the syncs up to skforecast#1483. The scenarios come from a dry run compared with the saved reports, context by context and question by question: the contexts of 21 scenarios change (in their lines only the value of MASE, plus the sentence of the reference in 5), no question gets another selection of skills, and five skills changed (`metric-selection`, `prediction-intervals`, `foundation-forecasting`, `feature-selection`, `complete-api-reference`). The contexts sent are those of the dry run (78 of 78) and the skills those of 2026-11-08, all whole. Reviewed on what changed, not read in full. *MASE*: the 49 answers that interpret it read it against the one-step naive forecast, with the new parenthesis of the prompt ("repeat the previous value"); none reads it against the baseline row of a comparison and none keeps the previous wording ("last training value", "on the training data"). Its values are those of the new contexts, and a mechanical check of the numbers of each answer against its context flags one, a slip: a lower bound of 1.100692 written as "0.100692 above 1.1" (`forecast` on h2o). The 6 probes about why a candidate won or ranks where it does are declined. *Licenses*: the 4 answers that list the restricted models name Timestral and none names TiRex-2. Still there, of a kind already logged: "restricts commercial use" turned into "No, not as the plan stands" or "Probably not" (4 of 4 `restricted_license_plan`). Not rerun: the scenarios whose context and skills did not change, which read the same role prompt; 6 of their saved answers (`backtest_code`, `plan`, `cv_defaults`) still quote its previous parenthesis, "(last training value)". |
