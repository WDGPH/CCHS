"""Precompute harmonized datasets for multi-cycle analysis."""

import pandas as pd
import pyarrow.parquet as pq
from pathlib import Path
import json
from hashlib import sha256
from tempfile import TemporaryDirectory
from uuid import uuid4
from typing import Dict, List, Tuple, Optional
from src.data.loader import build_harmonization_mapping, restore_geography_aliases


# Default precompute directory
PRECOMPUTE_DIR = Path("data/precomputed")
# Version 3 uses the loader that rejects colliding rename targets.
PRECOMPUTE_FORMAT_VERSION = 3


def crosswalk_fingerprint(crosswalk, cycle):
    """Hash only the effective source-to-target mappings for this cache."""
    sources = {
        mapping.get(cycle) for mapping in crosswalk.values()
        if mapping.get(cycle) and mapping[cycle] != "Not Available"
    }
    effective, _ = build_harmonization_mapping(crosswalk, cycle, sources)
    payload = json.dumps([PRECOMPUTE_FORMAT_VERSION, effective], sort_keys=True)
    return sha256(payload.encode("utf-8")).hexdigest()


def inspect_precomputed_cache(cycle, crosswalk, save_dir=PRECOMPUTE_DIR):
    """Return the verified metadata snapshot or the reason a cache is unusable."""
    data_path = save_dir / f"harmonized_data_{cycle}.parquet"
    bootstrap_path = save_dir / f"harmonized_bootstrap_{cycle}.parquet"
    meta_path = save_dir / f"metadata_{cycle}.json"
    if not all(path.is_file() for path in (data_path, bootstrap_path, meta_path)):
        return None, "Cache files are incomplete or missing."
    try:
        metadata = load_precomputed_metadata(cycle, save_dir)
    except (OSError, ValueError):
        return None, "Cache metadata cannot be read."
    if not isinstance(metadata, dict) or not isinstance(metadata.get("available_vars"), list):
        return None, "Cache metadata is invalid."
    if metadata.get("cycle") != cycle:
        return None, "Cache metadata identifies a different cycle."
    fingerprint = metadata.get("crosswalk_fingerprint")
    if not fingerprint:
        return None, "Cache predates crosswalk fingerprinting."
    if fingerprint != crosswalk_fingerprint(crosswalk, cycle):
        return None, "The crosswalk or precompute format has changed."
    generation = metadata.get("precompute_generation")
    try:
        for path in (data_path, bootstrap_path):
            schema = pq.read_schema(path)
            attrs = json.loads((schema.metadata or {}).get(b"PANDAS_ATTRS", b"{}"))
            if (not isinstance(attrs, dict) or not generation
                    or attrs.get("crosswalk_fingerprint") != fingerprint
                    or attrs.get("precompute_generation") != generation):
                return None, "Cache data and availability metadata are from different builds."
    except (OSError, ValueError):
        return None, "Cache data metadata cannot be read."
    return metadata, None


def precompute_unavailable_reason(cycle, crosswalk, save_dir=PRECOMPUTE_DIR):
    return inspect_precomputed_cache(cycle, crosswalk, save_dir)[1]


def check_precompute_status(cycles: List[str], save_dir: Path = PRECOMPUTE_DIR, *, crosswalk=None) -> Dict[str, bool]:
    """
    Check which cycles have been precomputed.
    
    Args:
        cycles: List of cycle years (e.g., ["2021", "2022", "2023"])
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Dictionary mapping cycle -> True/False (precomputed status)
    """
    if crosswalk is not None:
        return {
            cycle: precompute_unavailable_reason(cycle, crosswalk, save_dir) is None
            for cycle in cycles
        }
    status = {}
    
    for cycle in cycles:
        data_path = save_dir / f"harmonized_data_{cycle}.parquet"
        bootstrap_path = save_dir / f"harmonized_bootstrap_{cycle}.parquet"
        meta_path = save_dir / f"metadata_{cycle}.json"
        status[cycle] = (
            data_path.exists()
            and bootstrap_path.exists()
            and meta_path.exists()
        )
    
    return status


def load_precomputed_data(cycle: str, save_dir: Path = PRECOMPUTE_DIR) -> pd.DataFrame:
    """
    Load precomputed harmonized data for a cycle.
    
    Args:
        cycle: Cycle year (e.g., "2021")
        save_dir: Directory where precomputed data is stored
    
    Returns:
        DataFrame with harmonized variables
    
    Raises:
        FileNotFoundError: If precomputed data doesn't exist
    """
    path = save_dir / f"harmonized_data_{cycle}.parquet"
    
    if not path.exists():
        raise FileNotFoundError(f"Precomputed data not found: {path}")
    
    return pd.read_parquet(path)


