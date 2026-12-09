"""Extract variable metadata from a locally supplied CCHS codebook."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data.codebook_extractor import extract_variables_with_categories


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cycle", nargs="?", default="2024", choices=("2021", "2022", "2023", "2024"))
    args = parser.parse_args()
    cycle = args.cycle

    codebook = Path(f"codebooks/CCHS_{cycle}_DataDictionary_Freqs.pdf")
    output = Path(f"harmonization/CCHS_{cycle}.json")
    survey = Path(f"data/hs{cycle}_on_distr.parquet")
    known_variables = ()
    if survey.is_file():
        from pyarrow.parquet import read_schema

        known_variables = read_schema(survey).names

    diagnostics = []
    variables = extract_variables_with_categories(
        codebook, cycle=cycle, known_variables=known_variables, diagnostics=diagnostics,
    )
    for finding in diagnostics:
        print(json.dumps(finding, ensure_ascii=False), file=sys.stderr)

    with output.open("w", encoding="utf-8") as file:
        json.dump(variables, file, indent=2, ensure_ascii=False)
    print(f"Extracted {len(variables)} variables to {output}. Review findings on stderr.")


if __name__ == "__main__":
    main()
