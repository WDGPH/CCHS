"""Parsing logic for Statistics Canada CCHS Data Dictionary/Freqs PDF codebooks."""

import re
import unicodedata
from typing import Iterable


CATEGORY_ROW = re.compile(r"^(.+?)\s+(\d{1,3})\s+\d[\d,]*\s+\d[\d,]*\s+[\d.]+")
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
        cleaned[name] = {**info, "categories": options}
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
    in_answer_categories = False

    for line in lines:
        if "Variable Name:" in line:
            if current_variable:
                variables[current_variable] = {
                    "description": current_description,
                    "categories": codes.copy() if codes else {}
                }
            field = line.split("Variable Name:", 1)[1].strip()
            current_variable = VARIABLE_DETAILS.split(field, maxsplit=1)[0].strip()
            current_description = None
            codes = {}
            withheld_codes = set()
            in_answer_categories = False
        elif "Concept:" in line:
            current_description = line.split("Concept:", 1)[1].strip()
        elif "Answer Categories" in line:
            in_answer_categories = True
            continue
        elif in_answer_categories:
            match = CATEGORY_ROW.match(line)
            if match:
                meaning = match.group(1).strip()
                code = match.group(2).strip()
                _add_response_code(codes, withheld_codes, code, meaning, diagnostics, cycle, current_variable)
            elif line.strip() == "" or SECTION_END.match(line):
                in_answer_categories = False
                continue
        elif "Note:" in line or "Source:" in line or "Universe:" in line:
            in_answer_categories = False
            continue

    if current_variable:
        variables[current_variable] = {
            "description": current_description,
            "categories": codes.copy() if codes else {}
        }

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
