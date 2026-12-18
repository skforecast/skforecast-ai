# Security Policy

## Supported versions

Security fixes are released for the latest minor version of skforecast-ai (for
example, 0.6.x). Please upgrade to the latest release before reporting an
issue, since it may already be fixed.

| Version               | Supported |
|:----------------------|:---------:|
| Latest minor release  | Yes       |
| Older releases        | No        |

## Reporting a vulnerability

Please do not report security vulnerabilities through public GitHub issues,
discussions or pull requests.

Report them privately through one of these channels:

- GitHub private vulnerability reporting: go to the
  [Security tab](https://github.com/skforecast/skforecast-ai/security) of the
  repository and click **Report a vulnerability**.
- Email to the core developers: j.amatrodrigo@gmail.com and
  javier.escobar.ortiz@gmail.com.

Include as much of the following as you can:

- The affected version of skforecast-ai, of skforecast and of the other
  packages involved (pydantic-ai, the LLM provider, the MCP client).
- How skforecast-ai was used: Python API, CLI or MCP server, and with which
  options.
- A description of the vulnerability and its impact.
- Steps, code or prompts to reproduce it.
- Any known workaround.

We aim to acknowledge your report within 7 days and will keep you informed
while we work on a fix. Once it is released, we will publish a security
advisory and credit you, unless you prefer to remain anonymous.

A vulnerability in skforecast itself follows the
[security policy of skforecast](https://github.com/skforecast/skforecast/security/policy).
If you are not sure which project it belongs to, report it here.

## Security model

skforecast-ai generates Python scripts and runs them, can call an LLM, and
can serve its tools to coding agents through an MCP server. These are the
guarantees it is built on; a way to break any of them is a vulnerability.

- **The LLM never writes the code that runs.** Every forecasting decision
  comes from deterministic, rule-based code. What the LLM returns (refined
  lags and window features, cross-validation parameters) is parsed into
  Pydantic models and validated before it reaches a script; code blocks in
  its answers are never executed.
- **The code you see is the code that ran.** `forecast()` and `backtest()`
  execute the same script that `forecast_code()` and `backtest_code()`
  return, built from templates; every value from the user, the data or the
  LLM is validated and written into the script as a Python literal, never
  as code.
- **Datasets do not reach the LLM.** The LLM receives summary statistics of
  the data, never the dataset. Results carry the values they own
  (predictions, metrics); `ask()` warns with `DataSentToLLMWarning` before
  sending them when `send_data_to_llm=False`.
- **Credentials stay local.** API keys are read from the environment of the
  provider, from the `api_key` argument or from the CLI configuration file,
  which is written with permissions `0600`. They must never appear in
  results, generated scripts, logs or messages sent to the LLM.
- **The MCP server is confined.** It communicates over stdio only, reads
  only CSV files inside `--allow-dir` (also after resolving symbolic links),
  writes only to its output directory, accepts ids and typed arguments
  instead of plans or code, and runs foundation models with restrictive
  licenses only when `--allow-model` allows them. See
  [Security](https://ai.skforecast.org/stable/user-guides/mcp-server.html#security)
  in the MCP server guide.

## What is not a vulnerability

- **Scripts run with your permissions.** Generated scripts run in the Python
  process, with the permissions of the user who started it, as any code you
  run. The MCP server limits what the agent can read and pass, not what a
  script can do: run it as a user without access to what the agent should
  not reach.
- **What an agent does with its own tools.** A coding agent can read, copy
  or write files with the tools of its client, outside the MCP server. Keep
  your client asking before it writes or runs shell commands.
- **Wrong or misleading LLM answers.** An explanation that is inaccurate,
  including one steered by prompt injection, is a bug in the quality of the
  answer. It becomes a vulnerability when it changes what is executed, what
  is sent to the LLM or which files are read.
- **Model downloads.** Foundation models download their weights from the
  Hugging Face Hub the first time they run. Set `HF_HUB_OFFLINE=1` to
  forbid any connection to the Hub.
- **Loading pickled objects.** Forecasters, results and assistants saved
  with pickle, joblib or cloudpickle can execute arbitrary code when loaded,
  which is how these formats work in Python. Only load them from sources you
  trust.

## Official distribution

skforecast-ai is published only through these channels:

- The [`skforecast-ai`](https://pypi.org/project/skforecast-ai/) and
  [`skforecast-ai-mcp`](https://pypi.org/project/skforecast-ai-mcp/)
  packages on PyPI, uploaded from the GitHub Actions workflow of this
  repository with trusted publishing.
- The MCP registry entry `io.github.skforecast/skforecast-ai` and the
  Claude Code plugin in this repository.

A package or server with a similar name from any other source is not ours.
