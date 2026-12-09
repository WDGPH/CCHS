import json

import pandas as pd
import pytest

from src.analysis.comparability import LOOKUP_PATH, annotate_indicator_review, review_indicator
from src.analysis.trend_categories import comparable_trend_rows


LOOKUP = json.loads(LOOKUP_PATH.read_text())
CROSSWALK = {
    variable: review["source_variables"] for variable, review in LOOKUP["indicators"].items()
}
ACTUAL = {
    cycle: {mapping[cycle]: variable for variable, mapping in CROSSWALK.items()}
    for cycle in ("2021", "2022", "2023", "2024")
}


@pytest.mark.parametrize("variable,cycles,age,geography,expected", [
    ("GEN_01", ["2023", "2024"], 18, False, ("Approved", True)),
    ("GEN_05", ["2023", "2024"], 18, True, ("Conditionally comparable", False)),
    ("GEN_01", ["2022", "2023"], 12, False, ("Conditionally comparable", False)),
    ("GEN_01", ["2022", "2023"], 18, False, ("Conditionally comparable", True)),
    ("GEN_01", ["2021", "2023"], 18, False, ("Withheld", False)),
    ("GEODVCSD", ["2022", "2023"], 18, False, ("Withheld", False)),
    ("UNKNOWN", ["2023", "2024"], 18, False, ("Unreviewed", False)),
])
def test_reviewed_rename_population_and_geography(variable, cycles, age, geography, expected):
    status, permitted, _ = review_indicator(variable, cycles, CROSSWALK, ACTUAL, age, geography, LOOKUP)
    assert (status, permitted) == expected
    assert CROSSWALK["GEN_01"]["2021"] == "GEN_005"


def test_comparison_uses_actual_source_mapping_and_exports_review_scope():
    results = pd.DataFrame({
        "Variable": ["GEN_01"] * 2, "CYCLE": ["2023", "2024"],
        "Category ID": ["yes"] * 2, "Comparable category": ["Yes"] * 2,
        "Value": [1, 2],
    })
    population = pd.DataFrame({"CYCLE": ["2023", "2024"], "AWCAGE": [18, 29]})
    reviewed = annotate_indicator_review(
        results, ["2023", "2024"], CROSSWALK, ACTUAL, population, False,
    )
    assert reviewed["Comparison permitted"].all()
    assert reviewed["Comparability lookup version"].unique().tolist() == [LOOKUP["version"]]
    assert reviewed["Comparison population"].unique().tolist() == ["Ages 18 and older"]
    assert comparable_trend_rows(reviewed)["Value"].tolist() == ["yes", "yes"]

    stale = annotate_indicator_review(
        results, ["2023", "2024"], CROSSWALK, {**ACTUAL, "2023": {"OLD": "GEN_01"}}, population, False,
    )
    assert len(stale) == 2
    assert comparable_trend_rows(stale).empty
    assert stale["Comparability reason"].str.contains("source mapping for 2023").all()


def test_lookup_documents_each_referenced_source():
    for review in LOOKUP["indicators"].values():
        assert review["concept_id"] and review["rationale"]
        assert all(cycle in review["source_variables"] for cycle in ("2021", "2022", "2023", "2024"))
        assert all(LOOKUP["sources"][source]["url"].startswith("https://") for source in review["sections"])



def test_indicator_review_withholds_incomplete_results_even_with_valid_source_metadata():
    population = pd.DataFrame({"CYCLE": ["2023", "2024"], "AWCAGE": [18, 29]})
    results = pd.DataFrame({"Variable": ["GEN_01"], "CYCLE": ["2024"]})
    reviewed = annotate_indicator_review(
        results, ["2023", "2024"], CROSSWALK, ACTUAL, population, False,
    )
    assert reviewed["Indicator comparability"].iloc[0] == "Withheld"
    assert not reviewed["Comparison permitted"].iloc[0]
