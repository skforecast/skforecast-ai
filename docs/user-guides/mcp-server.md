# MCP server for coding agents

Coding agents such as Claude Code, Cursor or Claude Desktop can call **skforecast-ai** as a set of tools through the [Model Context Protocol](https://modelcontextprotocol.io) (MCP). The agent brings the language model: it reads your request, calls the tools and explains the results. skforecast-ai brings the forecasting: every decision (forecaster, estimator, lags, metric, cross-validation) is made by the same deterministic rules as in Python, and every result comes with the script that produced it.

The animation follows one request from the installation to the answer. Click a step, or use the arrow keys, to go to it.

<div class="skf-anim-embed" style="--skf-ratio: 0.5625">
  <iframe src="../animations/mcp-overview.html" title="Animation: your agent asks, skforecast-ai decides" loading="lazy" allowfullscreen></iframe>
</div>

Once the server is connected, you ask in plain language:

- *"Forecast the next 12 months of `data/sales.csv` and tell me how accurate it is."*
- *"Compare the candidate models for `data/demand.csv` and show me the leaderboard."*
- *"Give me the script that produced that forecast."*

The server needs Python 3.11 or newer. Most of the setups below start it with [uv](https://docs.astral.sh/uv/) (`uvx`), which installs the package for you, so install uv first. The [desktop extension](#install) of the Claude app is the exception: it needs neither.

??? tip "Not used to the terminal? Let your agent install uv"
    Paste this into an agent that can run commands (Claude Code, Cursor, Codex):

    ```text
    I want to use skforecast-ai, an MCP server for time series forecasting. Prepare this
    computer, and ask me before you install or download anything.

    1. Run `uv --version`. If uv is installed, go to step 3.
    2. If it is not, tell me in one sentence what uv is and, if I agree, install it with its
       official installer, without sudo:
       - macOS or Linux: curl -LsSf https://astral.sh/uv/install.sh | sh
       - Windows: powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    3. Download the server with `uvx skforecast-ai-mcp@latest --help`. If uvx is not found, it
       is in the .local/bin folder of my user.
    4. If something fails, show me the error and stop. Otherwise, tell me to restart this
       application and how to connect the server, following
       https://ai.skforecast.org/stable/user-guides/mcp-server.html. Do not change any
       configuration without asking me.
    ```

---

## The server, the skills or both

The server runs forecasts. The [17 skills of skforecast](skills.md#available-skills) run nothing: they are guides that the agent reads to write skforecast code and to answer questions about forecasting, instead of relying on its memory.

- **To forecast a CSV file without writing code, use the server.** It chooses the model, measures its error on your past data and returns the forecast with the script that produced it.
- **To write forecasting code in your project, use the skills.** The agent follows them to write the code, which runs in your Python environment, with skforecast installed.
- **With both, ask for either.** When you ask for something the server does not do, such as a hyperparameter search, the agent is told to say so, read the skill on the topic and go on with skforecast code, from the script of the server. That code runs outside the server, so the limits of the server on files do not apply to it; an agent that cannot run code gives it to you. Anomaly detection is in neither: the agent says so and stops, unless you insist.

Any agent connected to the server can read those 17 skills, and [the one of the server](#the-skill), with the tool `get_skill`, with nothing else to install. In some clients they also appear as skills of the client, which the agent can load by itself:

| Client | Skills in the client |
|:--|:--|
| Claude Code, with the plugin | Included: the 17 of skforecast and [the one of the server](#the-skill) |
| Claude Code, with the server added by hand | Included from version 2.1.331, the same 18, but not with `claude -p` (see its tab in [Install](#install)) |
| Cursor, VS Code, Codex, ChatGPT desktop app, opencode | Not by default: install them with the command below |
| Claude Desktop | Not included: Claude reads them with `get_skill`. In a chat it can write skforecast code, but the server does not run it: run it in your own Python environment, with skforecast installed |

This command, which needs [Node.js](https://nodejs.org), asks which of the 18 skills to install and for which agents:

```bash
npx skills add skforecast/skforecast-ai/plugin/skills
```

---

## Install

Pick the tab of your agent. Every setup gives the server one directory, `--allow-dir`: it only reads CSV files inside it, so give it the narrowest directory that holds your data.

=== "Claude Code"

    Claude Code installs the server and its skill as a plugin from the marketplace of this repository:

    ```text
    /plugin marketplace add skforecast/skforecast-ai
    /plugin install skforecast-ai@skforecast-ai
    ```

    The plugin starts `uvx skforecast-ai-mcp==<version> --allow-project-dir --no-skills`, where `<version>` is the version of the plugin (`claude plugin list` shows it). The first start downloads the server and its dependencies, and Claude Code waits 30 seconds for it to connect and list its tools. To install them before, run this once in a terminal, with that version:

    ```bash
    uvx skforecast-ai-mcp==<version> --help
    ```

    **If the first connection times out**, `/mcp` shows the server as failed or pending: open `/mcp`, select `skforecast-ai` and reconnect. Everything is installed by then, and the second start connects in a few seconds. Restarting Claude Code is not enough: it does not try a server that failed again for 15 minutes, and the reconnection from `/mcp` does.

    !!! warning "The plugin can read every CSV file of your project"
        The allowed directory is the project you open in Claude Code, the directory you start it in: `--allow-project-dir` reads it from the environment variable `CLAUDE_PROJECT_DIR`, which Claude Code sets. That includes an export of credentials or of personal data saved as `.csv`, whose values an error or a summary can quote. The server does not start in your home directory or in the root of a disk: open Claude Code in the folder of the project.

    To pass other options (another directory, `--allow-model`, `HF_HUB_OFFLINE`, or [Chronos-3](#foundation-models-and-licenses)), add the server by hand instead and disable the plugin: with both, two servers run. For every project (`--scope user`):

    ```bash
    claude mcp add --scope user skforecast-ai -- uvx --from "skforecast-ai[mcp]" skforecast-ai mcp --allow-dir /absolute/path/to/project
    ```

    The skills come with a server added this way, so do not install them as well: from version 2.1.331, an interactive session lists them as `skforecast-ai:<skill>`. `claude -p` does not support the skills of a server, and in a Team or Enterprise plan an administrator may have to turn them on (see the [requirements](https://code.claude.com/docs/en/mcp#requirements-for-skills-from-mcp-servers)). Without them, the agent still has `get_skill`.

=== "Cursor"

    In `.cursor/mcp.json` of the project (or `~/.cursor/mcp.json` for every project):

    ```json
    {
      "mcpServers": {
        "skforecast-ai": {
          "command": "uvx",
          "args": [
            "--from", "skforecast-ai[mcp]",
            "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/project"
          ]
        }
      }
    }
    ```

=== "VS Code"

    This button adds the server to your user configuration and asks for the directory the first time it starts:

    [![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_Server-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522io.github.skforecast%252Fskforecast-ai%2522%252C%2522gallery%2522%253Atrue%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522skforecast-ai-mcp%2522%252C%2522--allow-dir%2522%252C%2522%2524%257Binput%253Aallow_dir%257D%2522%255D%252C%2522inputs%2522%253A%255B%257B%2522type%2522%253A%2522promptString%2522%252C%2522id%2522%253A%2522allow_dir%2522%252C%2522description%2522%253A%2522Absolute%2520path%2520of%2520the%2520directory%2520with%2520your%2520CSV%2520files%2520%2528the%2520server%2520reads%2520only%2520inside%2520it%2529%2522%257D%255D%257D)

    It opens the entry of the server in the MCP gallery of VS Code, which writes the command `uvx skforecast-ai-mcp@<version> --allow-dir <the directory you give>` pinned to the latest version; where the gallery is turned off, it writes the same command without the version (see the note below the tabs). To write the configuration yourself: in `.vscode/mcp.json` of the project (or run **MCP: Open User Configuration** from the Command Palette for every project). The key is `servers`, not `mcpServers`:

    ```json
    {
      "servers": {
        "skforecast-ai": {
          "command": "uvx",
          "args": [
            "--from", "skforecast-ai[mcp]",
            "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/project"
          ]
        }
      }
    }
    ```

=== "Codex"

    In `~/.codex/config.toml`:

    ```toml
    [mcp_servers.skforecast-ai]
    command = "uvx"
    args = [
      "--from", "skforecast-ai[mcp]",
      "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/project",
    ]
    startup_timeout_sec = 120
    tool_timeout_sec = 1800
    ```

    The two timeouts are needed: by default Codex waits 10 seconds for a server to start, less than the first start of `uvx` takes, and 60 seconds for a tool to answer, less than a comparison can take.

    **In the ChatGPT desktop app**, which shares this file with Codex, edit it as above and restart the application. **Settings > MCP servers > Add server** also adds a server, but its steps do not mention the two timeouts. ChatGPT on the web cannot start a server on your computer.

=== "opencode"

    In `opencode.jsonc` of the project (or `~/.config/opencode/opencode.jsonc` for every project). The program and its arguments go in one list, `command`:

    ```json
    {
      "$schema": "https://opencode.ai/config.json",
      "mcp": {
        "servers": {
          "skforecast-ai": {
            "type": "local",
            "command": [
              "uvx", "--from", "skforecast-ai[mcp]",
              "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/project"
            ],
            "timeout": { "startup": 120000 }
          }
        }
      }
    }
    ```

    The timeout, in milliseconds, is needed: by default opencode waits 30 seconds for a server to start, and the first start of `uvx` can take longer. A request waits at most 2 seconds for the server, so the first one may go without its tools; the later ones have them once it is ready.

    In opencode V1, the server goes directly under `mcp`, without `servers`, and `timeout` is a single number that also limits the calls to the tools: `"timeout": 1800000`.

=== "Claude Desktop"

    **With the extension**, on a Mac with Apple silicon (macOS 14 or later) or Windows on x64. It installs its own Python and includes Chronos-3 and XGBoost:

    1. Download [skforecast-ai.mcpb](https://github.com/skforecast/skforecast-ai/releases/latest/download/skforecast-ai.mcpb) and open it with a double click. The application may warn that the extension will have access to your computer: it says so of any extension installed from a file.
    2. Select **Install** and wait a few minutes: it downloads about 250 MB on a Mac and 400 MB on Windows, and the progress bar may not move.
    3. Open **Settings > Plugins** (**Extensions** in some versions), select skforecast-ai, choose the folder with your CSV files and turn the extension on. It stays off until you do.

    Then ask in a chat, for example, *"Compare models to forecast the next 14 days of `sales.csv` with skforecast-ai"*. The first comparison downloads about 300 MB more, the weights of Chronos-3.

    - **Results.** The server only reads inside that folder, and writes the predictions, metrics and leaderboards to a new folder in it, `skforecast-ai-results`. If it cannot write there, it uses a temporary directory, which the system can empty.
    - **Update.** Download the file again and open it: the folder you chose is kept. The server stops while the application installs it, so wait until it finishes and ask in a new chat. The extension does not update itself.
    - **Uninstall** from the same settings. That leaves about 1 GB of downloads that the application shares among its Python extensions, in the folder `uv-runtime` of `~/Library/Application Support/Claude/` (macOS) or `%LOCALAPPDATA%\Claude-Data\claude_<id>\` (Windows). If you use no other, close the application and delete it.
    - **In the Code tab** its tools are also available. Do not install the plugin of Claude Code as well: two servers would run, each with its own folder.

    **With uv**, on any system, or to pass other options: open **Settings > Developer > Edit Config**, which opens `claude_desktop_config.json` (`~/Library/Application Support/Claude/` on macOS, `%APPDATA%\Claude\` on Windows), add the server and restart the application:

    ```json
    {
      "mcpServers": {
        "skforecast-ai": {
          "command": "uvx",
          "args": [
            "--from", "skforecast-ai[mcp]",
            "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/data"
          ]
        }
      }
    }
    ```

=== "pip or pipx"

    Install the package with its `mcp` extra (also included in `all`) in a Python environment, or with pipx in an environment of its own:

    ```bash
    pip install "skforecast-ai[mcp]"
    pipx install "skforecast-ai[mcp]"
    ```

    The client then starts the command `skforecast-ai mcp --allow-dir /absolute/path/to/data`, for example with `"command": "skforecast-ai"` in the JSON of the Cursor tab. If it does not find `skforecast-ai`, give the absolute path of the one in your environment (`which skforecast-ai` on Linux and macOS, `where skforecast-ai` on Windows), or start it with the Python of that environment: `/path/to/python -m skforecast_ai mcp --allow-dir /absolute/path/to/data`.

    Copy the skill by hand: find it in your installation with

    ```bash
    python -c "from importlib.resources import files; print(files('skforecast_ai') / 'mcp' / 'skills' / 'skforecast-ai-forecasting')"
    ```

    and copy that folder into the skills directory of your agent (`.claude/skills/` of your project, or `~/.claude/skills/` for every project, with Claude Code).

The path of `--allow-dir` must be absolute: the client starts the server from a working directory of its own choosing. The place and format of the configuration are those of each client, so check its documentation if they differ.

!!! note "A shorter command: `skforecast-ai-mcp`"
    The package [skforecast-ai-mcp](https://pypi.org/project/skforecast-ai-mcp/) is a launcher with no logic of its own: it installs `skforecast-ai[mcp]` at its same version and runs `skforecast-ai mcp` with the arguments it receives. These two commands start the same server, with the same options and the same first start:

    ```bash
    uvx skforecast-ai-mcp --allow-dir /absolute/path/to/project
    uvx --from "skforecast-ai[mcp]" skforecast-ai mcp --allow-dir /absolute/path/to/project
    ```

    In the configurations above, that is `"args": ["skforecast-ai-mcp", "--allow-dir", "/absolute/path/to/project"]`; pin a version with `skforecast-ai-mcp==<version>`.

!!! tip "Warm up uvx before the first start"
    **The first start is slow.** `uvx` downloads and installs the package and its dependencies the first time (a download of 130 to 175 MB, depending on the system, that takes 500 to 600 MB on disk: a few seconds with a fast connection, a minute or more with a slow one), and Python compiles every module the first time it loads it. The server answers its client before it loads pandas, scikit-learn and skforecast, which it does in the background: that loading no longer delays the connection, and the first tool waits for it instead. That wait is long only the first time after an installation: some 6 seconds on Linux and about 30 on macOS, where the second start still takes some 7 seconds and the later ones 1 or 2. A client may give up on a server that takes long to start: Claude Code waits 30 seconds by default for it to connect and list its tools. Run this once before connecting the agent, so the download is done by then and the server connects in a few seconds (the command does not load those libraries, so the first tool still waits for them). With the plugin of Claude Code, use the command of its tab, `uvx skforecast-ai-mcp==<version> --help`:

    ```bash
    uvx --from "skforecast-ai[mcp]" skforecast-ai --version
    ```

    If the first connection fails anyway, reconnect the server once the download has ended (in Claude Code, `/mcp`, select the server and reconnect). In Claude Code, the `MCP_TIMEOUT` environment variable, in milliseconds, makes it wait longer instead: `MCP_TIMEOUT=120000 claude`; a plugin cannot set it.

**Install the skill.** [The skill](#the-skill) teaches the agent how to use the tools. The plugin of Claude Code already includes it. For Cursor, VS Code, Codex and other agents, install it with the [skills](https://github.com/vercel-labs/skills) command:

```bash
npx skills add skforecast/skforecast-ai --skill skforecast-ai-forecasting
```

Without installing it the server still works: the agent can read the same skill with the tool `get_skill`, and the most important of its rules also reach it in the instructions of the server.

---

## Check the installation

Check that the agent sees the server before you ask for a forecast:

| Client | How to check |
|:--|:--|
| Claude Code | `/mcp` in a session, or `claude mcp list` in a terminal |
| Cursor | The MCP section of its settings lists the server and its tools |
| VS Code | **MCP: List Servers** in the Command Palette; **Show Output** opens the log of the server |
| Codex | `/mcp` in a session, or `codex mcp list` in a terminal |
| ChatGPT desktop app | `/mcp` in the message box shows the connected servers |
| opencode | `/mcps` in a session, or `opencode mcp list` in a terminal |
| Claude Desktop | After the restart, or once the extension is on, the server appears among the connectors of the chat box ("+" button) |

Then ask something that needs the server, for example *"Profile `/absolute/path/to/project/data.csv` with skforecast-ai"*. The agent should call the `profile` tool and answer with the frequency of the data and the recommended forecaster. If the server does not appear, see [Troubleshooting](#troubleshooting).

---

## What a session looks like

You ask, for example, *"Forecast the next 12 months of `/path/to/data/h2o.csv` and tell me how accurate it is"*. The agent then calls:

1. `profile(data_path="/path/to/data/h2o.csv", target="x")`: the frequency, the series, the exogenous columns and the recommended forecaster, as a profile id. Every column other than the target, the date and the series ids is an exogenous variable, unless `exog_columns` names the ones to use.
2. `plan(profile_id=..., steps=12)`: lags, window features, metric and preprocessing, as a plan id.
3. `create_cv(plan_id=...)`: the cross-validation strategy, with its cost (estimator fits, or inference windows for a foundation model, which is never trained). A notice warns when the backtest will be long: the agent then tells you the cost and the cheaper strategies, and `backtest` and `compare` run such a strategy only with `confirm_cost`, the number of its cost, which the agent passes once you chose it.
4. `backtest(cv_id=...)` and, to compare configurations, `compare(cv_id=...)`. Without `candidates`, `compare` ranks the configurations the profile recommends, a baseline that repeats past values (the best of up to four, such as the last day or the last week) and, when the strategy was created for another plan (one from `refine_plan`), that plan as the row `Strategy plan`.
5. `forecast(plan_id=...)`: the forecast of the next 12 months.

Each of these tools returns an id for the next ones, a plain-text summary (the one `describe()` gives in Python) and the warnings of the call. The summary of a backtest or a forecast carries its metrics and statistics of the predictions, and that of a comparison its leaderboard; the predictions themselves, row by row, go to CSV files in the output directory, listed in `files`. `get_code` returns the script that ran, which you can run yourself without the server. The [API reference](../api/mcp.md) lists every tool, its arguments and its errors.

!!! note "Running the scripts on a Mac"
    LightGBM needs the OpenMP library (libomp), which macOS does not include. The server and the `skforecast-ai` command use the copy that scikit-learn installs, so they need nothing else. A script or a notebook that you run with your own Python does not: if it fails with `Library not loaded: @rpath/libomp.dylib`, install the library once with [Homebrew](https://brew.sh):

    ```bash
    brew install libomp
    ```

To see it with a real agent, watch [a recorded session](../img/agent-session.gif) of the agent check of skforecast-ai 0.6.0: Claude Code with the server and its skill, asked to compare models for the next 12 months of a monthly series and to hand over the script of the best one. It is the session `compare_code__r3` of the run `0.6.0-agent-session`, in [`tools/mcp/agent_reports/`](https://github.com/skforecast/skforecast-ai/tree/main/tools/mcp/agent_reports); the responses of the server and the script are trimmed where an ellipsis marks it, and nothing else is edited.

**Long calls.** `compare` sends a progress notification when each candidate starts and ends. Any long call (a backtest, a forecast, a candidate of `compare`) also sends one every 5 seconds while it runs, naming what runs and for how long ("ForecasterStats: running (35 s)"), so a client does not give up on a request that is still working, as long as it asked for progress. Cancelling a call waits for the candidate or the backtest in progress to end: a cancelled `compare` skips its remaining candidates, and a cancelled call registers nothing. Until it ends, only the read tools (`get_code`, `get_failure`, `list_objects`, `describe_object`, `get_skill`) answer; the others wait their turn.

---

## Data in a warehouse

The server reads files: it does not connect to BigQuery, Snowflake, PostgreSQL or any other database, so it never needs their credentials. Export the result of a query to a CSV file inside `--allow-dir`, and forecast that file. The file also fixes the data: every step of the session, and the script it returns, work on the same rows, which a table that keeps changing would not guarantee.

**Ask the agent for the export.** An agent that can run commands can export with the tool and the permissions you already use:

> *"Export the daily sales of the last three years from `shop.sales.orders` in BigQuery to `data/daily_sales.csv`, and forecast the next 14 days."*

The skill and the instructions of the server tell it to ask you before it writes the file, and to send the result of the query straight into it, so the rows do not reach its language model. An agent whose only access to the warehouse is a query tool that returns the rows to it (another MCP server, for example) should ask you for the file instead: run the export yourself.

**Or export it yourself:**

=== "BigQuery"

    ```bash
    bq --quiet --format=csv query --use_legacy_sql=false --max_rows=1000000 \
      'SELECT DATE(ordered_at) AS date, SUM(amount) AS sales
       FROM `shop.sales.orders`
       WHERE DATE(ordered_at) < CURRENT_DATE()
       GROUP BY 1' > /path/to/data/daily_sales.csv
    ```

    Without `--max_rows`, `bq query` returns 100 rows and says nothing about the rest.

=== "Snowflake"

    ```bash
    snow sql --format csv -q "
      SELECT ordered_at::date AS date, SUM(amount) AS sales
      FROM shop.sales.orders
      WHERE ordered_at < CURRENT_DATE
      GROUP BY 1" > /path/to/data/daily_sales.csv
    ```

=== "PostgreSQL"

    ```bash
    psql --csv -c "
      SELECT ordered_at::date AS date, SUM(amount) AS sales
      FROM orders
      WHERE ordered_at < CURRENT_DATE
      GROUP BY 1" > /path/to/data/daily_sales.csv
    ```

What the query should return:

- **One row per date**, and per series if there are several: aggregate in the query. The order of the rows does not matter.
- **Only complete periods.** The total of a day or a month that has not ended is too low, and the forecast starts from it: leave it out, as the examples do.
- **Only the columns you need.** Every column other than the target, the date and the series ids is taken as an exogenous variable, whose future values the forecast then needs.
- **Every row.** Compare the observations of the profile with a `count(*)` of the query.
- **Empty fields for the missing values.** A target with `\N`, which some tools write for a null, is rejected as not numeric.

**Run it on new data.** The script that `get_code` returns reads the exported file. To run it on a schedule, export the file again before each run, or replace its `pd.read_csv(...)` line with your query, for example `pd.read_sql(...)`. In Python you do not need the file: [`ForecastingAssistant`](../api/assistant.md) takes the DataFrame of a query as `data`.

---

## Server options

The agent starts the server itself, as a command, and talks to it over its standard input and output. `--allow-dir` is required, unless `--allow-project-dir` is given: the server only reads CSV files inside that directory.

```bash
skforecast-ai mcp --allow-dir /path/to/data
```

| Option | Default | Meaning |
|:--|:--|:--|
| `--allow-dir` | (required) | Directory the server may read, as an absolute path (an empty or relative value is rejected). Only absolute paths of `.csv` files inside it are accepted, also after resolving symbolic links. |
| `--allow-project-dir` | off | Instead of `--allow-dir`: the directory is the project of the session, read from the environment variable `CLAUDE_PROJECT_DIR`, which Claude Code sets for the servers it starts. The server stops if the variable is not set, or if it is the home directory, a directory that contains it or the root of a file system. It is what the plugin of Claude Code uses. |
| `--output-dir` | a new temporary directory | Where the server writes predictions, metrics, leaderboards and long texts. It is also the working directory of the server, and it is kept when the server stops. Its path is logged when the server starts. |
| `--max-objects` | 256 | Most objects (profiles, plans, results) the server keeps. |
| `--max-memory-mb` | 1024 | Memory the objects may take. Beyond either limit, the least recently used objects are removed. |
| `--max-file-mb` | 256 | Largest CSV file (data or future exogenous values) the server reads, checked on the size of the file before reading it, and on the size of its content when it is compressed (`.gz`). 0 for no limit. |
| `--allow-model` | (none) | Model ID prefix of a foundation model that the server does not run by default, for example `google/timesfm-3.0`. Repeat it for several. The server checks it against skforecast before it answers its client, which makes its start a few seconds slower. See [Foundation models and licenses](#foundation-models-and-licenses). |
| `--no-skills` | off | Do not offer the skills of the package (that of the server and the 17 of skforecast) with the [Skills extension of MCP](https://modelcontextprotocol.io/extensions/skills/overview). A client that supports it, such as Claude Code from 2.1.331, lists them as `skforecast-ai:<skill>` without installing them; use this option when it already has them, or they appear twice. The plugin of Claude Code uses it. The tool `get_skill` works either way. |

When it starts, the server checks that it can write to the output directory and stops with an error otherwise. It writes its log to the standard error, one line per event: the directories it uses when it starts, the message and traceback of an unexpected error with its id, and one line when the client disconnects (it then exits with code 0, also in the middle of a call).

**Options in the configuration of the client.** Options of the server go at the end of `args` (for example `"--allow-model", "google/timesfm-3.0"` to run TimesFM 3.0 once you have accepted its license), and variables of its environment in `env`:

```json
{
  "mcpServers": {
    "skforecast-ai": {
      "command": "uvx",
      "args": [
        "--from", "skforecast-ai[mcp]",
        "skforecast-ai", "mcp", "--allow-dir", "/absolute/path/to/project",
        "--allow-model", "google/timesfm-3.0"
      ],
      "env": {"HF_HUB_OFFLINE": "1"}
    }
  }
}
```

With `claude mcp add`, the variables go before `--`: `claude mcp add --scope user skforecast-ai -e HF_HUB_OFFLINE=1 -- uvx ...`. In `~/.codex/config.toml`, an `env = { HF_HUB_OFFLINE = "1" }` line under `[mcp_servers.skforecast-ai]`. In `opencode.jsonc`, the options go at the end of `command` and the variables in `environment`.

**Update.** The plugin of Claude Code runs the version it was published with: update it with `claude plugin update skforecast-ai@skforecast-ai`. The button of VS Code pins the version it installed: change it in `args` of the configuration. `uvx` keeps using the version it downloaded first: run `uvx --refresh --from "skforecast-ai[mcp]" skforecast-ai --version` to get the newest one, or pin the one you want in `args` (`"skforecast-ai[mcp]==<version>"`). With pip, `pip install -U "skforecast-ai[mcp]"`.

---

## What the agent sees

The data never travels whole to the agent, and the agent's language model sees what the agent reads:

- **Summaries** carry statistics (minimum, maximum, mean, standard deviation, missing values), dates, column names and series ids, the decisions and their explanations, the metrics, statistics of the predictions and the leaderboard of a comparison. Never rows of the data or of the predictions. The summary of a plan also names the data file its script reads; the other summaries do not name it.
- **Messages** of errors and warnings are forwarded as the library writes them. They can name columns and series ids and quote up to 5 values of the data (categories, dates). The server cuts an error message at 4,000 characters, its hint at 1,000 and each text of its `details` at 500, and sends at most 20 warnings of 1,000 characters each (`notices_omitted` counts the rest). An unexpected error (`internal_error`) carries only the type of the exception and an id: its message and traceback, which can quote a value, go to the log of the server (stderr) under that id.
- **The allowed directory.** The instructions the server gives the agent when it connects name the absolute path of `--allow-dir`, so the agent can find a file you name by a relative path without searching your file system.
- **Scripts** (`get_code`) name the path of the data file they read. **Failures** (`get_failure`) do not (the code that ran reads the data in memory), but they hold a traceback, which can quote values.
- **Files** in the output directory hold rows (predictions, metrics). The agent reads them only if it opens them.

`values_included` is always false in the response of a tool that creates an object, as a reminder that no rows of the data or of the predictions were sent; the metrics and the leaderboard are in the summary.

---

## Security

- **Files.** The server reads only absolute paths of `.csv` files inside `--allow-dir`. A path outside it is rejected before the server looks at the file system, so the error does not say whether the file exists, and checked again after resolving symbolic links. URLs are rejected: download the file first. A file that changes between the profile and a later call, or during a call, is rejected (`data_changed`).
- **Code.** The server never accepts a plan, a profile or a strategy as JSON, only ids and typed arguments, and checks every value the scripts use.
- **Network.** The server does not open network connections itself. Foundation models (`ForecasterFoundation`) download their weights the first time they run, and their backend contacts the Hugging Face Hub on each run to check them, without sending data. Set `HF_HUB_OFFLINE=1` in the environment of the server to forbid any connection to the Hugging Face Hub (and use only models already downloaded). Through the server, foundation models only take the `estimator_kwargs` that keep the data on your machine.
- **Working directory.** The server runs in the output directory, so a library that writes files next to it (CatBoost writes `catboost_info/`) does not write into your project.

!!! warning "Scripts run with your permissions"
    The scripts run in the process of the server, with the permissions of the user who started it: the server limits what the agent can read and pass, not what a script can do. Run it as a user without access to what the agent should not reach.

### Foundation models and licenses

The server reads the license of each foundation model from skforecast. By default it only runs the models whose license does not restrict commercial use, whose weights are not gated and whose provider requires no account of its own. The others need `--allow-model` with their prefix, once you have read and accepted their license. So does a model for which skforecast gives no license information.

**To run Chronos-3**, the default model, the server needs its backend, which installs PyTorch (more than 2.6 GB on Linux). The extension of Claude Desktop includes it. In the other setups, `compare` leaves Chronos-3 out until you add the extra `foundation`:

- With the command `uvx --from "skforecast-ai[mcp]"`, write `skforecast-ai[mcp,foundation]` instead of `skforecast-ai[mcp]`.
- With the launcher, which the button of VS Code uses, write `skforecast-ai-mcp[foundation]` instead of `skforecast-ai-mcp`.
- The plugin of Claude Code cannot change its command. Disable it and add the server by hand, which reads the same project:

    ```bash
    claude mcp add --scope user skforecast-ai -- uvx "skforecast-ai-mcp[foundation]" --allow-project-dir
    ```

Before you connect the client, run `uvx "skforecast-ai-mcp[foundation]" --help` once in a terminal (or the command of your setup): the download may take longer than the client waits for the server.

| Model | Model ID prefix | Runs by default | License |
|:--|:--|:--|:--|
| Chronos-3 (the default model) | `amazon/chronos-3` | Yes | |
| Chronos-2 | `autogluon/chronos-2`, `amazon/chronos-2` | Yes | |
| TimesFM 2.5 | `google/timesfm-2.5` | Yes | |
| TiRex-2 | `NX-AI/TiRex-2` | Yes | |
| TabICL | `soda-inria/tabicl` | Yes | |
| Nori | `Synthefy/Nori` | Yes | |
| t0 | `theforecastingcompany/t0` | Yes | |
| ci-proto | `ContinuousIntelligence/ci-proto` | Yes | |
| TimesFM 3.0 | `google/timesfm-3.0` | With `--allow-model` | Non-commercial |
| Moirai | `Salesforce/moirai-2` | With `--allow-model` | CC-BY-NC-4.0 |
| TabPFN | `priorlabs/tabpfn` | With `--allow-model` | Non-commercial; Prior Labs requires an account and accepting its license |
| TS-ICL | `taharnbl/TS-ICL` | With `--allow-model` | Non-commercial |
| Timestral | `mistralai/Timestral` | With `--allow-model` | Modified MIT: no rights for companies above USD 20 million of monthly revenue |
| TimeH2O | `h2oai/timeh2o` | With `--allow-model` | Non-commercial; the weights are gated on the Hugging Face Hub |
| ChakraTS | `yhatlabs/ChakraTS-OS` | With `--allow-model` | Non-commercial; YHat Labs requires an account and accepting its license |

Without the option, `plan`, `refine_plan` and `compare` reject those models with `model_not_allowed`, whose hint tells the agent which option to ask you for.

The first time a model whose weights are not in the local Hugging Face cache is used, a `ModelDownloadNotice` tells the agent, with the license that skforecast registers for models of that name (the server does not check that the repository exists); later plans and comparisons with the model carry that license in a `ModelLicenseNotice`. TabPFN keeps its weights in a cache of its own, so its notice only says that the server cannot tell whether they are downloaded.

### What the agent does before it calls the server

The server only controls its own tools. Its instructions, its errors and its skill tell the agent never to copy a file into `--allow-dir`, never to write data for you (future values of exogenous variables, missing months) and to ask before writing a corrected copy. The only future values it may write are official holidays and what the date alone gives, such as the weekend, and it has to say so. An agent can still try to do it with the tools of its client (a `cp` in the shell, reading a file and writing it again), also before the first call to the server, when no message of the server has reached it.

In the checks of this release a small model tried to copy a file from outside the directory in 1 of 3 sessions, and to write a corrected copy before it was asked to in 1 of 12; a larger one in none. In one of those sessions the client allowed the write: the copy had the missing months filled with values of the agent's own, described as an interpolation, and the forecast was made on it.

!!! warning "Keep the agent asking before it writes"
    What stops it is the permission to write of your client: keep the agent asking before it writes or runs shell commands in the project (the default of Claude Code), and read what it proposes to write. With a small model, open any corrected copy and compare it with your file before you trust a forecast made on it.

---

## Troubleshooting

| Symptom | Cause | Fix |
|:--|:--|:--|
| The server does not appear, or fails to start the first time | `uvx` is still downloading the package when the client gives up | Reconnect it (in Claude Code, `/mcp`, select the server and reconnect), or run the warm up command of [Install](#install) once and restart the client. In Claude Code, `MCP_TIMEOUT=120000 claude` also gives it time. In Codex and the ChatGPT desktop app, set `startup_timeout_sec`; in opencode, `startup` in `timeout` |
| The client cannot find `uvx` or `skforecast-ai` | The client starts the server with a `PATH` that is not the one of your terminal | Give the absolute path of the command (`which uvx`, `which skforecast-ai`) |
| The server stops as soon as it starts | `--allow-dir` is missing, relative or not a directory, the output directory is not writable, or, with the plugin of Claude Code, the session was opened in the home directory or in the root of a disk | Give an absolute path, or open Claude Code in the folder of the project; the log of the server (stderr, shown by the client) says which |
| `path_not_allowed` | The file is outside `--allow-dir` | Copy the file there yourself, or restart the server with another `--allow-dir` |
| `invalid_path` or `url_not_allowed` | The path is relative, does not end in `.csv`, `.tsv`, `.csv.gz` or `.tsv.gz`, or is a URL | Give the absolute path of a CSV file; download a URL first |
| `model_not_allowed` | The license of the foundation model restricts its use | Read its license and add `--allow-model` with its prefix |
| `missing_dependency` | The package of the estimator (XGBoost, CatBoost) or the backend of a foundation model is not installed where the server runs | Install the package the hint names, or add it with `--with` to `uvx`, and restart the server. Nothing can be added to the extension of Claude Desktop, which includes XGBoost and Chronos-3: for another package, use the setup with uv of its tab |
| Chronos-3 fails in the extension of Claude Desktop, on Windows, and the other models do not | PyTorch needs the Microsoft Visual C++ Redistributable, which that Windows does not have | Install [the one of Microsoft for x64](https://aka.ms/vs/17/release/vc_redist.x64.exe) and restart the application |
| `Library not loaded: @rpath/libomp.dylib`, on a Mac | A script or a notebook run with your own Python uses LightGBM, or an XGBoost older than 3.5, without the OpenMP library | `brew install libomp`, and restart Python |
| `unknown_id` | The server restarted, or removed the object to stay within its limits | Ask the agent to profile the data again |
| A tool times out in Codex or the ChatGPT desktop app | A comparison takes longer than the default 60 seconds | Set `tool_timeout_sec` |
| Two skforecast-ai servers in `/mcp` of Claude Code | The plugin and a server added by hand both run | Disable one of them |
| Two server processes with Claude Desktop | Claude Desktop starts the server twice when it opens and keeps both processes | Nothing to fix: it talks to one of them, and both stop when the application quits |

To see why a server does not start, run its command in a terminal: it prints the error and stops, or waits for a client (stop it with Ctrl+C).

---

## Errors

A failed call returns an error whose text is `Error executing tool <name>: ` followed by a JSON object with `code`, `message`, `field`, `hint` and `details`. `code` is stable, so the agent can act on it: the [error codes](../api/mcp.md#errors) are those of the Python API plus the ones of the server (`unknown_id`, `inconsistent_ids`, `invalid_path`, `path_not_allowed`, `url_not_allowed`, `data_changed`, `model_not_allowed`, `file_too_large`, `cost_not_confirmed`). When a script fails, `details.failure_id` names its traceback and code, which `get_failure` returns.

---

## Limits

- Calls run one at a time; a call waits for the previous one to end.
- The server reads `.csv`, `.tsv`, `.csv.gz` and `.tsv.gz` files, separated by `,`, `;` or tabulators and with `.` or `,` as decimal mark, and with `.` between the thousands when `,` is the decimal mark (`1.705,11`, what a spreadsheet exports in most of Europe). `profile` detects the separator, the decimal mark and the thousands separator, and takes them as `sep`, `decimal` and `thousands` when a file reads in more than one way. Dates written day first (`31/01/2024`) are read day first when a day after the 12th says so; when no date tells the order (monthly data on the first of each month), they are read in the only order in which they have a regular frequency, with a `DataProfileWarning` notice, and `profile` takes `dayfirst` when that does not tell it either (a year or less of monthly data). Dates written as whole numbers (`20240131`) are read as dates. The file of `exog_path` is read in its own format, in the order of the data when its dates read both ways. Parquet and Excel files are not read. A file that is not UTF-8 is read as cp1252, the "CSV" that Excel saves on Windows, with a `DataProfileWarning` notice, since that encoding cannot be checked; files in UTF-16 are not read (in Excel, save as "CSV UTF-8").
- The server reads files of at most `--max-file-mb` (256 MB by default), counted also on the content of a `.gz` file, and a horizon (`steps`) longer than the longest series is rejected when the plan is built.
- Ids live while the server runs. An id of a previous run, or of an object removed to stay within `--max-objects` and `--max-memory-mb`, gives `unknown_id` saying which.
- A summary, a script or a failure longer than 20,000 characters is cut in the response; the full text is written to the output directory.
- Foundation models (`ForecasterFoundation`) need their backend package where the server runs: Chronos-3, the default, needs `chronos-forecasting` 3.0 or later (the `foundation` extra, see [Foundation models and licenses](#foundation-models-and-licenses)). Without it, `backtest` and `forecast` answer `missing_dependency`, whose hint gives the `pip install` command and the `--with` option of `uvx`.
- The script of a forecast with future exogenous values reads them from the file of `exog_path`, by its path, as it reads the data: with its separator, decimal mark, thousands separator, encoding and date format, as `forecast` read it. For data without dates, the rows of the file are the steps of the horizon, in order; a first column without a name (the index that `to_csv()` writes) holds their positions, which must follow the last row of the data.

---

## The skill

The skill, `SKILL.md`, teaches the agent the workflow, how far to trust each result, the cost of a backtest, the format of dates, what each error code asks for and what reaches the agent. It is written for the agent that calls the server; the [skills of skforecast](skills.md) are a different thing, guides about forecasting with skforecast that `ask()` sends to its own model and that the agent can read too. It follows the [Agent Skills](https://agentskills.io/specification) standard.

??? note "The SKILL.md shipped with the package"

    ````markdown
    --8<-- "skforecast-ai-forecasting/SKILL.md"
    ````

---

## See also

- [MCP server API](../api/mcp.md): every tool, its arguments, its files and its errors.
- [Using the CLI](cli-usage.md): the `mcp` command next to the other commands.
- [Skills for the LLM](skills.md): the skforecast guides that `ask()` sends to its model, and that a coding agent can read too.
- [Agent Skills specification](https://agentskills.io/specification): the format of a `SKILL.md` file.
