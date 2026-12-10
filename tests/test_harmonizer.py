from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.data.harmonizer import build_crosswalk, get_common_harmonized_vars, screen_trend_crosswalk


def test_build_crosswalk_requires_review_for_a_renamed_variable():
    descriptions = {
        "2021": {"OLD_VAR": "Has a family doctor"},
        "2022": {"NEW_VAR": "Has a family doctor"},
    }
    diagnostics = []
    assert build_crosswalk(["2021", "2022"], descriptions, diagnostics=diagnostics) == {
        "NEW_VAR": {"2022": "NEW_VAR", "2021": None}
    }
    assert diagnostics[0]["candidates"] == ["OLD_VAR"]
    assert build_crosswalk(
        ["2021", "2022"], descriptions, overrides={"NEW_VAR": {"2021": "OLD_VAR"}},
    ) == {"NEW_VAR": {"2022": "NEW_VAR", "2021": "OLD_VAR"}}


@pytest.mark.parametrize("source_ids", [("OLD_A", "OLD_B"), ("OLD_B", "OLD_A")])
def test_tied_candidates_require_review_in_either_input_order(source_ids):
    descriptions = {
        "2021": {source: "Has a family doctor" for source in source_ids},
        "2022": {"NEW": "Has a family doctor"},
    }
    diagnostics = []
    assert build_crosswalk(["2021", "2022"], descriptions, diagnostics=diagnostics)["NEW"]["2021"] is None
    assert diagnostics == [{
        "cycle": "2021", "variable": "NEW", "candidates": ["OLD_A", "OLD_B"],
        "reason": "Multiple source variables have the same description",
    }]
    assert build_crosswalk(
        ["2021", "2022"], descriptions, overrides={"NEW": {"2021": "OLD_B"}},
    )["NEW"]["2021"] == "OLD_B"


def test_targets_competing_for_one_source_are_reported_and_withheld():
    descriptions = {
        "2021": {"SOURCE": "Has a family doctor"},
        "2022": {"OTHER": "Has a family doctor", "SOURCE": "Has a family doctor"},
    }
    diagnostics = []
    result = build_crosswalk(["2021", "2022"], descriptions, diagnostics=diagnostics)
    assert all(mapping["2021"] is None for mapping in result.values())
    assert diagnostics[0]["targets"] == ["OTHER", "SOURCE"]


def test_same_code_requires_an_exact_description_match():
    earlier = {"PROBLEM": "Has heart disease", "OK": "Perceived health"}
    later = {"PROBLEM": "Has an eating disorder", "OK": "Perceived health"}
    result = build_crosswalk(["2021", "2022"], {"2021": earlier, "2022": later})
    assert result["PROBLEM"]["2021"] is None
    assert result["OK"]["2021"] == "OK"


def test_trends_withhold_incompatible_or_unverified_mapping_and_allow_reviewed_rename():
    crosswalk = {
        "NEW": {"2023": "OLD", "2024": "NEW"},
        "OTHER": {"2023": "PAP", "2024": "OTHER"},
        "SAME": {"2023": "SAME", "2024": "SAME"},
    }
    dictionaries = {
        "2023": {
            "OLD": {"description": "Health indicator", "categories": {"1": "Yes", "2": "No"}},
            "PAP": {"description": "Pap smear"},
            "SAME": {"description": "Heart disease"},
        },
        "2024": {
            "NEW": {"description": "Health indicator", "categories": {"7": "Yes", "8": "No"}},
            "OTHER": {"description": "Flu vaccine"},
            "SAME": {"description": "Eating disorder"},
        },
    }
    accepted, reasons = screen_trend_crosswalk(
        crosswalk, ["2023", "2024"], dictionaries, {"NEW": {"2023": "OLD"}},
    )

    assert accepted == {"NEW": crosswalk["NEW"]}
    assert "reviewed override" in reasons["OTHER"]
    assert "Descriptions differ" in reasons["SAME"]


