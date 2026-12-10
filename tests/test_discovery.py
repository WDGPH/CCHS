from math import erfc, sqrt

import pandas as pd
import pytest

from src.analysis.discovery import scan_cycle_changes


CYCLES = ("2023", "2024")


def test_scan_matches_labels_with_changed_codes_and_corrects_across_variables():
    crosswalk = {
        "OUTCOME": {"2023": "OLD", "2024": "NEW"},
        "ANOTHER": {cycle: "OTHER" for cycle in CYCLES},
        "CHANGED": {cycle: "CHANGED" for cycle in CYCLES},
    }
    metadata = {
        "2023": {
            "OLD": {"description": "Outcome", "categories": {
                "01": "Often", "02": "Never", "03": "Sometimes", "09": "Valid skip",
            }},
            "OTHER": {"description": "Another", "categories": {"1": "Yes", "2": "No"}},
            "CHANGED": {"description": "Changed", "categories": {"1": "<10", "2": "10 or more"}},
        },
        "2024": {
            "NEW": {"description": " outcome ", "categories": {
                "07": "OFTEN", "01": "Never", "03": "Sometimes", "09": "Valid skip",
            }},
            "OTHER": {"description": "Another", "categories": {"1": "Yes", "2": "No"}},
            "CHANGED": {"description": "Changed", "categories": {"1": ">10", "2": "10 or more"}},
        },
    }
    results = pd.DataFrame(
        [
            ("2023", "OUTCOME", 1., 30., 4., "A"),
            ("2024", "OUTCOME", 7., 45., 1., "E"),
            ("2023", "OUTCOME", 2., 35., 1., "A"),
            ("2024", "OUTCOME", 1., 34., 1., "A"),
            ("2023", "OUTCOME", 3., 30., 1., "A"),
            ("2023", "OUTCOME", 9., 5., 1., "A"),
            ("2024", "OUTCOME", 9., 21., 1., "A"),
            ("2023", "ANOTHER", 1., 47., 1., "A"),
            ("2024", "ANOTHER", 1., 51., 1., "A"),
            ("2023", "ANOTHER", 2., 53., 1., "A"),
            ("2024", "ANOTHER", 2., 49., 1., "F"),
        ],
        columns=["CYCLE", "Variable", "Value", "Prevalence", "Variance", "Release Category"],
    )
    changed = results.loc[results["Variable"].eq("ANOTHER")].assign(Variable="CHANGED")
    tested, family_size = scan_cycle_changes(
        pd.concat([results, changed]), CYCLES, crosswalk, metadata,
    )

    assert family_size == 5  # Includes one absent estimate and one suppressed estimate.
    assert tested["Response"].tolist() == ["Often", "Yes", "Never"]
    often, yes, never = tested.to_dict("records")
    harmonic_sum = sum(1 / rank for rank in range(1, 6))
    assert often["Change (pp)"] == 15.
    assert often["SE of change (pp)"] == pytest.approx(sqrt(5))
    assert often["Later release flag"] == "E"
    assert often["p-value"] == pytest.approx(erfc(15 / sqrt(10)))
    assert often["Adjusted p-value (BY)"] == pytest.approx(often["p-value"] * 5 * harmonic_sum)
    assert yes["Adjusted p-value (BY)"] == pytest.approx(yes["p-value"] * 5 * harmonic_sum / 2)
    assert never["Adjusted p-value (BY)"] == 1.


@pytest.mark.parametrize("variance", [float("nan"), float("inf"), -1.0, 0.0])
def test_scan_excludes_invalid_uncertainty_without_shrinking_family(variance):
    crosswalk = {"X": {cycle: "X" for cycle in CYCLES}}
    metadata = {
        cycle: {"X": {"description": "Question", "categories": {"1": "Yes"}}}
        for cycle in CYCLES
    }
    results = pd.DataFrame({
        "CYCLE": CYCLES, "Variable": ["X", "X"], "Value": [1, 1],
        "Prevalence": [33., 34.], "Variance": [variance, variance],
        "Release Category": ["A", "A"],
    })

    tested, family_size = scan_cycle_changes(results, CYCLES, crosswalk, metadata)

    assert family_size == 1
    assert tested.empty



def test_discovery_does_not_bypass_the_indicator_review():
    crosswalk = {"X": {cycle: "X" for cycle in CYCLES}}
    metadata = {
        cycle: {"X": {"description": "Question", "categories": {"1": "Yes"}}}
        for cycle in CYCLES
    }
    results = pd.DataFrame({
        "CYCLE": CYCLES, "Variable": ["X", "X"], "Value": [1, 1],
        "Prevalence": [20., 80.], "Variance": [1., 1.],
        "Release Category": ["A", "A"], "Comparison permitted": [False, False],
    })

    tested, family_size = scan_cycle_changes(results, CYCLES, crosswalk, metadata)

    assert tested.empty
    assert family_size == 0
