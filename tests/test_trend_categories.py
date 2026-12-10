from io import BytesIO

import pandas as pd

from src.analysis.comparison import create_comparison_summary
from src.analysis.trend_categories import annotate_trend_categories, comparable_trend_rows
from src.data.harmonizer import resolve_response_code
from src.utils.helpers import create_multi_cycle_excel, get_cycle_value_label, get_value_label


def test_category_swaps_keep_stable_prevalence_across_views_and_export():
    cycles = ["2023", "2024"]
    crosswalk = {"X": {"2023": "OLD", "2024": "NEW"}}
    metadata = {
        "2023": {"OLD": {"description": "Measured concept", "categories": {"01": "Yes", "02": "No"}}},
        "2024": {"NEW": {"description": "Measured concept", "categories": {"01": "No", "02": "Yes"}}},
    }
    results = pd.DataFrame({
        "Variable": ["X"] * 6, "CYCLE": ["2023"] * 3 + ["2024"] * 3,
        "Value": [1, 2, 3, 1, 2, 3], "Prevalence": [20., 80., 0., 80., 20., 0.],
    })
    aligned = annotate_trend_categories(results, cycles, crosswalk, metadata)
    assert aligned["Value"].tolist() == results["Value"].tolist()
    assert aligned["Source variable"].tolist() == ["OLD"] * 3 + ["NEW"] * 3
    assert aligned.loc[aligned["Value"].eq(3), "Category ID"].isna().all()
    plotted = comparable_trend_rows(aligned).pivot(index="Value", columns="CYCLE", values="Prevalence")
    assert plotted.loc["yes"].tolist() == [20., 20.]
    assert plotted.loc["no"].tolist() == [80., 80.]
    assert create_comparison_summary(aligned)["Change (pp)"].tolist() == [0., 0.]

    workbook = BytesIO(create_multi_cycle_excel(aligned, cycles))
    exported = pd.read_excel(workbook, sheet_name="Combined Results")
    summary = pd.read_excel(workbook, sheet_name="Comparison Summary")
    assert exported["Value"].tolist() == results["Value"].tolist()
    assert summary["Change (pp)"].tolist() == [0., 0.]


def test_code_resolution_honours_unambiguous_padding_and_identifier_padding():
    assert resolve_response_code(1, {"01": "Yes"}) == "01"
    assert resolve_response_code(9.999, {"09.999": "Not stated"}) == "09.999"
    assert resolve_response_code(1, {"01": "Yes", "1": "No"}) is None
    assert resolve_response_code("01", {"01": "Yes", "1": "No"}) == "01"
    assert resolve_response_code(1, {"01": "Place"}, preserve_padding=True) is None
    assert resolve_response_code(pd.NA, {"01": "Yes"}) is None
    assert get_value_label("X", 1, "2024", {"X": {"mappings": {"2024": {"01": "Yes"}}}}) == "Yes"
    assert get_cycle_value_label("GEODVCSD", 1, {"GEODVCSD": {"categories": {"01": "Place"}}}) == "1"



def test_trend_does_not_bridge_a_missing_selected_cycle():
    cycles = ["2022", "2023", "2024"]
    crosswalk = {"X": {cycle: "X" for cycle in cycles}}
    metadata = {
        cycle: {"X": {"description": "Measured concept", "categories": {"1": "Yes", "2": "No"}}}
        for cycle in cycles
    }
    results = pd.DataFrame({
        "Variable": ["X"] * 5, "CYCLE": ["2022", "2022", "2023", "2024", "2024"],
        "Value": [1, 2, 2, 1, 2], "Prevalence": [20., 80., 100., 35., 65.],
    })
    aligned = annotate_trend_categories(results, cycles, crosswalk, metadata)
    yes = aligned.loc[aligned["Value"].eq(1)]
    assert yes["Category ID"].tolist() == ["yes", "yes"]
    assert set(yes["Category comparison status"]) == {"Estimate unavailable in a selected cycle"}
    assert set(comparable_trend_rows(aligned)["Value"]) == {"no"}
    assert create_comparison_summary(aligned)["Category"].tolist() == ["No"]
