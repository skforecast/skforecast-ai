# Tools

Development scripts. They are not part of the skforecast-ai package.

| Path | Purpose |
|:-----|:--------|
| [`ai/`](ai/) | Syncs the AI assets from skforecast and checks the context sent to the LLM. See its README. |
| [`docs/`](docs/) | Scripts used to build and maintain the documentation (see below). |
| [`mcp/`](mcp/) | Checks the MCP server with a real agent (headless Claude Code sessions) and keeps the reviewed reports of the last release and of the one in development. Manual, pre-release. See its README. |
| [`release/`](release/) | `publish_pypi.py`: the checks of `.github/workflows/publish-pypi.yml` (version, release, contents of the distributions, index). Its `release` check also runs locally before creating a GitHub release. `build_desktop_extension.py`: builds the extension of the Claude desktop application. See `packages/README.md`. |
| [`perf/`](perf/) | Parity and timing scripts for performance and cleanup changes. See its README. |

## docs/

| Path | Purpose |
|:-----|:--------|
| [`home_page/`](docs/home_page/) | Generates the data and social card of the documentation home page, the data of the animations in `docs/animations/` and the GIF of a real agent session. See its README. |
| [`how_it_works/`](docs/how_it_works/) | Generates the light and dark "How it works" diagram of the README and the user guides. |
| [`hooks/`](docs/hooks/) | MkDocs hooks, loaded from `mkdocs.yml`. `page_meta.yml` holds the search engine title and description of every page; `python tools/docs/hooks/page_meta.py` checks them (CI runs it on pull requests that touch the docs). |
| `robots.txt` | robots.txt of the site, with the sitemap of the stable release. Copied by hand to the root of the branch that Netlify publishes. |
| `_redirects` | Redirect rules of the site, read by Netlify: the root answers with a 301 to the stable release (`!` forces it over the `index.html` that `mike set-default` writes). Copied by hand to the root of the branch that Netlify publishes, where `mike deploy` keeps it. Update it if the default version is no longer `stable`. |
| `check_release_notes.py` | Reports, for the version in development of `docs/releases/releases.md`, the undefined link references, the entries over the length ceiling and those without a pull request link. Used by the `release-note` skill. |
| `check_published_links.py` | Reports the broken links and anchors of a published version of the website. Run it after every `mike deploy` (see [Broken links](#broken-links)). |

### Broken links

`check_published_links.py` requests every link of the pages of a published
version, and looks for the anchor of those that point to ai.skforecast.org.
Run it after every `mike deploy`, once Netlify has published the version
(without a version it checks `stable`):

```bash
python tools/docs/check_published_links.py 0.6.0
```

It takes less than a minute, and lists each link with the pages that contain
it:

- Broken: fix the link in `docs/` (or in the docstring, for an API page) and
  deploy the version again. The exit code is 1.
- Not verified: the site blocks automated requests or does not answer at the
  moment, or this machine lost the connection. Open the link in a browser if
  in doubt; the exit code does not change.

The exit code is also 1 when a page of the version itself could not be read
(listed with `in sitemap.xml`): its links were not checked, so run the script
again.

Its tests use a local server instead of the network:

```bash
python -m pytest tools/docs/test_check_published_links.py -q -p no:cacheprovider
```
