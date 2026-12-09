"""Parsing logic for Statistics Canada CCHS Data Dictionary/Freqs PDF codebooks."""

import re
import unicodedata
from typing import Iterable


NUMBER = r"[+-]?\d+(?:\.\d+)?"
TABLE_TOTALS = r"\s+\d[\d,]*\s+\d[\d,]*\s+[\d.]+(?:\s|$)"
RANGE_ROW = re.compile(rf"^(.+?)\s+({NUMBER})\s*[-–—]\s*({NUMBER}){TABLE_TOTALS}")
CATEGORY_ROW = re.compile(rf"^(.+?)\s+({NUMBER}){TABLE_TOTALS}")
TRUNCATED_RANGE = re.compile(rf"^(.+?)\s+({NUMBER})\s*[-–—]$")
def response_label_key(label):
    """Fold case, whitespace, and common typesetting differences."""
    text = unicodedata.normalize("NFKC", label).replace("’", "'")
    return " ".join(text.casefold().split()).rstrip(".")


_NONRESPONSE_ALIASES = {
    "valid skip": "Valid skip",
    "valid skip - not applicable": "Valid skip",
    "skip": "Valid skip",
    "not stated": "Not stated",
    "ns": "Not stated",
    "not applicable": "Not applicable",
    "n/a": "Not applicable",
    "don't know": "Don't know",
    "do not know": "Don't know",
    "dk": "Don't know",
    "refusal": "Refusal",
    "refused": "Refusal",
    "rf": "Refusal",
}


def canonical_nonresponse_label(label):
    return _NONRESPONSE_ALIASES.get(response_label_key(label))


def type_codebook_metadata(info):
    """Separate response options, measured domains, and nonresponse codes."""
    info = dict(info)
    categories = {}
    missing = dict(info.get("missing_codes", {}))
    ranges = list(info.get("numeric_ranges", []))
    for code, label in info.get("categories", {}).items():
        truncated = TRUNCATED_RANGE.fullmatch(label)
        if truncated:
            units, lower = truncated.groups()
            # A legacy extract retained only the parsed endpoint. Require
            # a fresh extraction or a source-verified range for comparison.
            ranges.append({"lower": lower, "upper": None, "units": units})
        elif canonical_nonresponse_label(label) is not None:
            missing[code] = label
        else:
            categories[code] = label
    info["categories"] = categories
    if missing:
        info["missing_codes"] = missing
    if ranges:
        info["numeric_ranges"] = ranges
    return info

SECTION_END = re.compile(r"^(Note:|Source:|Universe:|Total)")


VARIABLE_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
VARIABLE_DETAILS = re.compile(r"\s+(?:Length|Position)(?=:|\s|$)")


def validate_codebook_metadata(variables, *, cycle=None, known_variables=(), diagnostics=None):
    """Clean verified extraction artifacts and quarantine unresolved metadata."""
    diagnostics = [] if diagnostics is None else diagnostics
    verified = set(known_variables)
    cleaned = {}
    for variable, info in variables.items():
        name = variable
        if not VARIABLE_IDENTIFIER.fullmatch(name):
            joined = "".join(name.split())
            corrected = (
                joined in verified and VARIABLE_IDENTIFIER.fullmatch(joined)
                and joined not in variables and joined not in cleaned
            )
            diagnostics.append({
                "cycle": cycle, "variable": variable, "reason": "Malformed variable identifier",
                "resolution": joined if corrected else "Withheld",
            })
            if not corrected:
                continue
            name = joined

        options = {}
        for code, label in info.get("categories", {}).items():
            label = unicodedata.normalize("NFKC", label).strip()
            scale = name == "LSM_01" and str(info.get("description", "")).casefold().startswith(
                "satisfaction with life in general"
            )
            is_marker = scale and (
                re.fullmatch(r"0?[1-8]", code) and label in {"|", "│"}
                or code in {"9", "09"} and label == "V"
            )
            if is_marker or not any(char.isalnum() for char in label):
                resolution = str(int(code)) if is_marker else "Withheld"
                diagnostics.append({
                    "cycle": cycle, "variable": name, "code": code,
                    "reason": "Unusable response label", "resolution": resolution,
                })
                if not is_marker:
                    continue
                label = resolution
            options[code] = label
        cleaned[name] = type_codebook_metadata({**info, "categories": options})
    return cleaned


def _add_response_code(codes, withheld, code, label, diagnostics, cycle, variable):
    if code in withheld:
        return
    if code in codes and unicodedata.normalize("NFKC", codes[code]) != unicodedata.normalize("NFKC", label):
        diagnostics.append({
            "cycle": cycle, "variable": variable, "code": code,
            "reason": "Conflicting response labels for the same code", "resolution": "Withheld",
        })
        withheld.add(code)
        del codes[code]
        return
    codes[code] = label


def parse_codebook_lines(lines: Iterable[str], *, cycle=None, known_variables=(), diagnostics=None) -> dict:
    """
    Parse codebook text lines into a variable -> {description, categories} dict.

    Expects the Statistics Canada CCHS Data Dictionary/Freqs layout: each
    variable starts with a "Variable Name:" line, has a "Concept:" line for
    its description, and an "Answer Categories" section listing "label code
    frequency frequency%" rows until a blank line or a Note:/Source:/
    Universe:/Total line ends the section.

    Args:
        lines: An iterable of text lines, in document order (may span
            multiple PDF pages - state carries across page boundaries the
            same way it does across lines within a page).

    Returns:
        Dict mapping variable_name -> {"description": str, "categories": {code: label}}
    """
    variables = {}
    diagnostics = [] if diagnostics is None else diagnostics
    current_variable = None
    current_description = None
    codes = {}
    withheld_codes = set()
    ranges = []
    in_answer_categories = False

    def finish_variable():
        if current_variable:
            variables[current_variable] = {"description": current_description, "categories": codes}
            if ranges:
                variables[current_variable]["numeric_ranges"] = ranges

    for line in lines:
        if "Variable Name:" in line:
            finish_variable()
            field = line.split("Variable Name:", 1)[1].strip()
            current_variable = VARIABLE_DETAILS.split(field, maxsplit=1)[0].strip()
            current_description = None
            codes = {}
            withheld_codes = set()
            ranges = []
            in_answer_categories = False
        elif "Concept:" in line:
            current_description = line.split("Concept:", 1)[1].strip()
        elif "Answer Categories" in line:
            in_answer_categories = True
        elif in_answer_categories:
            numeric = RANGE_ROW.match(line.strip())
            match = CATEGORY_ROW.match(line.strip()) if not numeric else None
            if numeric:
                units, lower, upper = numeric.groups()
                ranges.append({"lower": lower, "upper": upper, "units": units})
            elif match:
                label, code = match.groups()
                _add_response_code(codes, withheld_codes, code, label, diagnostics, cycle, current_variable)
            elif not line.strip() or SECTION_END.match(line):
                in_answer_categories = False
    finish_variable()

    return validate_codebook_metadata(
        variables, cycle=cycle, known_variables=known_variables, diagnostics=diagnostics,
    )


def extract_variables_with_categories(pdf_path, **validation_options) -> dict:
    """Extract variable/category metadata from a CCHS codebook PDF."""
    from pypdf import PdfReader

    lines = []
    with open(pdf_path, "rb") as file:
        reader = PdfReader(file)
        for page in reader.pages:
            lines.extend((page.extract_text() or "").splitlines())

    return parse_codebook_lines(lines, **validation_options)
