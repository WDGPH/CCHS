import json
import os
import sys
from pathlib import Path

# Add project root to path so `src` is importable when run as a script
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.harmonizer import auto_harmonize
from src.data.codebook_extractor import type_codebook_metadata

cycles = ["2021", "2022", "2023", "2024"]
harmonization_dir = "./harmonization"

# Load crosswalk
with open(os.path.join(harmonization_dir, "crosswalk.json"), encoding="utf-8") as f:
    crosswalk = json.load(f)

# Load variable/category metadata for each cycle
cycle_vars = {}
for cycle in cycles:
    with open(os.path.join(harmonization_dir, f"CCHS_{cycle}.json"), encoding="utf-8") as f:
        cycle_vars[cycle] = json.load(f)

# Harmonize common categories for all cycles
harmonized = {}
for concept_var, mapping in crosswalk.items():
    harmonized[concept_var] = {
        "harmonized_categories": [],
        "mappings": {},
        "missing_codes": {}
    }
    all_hcats = set()
    for cycle in cycles:
        var = mapping.get(cycle)
        info = type_codebook_metadata(cycle_vars[cycle].get(var, {})) if var else {}
        cats = info.get("categories", {})
        missing = info.get("missing_codes", {})
        if missing:
            harmonized[concept_var]["missing_codes"][cycle] = missing
        cat_map = {}
        for code, label in cats.items():
            hcat = auto_harmonize(label)
            cat_map[code] = hcat
            all_hcats.add(hcat)
        harmonized[concept_var]["mappings"][cycle] = cat_map
    harmonized[concept_var]["harmonized_categories"] = sorted(list(all_hcats))
    if not harmonized[concept_var]["missing_codes"]:
        del harmonized[concept_var]["missing_codes"]

with open(os.path.join(harmonization_dir, "categories.json"), "w", encoding="utf-8") as f:
    json.dump(harmonized, f, indent=2, ensure_ascii=False)

print("Category harmonization saved to categories.json")
