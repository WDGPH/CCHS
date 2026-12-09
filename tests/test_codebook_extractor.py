from __future__ import annotations

from src.data.codebook_extractor import parse_codebook_lines


CODEBOOK_TEXT = """\
Variable Name: DHH_SEX Length
Concept: Sex
Answer Categories Code Frequency Weighted Frequency %
Male 1 5,123 3,105,000 50.1
Female 2 5,100 3,090,000 49.9
Note: This variable is derived.
Variable Name: GEN_005 Length
Concept: Perceived health
Answer Categories Code Frequency Weighted Frequency %
Excellent 1 1,000 610,000 10.0
Not stated 9 50 30,500 0.5
"""


def test_parse_codebook_lines_extracts_description_and_categories():
    result = parse_codebook_lines(CODEBOOK_TEXT.splitlines())

    assert result["DHH_SEX"] == {
        "description": "Sex",
        "categories": {"1": "Male", "2": "Female"},
    }
    assert result["GEN_005"] == {
        "description": "Perceived health",
        "categories": {"1": "Excellent", "9": "Not stated"},
    }


def test_parse_codebook_lines_stops_category_section_on_blank_line():
    lines = [
        "Variable Name: FOO Length",
        "Concept: Foo concept",
        "Answer Categories Code Frequency Weighted Frequency %",
        "Yes 1 10 6,000 50.0",
        "",
        "No 2 10 6,000 50.0",
    ]

    result = parse_codebook_lines(lines)

    # The row after the blank line is outside the Answer Categories section
    # and must not be captured as a category.
    assert result["FOO"]["categories"] == {"1": "Yes"}


def test_parse_codebook_lines_handles_last_variable_without_trailing_marker():
    lines = [
        "Variable Name: ONLYVAR Length",
        "Concept: Only concept",
        "Answer Categories Code Frequency Weighted Frequency %",
        "Yes 1 10 6,000 50.0",
    ]

    result = parse_codebook_lines(lines)

    assert result == {
        "ONLYVAR": {"description": "Only concept", "categories": {"1": "Yes"}}
    }


def test_extraction_flags_split_and_malformed_identifiers_and_response_labels():
    lines = [
        "Variable Name: ALWDVDL Y  Length: 3.0 Position: 691",
        "Concept: Derived consumption: daily",
        "Answer Categories Code Frequency Weighted Frequency %",
        "Valid skip 996 50 10,000 1.0",
        "Variable Name: BAD ID Length:",
        "Concept: Quarantined",
        "Variable Name: LSM_01 Length:",
        "Concept: Satisfaction with life in general",
        "Answer Categories Code Frequency Weighted Frequency %",
        "| 01 1 10 1.0",
        "V 09 1 10 1.0",
        "Very satisfied 10 1 10 1.0",
        "Variable Name: OTHER Length:",
        "Concept: Other",
        "Answer Categories Code Frequency Weighted Frequency %",
        "| 01 1 10 1.0",
        "V 09 1 10 1.0",
    ]
    findings = []
    result = parse_codebook_lines(
        lines, cycle="2024", known_variables=["ALWDVDLY"], diagnostics=findings,
    )

    assert set(result) == {"ALWDVDLY", "LSM_01", "OTHER"}
    assert result["ALWDVDLY"]["description"] == "Derived consumption: daily"
    assert result["LSM_01"]["categories"] == {"01": "1", "09": "9", "10": "Very satisfied"}
    assert result["OTHER"]["categories"] == {"09": "V"}
    assert {(item["variable"], item.get("code"), item["resolution"]) for item in findings} == {
        ("ALWDVDL Y", None, "ALWDVDLY"), ("BAD ID", None, "Withheld"),
        ("LSM_01", "01", "1"), ("LSM_01", "09", "9"), ("OTHER", "01", "Withheld"),
    }
    assert all(item["cycle"] == "2024" for item in findings)


def test_conflicting_labels_cannot_overwrite_or_restore_a_code():
    diagnostics = []
    result = parse_codebook_lines([
        "Variable Name: HEALTH Length:",
        "Concept: Health",
        "Answer Categories Code Frequency Weighted Frequency %",
        "Yes 1 10 20 50.0",
        "No 1 10 20 50.0",
        "Yes 1 10 20 50.0",
        "Other 2 10 20 50.0",
    ], cycle="2024", diagnostics=diagnostics)

    assert result["HEALTH"]["categories"] == {"2": "Other"}
    assert diagnostics[0]["code"] == "1"
    assert diagnostics[0]["resolution"] == "Withheld"