def test_build_crosswalk_records_none_for_unmatched_description():
    descriptions = {
        "2021": {"UNRELATED": "Completely unrelated concept about housing"},
        "2022": {"NEW_VAR": "Has a family doctor"},
    }

    crosswalk = build_crosswalk(["2021", "2022"], descriptions)

    assert crosswalk["NEW_VAR"]["2021"] is None


def test_crosswalk_overrides_flow_into_generated_categories(tmp_path):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    harmonization = tmp_path / "harmonization"
    harmonization.mkdir()
    dictionaries = {
        "2021": {
            "WRONG": {"description": "Current wording", "categories": {"1": "No"}},
            "OLD_VAR": {"description": "Earlier wording", "categories": {"2": "Yes"}},
        },
        "2022": {"UNRELATED": {"description": "Current wording", "categories": {"3": "No"}}},
        "2023": {"UNCHANGED": {"description": "Current wording"}},
        "2024": {
            "NEW_VAR": {"description": "Current wording"},
            "OTHER_VAR": {"description": "Earlier wording"},
        },
    }
    for cycle, dictionary in dictionaries.items():
        (harmonization / f"CCHS_{cycle}.json").write_text(json.dumps(dictionary), encoding="utf-8")
    overrides = {
        "NEW_VAR": {"2021": "OLD_VAR", "2022": None, "2023": "UNCHANGED"},
        "OTHER_VAR": {"2021": None},
    }
    (harmonization / "crosswalk_overrides.json").write_text(json.dumps(overrides), encoding="utf-8")

    for script in ("build_crosswalk.py", "harmonize_categories.py"):
        subprocess.run([sys.executable, str(scripts / script)], cwd=tmp_path, check=True)

    crosswalk = json.loads((harmonization / "crosswalk.json").read_text(encoding="utf-8"))
    assert crosswalk["NEW_VAR"] == {
        "2021": "OLD_VAR", "2022": None, "2023": "UNCHANGED", "2024": "NEW_VAR"
    }
    assert crosswalk["OTHER_VAR"]["2021"] is None
    categories = json.loads((harmonization / "categories.json").read_text(encoding="utf-8"))
    assert categories["NEW_VAR"]["mappings"]["2021"] == {"2": "Yes"}
    assert categories["NEW_VAR"]["mappings"]["2022"] == {}


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"UNKNOWN": {"2021": "OLD_VAR"}}, "Unknown reference variable"),
        ({"NEW_VAR": "OLD_VAR"}, "must be a JSON object"),
        ({"NEW_VAR": {"2022": None}}, "must target an earlier cycle"),
        ({"NEW_VAR": {"2021": "MISSING"}}, "Unknown variable"),
        ({"NEW_VAR": {"2021": "OLD_VAR"}, "OTHER_VAR": {"2021": "OLD_VAR"}},
         "several targets"),
    ],
)
def test_build_crosswalk_rejects_invalid_overrides(overrides, message):
    descriptions = {
        "2021": {"OLD_VAR": "Health of teeth"},
        "2022": {"NEW_VAR": "Hours of sleep", "OTHER_VAR": "Health of teeth"},
    }

    with pytest.raises(ValueError, match=message):
        build_crosswalk(["2021", "2022"], descriptions, overrides=overrides)


def test_get_common_harmonized_vars_requires_presence_in_every_cycle():
    crosswalk = {
        "IN_BOTH": {"2021": "OLD_A", "2022": "NEW_A"},
        "ONLY_2022": {"2021": None, "2022": "NEW_B"},
    }
    data_dict = {
        "2021": pd.DataFrame({"OLD_A": [1]}),
        "2022": pd.DataFrame({"NEW_A": [1], "NEW_B": [1]}),
    }

    common = get_common_harmonized_vars(["2021", "2022"], crosswalk, data_dict)

    assert common == ["IN_BOTH"]