def load_precomputed_bootstrap(cycle: str, save_dir: Path = PRECOMPUTE_DIR) -> pd.DataFrame:
    """
    Load precomputed bootstrap weights for a cycle.
    
    Args:
        cycle: Cycle year (e.g., "2021")
        save_dir: Directory where precomputed data is stored
    
    Returns:
        DataFrame with bootstrap weights (ONT_ID and BSW columns)
    
    Raises:
        FileNotFoundError: If precomputed data doesn't exist
    """
    path = save_dir / f"harmonized_bootstrap_{cycle}.parquet"
    
    if not path.exists():
        raise FileNotFoundError(f"Precomputed bootstrap data not found: {path}")
    
    return pd.read_parquet(path)


def load_precomputed_metadata(cycle: str, save_dir: Path = PRECOMPUTE_DIR) -> Dict:
    """
    Load metadata for precomputed cycle.
    
    Args:
        cycle: Cycle year (e.g., "2021")
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Dictionary with metadata (available_vars, record_count, etc.)
    
    Raises:
        FileNotFoundError: If metadata doesn't exist
    """
    path = save_dir / f"metadata_{cycle}.json"
    
    if not path.exists():
        raise FileNotFoundError(f"Metadata not found: {path}")
    
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def get_common_variables(cycles: List[str], save_dir: Path = PRECOMPUTE_DIR, *, crosswalk=None) -> List[str]:
    """
    Get variables available across all selected cycles using precomputed metadata.
    
    Args:
        cycles: List of cycle years
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Sorted list of common harmonized variable names
    """
    all_vars = []
    for cycle in cycles:
        if crosswalk is not None:
            meta, reason = inspect_precomputed_cache(cycle, crosswalk, save_dir)
            if reason is not None:
                return []
        else:
            try:
                meta = load_precomputed_metadata(cycle, save_dir)
            except FileNotFoundError:
                return []
        all_vars.append(set(meta["available_vars"]))

    # Find intersection
    common = set.intersection(*all_vars) if all_vars else set()
    return sorted(list(common))


