"""Data loading functions for CCHS analysis."""

import os
import json
import pandas as pd
import streamlit as st
from config.settings import DATA_PATH, AVAILABLE_CYCLES


def build_harmonization_mapping(crosswalk: dict, cycle: str, available_columns) -> tuple[dict, list]:
    """
    Build a safe rename mapping for one cycle.

    If multiple harmonized variables point at the same source column, prefer the
    identity mapping (e.g. GEODVHR4 -> GEODVHR4) and otherwise keep the first
    mapping encountered. This prevents exact-match geography columns from being
    renamed away by alias entries later in the crosswalk.
    """
    rename_dict = {}
    available_vars = []
    available_column_set = set(available_columns)

    for harmonized_var, cycle_mapping in crosswalk.items():
        cycle_specific_var = cycle_mapping.get(cycle)
        if not cycle_specific_var or cycle_specific_var == "Not Available":
            continue
        if cycle_specific_var not in available_column_set:
            continue

        existing_target = rename_dict.get(cycle_specific_var)
        if existing_target is None:
            rename_dict[cycle_specific_var] = harmonized_var
            available_vars.append(harmonized_var)
            continue

        if existing_target == cycle_specific_var:
            continue

        if harmonized_var == cycle_specific_var:
            rename_dict[cycle_specific_var] = harmonized_var
            if existing_target in available_vars:
                available_vars.remove(existing_target)
            if harmonized_var not in available_vars:
                available_vars.append(harmonized_var)

    return rename_dict, available_vars


def restore_geography_aliases(df: pd.DataFrame) -> pd.DataFrame:
    """
    Restore expected geography columns when an older harmonization pass renamed
    them to alias fields.
    """
    restored = df.copy()

    if 'GEODVHR4' not in restored.columns and 'GEODVOHR' in restored.columns:
        restored['GEODVHR4'] = restored['GEODVOHR']

    return restored


