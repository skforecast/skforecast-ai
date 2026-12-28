# Packages

Packages published to PyPI from this repository besides `skforecast-ai`
itself. They are not part of the `skforecast-ai` distribution
(`MANIFEST.in` prunes this folder).

| Path | Purpose |
|:-----|:--------|
| [`skforecast-ai-mcp/`](skforecast-ai-mcp/) | Launcher of the MCP server: depends on `skforecast-ai[mcp]` at the same version and runs `skforecast-ai mcp`. It is the package that `server.json`, the entry of the server in the [MCP registry](https://registry.modelcontextprotocol.io), names: the registry accepts a package, not one of its extras. |
| [`desktop-extension/`](desktop-extension/) | Extension of the Claude desktop application (`.mcpb`). It is not on PyPI: `tools/release/build_desktop_extension.py` builds it and each GitHub release carries it (step 7). It depends on the launcher and on `skforecast-ai[foundation]` at the same version, and on XGBoost: a package cannot be added to an installed extension. |

## Versions

`skforecast-ai-mcp`, its pin of `skforecast-ai[mcp]` and the two versions of
`server.json` follow `pyproject.toml`
(`tests/test_mcp_registry_distribution.py`), and so do the versions and pins
of `desktop-extension/` (`tests/test_desktop_extension.py`). The
`release-bump` skill updates them.

## A release, step by step

`.github/workflows/publish-pypi.yml` publishes `skforecast-ai` and
`skforecast-ai-mcp` to PyPI with Trusted Publishing (no token), since
0.4.2. The other steps are done by hand, in this order:

1. Run `release-bump` and merge everything into the release branch
   `X.Y.x`, with the release notes of the version closed.
2. Open the pull request `X.Y.x` to `main` and wait for the tests and the
   coverage to pass. Do not merge it yet: the marketplace of this
   repository and the plugin directory serve `main`, and
   `plugin/.mcp.json` pins a version of `skforecast-ai-mcp` that is not on
   PyPI. Write down the commit of its head
   (`gh pr view <n> --json headRefOid --jq .headRefOid`): the next steps
   use that commit, not the name of the branch, so a later push to `X.Y.x`
   cannot slip into the release.
3. Check the release before creating it, in a checkout of that commit.
   The workflow checks the versions, the tag, the **pre-release** mark and
   the branch only once the release is published, and by then GitHub has
   notified its watchers and Zenodo has archived it with a DOI. The
   workflow runs this same command (it reads the files and git, and needs
   `packaging`):

   ```bash
   git fetch origin X.Y.x
   git switch --detach <sha>
   python tools/release/publish_pypi.py release --tag vX.Y.Z --prerelease false --sha <sha>
   ```

   `--prerelease true` only for a pre-release version (`X.Y.Zrc1`).
4. Create the GitHub release `vX.Y.Z` on that commit and publish it
   (`--prerelease` for a pre-release version):

   ```bash
   gh release create vX.Y.Z --target <sha> --title vX.Y.Z \
     --notes "See https://ai.skforecast.org/X.Y.Z/releases/releases for more information on this new release."
   ```

   The workflow starts by itself; approve the two deployments in its run
   (**Review deployments**), first `skforecast-ai` and then
   `skforecast-ai-mcp`. If an upload fails, **Re-run failed jobs** works
   only when the failed job uploaded nothing (`skforecast-ai-mcp` after
   `skforecast-ai` went up): a publishing job that uploaded some file
   fails again, since it does not skip existing files, and **Re-run all
   jobs** fails at the check of the index once any file of the version is
   there (see "The publishing workflow").
5. Publish the entry of the MCP registry (see below) and check that the
   command of the plugin starts with the new version.
6. Merge the pull request into `main`.
7. Build the desktop extension and upload it to the GitHub release (see
   below). The user guide links to the file of the latest release, so the
   link is broken until this step: do it in every release.
8. Select **Publish** for the new version in the plugin directory of
   Anthropic (see below).
9. Optional: **Deploy** and **Make Release** in Glama, so its listing
   tests and scans the new version (see below).

## The publishing workflow

It builds both packages, runs `twine check --strict`, checks the files of
each distribution, installs the two wheels in a clean environment to run
them, uploads `skforecast-ai` and then the launcher, which pins its exact
version, compares the SHA256 of the files on the index with those built,
and installs the launcher back from the index (the two packages without
dependencies, their dependencies only from PyPI). Both installations run
on Python 3.13 and on the lowest version that `requires-python` accepts.
It does not run the test suite: the tests are the ones of step 2.

Before the approval of a deployment, `tools/release/publish_pypi.py`
fails the run when the version is not canonical (`0.5.0rc1`, not
`0.5.0-rc1`), when the index already has it and, for a release, when the
tag is not `v` plus the version, when the **pre-release** mark of the
GitHub release does not match the version, or when its commit is not on
the release branch `X.Y.x` of the version. The actions are pinned by
commit, with the version in a comment, since the publishing jobs hold an
OIDC token.

| Trigger | Index | GitHub environment |
|:--------|:------|:-------------------|
| A published GitHub release, tag `vX.Y.Z` | PyPI | `pypi` |
| A tag `test-publish-*`, or a manual run | TestPyPI | `testpypi` |

A draft of a release starts nothing; a pre-release does. When a check of
the build fails, nothing is uploaded: reject the deployment if it is
waiting, delete the release and its tag
(`gh release delete vX.Y.Z --cleanup-tag`), fix it and start again from
step 2. Zenodo has already archived the published release: review the new
version there.

When an upload fails, what can be re-run in the same run follows from
`skip-existing` being off and from the check of the index in the build:

- **Re-run failed jobs** finishes the release when the failed job
  uploaded nothing: the upload of `skforecast-ai-mcp` after that of
  `skforecast-ai` went through, or a job that failed before its upload.
- A publishing job that uploaded some of its files (the wheel but not
  the sdist) fails when it runs again, because the index rejects the file
  that it already has. The missing file can then only go up by hand, from
  the `dist` artifact of the run (see "Publishing to PyPI by hand").
- **Re-run all jobs** builds again and fails at the check of the index
  as soon as any file of the version is there. A rehearsal builds a new
  `.devN`, so re-running all its jobs is a new rehearsal.

Setup, done once per index (<https://pypi.org> and <https://test.pypi.org>
are separate accounts): each of the two projects has, in **Settings**,
**Publishing**, a GitHub publisher with owner `skforecast`, repository
`skforecast-ai`, workflow `publish-pypi.yml` and the environment of the
table. Only an Owner of the project can add it, and both projects need it:
with one alone, the other upload answers 403, `OIDC scoped token is not
valid for project`. A project that the index does not have yet takes a
pending publisher, from **Publishing** in the settings of the account. In
GitHub, the environment `pypi` has the two maintainers as required
reviewers (the approval of one is enough) and deploys only from tags
`v*`; `testpypi` has no rules.

A rehearsal on TestPyPI, from any branch that has the workflow (the manual
run needs the workflow on `main`):

```bash
git tag test-publish-X.Y.Z-1
git push origin test-publish-X.Y.Z-1
# afterwards
git push origin --delete test-publish-X.Y.Z-1
git tag -d test-publish-X.Y.Z-1
```

A rehearsal publishes `X.Y.Z.devN`, `N` being the UTC time of the build
(`0.5.0.dev20261109153000`): an index never takes the same file name
twice, even after it is deleted, so rehearsing `X.Y.Z` itself would take
the names of the release on TestPyPI, and a repeated rehearsal would have
nothing new to upload. Each one uploads and checks new files.

## The entry of the MCP registry (step 5)

From the root of the repository, on the release branch, once
`skforecast-ai-mcp` X.Y.Z is on PyPI:

```bash
mcp-publisher validate
mcp-publisher login github --token <token with read:org>
mcp-publisher publish

# Check: the new version is the one with "isLatest": true
curl -s "https://registry.modelcontextprotocol.io/v0.1/servers?search=skforecast"

# The command of the plugin starts with the new version
CLAUDE_PROJECT_DIR="$PWD" uvx skforecast-ai-mcp==X.Y.Z --allow-project-dir < /dev/null
```

`mcp-publisher` is installed with `brew install mcp-publisher`. The GitHub
account of the login must be an Owner of the `skforecast` organization: the
registry gives the namespace `io.github.skforecast` only to that role, which
it reads with the token of the login (`GET /user/memberships/orgs`, which
needs the `read:org` scope). The login in the browser
(`mcp-publisher login github`, 1.8.1) gave a token without access to the
organizations, and `publish` answered 403 with only
`io.github.<user>/*` allowed, also with a public membership. What works is
a classic personal access token with the `read:org` scope and nothing else
(<https://github.com/settings/tokens/new>), passed with `--token`. The
registry receives that token to exchange it, so delete it afterwards or
give it an expiration date. To keep it between releases out of any file,
the Keychain of macOS holds it:

```bash
# Once; it asks for the token without showing it
security add-generic-password -a "$USER" -s mcp-publisher-github -w

mcp-publisher login github --token "$(security find-generic-password -a "$USER" -s mcp-publisher-github -w)"
```

The registry looks for the line `mcp-name: io.github.skforecast/skforecast-ai`
in the README that `skforecast-ai-mcp` publishes to PyPI, so `publish`
fails until the launcher is there. A published version of the entry cannot
be changed, so run `mcp-publisher validate` and read `server.json` once
more before publishing it.

## The desktop extension (step 7)

In the checkout of the release, once both packages are on PyPI, since the
`uv.lock` of the extension takes them from there. It needs uv and Node.js:

```bash
python tools/release/build_desktop_extension.py
gh release upload vX.Y.Z dist/skforecast-ai.mcpb
```

Then open the file in the application, on a Mac or on Windows, and run a
comparison: nothing else tests the extension with the published packages.
To try it before the release, `--trial 1` builds it with the wheels of the
checkout, as the version `X.Y.Z-dev.1`.

The name of the file has no version so that this link always works:
`https://github.com/skforecast/skforecast-ai/releases/latest/download/skforecast-ai.mcpb`.
GitHub does not count a pre-release as the latest one. An extension
installed from a file does not update itself: the user downloads the new
one.

## The plugin directory of Anthropic (step 8)

The plugin (`plugin/`) is listed in the plugin directory of Anthropic,
submitted on 2026-10-09 from <https://claude.ai/directory/manage>. The
directory follows `main` and does not need a new submission for a release,
but two settings chosen at the submission leave a step by hand:

- **Auto-publish is off.** A version that passes the checks is not live
  until someone selects **Publish** on the page of the plugin. It is the
  gate of the release: the checks of the directory do not look at PyPI, so
  they pass a `plugin/.mcp.json` that pins a version of `skforecast-ai-mcp`
  that does not exist yet, and that plugin would not start.
- **Scheduled check only**, no GitHub webhook. The directory looks at
  `main` about every 6 hours; **Check for new commits** on the page of the
  plugin does it at once.

So, in every release, once the release branch is merged into `main`:

1. Open the plugin from **Submissions** in the portal, select **Check for
   new commits** and wait for the scan of the new commit.
2. A launcher with a pinned package (`Runs a pinned npx or uvx package`) is
   held for a reviewer of Anthropic, possibly in every version. When the
   version passes, select **Publish**. Until then the listing keeps serving
   the previous version.

Both settings can be changed in the **Settings** tab of the plugin.

## Glama (step 9)

The server is listed in Glama (<https://glama.ai/mcp/servers/skforecast/skforecast-ai>),
claimed through `glama.json`, which names the maintainers by their GitHub
user: Glama gives the listing of a repository of an organization only to
them. awesome-mcp-servers lists a server only when its Glama listing
starts the server and lists its tools.

Glama builds a Docker image from a spec written in its web, not in this
repository (**Dockerfile** in the admin of the listing):

| Field | Value |
|:--|:--|
| Python version | `3.13` |
| Build steps | `["uv run --no-project --with skforecast-ai-mcp skforecast-ai-mcp --help"]` |
| CMD arguments | `["mcp-proxy", "--", "uv", "run", "--no-project", "--with", "skforecast-ai-mcp", "skforecast-ai-mcp", "--allow-dir", "/tmp"]` |
| Environment variables JSON schema | `{"type": "object", "properties": {}, "required": []}` |
| Placeholder parameters | `{}` |

The other fields keep their defaults. Why it is written this way:

- Glama refuses `uvx` in the command and asks for `uv run`; `--with`
  makes the same temporary environment. `--no-project` is needed because
  Glama runs the command in a clone of this repository, whose
  `pyproject.toml` would make `uv run` install `skforecast-ai` from the
  source instead of the package of PyPI.
- The build step fills the cache of uv in the image, so the server does
  not download its packages (67 on Linux) when it starts.
- The directory is fixed: Glama sets no `CLAUDE_PROJECT_DIR`, and the
  server needs one.
- The package has no version, so every build takes the latest one of
  PyPI and the spec does not change in a release. The commit that Glama
  pins in the clone does not matter for the same reason.
- Glama read `--allow-dir` from `server.json` and proposed it as an
  environment variable. It is an argument, so the schema stays empty.

A release in Glama is a snapshot of a successful build: **Deploy** builds
the image and starts the server, then **Make Release** publishes it with a
version. That version is Glama's, not the one of the package: for 0.5.0
Glama refused `0.5.0` and published the release as `0.1.1`. It does not
matter, since the image takes the latest package of
PyPI. Repeating it after a release of the package is optional; the
listing stays valid without it.

## Publishing to PyPI by hand

Only when the workflow cannot be used. It needs a token of each project
and `build` and `twine` in the environment. `skforecast-ai` goes first:
the launcher pins its version.

```bash
# skforecast-ai, from the root of the repository
rm -rf dist build skforecast_ai.egg-info
python -m build
python -m twine check --strict dist/*
python -m twine upload dist/*

# The launcher (user __token__, password the token of the project)
cd packages/skforecast-ai-mcp
rm -rf dist build skforecast_ai_mcp.egg-info
python -m build
python -m twine check --strict dist/*
python -m twine upload dist/*
```

`dist/` is removed first because twine uploads every file in it, and the
files of a version already on PyPI make the upload fail. Each upload takes
the `dist/` of the directory it runs in: check the directory first.

To finish an upload of the workflow that stopped halfway, upload the
missing file from the artifact of its run instead of building it again,
so that the files of the version all come from the same build:

```bash
gh run download <run id> -n dist -D <empty directory>
python -m twine upload <empty directory>/<project>/<missing file>
```
