import json
import os
import sys
from pathlib import Path

# Add project root to path so `src` is importable when run as a script
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.harmonizer import build_crosswalk

# Paths to harmonized JSONs for each cycle
data_dir = "./harmonization"
cycles = ["2021", "2022", "2023", "2024"]
cycle_files = {cycle: os.path.join(data_dir, f"CCHS_{cycle}.json") for cycle in cycles}

# Load variable descriptions for each cycle
descriptions = {}
for cycle, path in cycle_files.items():
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
        descriptions[cycle] = {var: v["description"] for var, v in data.items()}

override_path = Path(data_dir) / "crosswalk_overrides.json"
overrides = {}
if override_path.exists():
    with override_path.open(encoding="utf-8") as f:
        overrides = json.load(f)
    if not isinstance(overrides, dict):
        raise ValueError("Crosswalk overrides must be a JSON object.")

# Use the most recent cycle (last in the list) as reference.
diagnostics = []
crosswalk = build_crosswalk(cycles, descriptions, overrides=overrides, diagnostics=diagnostics)
for finding in diagnostics:
    print(json.dumps(finding, ensure_ascii=False), file=sys.stderr)
if diagnostics:
    print(f"Review {len(diagnostics)} suggested or ambiguous crosswalk matches above.", file=sys.stderr)

# Save crosswalk
with open(os.path.join(data_dir, "crosswalk.json"), "w", encoding="utf-8") as f:
    json.dump(crosswalk, f, indent=2, ensure_ascii=False)

print(f"Crosswalk saved to {os.path.join(data_dir, 'crosswalk.json')}")