@st.cache_data
def load_cycle_data(cycle: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load main data and bootstrap data for a specific cycle."""
    data_file = os.path.join(DATA_PATH, f"hs{cycle}_on_distr.parquet")
    bootstrap_file = os.path.join(DATA_PATH, f"hs{cycle}_on_bootwt.parquet")
    
    if os.path.exists(data_file) and os.path.exists(bootstrap_file):
        data = pd.read_parquet(data_file)
        bootstrap_data = pd.read_parquet(bootstrap_file)
        return data, bootstrap_data
    else:
        st.error(f"Data files for cycle {cycle} are missing. Please check the 'data/' directory.")
        return None, None


@st.cache_data
def load_variable_descriptions(cycle: str) -> tuple[pd.DataFrame, dict]:
    """Load variable descriptions from harmonized JSON file for a specific cycle."""
    try:
        # Load from harmonized JSON file first
        json_file = os.path.join("harmonization", f"CCHS_{cycle}.json")
        if os.path.exists(json_file):
            with open(json_file, "r", encoding="utf-8") as f:
                var_dict = json.load(f)
            
            # Extract descriptions from JSON structure
            descriptions_data = []
            desc_dict = {}
            
            for var_name, var_info in var_dict.items():
                description = var_info.get("description", "")
                if description:
                    descriptions_data.append({
                        'Variable': var_name,
                        'Description': description
                    })
                    desc_dict[var_name] = description
            
            # Ensure all variables are included, even if description is missing
            for var_name in var_dict.keys():
                if var_name not in desc_dict:
                    descriptions_data.append({
                        'Variable': var_name,
                        'Description': "No description available"
                    })
                    desc_dict[var_name] = "No description available"
            
            # Create DataFrame from extracted data
            if descriptions_data:
                desc_df = pd.DataFrame(descriptions_data)
                return desc_df, desc_dict
        
        # Fallback to CSV file if JSON doesn't exist or is empty
        desc_file = os.path.join(DATA_PATH, f"CCHS_{cycle}_Recoded_Variables.csv")
        if os.path.exists(desc_file):
            descriptions = pd.read_csv(desc_file)
            desc_dict = dict(zip(descriptions['Variable'], descriptions['Description']))
            return descriptions, desc_dict
        
        # If neither exists, return empty
        return None, {}
        
    except Exception as e:
        st.error(f"Error loading variable descriptions for cycle {cycle}: {e}")
        return None, {}


@st.cache_data
def load_json_variable_descriptions(cycle: str) -> dict:
    """Load JSON variable descriptions for a specific cycle (legacy function for compatibility)."""
    json_file = os.path.join("harmonization", f"CCHS_{cycle}.json")
    if os.path.exists(json_file):
        with open(json_file, "r", encoding="utf-8") as f:
            var_dict = json.load(f)
        return {k: v.get("description", "") for k, v in var_dict.items()}
    return {}


@st.cache_data
def load_cycle_variable_info(cycle: str) -> dict:
    """Load complete variable information (descriptions AND categories) for a specific cycle."""
    json_file = os.path.join("harmonization", f"CCHS_{cycle}.json")
    if os.path.exists(json_file):
        with open(json_file, "r", encoding="utf-8") as f:
            from src.data.codebook_extractor import type_codebook_metadata

            return {name: type_codebook_metadata(info) for name, info in json.load(f).items()}
    return {}


@st.cache_data
def load_crosswalk() -> dict:
    """Load harmonization crosswalk."""
    crosswalk_file = os.path.join("harmonization", "crosswalk.json")
    if os.path.exists(crosswalk_file):
        with open(crosswalk_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


@st.cache_data
def load_categories() -> dict:
    """Load harmonization categories."""
    categories_file = os.path.join("harmonization", "categories.json")
    if os.path.exists(categories_file):
        with open(categories_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


@st.cache_data
def load_ontario_csd_lookup() -> dict:
    """Load the Ontario census subdivision code-to-name lookup."""
    lookup_file = os.path.join("harmonization", "ontario_csd_lookup.json")
    if os.path.exists(lookup_file):
        with open(lookup_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


@st.cache_data
def load_ontario_official_municipalities() -> dict:
    """Load the official Ontario municipalities lookup keyed by CSD code."""
    lookup_file = os.path.join("harmonization", "ontario_official_municipalities.json")
    if os.path.exists(lookup_file):
        with open(lookup_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


@st.cache_data
def merge_data(filtered_data, bootstrap_data):
    """Merge survey records with bootstrap weights without pooling cycles.

    Multi-cycle trend analysis keeps each survey cycle independent. When a
    ``CYCLE`` column is present, it must be present on both frames and becomes
    part of the join key. The one-to-one validation prevents repeated IDs from
    silently multiplying records and biasing estimates.
    """
    survey_has_cycle = 'CYCLE' in filtered_data.columns
    bootstrap_has_cycle = 'CYCLE' in bootstrap_data.columns

    if survey_has_cycle != bootstrap_has_cycle:
        raise ValueError(
            "Cycle-aware analysis requires a CYCLE column on both survey and "
            "bootstrap data. Regenerate precomputed files if necessary."
        )

    join_columns = ['ONT_ID']
    if survey_has_cycle:
        join_columns.insert(0, 'CYCLE')

    return pd.merge(
        filtered_data,
        bootstrap_data,
        on=join_columns,
        how='left',
        validate='one_to_one',
    )


@st.cache_data
def load_multi_cycle_data(cycles: list, crosswalk: dict, categories: dict):
    """
    Load and harmonize data from multiple cycles using pre-computed crosswalk.
    This uses simple column renaming (no value transformation) for performance.
    
    Args:
        cycles: List of cycle years to load (e.g., ["2021", "2022", "2023"])
        crosswalk: Crosswalk dictionary mapping harmonized_var -> {cycle: cycle_specific_var}
        categories: Categories dictionary (not used, kept for compatibility)
    
    Returns:
        frames (tuple[pd.DataFrame | None, pd.DataFrame | None]): Combined survey
            and bootstrap frames, or (None, None) if an error occurs.
    """
    if not cycles:
        st.error("No cycles specified for multi-cycle loading.")
        return None, None
    
    if not crosswalk:
        st.warning("No crosswalk provided. Loading cycles without harmonization.")
    
    combined_data_list = []
    combined_bootstrap_list = []
    
    for cycle in cycles:
        # Load raw data for this cycle
        data, bootstrap_data = load_cycle_data(cycle)
        if data is None or bootstrap_data is None:
            st.warning(f"Skipping cycle {cycle} due to missing data files.")
            continue

        rename_dict = {}
        if crosswalk:
            rename_dict, _ = build_harmonization_mapping(crosswalk, cycle, data.columns)
        
        # Apply harmonization - just column rename, no value transformation (fast!)
        harmonized_data = data.rename(columns=rename_dict) if rename_dict else data.copy()
        harmonized_data = restore_geography_aliases(harmonized_data)
        harmonized_data['CYCLE'] = cycle
        
        cycle_bootstrap = bootstrap_data.copy()
        cycle_bootstrap['CYCLE'] = cycle

        combined_data_list.append(harmonized_data)
        combined_bootstrap_list.append(cycle_bootstrap)
    
    if not combined_data_list:
        st.error("No valid cycles could be loaded.")
        return None, None
    
    # Before the concat line, check for and remove duplicate columns
    for i, df in enumerate(combined_data_list):
        duplicates = df.columns[df.columns.duplicated()].unique()
        if len(duplicates) > 0:
            import streamlit as st
            st.warning(f"Cycle {cycles[i]} has duplicate columns: {duplicates.tolist()}")
            print(f"Duplicate columns in cycle {cycles[i]}: {duplicates.tolist()}")
            # Remove duplicate columns, keeping first occurrence
            combined_data_list[i] = df.loc[:, ~df.columns.duplicated()]
    
    # Same check for bootstrap data if it exists
    if combined_bootstrap_list:
        for i, df in enumerate(combined_bootstrap_list):
            duplicates = df.columns[df.columns.duplicated()].unique()
            if len(duplicates) > 0:
                import streamlit as st
                st.warning(f"Cycle {cycles[i]} bootstrap data has duplicate columns: {duplicates.tolist()}")
                combined_bootstrap_list[i] = df.loc[:, ~df.columns.duplicated()]
    
    # Combine all cycles (fast concat operation)
    combined_data = pd.concat(combined_data_list, ignore_index=True)
    combined_bootstrap = pd.concat(combined_bootstrap_list, ignore_index=True)
    
    return combined_data, combined_bootstrap


# Legacy function for backward compatibility
@st.cache_data
def load_data():
    """Legacy function - loads 2021 data by default for backward compatibility."""
    return load_cycle_data("2021")
