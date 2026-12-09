"""Align cross-cycle prevalence results by their codebook response identity."""

import unicodedata

import pandas as pd

from src.analysis.comparability import PERMITTED
from src.data.harmonizer import resolve_response_code
from src.analysis.domains import is_nonresponse_label


CATEGORY_ID = "Category ID"
CATEGORY_LABEL = "Comparable category"
CATEGORY_STATUS = "Category comparison status"


def _identity(label):
    # Preserve punctuation because it can distinguish thresholds and ranges.
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def annotate_trend_categories(results, cycles, crosswalk, cycle_metadata):
    """Attach comparison identities without changing the source response codes."""
    results = results.copy()
    results["Source variable"] = pd.Series(pd.NA, index=results.index, dtype="string")
    results[CATEGORY_ID] = pd.Series(pd.NA, index=results.index, dtype="string")
    results[CATEGORY_LABEL] = pd.Series(pd.NA, index=results.index, dtype="string")
    results[CATEGORY_STATUS] = "Unresolved category"

    for variable, rows in results.groupby("Variable"):
        dictionaries = {}
        descriptions = set()
        for cycle in cycles:
            source = crosswalk.get(variable, {}).get(cycle)
            cycle_rows = rows.loc[rows["CYCLE"].eq(cycle)]
            if source:
                results.loc[cycle_rows.index, "Source variable"] = source
            info = cycle_metadata.get(cycle, {}).get(source, {})
            description = info.get("description") or ""
            descriptions.add(_identity(description))
            labels = {**info.get("categories", {}), **info.get("missing_codes", {})}
            code_ids = {
                str(code): _identity(label) for code, label in labels.items()
                if isinstance(label, str) and any(char.isalnum() for char in label)
                and not is_nonresponse_label(label)
            }
            # Codebook labels shared by multiple codes are ambiguous.
            repeated = pd.Series(list(code_ids.values()), dtype=str)
            ambiguous = set(repeated[repeated.duplicated(keep=False)])
            code_ids = {code: category for code, category in code_ids.items() if category not in ambiguous}
            dictionaries[cycle] = (labels, code_ids, info, source)

        if len(descriptions) != 1 or "" in descriptions or len(dictionaries) < 2:
            results.loc[rows.index, CATEGORY_STATUS] = "Comparable codebook descriptions are unavailable"
            continue
        shared = set.intersection(*(set(entries[1].values()) for entries in dictionaries.values()))
        first_labels, first_ids, _, _ = dictionaries[min(dictionaries)]
        canonical = {identity: first_labels[code] for code, identity in first_ids.items()}
        for cycle, (labels, code_ids, info, source) in dictionaries.items():
            cycle_rows = rows.loc[rows["CYCLE"].eq(cycle)]
            resolved = cycle_rows["Value"].map(
                lambda value: resolve_response_code(
                    value, labels, preserve_padding=info.get("preserve_padding", False)
                    or str(source).startswith("GEO"),
                )
            )
            nonresponse = resolved.map(labels).map(
                lambda label: isinstance(label, str) and is_nonresponse_label(label)
            )
            missing = nonresponse | cycle_rows["Value"].isna()
            results.loc[missing.index[missing], CATEGORY_STATUS] = "Missing or nonresponse"
            ids = resolved.map(code_ids)
            valid = ids.isin(shared) & ~ids.duplicated(keep=False)
            valid_rows = ids.index[valid]
            results.loc[valid_rows, CATEGORY_ID] = ids.loc[valid].astype("string")
            results.loc[valid_rows, CATEGORY_LABEL] = ids.loc[valid].map(canonical).astype("string")
            results.loc[valid_rows, CATEGORY_STATUS] = "Matched codebook category"

        identified = results.loc[rows.index].dropna(subset=[CATEGORY_ID])
        coverage = identified.groupby(CATEGORY_ID)["CYCLE"].nunique()
        complete = coverage.index[coverage.eq(len(set(cycles)))]
        partial = identified.loc[~identified[CATEGORY_ID].isin(complete)].index
        results.loc[partial, CATEGORY_STATUS] = "Estimate unavailable in a selected cycle"
    return results


def comparable_trend_rows(results):
    """Return rows keyed by category identity for side-by-side comparisons."""
    if CATEGORY_ID not in results:
        return results
    eligible = results[CATEGORY_ID].notna()
    if CATEGORY_STATUS in results:
        eligible &= results[CATEGORY_STATUS].eq("Matched codebook category")
    if PERMITTED in results:
        eligible &= results[PERMITTED].fillna(False)
    comparable = results.loc[eligible].copy()
    comparable["Value"] = comparable[CATEGORY_ID]
    comparable["Label"] = comparable[CATEGORY_LABEL]
    return comparable
