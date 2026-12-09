"""Smart data loader that uses precomputed data when available, falls back to real-time."""

import pandas as pd
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from src.data.loader import build_harmonization_mapping, restore_geography_aliases
from src.data.precompute import (
    load_precomputed_data,
    load_precomputed_bootstrap,
    load_precomputed_metadata,
    check_precompute_status,
    crosswalk_fingerprint,
    precompute_unavailable_reason,
    get_common_variables,
    PRECOMPUTE_DIR
)


def smart_load_cycle(
    cycle: str,
    crosswalk: Dict = None,
    use_precompute: bool = True,
    *, save_dir: Path = PRECOMPUTE_DIR,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict, bool]:
    """
    Smart loader that uses precomputed data when available, falls back to real-time.

    Args:
        cycle: Cycle name (e.g., "2021")
        crosswalk: Crosswalk dictionary (needed for real-time harmonization)
        use_precompute: Whether to attempt using precomputed data

    Returns:
        Tuple of (harmonized_data, bootstrap_data, metadata, is_precomputed)
    """
    is_precomputed = False
    
    # Try precomputed first if enabled
    if use_precompute and crosswalk is not None:
        try:
            status = check_precompute_status([cycle], save_dir, crosswalk=crosswalk)
            if status.get(cycle, False):
                data = load_precomputed_data(cycle, save_dir)
                if data.attrs.get("crosswalk_fingerprint") != crosswalk_fingerprint(crosswalk, cycle):
                    raise ValueError("Precomputed data does not match the active crosswalk.")
                data = restore_geography_aliases(data)
                bootstrap = load_precomputed_bootstrap(cycle, save_dir)
                if 'CYCLE' not in bootstrap.columns:
                    raise ValueError(
                        f"Precomputed bootstrap data for {cycle} is missing CYCLE. "
                        "Regenerate precomputed files."
                    )
                metadata = load_precomputed_metadata(cycle, save_dir)
                if metadata.get("crosswalk_fingerprint") != data.attrs["crosswalk_fingerprint"]:
                    raise ValueError("Precomputed data and metadata have different crosswalk fingerprints.")
                is_precomputed = True
                return data, bootstrap, metadata, is_precomputed
        except Exception as e:
            print(f"⚠️ Failed to load precomputed data for {cycle}: {e}")
            print("Falling back to real-time processing...")
    
    # Fall back to real-time processing
    if crosswalk is None:
        raise ValueError("Crosswalk required for real-time processing")
    
    # Import here to avoid circular dependency
    from src.data.loader import load_cycle_data
    
    # Load raw data
    raw_data, bootstrap_data = load_cycle_data(cycle)
    
    # Create harmonization mapping
    rename_dict, available_vars = build_harmonization_mapping(
        crosswalk, cycle, raw_data.columns
    )
    
    # Apply harmonization
    harmonized_data = raw_data.rename(columns=rename_dict)
    harmonized_data = restore_geography_aliases(harmonized_data)
    
    # Add CYCLE column
    harmonized_data['CYCLE'] = cycle
    bootstrap_data = bootstrap_data.copy()
    bootstrap_data['CYCLE'] = cycle
    
    # Create metadata
    metadata = {
        'cycle': cycle,
        'available_vars': available_vars,
        'record_count': len(harmonized_data),
        'harmonization_mapping': rename_dict,
        'realtime': True
    }
    
    return harmonized_data, bootstrap_data, metadata, is_precomputed


def smart_load_multiple_cycles(
    cycles: List[str],
    crosswalk: Dict = None,
    use_precompute: bool = True,
    *, save_dir: Path = PRECOMPUTE_DIR,
) -> Dict[str, Dict]:
    """
    Load multiple cycles using smart loading.

    Args:
        cycles: List of cycle years to load
        crosswalk: Crosswalk dictionary (needed for real-time fallback)
        use_precompute: Whether to attempt using precomputed data

    Returns:
        Dict mapping cycle -> {
            'data': DataFrame,
            'bootstrap': DataFrame,
            'metadata': Dict,
            'precomputed': bool
        }
    """
    results = {}

    for cycle in cycles:
        try:
            data, bootstrap, metadata, is_precomputed = smart_load_cycle(
                cycle, crosswalk, use_precompute, save_dir=save_dir,
            )
            results[cycle] = {
                'data': data,
                'bootstrap': bootstrap,
                'metadata': metadata,
                'precomputed': is_precomputed
            }
        except Exception as e:
            print(f"❌ Error loading {cycle}: {e}")
            import traceback
            traceback.print_exc()
            continue
    
    return results


