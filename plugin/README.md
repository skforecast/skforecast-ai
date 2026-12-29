# skforecast-ai

Forecast time series in CSV files from your coding agent, with deterministic [skforecast](https://skforecast.org) workflows. The plugin brings three things:

- **The skforecast-ai MCP server**, whose tools profile a file, plan a forecaster, backtest it, compare candidates and forecast.
- **The skill of the server**, `skforecast-ai-forecasting`, which teaches the agent to use those tools.
- **The 17 skills of skforecast**, which the agent reads to answer questions about forecasting and to write skforecast code in your project, for example a hyperparameter search, which the server does not do.

The agent brings the language model and explains the results. Every forecasting decision (forecaster, estimator, lags, metric, cross-validation) comes from rule-based code, so the same file gives the same plan and the same predictions, and every result comes with the Python script that produced it.

Ask in plain language:

- "Forecast the next 12 months of `data/sales.csv` and tell me how accurate it is."
- "Compare the candidate models for `data/demand.csv` and show me the leaderboard."
- "Give me the script that produced that forecast."

## Requirements

[uv](https://docs.astral.sh/uv/) must be installed: the plugin starts the server with `uvx`. The server needs Python 3.11 or newer, which `uv` provides.

## The skforecast skills

They are the ones of the [skforecast](https://skforecast.org/latest/quick-start/ai-assisted-forecasting.html) repository, copied without changes, and appear as `skforecast-ai:<skill-name>`. The agent loads one when your request needs it. They are text only: to run the code it writes, the agent needs skforecast in the Python environment of your project, and that code runs outside the server, so what this page says about the files the server reads and what it shows to the agent does not apply to it. The guide explains [when to use the server, the skills or both](https://ai.skforecast.org/stable/user-guides/mcp-server.html#the-server-the-skills-or-both).

**If you already have the skforecast plugin**, every one of these skills appears twice, also as `skforecast:<skill-name>`. Uninstall that plugin, since this one brings the same skills:

```text
/plugin uninstall skforecast@skforecast
```

**If you want fewer skills**: their names and descriptions take part of the context that Claude Code reserves for all your skills, and it cannot turn off a single skill of a plugin. To have only the server and its skill, uninstall this plugin and follow the [guide](https://ai.skforecast.org/stable/user-guides/mcp-server.html) to add the server by hand with the option `--no-skills` and install its skill.

## What the plugin runs

One local MCP server over stdio, started with the command of `.mcp.json`:

```text
uvx skforecast-ai-mcp==<version> --allow-project-dir --no-skills
```

- **`--no-skills`** keeps the server from offering the skills a second time: the plugin already brings them.
- **It downloads** the package `skforecast-ai-mcp`, the launcher of the server, pinned to the version of the plugin, with `skforecast-ai` at that same version and their dependencies from PyPI the first time. Nothing else is installed.
- **It reads** only `.csv` files inside the project you open, by absolute path. That includes any export of credentials or of personal data saved as `.csv` in the project. The project is the directory the agent was started in, which the server reads from the environment variable `CLAUDE_PROJECT_DIR`; it refuses to start in your home directory or in the root of a disk.
- **It writes** predictions, metrics and leaderboards to a new temporary directory, never into your project.
- **It runs** the generated forecasting scripts in the process of the server, with your permissions.
- **It opens no network connection itself.** Foundation models need a backend package that the plugin does not install. If you add one, it downloads the weights of the model from the Hugging Face Hub the first time and checks them on each run, without sending data.
- **It reads no credential.** Like every local MCP server, it inherits the environment of the agent and does not read the API keys in it. A foundation model backend, if you add one, downloads through the Hugging Face Hub client, which signs those downloads with the Hugging Face login of your machine when there is one, as in any other program. `HF_HUB_OFFLINE=1` keeps it from connecting once the weights are in the cache.

There are no hooks, no commands and no other scripts in the plugin.

## The first start

The first start downloads 130 to 175 MB, depending on the system (500 to 600 MB on disk), and Claude Code waits 30 seconds for the server to connect. To install it before, run this once in a terminal, with the version of the plugin (`claude plugin list` shows it):

```bash
uvx skforecast-ai-mcp==<version> --help
```

If the first connection times out anyway, open `/mcp`, select `skforecast-ai` and reconnect: everything is installed by then, and the second start connects in a few seconds. Restarting Claude Code is not enough: it does not try a server that failed again for 15 minutes.

The server connects before it loads pandas, scikit-learn and skforecast, so the first tool call after an installation waits for them: some 6 seconds on Linux and about 30 on macOS. Later sessions do not wait.

## What the agent sees

The responses of the tools carry summaries: statistics of the data, dates, column names, the decisions and their explanations, the metrics and the leaderboard. They never carry rows of your data or of the predictions, which stay in files on your machine. Error and warning messages can name columns and quote up to 5 values of the data.

## Privacy

The plugin and its server collect nothing. Everything runs on your machine: the skforecast team receives no data, no telemetry and no usage statistics, and the server keeps nothing after it stops except the files it wrote for you. What reaches the language model of your agent is what the tools return, described in the section above, under the terms of the provider of that agent.

## Documentation

[MCP server for coding agents](https://ai.skforecast.org/stable/user-guides/mcp-server.html) has the setup for other clients, every tool and option, what the server does with your data and the troubleshooting.

## License

Apache-2.0. Source: <https://github.com/skforecast/skforecast-ai>. The skforecast skills come from <https://github.com/skforecast/skforecast>, BSD-3-Clause.
