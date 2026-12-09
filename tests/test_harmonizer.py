from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.data.harmonizer import build_crosswalk, get_common_harmonized_vars


def test_build_crosswalk_matches_by_description_and_uses_last_cycle_as_reference():
    descriptions = {
        "2021": {"OLD_VAR": "Has a family doctor"},
        "2022": {"NEW_VAR": "Has a family doctor"},
    }

    crosswalk = build_crosswalk(["2021", "2022"], descriptions)

    assert crosswalk == {"NEW_VAR": {"2022": "NEW_VAR", "2021": "OLD_VAR"}}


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
    overrides = {"NEW_VAR": {"2021": "OLD_VAR", "2022": None}, "OTHER_VAR": {"2021": None}}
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
        ({"NEW_VAR": {"2021": "OLD_VAR"}}, "also mapped to OTHER_VAR"),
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
