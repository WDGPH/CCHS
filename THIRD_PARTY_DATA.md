# Third-Party Data and Metadata

## CCHS respondent data and bootstrap weights

This repository does not distribute CCHS respondent-level data, bootstrap
weights, or derived respondent-level datasets. Each organization must obtain and
use its files under its own authorization and applicable Statistics Canada or
provincial data-sharing terms.

The MIT license in this repository applies to project code. It does not grant
rights to CCHS microdata supplied separately by an analyst or organization.

## CCHS harmonization metadata

`harmonization/crosswalk.json` and `categories.json` are WDGPH's working
harmonization lookups for the 2021–2024 annual cycles. They contain variable
identifiers, cycle mappings, response codes, and harmonized option labels.
The per-cycle `harmonization/CCHS_<year>.json` extracts contain codebook
descriptions and cycle-specific metadata. Each organization generates those
Git-ignored files from the codebooks it is authorized to use.

> Adapted from Statistics Canada, Canadian Community Health Survey (CCHS),
> Annual Component, 2021–2024, cycle-specific Data Dictionary and Frequencies
> documentation. This does not constitute an endorsement by Statistics Canada
> of this product.

The lookup snapshot comes from WDGPH's annual-cycle working files. Exact
editions and checksums of the source codebooks were not recorded. The
repository also tracks individual reviewed corrections in
`harmonization/crosswalk_overrides.json`. Include a shareable source and
rationale for corrections in the PR.

