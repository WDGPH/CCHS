from __future__ import annotations

import pytest

from scripts.harmonize_categories import build_category_lookup
from src.data.harmonizer import auto_harmonize


@pytest.mark.parametrize(
    "label,expected",
    [
        ("NOT STATED", "Not stated"),
        ("Valid skip - Not applicable", "Valid skip"),
        ("Don’t know", "Don't know"),
        ("Female", "Female"),
        (" male. ", "Male"),
        ("YES.", "Yes"),
        ("no", "No"),
        ("Not at all stressful", "Not at all stressful"),
        ("Not very stressful", "Not very stressful"),
        ("Some difficulty, but no help required", "Some difficulty, but no help required"),
        ("Cannot do at all", "Cannot do at all"),
        ("Yes, with help", "Yes, with help"),
        ("Female household member", "Female household member"),
    ],
)
def test_auto_harmonize_recognizes_whole_labels(label, expected):
    assert auto_harmonize(label) == expected


def test_publish_preserves_distinct_options_and_reports_shared_labels():
    findings = []
    crosswalk = {"ACTIVITY": {"2024": "SOURCE"}}
    dictionaries = {"2024": {"SOURCE": {"categories": {
        "01": "No difficulty",
        "02": "Some difficulty, but no help required",
        "03": "Yes",
        "04": " YES. ",
        "06": "Valid skip - Not applicable",
        "09": "NS",
    }}}}
    lookup = build_category_lookup(crosswalk, dictionaries, diagnostics=findings)

    assert lookup["ACTIVITY"]["mappings"]["2024"] == {
        "01": "No difficulty",
        "02": "Some difficulty, but no help required",
        "03": "Yes [code 03]",
        "04": "Yes [code 04]",
    }
    assert lookup["ACTIVITY"]["missing_codes"]["2024"] == {"06": "Valid skip", "09": "Not stated"}
    assert findings == [{
        "concept": "ACTIVITY", "cycle": "2024", "source_variable": "SOURCE",
        "label": "Yes", "codes": ["03", "04"],
    }]



def test_disambiguation_does_not_shadow_an_existing_label():
    lookup = build_category_lookup(
        {"X": {"2024": "X"}},
        {"2024": {"X": {"categories": {"01": "Yes", "02": "Yes", "03": "Yes [code 01]"}}}},
        diagnostics=[],
    )
    labels = lookup["X"]["mappings"]["2024"]
    assert labels["03"] == "Yes [code 01]"
    assert len({label.casefold() for label in labels.values()}) == 3
