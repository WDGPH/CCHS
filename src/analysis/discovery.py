"""Exploratory hypothesis tests for prevalence changes between annual cycles."""

from math import erfc, isfinite, sqrt

import numpy as np
import pandas as pd

from src.analysis.domains import is_nonresponse_label
from src.data.harmonizer import get_comparable_response_codes, normalize_response_code


def scan_cycle_changes(results, cycles, crosswalk, cycle_variable_info):
    """Return tested contrasts and the size of the multiple-testing family.

    Estimates use independently sampled cycles and a normal approximation with
    the sum of their bootstrap variances. The Benjamini–Yekutieli adjustment
    treats untestable contrasts as having a p-value of one.
    """
    first, last = cycles
    eligible = results["CYCLE"].isin(cycles)
    if "Comparison permitted" in results:
        eligible &= results["Comparison permitted"].eq(True).fillna(False)
    pair_results = results.loc[eligible]
    comparisons = []
    family_size = 0

    for variable, estimates in pair_results.groupby("Variable", sort=False):
        categories = get_comparable_response_codes(
            variable, cycles, crosswalk, cycle_variable_info,
        )
        if not categories:
            continue

        estimates = estimates.assign(Code=estimates["Value"].map(normalize_response_code))
        estimates = estimates.drop_duplicates(["CYCLE", "Code"], keep=False)
        usable = estimates.loc[estimates["Release Category"].isin(["A", "E"])]
        by_code = usable.set_index(["CYCLE", "Code"])[
            ["Prevalence", "Variance", "Release Category"]
        ].to_dict("index")

        for label, (first_code, last_code) in categories.items():
            if is_nonresponse_label(label):
                continue
            family_size += 1
            before = by_code.get((first, first_code))
            after = by_code.get((last, last_code))
            if before is None or after is None:
                continue

            estimates_and_variances = [
                before["Prevalence"], after["Prevalence"], before["Variance"], after["Variance"],
            ]
            if not all(pd.notna(value) and isfinite(value) for value in estimates_and_variances):
                continue
            earlier, later, earlier_variance, later_variance = estimates_and_variances
            variance = earlier_variance + later_variance
            if min(earlier_variance, later_variance) < 0 or not isfinite(variance) or variance <= 0:
                continue
            change = later - earlier
            standard_error = sqrt(variance)
            comparisons.append({
                "Variable": variable,
                "Response": label,
                "Earlier cycle": first,
                "Later cycle": last,
                "Earlier prevalence (%)": earlier,
                "Later prevalence (%)": later,
                "Change (pp)": change,
                "SE of change (pp)": standard_error,
                "Earlier release flag": before["Release Category"],
                "Later release flag": after["Release Category"],
                "p-value": erfc(abs(change) / standard_error / sqrt(2)),
            })

    tested = pd.DataFrame(comparisons)
    if tested.empty:
        return tested, family_size

    tested = tested.sort_values("p-value", kind="stable", ignore_index=True)
    ranks = np.arange(1, len(tested) + 1)
    harmonic_sum = sum(1 / rank for rank in range(1, family_size + 1))
    scaled = tested["p-value"].to_numpy() * family_size * harmonic_sum / ranks
    tested["Adjusted p-value (BY)"] = np.minimum.accumulate(scaled[::-1])[::-1].clip(0, 1)
    return tested, family_size
