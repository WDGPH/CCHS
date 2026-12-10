# CCHS Bootstrap Analysis Tool

[![CI](https://github.com/WDGPH/CCHS/actions/workflows/ci.yml/badge.svg)](https://github.com/WDGPH/CCHS/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-PHIZ-blue)](https://docs.phiz.ca/cchs/)
[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/WDGPH/CCHS)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A local Streamlit application for public health analysts and epidemiologists who
work with Canadian Community Health Survey (CCHS) data. It supports geographic
filtering, bootstrap prevalence estimates, CCHS release-quality indicators,
age-stratified analysis, exports, and comparisons across annual cycles.

> **Project status:** This is a public-health-unit analytical tool under active
> validation. It is not an official Statistics Canada product. Analysts remain
> responsible for following their CCHS data-sharing agreements, organizational
> privacy policies, and applicable release standards.

Full documentation, including the methodology and code reference, is published
at <https://docs.phiz.ca/cchs/>.

## Analysis modes

- **Single Cycle** calculates estimates for one CCHS year.
- **Multi-Cycle Trends** calculates each selected year independently and compares
  the resulting estimates across years.
- **Cycle Pooling** combines two or more selected years into one average-period
  estimate to improve precision for small geographic populations.

Multi-Cycle Trends does **not** pool respondent-level records or weights across
cycles. Cycle Pooling is a separate workflow with explicit pooled-weight,
variance, harmonization, and completeness checks.

Supported configurations currently include CCHS 2021, 2022, 2023, and 2024.

## Reviewed cross-cycle comparisons

Multi-Cycle Trends shows a comparability decision alongside each indicator. The
first reviewed indicators are self-rated general and mental health for
province-wide Ontario adults. The 2023–2024 comparison is approved within this
scope. Comparisons that include 2022 require a verified adult-only population.
The review records the 2021 variable renames and withholds comparisons across
the questionnaire redesign. Census subdivision comparisons are withheld pending
a reviewed boundary concordance. Per-cycle estimates remain available.

The [indicator comparability lookup](harmonization/indicator_comparability.json)
records the source variables, editions, restrictions, and rationale. Exports
include the lookup version and scope. The review uses the [2023 CCHS target
population](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1496481)
and [Statistics Canada's census geography changes](https://www150.statcan.gc.ca/n1/pub/92f0009x/92f0009x2021001-eng.htm).

## Combine response categories

In a variable's detailed results, open **Combine response categories**. Select
two or more response codes and enter a label for the combined category. The
table and chart update with recalculated estimates, confidence intervals, and
applicable release flags. Use **Download recalculated results (CSV)** to export
the grouped results with their source codes. In Multi-Cycle Trends, use the
controls inside the detailed results for each cycle.

## Bring your own data

The repository does not distribute CCHS respondent data, bootstrap weights, or
codebook PDFs. Public health units run the application locally with files they
are authorized to use.

Place cycle files under `data/` using this convention:

```text
data/
├── hs2021_on_distr.parquet
├── hs2021_on_bootwt.parquet
├── hs2022_on_distr.parquet
├── hs2022_on_bootwt.parquet
├── hs2023_on_distr.parquet
├── hs2023_on_bootwt.parquet
├── hs2024_on_distr.parquet
└── hs2024_on_bootwt.parquet
```

Main files must include `ONT_ID`, `WTS_S`, and the variables being analyzed.
Bootstrap files must include `ONT_ID` and replicate-weight columns beginning with
`BSW`. The application validates one-to-one joins. Multi-cycle trend processing
also attaches the cycle year to both frames so identifiers cannot cross-join
between years.

`data/` and local codebook PDFs are Git-ignored. Do not commit CCHS microdata,
derived respondent-level files, bootstrap weights, or codebooks.

The repository includes `harmonization/crosswalk.json` and `categories.json`
for 2021–2024. They link variable identifiers across years and map response
codes to harmonized option labels. Obtain the cycle codebooks separately and
generate the local, Git-ignored `harmonization/CCHS_<year>.json` files for
variable descriptions and cycle-specific metadata. To rebuild the lookups, see
[Adding a New CCHS Cycle](ADDING_A_CYCLE.md) and
[Third-party data and metadata](THIRD_PARTY_DATA.md).

## Install and run locally

Requirements:

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)

```bash
git clone https://github.com/WDGPH/CCHS.git
cd CCHS
uv sync --locked
uv run streamlit run app.py
```

Open <http://127.0.0.1:8501>.

`pyproject.toml` and `uv.lock` are the authoritative dependency files. This
project intentionally does not maintain `requirements.txt`.

The committed `.streamlit/config.toml` binds the application to localhost and
disables Streamlit usage-statistics collection. Routine analysis reads local
files and performs calculations locally.

## Multi-cycle trend workflow

1. Select **Multi-Cycle Trends**.
2. Choose two or more cycles.
3. Select geography and inclusion filters.
4. Choose variables available across the selected cycles.
5. Run the analysis.
6. Review cycle-specific estimates, confidence intervals, release flags, and
   trend charts.

Harmonized names make equivalent variables easier to compare, but analysts must
still confirm that concepts and response categories are comparable across years.
The generated crosswalk uses automated matching and requires subject-matter
review.

## Cycle-pooling workflow

1. Select **Cycle Pooling** and choose at least two cycles.
2. Apply the same geography, inclusion, and age settings to every cycle.
3. Choose variables available across all selected cycles.
4. Run the analysis and review the single pooled estimate, confidence interval,
   release flag, and combined unweighted sample size.

Pooling enforces the common minimum age across selected cycles: 12+ for
2021–2022, and 18+ whenever 2023 or 2024 is included. Complete numeric respondent
ages are required. A selected cycle must retain records after this restriction.
Selections crossing the 2022 redesign require an explicit analyst compatibility
review. Geographic filtering across 2016 and 2021 census vintages also requires
review of boundaries and codes. The review is scoped to the selected cycles and
filters; it does not certify that the survey concepts are comparable. Population
scope and review status are included in pooled exports.

These age and design requirements follow Statistics Canada's methodology for
[2022](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1383236) and
[2023](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&Id=1496481).

For `K` selected annual cycles, every main and bootstrap weight is scaled by
`1 / K`. Weighted populations therefore represent the average annual population
over the selected period, not the sum of annual populations. Prevalence is a
population-weighted average-period estimate.

Cycles are treated as independent samples for variance estimation. Replicates
replace one cycle's scaled weights at a time, and the resulting cycle-specific
variance contributions are summed. Replicate numbers from different annual
files are not treated as paired or correlated.

Pooling stops when a selected cycle has no records after filtering, replicate
weights are missing or invalid, or category mappings are only partially
harmonized. Cycle-specific data-dictionary categories are used ahead of the
generated category file so incomplete generated mappings do not block otherwise
compatible cycles. Equivalent label spellings use a shared category identity;
malformed labels and duplicate labels for distinct codes stop pooling until the
dictionary has been reviewed. Pooling increases sample size but does not repair a change in survey
concept, collection method, geography, or target population. Analysts must
confirm that the selected cycles and variables are substantively comparable and
that an average-period estimate is appropriate.

## Statistical outputs

For each variable value, the tool reports:

- weighted prevalence and population
- unweighted numerator and denominator
- bootstrap variance and standard error
- confidence interval using the documented CCHS `z = 2.0` convention
- coefficient of variation
- CCHS 2022+ A/E/F release category and action

Release flags are displayed by default for supported 2022+ cycles. Analysts
should suppress category F estimates and apply their organization's complete
review and rounding process before publication.

See:

- [Bootstrap analysis methodology](bootstrap_analysis_documentation.md)
- [CCHS 2024 data-quality standards](docs/CCHS_2024_Data_Quality_Standards.md)
- [Privacy and security overview](docs/CCHS_Data_Privacy_Security_Guide.md)

## Precomputing harmonized files

Precomputing can improve local performance without changing the statistical
method:

```bash
uv run python scripts/precompute_cycles.py
uv run python scripts/precompute_cycles.py --validate-only
```

Generated files remain under `data/precomputed/` and are ignored by Git. Metadata
is stored as JSON. The app loads source data when the saved cache format or the
selected cycle's crosswalk mappings change. Run
`uv run python scripts/precompute_cycles.py` to rebuild the local cache.

## Adding a cycle

See [Adding a New CCHS Cycle](ADDING_A_CYCLE.md). Codebook extraction uses the
declared `pypdf` dependency:

```bash
uv run python scripts/extract_codebook.py
```

Review all extracted descriptions, categories, and generated crosswalk mappings
before analytical use.

## Development

Install the locked development environment and run the synthetic-data test suite:

```bash
uv sync --locked --dev
uv run pytest -q
uv run python -m compileall -q app.py config scripts src
```

Tests and continuous integration do not require CCHS data.

## Documentation site

Documentation source stays in this repository. The [PHIZ documentation hub](https://docs.phiz.ca/cchs/)
provides the shared presentation, version selection, search, and publication.
The Streamlit application continues to run locally as described above.

Build or serve the source documentation with the locked environment:

```bash
uv sync --locked --group docs
uv run --locked --group docs python -m mkdocs build --strict
uv run --locked --group docs python -m mkdocs serve
```

Open <http://127.0.0.1:8000> for the local Material preview. The hub applies its
shared theme when building these same pages. Pull requests and pushes to `main`
run the strict documentation check; this repository does not publish a docs site.

### Notify the documentation hub

When `DOCS_HUB_NOTIFY_ENABLED` is true, the no-checkout notification workflow
uses `DOCS_HUB_TRIGGER_TOKEN` only to dispatch the hub's fixed workflows.
Documentation builds do not receive that credential. Manual notification requests
both a development build and release reconciliation; the hub controls publication.

Pushes to `main` request a full hub build that updates `latest`. Creation or
updates of stable `vX.Y.Z` tags, and deletion of those tags, request release
reconciliation. The hub proposes release-lock changes for review and builds the
complete candidate before a maintainer merges it. The current manual is selected
by the hub release lock; a tag notification does not select it automatically.

A reused or deleted older tag may have a workflow without this notifier. After
changing historical tags, run **Notify documentation hub** from `main`, or run the
hub's **Propose documentation releases** workflow with `source_repo=WDGPH/CCHS`.
Review corrected or withdrawn versions in the resulting hub pull request.
Notifications use fixed hub workflows on `main`; they do not check out source
code or pass credentials to documentation builds. There is no polling workflow.

## Repository structure

```text
app.py                 Streamlit entry point
config/                Application and analysis settings
src/analysis/           Bootstrap and quality calculations
src/data/               Loading, harmonization, and preprocessing
src/ui/                 Streamlit interface components
harmonization/          Cycle metadata, crosswalks, and lookup tables
scripts/                Local conversion and precompute utilities
tests/                  Synthetic-data tests
```

## Data and metadata provenance

See [Third-party data and metadata](THIRD_PARTY_DATA.md). The repository's MIT
license applies to project code; it does not replace the terms governing CCHS
data or third-party metadata.

## Contributing and security

- [Contributing guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)

## License

Project code is licensed under the [MIT License](LICENSE).
