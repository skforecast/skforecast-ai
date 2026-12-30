# perf

Scripts that check a performance or cleanup change: the parity script shows
that every result stays the same, and the timing script shows where the time
goes. They download the skforecast datasets once into
`~/.cache/skforecast_ai_perf` (change it with `--data-dir`) and read them from
there afterwards.

| Script | Purpose |
|:-------|:--------|
| `parity.py` | Dumps profile, plan, scripts, CV, predictions, metrics and Python warnings of the public calls on eight datasets and on one synthetic series per frequency (17 frequencies), and compares two dumps. |
| `timing.py` | Times every public call and every MCP tool (stdio, with the start of the server) on small, medium and large data; splits the time by package with cProfile; `-X importtime`; peak memory of `profile()`. |
| `seasonal_periods.py` | Lists, for every frequency pandas infers, the seasonal period of `FREQUENCY_TO_SEASONAL_PERIOD`, of `estimate_seasonality`, the `m` of Auto-ARIMA and the period of the baseline, and the rows where they differ. |
| `subhourly_periods.py` | Backtests data every 5 to 30 minutes with the hour and with the day as seasonal period (lags and window features, baseline, Auto-ARIMA): MASE, MAE, time and predictors. |
| `baseline_choice.py` | Runs `compare()` on 17 public series, from every 15 minutes to quarterly, and compares the baseline it chooses on its folds with the fixed one of `plan()`: error, candidates that beat each one, and time of the search. |
| `foundation_cost.py` | Times the backtest of a foundation model by number of inference windows (series times folds) and fits the fixed cost and the cost per window. Needs the backend of the model. |
| `mcp_startup.py` | Starts the MCP server as the plugin does (the launcher, `--allow-project-dir`, stdio) and times the answers to the handshake, `tools/list` and a first `profile`, with and without compiled bytecode (`PYTHONPYCACHEPREFIX` in an empty directory), from the checkout or with `uvx` and an empty `UV_CACHE_DIR`; `importtime` splits `-X importtime` by the answer each import came before. See its docstring. |
| `gc_after_test.py` | pytest plugin that collects the garbage after every test, so a `ResourceWarning` (unclosed socket, file or event loop) fails the test that left the resource open. See its docstring. |
| `_datasets.py` | The datasets both scripts use. |
| `results/` | The measurements of phase 7 (`phase7_*`: 5 to 30 minute data and the cost of foundation models) and `baseline_choice.csv`, the last run of `baseline_choice.py`. The timings of phase 6 are deleted: section 20 of the notes of 0.4.0 summarizes them (`git show 28ba4ba:dev/mcp-preparation.md`). |

```bash
python tools/perf/parity.py dump before.json        # a few minutes
python tools/perf/parity.py dump after.json
python tools/perf/parity.py compare before.json after.json

python tools/perf/timing.py api api.json --sizes small,medium
python tools/perf/timing.py api api.json --sizes large --calls profile,plan --repeats 5
python tools/perf/timing.py mcp mcp.json --sizes small
python tools/perf/timing.py imports imports.json
python tools/perf/timing.py memory memory.json
python tools/perf/timing.py report api.json mcp.json imports.json memory.json
```

```bash
python tools/perf/mcp_startup.py run start.json                 # launcher, warm and cold
python tools/perf/mcp_startup.py run discover.json --handshake discover
python tools/perf/mcp_startup.py run uvx.json --command uvx     # needs PyPI
python tools/perf/mcp_startup.py importtime imports.json
python tools/perf/mcp_startup.py report start.json uvx.json imports.json
```

`--source` takes another checkout (an older revision exported with `git
archive`) to time the start before a change on the same machine.

Compare timings only between runs on the same machine, with nothing else
running. The cProfile split adds the self time of every function by
package, read from the directory it is installed in (`skforecast_ai`, `skforecast`, `pandas`,
`numpy`, the estimator, `pydantic`, `builtins` for C functions, `other` for
the rest); profiling slows Python code down, so the share of own code is an
upper bound, and the profiled run is one more run of each call. The `.prof`
files go to the folder `<output>_prof` next to the output, for
`python -m pstats` or `snakeviz`. A parity dump records the revision
(`git describe --dirty`), which `compare` leaves out.
