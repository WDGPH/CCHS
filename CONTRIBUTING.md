# Contributing to the CCHS Bootstrap Analysis Tool

Thank you for your interest in contributing! This project is open source under the
MIT license, and contributions of all kinds are welcome — bug reports, feature
requests, documentation improvements, and code.

## Reporting Issues

- Please use [GitHub Issues](https://github.com/WDGPH/CCHS/issues) to report bugs or request enhancements.
- When reporting a bug, include steps to reproduce, what you expected, what happened,
  and your environment (OS, Python version).
- For security-sensitive issues, do **not** open a public issue — follow the process
  in [SECURITY.md](SECURITY.md) instead.

## Development Setup

This project uses [uv](https://astral.sh/uv) for dependency management.

```bash
uv sync --locked --dev        # create .venv from uv.lock, including test tools
uv run streamlit run app.py   # run the app locally
uv run pytest -q              # run synthetic-data tests
```

Authoritative dependencies live in `pyproject.toml` (and `uv.lock`). Add a package
with `uv add package_name` and commit the updated manifest and lock file.

## Submitting Changes

1. **Fork** the repository and clone your fork.
2. **Create a branch** for your work:
   ```bash
   git checkout -b feature/your-feature-name
   ```
3. **Make your changes**, following the existing project structure. Application code
   lives under `app.py`, `config/`, and `src/`; supporting scripts live under `scripts/`.
4. **Test locally** with `uv run pytest -q` and ensure existing functionality still works.
5. **Commit** with clear, descriptive messages:
   ```bash
   git commit -m "Add feature: short description"
   ```
6. **Push** your branch to your fork and **open a pull request** against the main
   repository. Include a summary of your changes and any relevant context.

## Code Style

For each analytical change, document the exact method, primary source and section,
assumptions, and validation evidence in
[the methodology guide](bootstrap_analysis_documentation.md). Distinguish
survey-provider requirements from application choices. Validate estimator changes
against a hand calculation or an independent implementation with explicit variance
settings; state any remaining provider-specific checks. Keep each issue in its own
commit. Use synthetic fixtures and keep local variable dictionaries, survey records,
and generated analysis data out of commits.

- Follow [PEP 8](https://peps.python.org/pep-0008/) for Python code.
- Use clear, descriptive variable and function names.
- Add docstrings and comments only where the intent is non-obvious.
- Keep code modular and avoid duplicating logic.

> Note: this project does not currently pin an autoformatter or linter in
> `pyproject.toml`. If you use one locally (e.g. `ruff` or `black`), keep changes
> scoped to the lines you are editing so diffs stay reviewable.

## Documentation changes

Edit Markdown and API docstrings in this repository. Run the strict documentation
build in the [project overview](https://github.com/WDGPH/CCHS#documentation-site) before submitting a change.
The hub owns shared styling and publication; keep local preview configuration
compatible with the locked documentation dependencies.

## Crosswalk corrections

Add reviewed variable matches to `harmonization/crosswalk_overrides.json`.
Each key is a variable from the reference cycle (currently 2024). Its value
maps earlier cycle years to the correct variable name or to `null` when there
is no comparable variable. For example, using synthetic variable names:

```json
{
  "EXAMPLE_CURRENT": {
    "2021": "EXAMPLE_OLD",
    "2022": null
  }
}
```

In the PR, cite documentation that can be shared and explain why the variables
measure the same concept or why an existing match should be cleared. Review
the question wording, eligible population, and response categories. If a
variable is already mapped to another concept in that cycle, review both
matches and correct or clear the conflicting mapping in the same PR. See the
[third-party metadata policy](THIRD_PARTY_DATA.md) for what can be contributed.

With your local cycle dictionaries in place, regenerate the crosswalk and
categories, then rebuild any affected precomputed cycles:

```bash
uv run python scripts/build_crosswalk.py
uv run python scripts/harmonize_categories.py
uv run python scripts/precompute_cycles.py --cycles 2021 2022
```

Include the corrections and any corresponding, reviewed changes to the
crosswalk and categories in the PR. Check that the lookup diff is scoped to
the intended changes. Keep cycle dictionaries and precomputed files local.

## Contact

For questions that are not suited to a public issue, you can reach the maintainer at
innovation@wdgpublichealth.ca.
