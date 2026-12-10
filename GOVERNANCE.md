# Governance

skforecast-ai is part of the skforecast ecosystem and is maintained by the
same core team as [skforecast](https://github.com/skforecast/skforecast). This
document describes how the project is run and how decisions are made.

## Roles

**Users** use skforecast-ai and help by reporting bugs, asking questions and
sharing feedback in [GitHub Issues](https://github.com/skforecast/skforecast-ai/issues).

**Contributors** are everyone who contributes code, tests, documentation,
skills or reviews. Anyone can become a contributor by following the
[Contribution Guide](CONTRIBUTING.md); code contributions require agreeing to
the [Contributor License Agreement](CONTRIBUTOR_LICENSE_AGREEMENT.md).

**Core maintainers** are responsible for the direction, the quality and the
security of the project. They review and merge pull requests, publish
releases, manage the repository and its packages, enforce the
[Code of Conduct](CODE_OF_CONDUCT.md) and handle security reports. The current
core maintainers are:

- Joaquín Amat Rodrigo ([@JoaquinAmatRodrigo](https://github.com/JoaquinAmatRodrigo))
- Javier Escobar Ortiz ([@JavierEscobarOrtiz](https://github.com/JavierEscobarOrtiz))

## Decision making

Decisions are made openly whenever possible. A proposal starts as an issue,
so it can be discussed before any code is written, and becomes a pull request
against the current release branch.

The core maintainers decide by consensus. Any of them can approve and merge a
pull request; changes to the public API, to the guarantees of the
[security model](SECURITY.md#security-model) or to this document need the
agreement of all of them. When consensus cannot be reached, the change is not
made until it is.

The principles that guide technical decisions (deterministic decisions first,
the LLM only explains and refines, the code you see is the code that ran,
datasets never reach the LLM) are described in [AGENTS.md](AGENTS.md).

## Releases

Each minor version is developed on its release branch (for example `0.6.x`)
and merged into `main` when it is published. Only core maintainers publish
releases; the packages are uploaded to PyPI by the GitHub Actions workflow of
this repository with trusted publishing. Security fixes follow the
[Security Policy](SECURITY.md).

## Security

The core maintainers act as the security team. Vulnerabilities are reported
privately and handled as described in the [Security Policy](SECURITY.md), and
security fixes take priority over any other work.

## Relationship with skforecast

skforecast-ai builds on skforecast and follows its releases. The agent skills
and the LLM reference in `skforecast_ai/skills/` and `skforecast_ai/resources/`
are maintained in the skforecast repository and synced here. Bugs and missing
features of skforecast are fixed upstream rather than worked around in
skforecast-ai.

## Becoming a core maintainer

Contributors with a sustained record of high-quality contributions and
reviews can be invited to become core maintainers by consensus of the current
core maintainers. A core maintainer who steps down or is inactive for a long
period moves to emeritus status, and keeps the recognition of their work.

## Changes to this document

Changes to this document are proposed as pull requests and need the agreement
of all core maintainers.