def get_common_vars_smart(
    cycles: List[str],
    crosswalk: Dict = None,
    use_precompute: bool = True,
    *, save_dir: Path = PRECOMPUTE_DIR,
) -> List[str]:
    """
    Get common variables across cycles using smart approach.
    Uses precomputed metadata when available for speed.

    Args:
        cycles: List of cycle years
        crosswalk: Crosswalk dictionary (needed for real-time fallback)
        use_precompute: Whether to attempt using precomputed data

    Returns:
        Sorted list of common harmonized variable names
    """
    # Check if all cycles are precomputed
    if use_precompute and crosswalk is not None:
        status = check_precompute_status(cycles, save_dir, crosswalk=crosswalk)
        all_precomputed = all(status.get(c, False) for c in cycles)

        if all_precomputed:
            # Fast path - use precomputed metadata
            try:
                return get_common_variables(cycles, save_dir, crosswalk=crosswalk)
            except Exception as e:
                print(f"⚠️ Failed to get common vars from precomputed: {e}")

    # Slow path - load and check manually
    cycle_data = smart_load_multiple_cycles(cycles, crosswalk, use_precompute, save_dir=save_dir)

    if not cycles or set(cycle_data) != set(cycles):
        return []

    # Get intersection of available vars
    all_vars = [set(result['metadata']['available_vars']) for result in cycle_data.values()]
    common = set.intersection(*all_vars) if all_vars else set()
    return sorted(list(common))


def load_and_combine_cycles_smart(
    cycles: List[str],
    crosswalk: Dict = None,
    use_precompute: bool = True,
    *, save_dir: Path = PRECOMPUTE_DIR,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Load multiple cycles and combine into single DataFrames.
    Smart loader that uses precomputed data when available.

    Args:
        cycles: List of cycle years to load and combine
        crosswalk: Crosswalk dictionary (needed for real-time fallback)
        use_precompute: Whether to attempt using precomputed data

    Returns:
        Tuple of (combined_data, combined_bootstrap)
    """
    # Load all cycles
    cycle_data = smart_load_multiple_cycles(cycles, crosswalk, use_precompute, save_dir=save_dir)
    
    if not cycle_data:
        raise ValueError("No cycles were successfully loaded")
    
    # Combine data
    combined_data_list = []
    combined_bootstrap_list = []
    
    for cycle, result in cycle_data.items():
        combined_data_list.append(result['data'])
        combined_bootstrap_list.append(result['bootstrap'])
    
    # Concatenate
    combined_data = pd.concat(combined_data_list, ignore_index=True)
    combined_bootstrap = pd.concat(combined_bootstrap_list, ignore_index=True)
    
    return combined_data, combined_bootstrap


def get_precompute_summary(cycles: List[str], crosswalk: Dict, *, save_dir: Path = PRECOMPUTE_DIR) -> Dict:
    """
    Get summary of precompute status for cycles.
    
    Args:
        cycles: List of cycle years to check
    
    Returns:
        Dictionary with summary information
    """
    reasons = {
        cycle: precompute_unavailable_reason(cycle, crosswalk, save_dir)
        for cycle in cycles
    }
    precomputed = [c for c, reason in reasons.items() if reason is None]
    missing = [c for c in cycles if reasons[c] is not None]

    summary = {
        'total_cycles': len(cycles),
        'precomputed_cycles': precomputed,
        'missing_cycles': missing,
        'unavailable_reasons': {c: reasons[c] for c in missing},
        'all_precomputed': len(missing) == 0,
        'none_precomputed': len(precomputed) == 0,
        'partial_precomputed': 0 < len(precomputed) < len(cycles)
    }
    
    # Try to get common variables if all precomputed
    if summary['all_precomputed']:
        try:
            common_vars = get_common_variables(cycles, save_dir, crosswalk=crosswalk)
            summary['common_variables_count'] = len(common_vars)
        except Exception:
            summary['common_variables_count'] = None
    
    return summary
