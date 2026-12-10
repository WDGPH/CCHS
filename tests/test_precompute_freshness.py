import json

import pandas as pd

from src.data import loader
from src.data.harmonizer import screen_trend_crosswalk
from src.data.precompute import (
    create_variable_availability_index,
    crosswalk_fingerprint,
    load_variable_availability_index,
    precompute_cycle_data,
)
from src.data.smart_loader import (
    get_common_vars_smart,
    get_precompute_summary,
    smart_load_cycle,
    smart_load_multiple_cycles,
)


def test_precomputed_cache_uses_active_mapping_for_data_and_availability(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    survey = pd.DataFrame({"ONT_ID": [1], "WTS_S": [1.], "OLD": [11], "NEW": [22], "ONLY_NEW": [33]})
    bootstrap = pd.DataFrame({"ONT_ID": [1], "BSW1": [1.]})
    survey.to_parquet(tmp_path / "hs2024_on_distr.parquet")
    bootstrap.to_parquet(tmp_path / "hs2024_on_bootwt.parquet")
    original = {"INDICATOR": {"2024": "OLD", "2023": "OLD"}}
    precompute_cycle_data("2024", original, tmp_path, cache)
    create_variable_availability_index(["2024"], cache)

    unrelated = {"INDICATOR": {"2023": "NEW", "2024": "OLD"}}
    def unexpected_source(cycle):
        raise AssertionError("Fresh cache should not read source files")

    monkeypatch.setattr(loader, "load_cycle_data", unexpected_source)
    data, _, _, cached = smart_load_cycle("2024", unrelated, save_dir=cache)
    assert cached and data["INDICATOR"].tolist() == [11]
    assert get_common_vars_smart(["2024"], unrelated, save_dir=cache) == ["INDICATOR"]
    assert load_variable_availability_index(cache, crosswalk=unrelated) == {"INDICATOR": ["2024"]}

    active = {"INDICATOR": {"2024": "NEW"}, "ADDITIONAL": {"2024": "ONLY_NEW"}}
    monkeypatch.setattr(loader, "load_cycle_data", lambda cycle: (survey.copy(), bootstrap.copy()))
    data, _, _, cached = smart_load_cycle("2024", active, save_dir=cache)
    assert not cached and data["INDICATOR"].tolist() == [22]
    assert get_common_vars_smart(["2024"], active, save_dir=cache) == ["ADDITIONAL", "INDICATOR"]
    assert load_variable_availability_index(cache, crosswalk=active) == {}
    assert "changed" in get_precompute_summary(["2024"], active, save_dir=cache)["unavailable_reasons"]["2024"]

    sidecar = cache / "metadata_2024.json"
    metadata = json.loads(sidecar.read_text())
    del metadata["crosswalk_fingerprint"]
    sidecar.write_text(json.dumps(metadata))
    data, _, _, cached = smart_load_cycle("2024", active, save_dir=cache)
    assert not cached and data["INDICATOR"].tolist() == [22]
    assert "predates" in get_precompute_summary(["2024"], active, save_dir=cache)["unavailable_reasons"]["2024"]


def test_cache_rejects_a_bootstrap_file_from_a_different_build(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    survey = pd.DataFrame({"ONT_ID": [1], "WTS_S": [1.], "SOURCE": [11]})
    bootstrap = pd.DataFrame({"ONT_ID": [1], "BSW1": [1.]})
    survey.to_parquet(tmp_path / "hs2024_on_distr.parquet")
    bootstrap.to_parquet(tmp_path / "hs2024_on_bootwt.parquet")
    crosswalk = {"OUTCOME": {"2024": "SOURCE"}}
    _, first_bootstrap, _ = precompute_cycle_data("2024", crosswalk, tmp_path, cache)
    precompute_cycle_data("2024", crosswalk, tmp_path, cache)
    first_bootstrap.to_parquet(cache / "harmonized_bootstrap_2024.parquet")

    assert "different builds" in get_precompute_summary(
        ["2024"], crosswalk, save_dir=cache,
    )["unavailable_reasons"]["2024"]
    monkeypatch.setattr(loader, "load_cycle_data", lambda cycle: (survey.copy(), bootstrap.copy()))
    _, _, _, cached = smart_load_cycle("2024", crosswalk, save_dir=cache)
    assert not cached


def test_screened_trend_cannot_load_a_removed_alias_from_cache(tmp_path, monkeypatch):
    cycles = ["2022", "2023"]
    cache = tmp_path / "cache"
    original = {
        "A": {"2022": "OLD22", "2023": "OLD23"},
        "B": {"2022": "A", "2023": "A"},
        "NEW": {"2022": "NEW", "2023": "NEW"},
    }
    overrides = {variable: original[variable] for variable in ("A", "B")}
    variable_info = {}
    surveys = {}
    bootstrap = pd.DataFrame({"ONT_ID": [1], "BSW1": [1.]})
    for cycle in cycles:
        source = original["A"][cycle]
        variable_info[cycle] = {
            source: {"description": "Renamed measure"},
            "A": {"description": "Optional separate measure"},
            "NEW": {"description": "Unchanged measure"},
        }
        # A is described by the codebook but absent from the supplied extract.
        surveys[cycle] = pd.DataFrame(
            {"ONT_ID": [1], "WTS_S": [1.], source: [11], "NEW": [22]}
        )
        surveys[cycle].to_parquet(tmp_path / f"hs{cycle}_on_distr.parquet")
        bootstrap.to_parquet(tmp_path / f"hs{cycle}_on_bootwt.parquet")
        precompute_cycle_data(cycle, original, tmp_path, cache)
    create_variable_availability_index(cycles, cache)
    assert load_variable_availability_index(cache, crosswalk=original)["A"] == cycles

    edited = {**original, "A": {"2022": "OLD22"}}
    screened, excluded = screen_trend_crosswalk(edited, cycles, variable_info, overrides)
    assert excluded == {"A": "No approved source mapping for 2023."}
    assert set(screened) == {"B", "NEW"}
    monkeypatch.setattr(loader, "load_cycle_data", lambda cycle: (surveys[cycle], bootstrap))

    assert get_common_vars_smart(cycles, screened, save_dir=cache) == ["NEW"]
    assert load_variable_availability_index(cache, crosswalk=screened) == {}
    loaded = smart_load_multiple_cycles(cycles, screened, save_dir=cache)
    assert set(loaded) == set(cycles)
    for result in loaded.values():
        assert not result["precomputed"]
        assert "A" not in result["data"].columns
        assert result["metadata"]["available_vars"] == ["NEW"]


def test_crosswalk_fingerprint_ignores_claim_order_and_other_cycles():
    first = {"A": {"2024": "SOURCE", "2023": "OLD"}, "B": {"2024": "SOURCE"}}
    reordered = {"B": {"2024": "SOURCE"}, "A": {"2023": "NEW", "2024": "SOURCE"}}

    assert crosswalk_fingerprint(first, "2024") == crosswalk_fingerprint(reordered, "2024")
