"""Build a shareable category lookup from local cycle dictionaries."""

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.codebook_extractor import response_label_key, type_codebook_metadata
from src.data.harmonizer import auto_harmonize


def build_category_lookup(crosswalk, cycle_variables, *, diagnostics):
    harmonized = {}
    for concept, cycle_mapping in crosswalk.items():
        mappings = {}
        missing_codes = {}
        for cycle, variables in cycle_variables.items():
            source = cycle_mapping.get(cycle)
            info = type_codebook_metadata(variables.get(source, {}))
            categories = info["categories"]
            missing = info.get("missing_codes", {})
            labels = {code: auto_harmonize(label) for code, label in {**categories, **missing}.items()}
            by_label = defaultdict(list)
            for code, label in labels.items():
                by_label[response_label_key(label)].append(code)
            occupied = set(by_label)
            for codes in by_label.values():
                if len(codes) < 2:
                    continue
                diagnostics.append({
                    "concept": concept, "cycle": cycle, "source_variable": source,
                    "label": labels[codes[0]], "codes": codes,
                })
                for code in codes:
                    candidate = f"{labels[code]} [code {code}]"
                    while response_label_key(candidate) in occupied:
                        candidate += f" [code {code}]"
                    labels[code] = candidate
                    occupied.add(response_label_key(candidate))
            mappings[cycle] = {code: labels[code] for code in categories}
            if missing:
                missing_codes[cycle] = {code: labels[code] for code in missing}

        entry = {
            "harmonized_categories": sorted({label for mapping in mappings.values() for label in mapping.values()}),
            "mappings": mappings,
        }
        if missing_codes:
            entry["missing_codes"] = missing_codes
        harmonized[concept] = entry
    return harmonized


def main():
    directory = Path("harmonization")
    crosswalk = json.loads((directory / "crosswalk.json").read_text(encoding="utf-8"))
    cycle_variables = {
        cycle: json.loads((directory / f"CCHS_{cycle}.json").read_text(encoding="utf-8"))
        for cycle in ("2021", "2022", "2023", "2024")
    }
    diagnostics = []
    harmonized = build_category_lookup(crosswalk, cycle_variables, diagnostics=diagnostics)
    for finding in diagnostics:
        print(json.dumps(finding, ensure_ascii=False), file=sys.stderr)
    if diagnostics:
        print(f"Disambiguated {len(diagnostics)} shared response labels. Review the findings above.", file=sys.stderr)
    with (directory / "categories.json").open("w", encoding="utf-8") as file:
        json.dump(harmonized, file, indent=2, ensure_ascii=False)
    print("Category harmonization saved to categories.json")


if __name__ == "__main__":
    main()
