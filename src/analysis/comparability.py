"""Apply the reviewed scope for cross-cycle CCHS indicator comparisons."""

import json
from pathlib import Path

import pandas as pd


LOOKUP_PATH = Path(__file__).resolve().parents[2] / "harmonization" / "indicator_comparability.json"
STATUS = "Indicator comparability"
PERMITTED = "Comparison permitted"
REASON = "Comparability reason"


def review_indicator(variable, cycles, crosswalk, actual_mappings, minimum_age, geography_filtered, lookup):
    """Return the reviewed status, decision, and reason for the selected scope."""
    review = lookup["indicators"].get(variable)
    if not review:
        return "Unreviewed", False, "This indicator has no documented cross-cycle review."
    cycle_set = set(cycles)
    if len(cycle_set) < 2:
        return "Withheld", False, "A trend requires at least two analyzed cycles."
    if "trend" not in review["approved_uses"]:
        return "Withheld", False, review["rationale"]

    for cycle in cycles:
        source = review["source_variables"].get(cycle)
        if (not source or crosswalk.get(variable, {}).get(cycle) != source
                or actual_mappings.get(cycle, {}).get(source) != variable):
            return "Withheld", False, f"The actual source mapping for {cycle} has not been verified."

    if not cycle_set <= set(review["conditional_cycles"]):
        return "Withheld", False, "The selected cycles span a change in questionnaire wording or design."
    if geography_filtered:
        return "Conditionally comparable", False, "The pilot covers province-wide Ontario estimates."
    required_age = review["minimum_age"]
    if minimum_age is None or minimum_age < required_age:
        return "Conditionally comparable", False, f"Both populations must be verified as ages {required_age} and older."
    if cycle_set <= set(review["approved_cycles"]):
        return "Approved", True, review["rationale"]
    return "Conditionally comparable", True, f"Verified common age scope of {required_age}+ and province-wide geography."


def annotate_indicator_review(results, cycles, crosswalk, actual_mappings, data, geography_filtered):
    lookup = json.loads(LOOKUP_PATH.read_text(encoding="utf-8"))
    age_columns = [column for column in ("AWCAGE", "DHH_AGE") if column in data]
    minimum_age = None
    if age_columns and not data.empty and set(data["CYCLE"].unique()) == set(cycles):
        age = pd.to_numeric(data[age_columns].bfill(axis=1).iloc[:, 0], errors="coerce")
        if age.between(0, 125).all():
            minimum_age = age.min()

    results = results.copy()
    results["Comparability lookup version"] = lookup["version"]
    results["Comparison population"] = f"Ages {minimum_age:g} and older" if minimum_age is not None else "Age scope unverified"
    results["Comparison geography"] = "Filtered geography" if geography_filtered else "Ontario, province-wide"
    results["Indicator concept ID"] = results["Variable"].map(
        lambda variable: lookup["indicators"].get(variable, {}).get("concept_id")
    )
    results[STATUS] = "Unreviewed"
    results[PERMITTED] = False
    results[REASON] = ""
    for variable, rows in results.groupby("Variable"):
        status, permitted, reason = review_indicator(
            variable, cycles, crosswalk, actual_mappings, minimum_age, geography_filtered, lookup,
        )
        if permitted and set(rows["CYCLE"].unique()) != set(cycles):
            status, permitted, reason = "Withheld", False, "An estimate is unavailable in a selected cycle."
        results.loc[rows.index, STATUS] = status
        results.loc[rows.index, PERMITTED] = permitted
        results.loc[rows.index, REASON] = reason
    return results