The reviewed overrides keep the 2021 source renames from `GEN_005` and
`GEN_015` to `GEN_01` and `GEN_05`. The questionnaire sections are
`GEN_Q005` and `GEN_Q015` in 2021 and `GEN_Q01` and `GEN_Q05` in 2024.
The local dictionaries confirmed that the previous ice hockey, Pap test, and
eating-disorder mappings pointed to different survey questions in the flagged
cycles. Those mappings are cleared. The source rename record supports a
separate review of questionnaire wording and survey scope.
[2021 annual questionnaire](https://www23.statcan.gc.ca/imdb/p3Instr.pl?Function=assembleInstr&Item_Id=1293153)
and [2024 annual questionnaire](https://www23.statcan.gc.ca/imdb/p3Instr.pl?Function=assembleInstr&Item_Id=1532313).

The corrected snapshot repairs the split `ALWDVDLY` identifier using the
2023 dictionary and the 2023–2024 survey column schemas. The intermediate
`LSM_01` scale markers are represented by their numeric scores. The numeric
range for `HWT_05B` is excluded from the discrete options. Its valid-skip and
not-stated values remain in the separate missing-code mapping. The published
2023 dictionary confirms the range. The 2022 public-use dictionary available
locally omits the variable, so truncated 2022 and 2024 values were withheld
from the range comparison.

[2023 rounded master-file dictionary, pages 42, 44 and 165](https://communitydata.ca/sites/default/files/CCHS_2023_Data_Dictionary_%28rounded_frequencies%29.pdf)
and [2024 annual questionnaire, life satisfaction measures](https://www23.statcan.gc.ca/imdb/p3Instr.pl?Function=assembleInstr&Item_Id=1532313).


To regenerate these files, see [Adding a New CCHS Cycle](ADDING_A_CYCLE.md):

- `scripts/extract_codebook.py` parses variable names, concept descriptions,
  and answer-category tables out of a local
  `codebooks/CCHS_<year>_DataDictionary_Freqs.pdf` (also Git-ignored) into
  `harmonization/CCHS_<year>.json`. PDF text extraction can introduce ligature
  artifacts in descriptions (e.g. "file" rendered as "ﬁle") and is not
  guaranteed to produce perfect category mappings - review output before use.
- `scripts/build_crosswalk.py` creates automatic mappings for matching variable
  codes with a unique matching description. It reports tied descriptions and
  competing source claims. A renamed variable needs an explicit reviewed
  override. Unresolved mappings are recorded as `null`. Multi-Cycle Trends
  checks the selected cycles’ descriptions and response categories before it
  loads their mapped columns.
- `scripts/harmonize_categories.py` builds `categories.json` from the crosswalk.
  It canonicalizes complete labels such as “Yes”, “No”, and standard
  nonresponse variants. Longer options retain their wording. When multiple
  codes in one concept and cycle would share a label, the script keeps each
  code visible and reports the concept, cycle, source variable, and codes
  on stderr. Review those findings against the source before publishing.

None of these generated files contain respondent records, frequencies, or
weights - only variable-level metadata. Before relying on them, or
redistributing your own generated copies, confirm they remain consistent with
your codebook's source documentation and the terms under which your
organization obtained it.

Primary survey documentation is available from Statistics Canada:

- Canadian Community Health Survey (CCHS) - Annual Component, Statistics
  Canada Survey number 3226
- <https://www.statcan.gc.ca/en/survey/household/3226>
- <https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&SDDS=3226>

If your codebook was sourced from a Statistics Canada Public Use Microdata
File (PUMF) release, that documentation is covered by the Statistics Canada
Open Licence, and the following acknowledgment applies to any metadata you
derive from it and choose to redistribute:

> Adapted from Statistics Canada, Canadian Community Health Survey (CCHS),
> Annual Component, cycle-specific Data Dictionary and Frequencies
> documentation. This does not constitute an endorsement by Statistics Canada
> of this product.

Note that CCHS PUMF releases use a smaller, disclosure-controlled variable
set than the full annual-component share file (for example, StatCan's 2022
PUMF data dictionary lists roughly 255 variables, versus several hundred in
a typical share-file extract), so a PUMF-derived cycle file will not match
one generated from a share-file codebook variable-for-variable.

## Geographic lookup metadata

The geographic lookup files contain public names, classifications, and codes
used for interface labels and filtering. They contain no CCHS respondent
records. They are adapted third-party data and are not licensed solely under
the repository's MIT license.

### Ontario census subdivisions

`harmonization/ontario_csd_lookup.json` is an Ontario subset and JSON adaptation
of Statistics Canada's:

- [2021 Census Geographic Attribute
  File](https://www12.statcan.gc.ca/census-recensement/2021/geo/aip-pia/attribute-attribs/index2021-eng.cfm)
- Reference date: January 1, 2021
- Release date: February 9, 2022
- Retrieved: July 29, 2026
- Licence: [Statistics Canada Open
  Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence)

The repository file contains 577 Ontario census-subdivision records keyed by
seven-digit SGC code. It retains Statistics Canada census-subdivision names and
type abbreviations.

Required source acknowledgment:

> Adapted from Statistics Canada, 2021 Census Geographic Attribute File,
> reference date January 1, 2021. This does not constitute an endorsement by
> Statistics Canada of this product.

### Ontario official municipalities

`harmonization/ontario_official_municipalities.json` is an adapted subset of the
Ontario Ministry of Municipal Affairs and Housing:

- [Municipalities dataset, including the "List of municipalities"
  resource](https://data.ontario.ca/en/dataset/municipalities)
- Source-file date: May 26, 2026
- Catalogue update date: June 3, 2026
- Retrieved: July 29, 2026
- Licence: [Open Government Licence – Ontario,
  version 1.0](https://www.ontario.ca/page/open-government-licence-ontario)

The source dataset provides municipality name, municipal status, and geographic
area. The repository file contains all 414 lower-tier and single-tier records
from the pinned source and adds Statistics Canada census-subdivision codes and
normalized names. The 30 upper-tier source records are excluded because they
are not census subdivisions. This is therefore a value-added join rather than
an unmodified copy of the Ontario resource. The Statistics Canada acknowledgment
above also applies to the incorporated codes and names.

Required Ontario source acknowledgment:

> Contains information licensed under the Open Government Licence – Ontario.

### Reproducibility

The lookups were regenerated on July 29, 2026, replacing earlier JSON whose
exact source snapshots had not been recorded. Exact source URLs, dates, SHA-256
checksums, output checksums, record counts, and the transformation summary are
stored in `harmonization/geographic_lookup_provenance.json`.

Regenerate and verify the files with:

```bash
uv run python scripts/generate_geographic_lookups.py
uv run pytest -q tests/test_geographic_lookups.py
```

The generator pins both downloads by checksum, repairs a documented encoding
defect in the current Ontario CSV, rejects missing or ambiguous matches, and
records explicit cross-vintage name overrides. To adopt a newer Ontario source
or future Statistics Canada geography, update the source URL, checksum, dates,
and any reviewed name mappings together.

## Codebook PDFs

Codebook PDFs are local inputs used by the extraction scripts and are not
distributed. `codebooks/*.pdf` is Git-ignored. Analysts must obtain codebooks
from an authorized source and comply with the source terms.