def precompute_cycle_data(
    cycle: str,
    crosswalk: Dict,
    data_path: str = "data",
    save_dir: Path = PRECOMPUTE_DIR
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
    """
    Precompute harmonized data for a single cycle.

    Creates:
    - harmonized_data_{cycle}.parquet: Harmonized survey data
    - harmonized_bootstrap_{cycle}.parquet: Bootstrap weights with ONT_ID
    - metadata_{cycle}.json: Variable metadata and availability

    Category value labels are not baked in here - they're resolved at
    display time from categories.json via get_value_label().

    Args:
        cycle: Cycle year (e.g., "2021")
        crosswalk: Crosswalk dictionary for variable harmonization
        data_path: Path to raw data files
        save_dir: Directory to save precomputed files

    Returns:
        Tuple of (harmonized_data, harmonized_bootstrap, metadata)
    """
    import os
    print(f"Precomputing {cycle}...")
    
    # Create output directory if needed
    save_dir.mkdir(parents=True, exist_ok=True)
    
    # Load raw data
    data_file = os.path.join(data_path, f"hs{cycle}_on_distr.parquet")
    bootstrap_file = os.path.join(data_path, f"hs{cycle}_on_bootwt.parquet")
    
    if not os.path.exists(data_file) or not os.path.exists(bootstrap_file):
        raise FileNotFoundError(f"Raw data files not found for cycle {cycle}")
    
    data = pd.read_parquet(data_file)
    bootstrap_data = pd.read_parquet(bootstrap_file)
    
    # Create harmonization mapping for this cycle
    rename_dict, available_vars = build_harmonization_mapping(
        crosswalk, cycle, data.columns
    )
    
    # Apply harmonization (rename columns)
    harmonized_data = data.rename(columns=rename_dict)
    harmonized_data = restore_geography_aliases(harmonized_data)
    
    # Handle duplicate columns (keep first occurrence only)
    # This can happen when multiple cycle-specific variables map to same harmonized name
    if harmonized_data.columns.duplicated().any():
        duplicate_cols = harmonized_data.columns[harmonized_data.columns.duplicated()].unique().tolist()
        print(f"   ⚠️  Warning: Removing {len(duplicate_cols)} duplicate columns: {duplicate_cols[:10]}{'...' if len(duplicate_cols) > 10 else ''}")
        harmonized_data = harmonized_data.loc[:, ~harmonized_data.columns.duplicated(keep='first')]
    
    # Add CYCLE column for multi-cycle identification
    harmonized_data['CYCLE'] = cycle
    
    # Keep only harmonized columns plus core variables
    core_vars = ['ONT_ID', 'WTS_S', 'GEODVHR4', 'GEODVCSD']
    # Add age column (varies by cycle)
    if 'DHH_AGE' in harmonized_data.columns:
        core_vars.append('DHH_AGE')
    if 'AWCAGE' in harmonized_data.columns:
        core_vars.append('AWCAGE')
    
    # Keep harmonized vars + core vars that exist
    cols_to_keep = list(set(available_vars + core_vars + ['CYCLE']) & set(harmonized_data.columns))
    harmonized_data = harmonized_data[cols_to_keep]
    
    # Cycle-qualified bootstrap data keeps trend comparisons independent and
    # prevents repeated ONT_ID values in different years from cross-joining.
    harmonized_bootstrap = bootstrap_data.copy()
    harmonized_bootstrap['CYCLE'] = cycle
    
    fingerprint = crosswalk_fingerprint(crosswalk, cycle)
    generation = uuid4().hex
    provenance = {"crosswalk_fingerprint": fingerprint, "precompute_generation": generation}
    harmonized_data.attrs.update(provenance)
    harmonized_bootstrap.attrs.update(provenance)
    metadata = {
        'cycle': cycle,
        'available_vars': available_vars,
        'record_count': len(harmonized_data),
        'core_vars': core_vars,
        'precompute_date': pd.Timestamp.now().isoformat(),
        'harmonization_mapping': rename_dict,
        **provenance,
    }

    output_path = save_dir / f"harmonized_data_{cycle}.parquet"
    bootstrap_output_path = save_dir / f"harmonized_bootstrap_{cycle}.parquet"
    metadata_path = save_dir / f"metadata_{cycle}.json"
    # Stage all files first. Publish metadata last and require generation
    # agreement when readers see a partial or concurrent replacement.
    with TemporaryDirectory(dir=save_dir) as staging:
        staged = Path(staging)
        harmonized_data.to_parquet(staged / output_path.name, index=False)
        harmonized_bootstrap.to_parquet(staged / bootstrap_output_path.name, index=False)
        (staged / metadata_path.name).write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        for path in (output_path, bootstrap_output_path, metadata_path):
            (staged / path.name).replace(path)

    print(f"✅ {cycle}: {len(available_vars)} variables, {len(harmonized_data):,} records")
    print(f"   Saved to: {output_path}")
    
    return harmonized_data, harmonized_bootstrap, metadata


def precompute_all_cycles(
    cycles: List[str],
    crosswalk: Dict,
    data_path: str = "data",
    save_dir: Path = PRECOMPUTE_DIR
) -> Dict[str, Dict]:
    """
    Precompute data for all specified cycles.

    Args:
        cycles: List of cycle years to precompute
        crosswalk: Crosswalk dictionary
        data_path: Path to raw data files
        save_dir: Directory to save precomputed files

    Returns:
        Dictionary mapping cycle -> {'data': DataFrame, 'bootstrap': DataFrame, 'metadata': Dict}
    """
    results = {}

    for cycle in cycles:
        try:
            data, bootstrap, meta = precompute_cycle_data(
                cycle, crosswalk, data_path, save_dir
            )
            results[cycle] = {
                'data': data,
                'bootstrap': bootstrap,
                'metadata': meta
            }
        except Exception as e:
            print(f"❌ Failed to precompute {cycle}: {e}")
            import traceback
            traceback.print_exc()
    
    return results


def run_precompute_workflow(
    cycles: List[str],
    crosswalk: Dict,
    data_path: str = "data",
    save_dir: Path = PRECOMPUTE_DIR
) -> Dict:
    """
    Run the full precompute workflow and return a compact status summary.

    Args:
        cycles: List of cycle years to precompute
        crosswalk: Crosswalk dictionary
        data_path: Path to raw data files
        save_dir: Directory to save precomputed files

    Returns:
        Dictionary with success flag, validation results, and per-cycle summary.
    """
    results = precompute_all_cycles(
        cycles=cycles,
        crosswalk=crosswalk,
        data_path=data_path,
        save_dir=save_dir,
    )

    if not results:
        return {
            "success": False,
            "results": {},
            "validation": {},
            "message": "No cycles were successfully precomputed.",
        }

    validation = validate_precomputed_data(list(results.keys()), save_dir)

    try:
        create_variable_availability_index(
            cycles=list(results.keys()),
            save_dir=save_dir,
        )
    except Exception as exc:
        print(f"⚠️ Failed to create availability index: {exc}")

    all_valid = all(validation.values()) if validation else False
    return {
        "success": all_valid,
        "results": {
            cycle: {
                "record_count": result["metadata"]["record_count"],
                "available_vars": len(result["metadata"]["available_vars"]),
            }
            for cycle, result in results.items()
        },
        "validation": validation,
        "message": "Precompute completed successfully." if all_valid else "Precompute completed, but validation failed for one or more cycles.",
    }


def load_variable_availability_index(
    save_dir: Path = PRECOMPUTE_DIR, *, crosswalk=None,
) -> Dict[str, List[str]]:
    """
    Load the variable availability index (which variables exist in which cycles).

    Pass the active crosswalk when using the index for analysis so stale
    cycles are excluded and rebuilt metadata is reflected.
    
    Args:
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Dictionary mapping variable_name -> [list of cycles where it exists]
    """
    index_path = save_dir / "variable_availability.json"
    
    if not index_path.exists():
        raise FileNotFoundError(f"Variable availability index not found: {index_path}")
    
    with open(index_path, encoding="utf-8") as f:
        index = json.load(f)
    if crosswalk is None:
        return index

    # Reuse current sidecars for every cycle listed in the serialized index.
    # The index may predate a rebuild that refreshed the data and metadata.
    cycles = sorted({cycle for listed in index.values() for cycle in listed})
    current = {}
    for cycle in cycles:
        metadata, reason = inspect_precomputed_cache(cycle, crosswalk, save_dir)
        if reason is None:
            for variable in metadata["available_vars"]:
                current.setdefault(variable, []).append(cycle)
    return current


def create_variable_availability_index(
    cycles: List[str],
    save_dir: Path = PRECOMPUTE_DIR
) -> Dict[str, List[str]]:
    """
    Create a variable availability index from precomputed metadata.
    
    Args:
        cycles: List of cycles to include in index
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Dictionary mapping variable_name -> [list of cycles where it exists]
    """
    availability_index = {}
    
    for cycle in cycles:
        try:
            meta = load_precomputed_metadata(cycle, save_dir)
            for var in meta['available_vars']:
                if var not in availability_index:
                    availability_index[var] = []
                availability_index[var].append(cycle)
        except FileNotFoundError:
            print(f"⚠️ Metadata not found for {cycle}, skipping...")
            continue
    
    # Save index
    index_path = save_dir / "variable_availability.json"
    with open(index_path, 'w') as f:
        json.dump(availability_index, f, indent=2)
    
    print(f"✅ Variable availability index created: {len(availability_index)} variables")
    print(f"   Saved to: {index_path}")
    
    return availability_index


def validate_precomputed_data(cycles: List[str], save_dir: Path = PRECOMPUTE_DIR) -> Dict[str, bool]:
    """
    Validate that precomputed data exists and is loadable for specified cycles.
    
    Args:
        cycles: List of cycles to validate
        save_dir: Directory where precomputed data is stored
    
    Returns:
        Dictionary mapping cycle -> True (valid) or False (invalid/missing)
    """
    validation = {}
    
    for cycle in cycles:
        try:
            # Try loading data
            data = load_precomputed_data(cycle, save_dir)
            bootstrap = load_precomputed_bootstrap(cycle, save_dir)
            metadata = load_precomputed_metadata(cycle, save_dir)
            
            # Basic validation checks
            checks = [
                len(data) > 0,
                'CYCLE' in data.columns,
                'ONT_ID' in data.columns,
                len(bootstrap) > 0,
                'ONT_ID' in bootstrap.columns,
                'CYCLE' in bootstrap.columns,
                len(metadata.get('available_vars', [])) > 0,
                metadata.get('cycle') == cycle
            ]
            
            validation[cycle] = all(checks)
            
            if validation[cycle]:
                print(f"✅ {cycle}: Valid ({len(data):,} records, {len(metadata['available_vars'])} vars)")
            else:
                print(f"❌ {cycle}: Failed validation checks")
                
        except Exception as e:
            print(f"❌ {cycle}: {e}")
            validation[cycle] = False
    
    return validation
