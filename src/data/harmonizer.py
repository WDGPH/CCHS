"""Data harmonization functions for multi-cycle CCHS analysis."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re
import unicodedata
from typing import Optional

import pandas as pd

from src.data.codebook_extractor import canonical_nonresponse_label, response_label_key


POOLED_VALUE_COLUMN = "__POOLED_HARMONIZED_VALUE__"


def _category_key(value):
    if pd.isna(value):
        return None
    key = str(value).strip()
    # Survey files often store integer codes as floats while dictionaries use
    # zero-padded strings. Normalize both sides without rounding other codes.
    if re.fullmatch(r"[+-]?\d+(?:\.0+)?", key):
        return str(int(key.partition(".")[0]))
    return key


def resolve_response_code(value, labels, *, preserve_padding=False):
    """Resolve exact string codes first, then unambiguous numeric aliases."""
    if pd.isna(value):
        return None
    text = str(value)
    if (preserve_padding or isinstance(value, str)) and text in labels:
        return text
    if preserve_padding:
        return None
    def numeric_code(raw):
        try:
            number = Decimal(str(raw))
        except InvalidOperation:
            return None
        return number if number.is_finite() else None

    key = numeric_code(value)
    if key is None:
        return text if text in labels else None
    candidates = [code for code in labels if numeric_code(code) == key]
    if len(candidates) == 1:
        return candidates[0]
    return None


def _normalize_category_mapping(mapping, variable, cycle):
    normalized = {}
    for code, label in mapping.items():
        key = _category_key(code)
        if key is None:
            raise ValueError(f"Category mapping for {variable} in cycle {cycle} has a missing code.")
        if key in normalized and normalized[key] != label:
            raise ValueError(
                f"Category mapping for {variable} in cycle {cycle} has conflicting "
                f"labels for equivalent code {key}."
            )
        normalized[key] = label
    return normalized


def _normalize_metadata_text(value):
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def _validated_category_mapping(mapping, variable, cycle, *, normalize_text=_normalize_metadata_text):
    normalized = _normalize_category_mapping(mapping, variable, cycle)
    label_codes = {}
    for code, label in normalized.items():
        label_key = normalize_text(label) if isinstance(label, str) else ""
        if not isinstance(label, str) or not label_key:
            raise ValueError(
                f"Category mapping for {variable} in cycle {cycle} has an empty "
                f"or malformed label for code {code}."
            )
        if label_key in label_codes:
            raise ValueError(
                f"Category mapping for {variable} in cycle {cycle} has ambiguous "
                f"duplicate labels for codes {label_codes[label_key]} and {code}. "
                "Review the data dictionary before pooling."
            )
        label_codes[label_key] = code
    return normalized


def numeric_ranges_compatible(infos):
    """Require confirmed bounds and equivalent units for a numeric comparison."""
    definitions = []
    for info in infos:
        ranges = info.get("numeric_ranges", [])
        if not ranges:
            return False
        definition = set()
        for row in ranges:
            # Unit punctuation carries meaning (e.g. m/s and m s).
            units = " ".join(unicodedata.normalize("NFKC", row.get("units") or "").casefold().split())
            try:
                lower = Decimal(str(row.get("lower")))
                upper = Decimal(str(row.get("upper")))
            except InvalidOperation:
                return False
            if not units or not lower.is_finite() or not upper.is_finite() or lower > upper:
                return False
            definition.add((lower, upper, units))
        definitions.append(definition)
    return bool(definitions) and all(definition == definitions[0] for definition in definitions[1:])


def has_numeric_range(variable, cycles, crosswalk, cycle_variable_info):
    return any(
        cycle_variable_info.get(cycle, {}).get(
            crosswalk.get(variable, {}).get(cycle) or variable, {}
        ).get("numeric_ranges")
        for cycle in cycles
    )


def assess_harmonized_compatibility(
    variable: str,
    cycles: list,
    crosswalk: dict,
    cycle_variable_info: dict,
    *, normalize_text=_normalize_metadata_text,
):
    """Return whether a crosswalk entry is safe to pool and the reason.

    Availability is not enough for pooling. This conservative check requires
    equivalent normalized descriptions and equivalent category-label sets in
    every selected cycle. Continuous variables are accepted when all cycles
    consistently have no categorical metadata.
    """
    variable_crosswalk = crosswalk.get(variable, {})
    metadata = []
    cycle_infos = []
    for cycle_value in cycles:
        cycle = str(cycle_value)
        cycle_variable = variable_crosswalk.get(cycle)
        if not cycle_variable:
            return False, f"No crosswalk variable for cycle {cycle}."
        variable_info = cycle_variable_info.get(cycle, {}).get(cycle_variable)
        if not variable_info:
            return False, f"No data-dictionary metadata for {cycle_variable} in {cycle}."
        cycle_infos.append(variable_info)
        description = normalize_text(variable_info.get("description") or "")
        if not description:
            return False, f"No description for {cycle_variable} in cycle {cycle}."
        try:
            mapping = _validated_category_mapping(
                variable_info.get("categories", {}), variable, cycle, normalize_text=normalize_text,
            )
        except ValueError as error:
            return False, str(error)
        category_labels = {normalize_text(label) for label in mapping.values()}
        metadata.append((cycle, cycle_variable, description, category_labels))

    if any(info.get("numeric_ranges") for info in cycle_infos):
        if not numeric_ranges_compatible(cycle_infos):
            return False, "Numeric units or range definitions differ or are unverified."
        return False, "Numeric measures require a numeric estimator."

    descriptions = {item[2] for item in metadata}
    if len(descriptions) != 1:
        details = "; ".join(
            f"{cycle} {cycle_variable}"
            for cycle, cycle_variable, _, _ in metadata
        )
        return False, f"Descriptions differ across mapped variables ({details})."

    category_sets = [item[3] for item in metadata]
    categorical_cycles = [
        metadata[index][0]
        for index, labels in enumerate(category_sets)
        if labels
    ]
    if categorical_cycles and len(categorical_cycles) != len(metadata):
        missing = [
            metadata[index][0]
            for index, labels in enumerate(category_sets)
            if not labels
        ]
        return False, (
            "Categorical metadata is missing for cycle(s): "
            + ", ".join(missing)
            + "."
        )
    if category_sets and any(labels != category_sets[0] for labels in category_sets[1:]):
        return False, "Response category labels differ across cycles."

    return True, "Descriptions and category structures match across cycles."


def filter_poolable_variables(
    variables: list,
    cycles: list,
    crosswalk: dict,
    cycle_variable_info: dict,
):
    """Split common columns into poolable variables and incompatibility reasons."""
    poolable = []
    issues = {}
    for variable in variables:
        compatible, reason = assess_harmonized_compatibility(
            variable, cycles, crosswalk, cycle_variable_info
        )
        if compatible:
            poolable.append(variable)
        else:
            issues[variable] = reason
    return poolable, issues


def prepare_pooled_variable(
    data: pd.DataFrame,
    variable: str,
    categories: dict,
    cycle_col: str = "CYCLE",
    cycle_variable_info: Optional[dict] = None,
    crosswalk: Optional[dict] = None,
):
    """Prepare comparable response values for cycle pooling.

    Cycle-specific data-dictionary categories are authoritative when supplied;
    the generated categories file is only a fallback. When category mappings
    exist, every observed cycle and non-null value must be mapped. This prevents
    unlike codes from being silently pooled. If no selected cycle has mappings,
    shared raw values are retained (for continuous variables and stable codes).

    Returns a copied frame, the analysis column name, and whether labels were
    harmonized.
    """
    if variable not in data.columns or cycle_col not in data.columns:
        raise ValueError(
            f"Pooling requires both {variable!r} and {cycle_col!r} columns."
        )

    cycles = data[cycle_col].dropna().astype(str).str.strip().unique().tolist()
    if cycle_variable_info is not None:
        mappings = {}
        variable_crosswalk = (crosswalk or {}).get(variable, {})
        for cycle in cycles:
            cycle_variable = variable_crosswalk.get(cycle) or variable
            variable_info = cycle_variable_info.get(cycle, {}).get(
                cycle_variable, {}
            )
            if variable_info.get("numeric_ranges"):
                raise ValueError(f"{variable} in {cycle} is a numeric measure and requires a numeric estimator.")
            mappings[cycle] = {**variable_info.get("categories", {}), **variable_info.get("missing_codes", {})}
    else:
        mappings = (
            categories.get(variable, {}).get("mappings", {})
            if categories
            else {}
        )
    cycle_mappings = {
        cycle: _validated_category_mapping(mappings.get(cycle, {}), variable, cycle)
        for cycle in cycles
    }
    cycles_with_mappings = [cycle for cycle, mapping in cycle_mappings.items() if mapping]

    if not cycles_with_mappings:
        return data, variable, False
    if len(cycles_with_mappings) != len(cycles):
        missing = sorted(set(cycles) - set(cycles_with_mappings))
        raise ValueError(
            f"Category harmonization for {variable} is incomplete; no mapping "
            f"is available for cycle(s): {', '.join(missing)}."
        )

    # Use the same identity rule for compatibility checks and response grouping.
    # Choose stable display labels regardless of cycle selection order.
    canonical_labels = {}
    for cycle in sorted(cycle_mappings):
        for label in cycle_mappings[cycle].values():
            canonical_labels.setdefault(
                _normalize_metadata_text(label),
                " ".join(unicodedata.normalize("NFKC", label).split()),
            )

    result = data.copy()
    result[POOLED_VALUE_COLUMN] = pd.NA
    for cycle, mapping in cycle_mappings.items():
        mask = result[cycle_col].astype(str).str.strip().eq(cycle)
        values = result.loc[mask, variable]
        keys = values.map(_category_key)
        unmapped = sorted(set(keys.dropna()) - set(mapping))
        if unmapped:
            preview = ", ".join(unmapped[:5])
            suffix = " ..." if len(unmapped) > 5 else ""
            raise ValueError(
                f"Category harmonization for {variable} has unmapped value(s) "
                f"in cycle {cycle}: {preview}{suffix}."
            )
        canonical_mapping = {
            code: canonical_labels[_normalize_metadata_text(label)]
            for code, label in mapping.items()
        }
        result.loc[mask, POOLED_VALUE_COLUMN] = keys.map(canonical_mapping).to_numpy()

    return result, POOLED_VALUE_COLUMN, True


def crosswalk_source_claims(crosswalk, cycle):
    """Return the targets claiming each source variable in a cycle."""
    claims = defaultdict(list)
    for target, mapping in crosswalk.items():
        source = mapping.get(cycle)
        if source and source != "Not Available":
            claims[source].append(target)
    return claims


def build_crosswalk(cycles, descriptions, *, overrides=None, diagnostics=None):
    """Build a crosswalk from same-code description matches and reviewed overrides."""
    overrides = overrides or {}
    diagnostics = [] if diagnostics is None else diagnostics
    reference = cycles[-1]
    reference_variables = descriptions[reference]
    crosswalk = {variable: {reference: variable} for variable in reference_variables}
    for variable, mapping in overrides.items():
        if variable not in crosswalk:
            raise ValueError(f"Unknown reference variable in crosswalk overrides: {variable}.")
        if not isinstance(mapping, dict):
            raise ValueError(f"Crosswalk overrides for {variable} must be a JSON object.")
        for cycle, source in mapping.items():
            if cycle not in cycles[:-1]:
                raise ValueError(f"Crosswalk override for {variable} must target an earlier cycle: {cycle}.")
            if source is not None and (not isinstance(source, str) or source not in descriptions[cycle]):
                raise ValueError(f"Unknown variable {source!r} in crosswalk override for {variable}, cycle {cycle}.")

    for cycle in cycles[:-1]:
        local_by_description = defaultdict(list)
        for source, description in descriptions[cycle].items():
            if description:
                local_by_description[response_label_key(description)].append(source)

        candidates_by_target = {
            variable: sorted(local_by_description.get(response_label_key(description or ""), []))
            for variable, description in reference_variables.items()
        }
        claims = defaultdict(list)
        for variable, candidates in candidates_by_target.items():
            if cycle in overrides.get(variable, {}):
                continue
            for source in candidates:
                claims[source].append(variable)
        for source, targets in sorted(claims.items()):
            if len(targets) > 1:
                diagnostics.append({
                    "cycle": cycle, "source": source, "targets": sorted(targets),
                    "reason": "Multiple reference variables claim this source",
                })

        for variable, candidates in candidates_by_target.items():
            crosswalk[variable][cycle] = None
            if len(candidates) > 1:
                diagnostics.append({
                    "cycle": cycle, "variable": variable, "candidates": candidates,
                    "reason": "Multiple source variables have the same description",
                })
            elif len(candidates) == 1:
                source = candidates[0]
                if source == variable and len(claims[source]) <= 1:
                    crosswalk[variable][cycle] = source
                elif source != variable and cycle not in overrides.get(variable, {}):
                    diagnostics.append({
                        "cycle": cycle, "variable": variable, "candidates": candidates,
                        "reason": "A renamed variable requires a reviewed override",
                    })

        for variable, mapping in overrides.items():
            if cycle in mapping:
                crosswalk[variable][cycle] = mapping[cycle]

        for source, targets in crosswalk_source_claims(crosswalk, cycle).items():
            if len(targets) > 1:
                raise ValueError(
                    f"Reviewed crosswalk maps {source} in {cycle} to several targets: "
                    f"{', '.join(sorted(targets))}. Review all competing matches."
                )
    return crosswalk


def screen_trend_crosswalk(crosswalk, cycles, cycle_variable_info, reviewed_overrides):
    """Keep approved source mappings with compatible metadata before trend loading."""
    claims = {cycle: crosswalk_source_claims(crosswalk, cycle) for cycle in cycles}
    accepted = {}
    excluded = {}
    for variable, mapping in crosswalk.items():
        for cycle in cycles:
            source = mapping.get(cycle)
            if not source or source == "Not Available":
                excluded[variable] = f"No approved source mapping for {cycle}."
                break
            if len(claims[cycle][source]) > 1:
                excluded[variable] = f"{source} in {cycle} is claimed by multiple variables."
                break
            if source != variable and reviewed_overrides.get(variable, {}).get(cycle) != source:
                excluded[variable] = f"The mapping to {source} in {cycle} needs a reviewed override."
                break
        else:
            compatible, reason = assess_harmonized_compatibility(
                variable, cycles, crosswalk, cycle_variable_info,
                normalize_text=lambda label: response_label_key(auto_harmonize(label)),
            )
            if compatible:
                accepted[variable] = mapping
            else:
                excluded[variable] = reason
    return accepted, excluded


_RESPONSE_ALIASES = {"yes": "Yes", "no": "No", "female": "Female", "male": "Male"}


def auto_harmonize(label: str) -> str:
    """Canonicalize whole response labels and preserve longer option text."""
    key = response_label_key(label)
    return canonical_nonresponse_label(label) or _RESPONSE_ALIASES.get(key, label.strip())


def get_common_harmonized_vars(cycles: list, crosswalk: dict, data_dict: dict) -> list:
    """
    Get harmonized variables that exist in all specified cycles.
    
    Args:
        cycles: List of cycle years
        crosswalk: Crosswalk dictionary
        data_dict: Dictionary mapping cycle -> DataFrame (with cycle-specific column names)
    
    Returns:
        List of harmonized variable names available in all cycles
    """
    common_vars = []
    
    for harmonized_var, cycle_mapping in crosswalk.items():
        available_in_all = True
        for cycle in cycles:
            cycle_specific_var = cycle_mapping.get(cycle)
            if not cycle_specific_var or cycle_specific_var not in data_dict[cycle].columns:
                available_in_all = False
                break
        
        if available_in_all:
            common_vars.append(harmonized_var)
    
    return common_vars
