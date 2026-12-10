"""
Refactored CCHS Analysis Application
Main entry point using modular components with multi-cycle support
"""

import streamlit as st
import pandas as pd
import time
from functools import partial
import hashlib
import json

# Import all modules from the refactored structure
from config.settings import (
    APP_BRANDING, PAGE_CONFIG, DEFAULT_CYCLE, AVAILABLE_CYCLES,
    DEFAULT_WEIGHT_COLUMN, BOOTSTRAP_PREFIX,
)
from config.styles import CSS_STYLES
from src.data.loader import (
    load_cycle_data, load_multi_cycle_data, 
    load_variable_descriptions, load_json_variable_descriptions, 
    load_cycle_variable_info, load_crosswalk, load_crosswalk_overrides, load_categories, merge_data
)
from src.data.processor import create_age_groups, apply_region_filter, apply_inclusion_flag_filters
from src.data.pooling import get_pooling_policy, prepare_pooling_population, annotate_pooling_population
from src.data.harmonizer import (
    filter_poolable_variables, has_numeric_range, prepare_pooled_variable, screen_trend_crosswalk,
)
from src.analysis.bootstrap import (
    run_bootstrap_analysis_for_all_values,
    run_cycle_pooled_analysis,
)
from src.analysis.domains import recalculate_response_domain
from src.analysis.trend_categories import annotate_trend_categories
from src.analysis.comparability import annotate_indicator_review
from src.ui.components import (
    display_data_metrics, create_content_card, create_workflow_stepper,
    get_quality_badge, display_quality_legend
)
from src.ui.sidebar import (
    create_analysis_mode_selector,
    create_cycle_selector,
    create_multi_cycle_selector,
    create_variable_search_sidebar, 
    create_geographic_filters_sidebar, 
    create_inclusion_flag_filters_sidebar,
    create_age_group_configuration,
    create_apply_filters_section
)
from src.ui.results import display_results, display_crosstab_report, display_multi_cycle_results, is_multi_cycle
from src.ui.pooling_guidance import display_pooling_guidance
from src.utils.session import (
    initialize_session_state, get_session_state, set_session_state,
    synchronize_analysis_cycles,
)
from src.utils.helpers import (
    validate_data_columns, 
    create_excel_download, 
    create_multi_cycle_excel,
    get_cycle_varname, 
    get_value_label,
    get_cycle_value_label,
    get_available_harmonized_vars, 
    merge_descriptions
)


def main():
    """Main application function with multi-cycle support."""
    # Configure page
    st.set_page_config(**PAGE_CONFIG)
    
    # Apply custom CSS styles
    st.markdown(CSS_STYLES, unsafe_allow_html=True)
    
    # Initialize session state
    initialize_session_state()

    if APP_BRANDING.get("logo_url"):
        logo_col, title_col = st.columns([1, 4])
        with logo_col:
            st.image(APP_BRANDING["logo_url"])
    else:
        title_col = st.container()

    with title_col:
        st.markdown("""
        <div style="padding: 1rem 0;">
            <h1 style="margin: 0; font-size: 2.5rem; font-weight: 700; color: var(--primary);">
                {header_title}
            </h1>
            <p style="margin: 0.5rem 0 0 0; font-size: 1.1rem; color: var(--text-light);">
                {header_subtitle}
            </p>
        </div>
        """.format(
            header_title=APP_BRANDING["header_title"],
            header_subtitle=APP_BRANDING["header_subtitle"]
        ), unsafe_allow_html=True)
    
    # Load harmonization data (needed for both modes)
    crosswalk = load_crosswalk()
    categories = load_categories()
    
    # Analysis mode selection in sidebar
    analysis_mode = create_analysis_mode_selector()
    is_pooling_mode = analysis_mode == "Cycle Pooling"
    is_multi_cycle_mode = analysis_mode in {"Multi-Cycle Trends", "Cycle Pooling"}
    pooling_compatibility_issues = {}
    
    # Handle mode switching with warning if user has active work
    previous_mode = get_session_state('analysis_mode')
    if previous_mode and previous_mode != analysis_mode:
        # Check if user has active work
        has_selections = get_session_state('selected_variables') and len(get_session_state('selected_variables')) > 0
        has_results = get_session_state('combined_results') is not None
        
        if has_selections or has_results:
            st.warning(f"⚠️ Switching from {previous_mode} to {analysis_mode} will clear your current selections and results.")
            col1, col2 = st.columns(2)
            with col1:
                if st.button("Continue and Clear", type="primary"):
                    set_session_state('filtered_data', None)
                    set_session_state('merged_data', None)
                    set_session_state('combined_results', None)
                    set_session_state('selected_variables', [])
                    set_session_state('analysis_mode', analysis_mode)
                    st.rerun()
            with col2:
                if st.button("Cancel"):
                    st.rerun()
            st.stop()
        else:
            # No active work, safe to switch
            set_session_state('filtered_data', None)
            set_session_state('merged_data', None)
            set_session_state('combined_results', None)
    set_session_state('analysis_mode', analysis_mode)
    
    # Route to appropriate data loading based on mode
    if is_multi_cycle_mode:
        # Multi-cycle mode
        selected_cycles = create_multi_cycle_selector(
            crosswalk, {}, pooling=is_pooling_mode
        )
        synchronize_analysis_cycles(selected_cycles)
        
        if not selected_cycles:
            st.warning("⚠️ Please select at least one cycle to proceed.")
            st.stop()

        if is_pooling_mode and len(selected_cycles) < 2:
            st.warning("⚠️ Cycle Pooling requires at least two cycles.")
            st.stop()

        if is_pooling_mode:
            display_pooling_guidance(selected_cycles)
        else:
            st.info(
                "Multi-Cycle Trends calculates estimates independently for each "
                "selected cycle and compares them across years. It does not pool "
                "respondent records across cycles."
            )
        
        cycle_var_info_dict = {cycle: load_cycle_variable_info(cycle) for cycle in selected_cycles}
        if not is_pooling_mode:
            try:
                reviewed_overrides = load_crosswalk_overrides()
            except (OSError, ValueError) as error:
                st.error(f"Crosswalk overrides could not be loaded. {error}")
                st.stop()
            crosswalk, excluded = screen_trend_crosswalk(
                crosswalk, selected_cycles, cycle_var_info_dict, reviewed_overrides,
            )
            trend_signature = hashlib.sha256(
                json.dumps([crosswalk, cycle_var_info_dict, categories], sort_keys=True).encode()
            ).hexdigest()
            previous_signature = get_session_state("trend_metadata_signature")
            if previous_signature is not None and previous_signature != trend_signature:
                for key in ("filtered_data", "merged_data", "combined_results"):
                    set_session_state(key, None)
                set_session_state("selected_variables", [])
                st.session_state.pop("variable_multiselect", None)
            set_session_state("trend_metadata_signature", trend_signature)
            if excluded:
                with st.expander(f"Review variables excluded from trends ({len(excluded):,})"):
                    st.dataframe(
                        pd.DataFrame(sorted(excluded.items()), columns=["Variable", "Reason"]),
                        hide_index=True,
                    )

        # Load multi-cycle harmonized data using smart loader
        from src.data.smart_loader import smart_load_multiple_cycles
        from config.settings import ENABLE_PRECOMPUTING
        
        with st.spinner("🔄 Loading multi-cycle data..."):
            cycle_data_dict = smart_load_multiple_cycles(
                selected_cycles,
                crosswalk,
                use_precompute=ENABLE_PRECOMPUTING
            )
        
        if not cycle_data_dict:
            st.error("❌ Failed to load multi-cycle data.")
            st.stop()
        if is_pooling_mode and set(cycle_data_dict) != set(selected_cycles):
            failed_cycles = sorted(set(selected_cycles) - set(cycle_data_dict))
            st.error(
                "❌ Pooling stopped because these selected cycles could not be "
                f"loaded: {', '.join(failed_cycles)}"
            )
            st.stop()
        
        # Show performance info to user
        precomputed_cycles = [c for c, r in cycle_data_dict.items() if r['precomputed']]
        realtime_cycles = [c for c, r in cycle_data_dict.items() if not r['precomputed']]
        
        if precomputed_cycles and realtime_cycles:
            st.info(f"⚡ Loaded from cache: {', '.join(precomputed_cycles)} | ⏱️ Real-time: {', '.join(realtime_cycles)}")
        elif precomputed_cycles:
            st.success(f"⚡ Loaded from cache: {', '.join(precomputed_cycles)}")
        elif realtime_cycles:
            st.info(f"⏱️ Processed in real-time: {', '.join(realtime_cycles)}")
        
        # Combine data from all cycles
        combined_data_list = [result['data'] for result in cycle_data_dict.values()]
        combined_bootstrap_list = [result['bootstrap'] for result in cycle_data_dict.values()]
        
        data = pd.concat(combined_data_list, ignore_index=True)
        bootstrap_data = pd.concat(combined_bootstrap_list, ignore_index=True)
        
        available_harmonized_vars = []
        if set(cycle_data_dict) == set(selected_cycles):
            available_harmonized_vars = sorted(set.intersection(*(
                set(loaded["metadata"]["available_vars"]) for loaded in cycle_data_dict.values()
            )))

        # Load variable descriptions (use first cycle as reference)
        desc_df, desc_dict = load_variable_descriptions(selected_cycles[0])
        json_desc_dict = load_json_variable_descriptions(selected_cycles[0])
        
        if is_pooling_mode:
            available_harmonized_vars, pooling_compatibility_issues = filter_poolable_variables(
                available_harmonized_vars,
                selected_cycles,
                crosswalk,
                cycle_var_info_dict,
            )
        
        merged_desc_dict = merge_descriptions(json_desc_dict, desc_dict)
        
        # Display data overview
        cycles_str = ', '.join(selected_cycles)
        st.markdown(create_content_card(
            f"{'Cycle Pooling' if is_pooling_mode else 'Multi-Cycle Trends'} Dataset Overview - Cycles {cycles_str}",
            f"Combined and harmonized data from {len(selected_cycles)} survey cycle(s)"
        ), unsafe_allow_html=True)
        
        display_data_metrics(data)
        st.info(f"📊 Data harmonized and combined from cycles: {cycles_str}")
        if is_pooling_mode and pooling_compatibility_issues:
            st.warning(
                f"Excluded {len(pooling_compatibility_issues):,} common column(s) "
                "from pooling because their meanings or category structures "
                "are not equivalent across all selected cycles."
            )
            with st.expander("Review variables excluded from pooling"):
                compatibility_df = pd.DataFrame(
                    [
                        {"Variable": variable, "Reason": reason}
                        for variable, reason in pooling_compatibility_issues.items()
                    ]
                )
                st.dataframe(compatibility_df, use_container_width=True)
        
        cycle = cycles_str
        use_harmonized = True
        
    else:
        # Single cycle mode - use sidebar selector only
        cycle = create_cycle_selector()
        synchronize_analysis_cycles([cycle])
        set_session_state('cycle', cycle)
        
        # Load data based on selected cycle
        data, bootstrap_data = load_cycle_data(cycle)
        if data is None or bootstrap_data is None:
            st.error("❌ Failed to load required data files. Please check your data directory.")
            return
        
        # Load variable descriptions for the selected cycle
        desc_df, desc_dict = load_variable_descriptions(cycle)
        json_desc_dict = load_json_variable_descriptions(cycle)
        cycle_var_info = load_cycle_variable_info(cycle)  # Load full info with categories
        merged_desc_dict = merge_descriptions(json_desc_dict, desc_dict)
        
        # Display data overview
        st.markdown(create_content_card(
            f"Dataset Overview - Cycle {cycle}",
            f"Summary statistics and metadata for the {cycle} CCHS dataset"
        ), unsafe_allow_html=True)
        
        display_data_metrics(data)
        
        available_harmonized_vars = []
        use_harmonized = False
    
    # Determine current workflow step
    current_step = 1
    if get_session_state('merged_data') is not None:
        if get_session_state('selected_variables') and len(get_session_state('selected_variables')) > 0:
            if get_session_state('combined_results') is not None:
                current_step = 4
            else:
                current_step = 3
        else:
            current_step = 2
    
    # Display workflow progress indicator
    create_workflow_stepper(current_step)
    
    # Geographic filters with data preview
    geographic_filters = create_geographic_filters_sidebar(data)
    
    # Inclusion flag filters (works for all cycles)
    selected_inclusion_flags = create_inclusion_flag_filters_sidebar(
        data if 'data' in locals() else None,
        merged_desc_dict if 'merged_desc_dict' in locals() else None
    )
    set_session_state('selected_inclusion_flags', selected_inclusion_flags)
    
    # Age group configuration
    age_bins, age_labels = create_age_group_configuration()
    set_session_state('age_bins', age_bins)
    set_session_state('age_labels', age_labels)
    
    # Apply filters button
    apply_filters = create_apply_filters_section()

    pooling_policy = None
    pooling_reviewed = False
    if is_pooling_mode:
        geography_filtered = any(geographic_filters.values())
        pooling_policy = get_pooling_policy(selected_cycles, geography_filtered)
        st.info(f"Pooled estimates use the common population aged {pooling_policy['minimum_age']} and older.")
        if pooling_policy['review_reasons']:
            for reason in pooling_policy['review_reasons']:
                st.warning(reason)
            review_context = json.dumps(
                [sorted(selected_cycles), geographic_filters, selected_inclusion_flags],
                sort_keys=True, default=str,
            )
            review_key = hashlib.sha256(review_context.encode()).hexdigest()[:16]
            pooling_reviewed = st.sidebar.checkbox(
                "I have reviewed survey-design and geography compatibility for these cycles and filters",
                key=f"pooling_compatibility_review_{review_key}",
            )
            if not pooling_reviewed:
                for state_key in ['filtered_data', 'merged_data', 'combined_results']:
                    set_session_state(state_key, None)
                set_session_state('selected_variables', [])
                st.session_state.pop('variable_multiselect', None)
                st.info("Complete the compatibility review before preparing pooled data.")
                st.stop()
    
    # Main content area - Auto-merge data after filtering
    if apply_filters:
        # Prepared data and results belong to the previously applied filters.
        for state_key in ['filtered_data', 'merged_data', 'combined_results']:
            set_session_state(state_key, None)
        with st.spinner("🔄 Applying geographic and inclusion flag filters and preparing data..."):
            # Apply geographic filters first
            filtered_data = apply_region_filter(
                data,
                district_codes=geographic_filters.get('district_codes'),
                health_region_codes=geographic_filters.get('health_region_codes')
            )
            
            # Apply inclusion flag filters if any selected
            if any(selected_inclusion_flags.values()):
                filtered_data = apply_inclusion_flag_filters(filtered_data, selected_inclusion_flags)

            if is_pooling_mode:
                try:
                    filtered_data = prepare_pooling_population(
                        filtered_data, selected_cycles, reviewed=pooling_reviewed,
                        geography_filtered=geography_filtered,
                    )
                except ValueError as error:
                    st.error(f"Pooling stopped: {error}")
                    st.stop()
            
            # Add age groups with user-configured bins/labels
            age_bins = get_session_state('age_bins')
            age_labels = get_session_state('age_labels')
            filtered_data = create_age_groups(filtered_data, age_bins=age_bins, age_labels=age_labels)
            
            # Automatically merge with bootstrap data (no manual step needed)
            merged_data = merge_data(filtered_data, bootstrap_data)
            
            # Check which cycles remain after filtering (for multi-cycle mode)
            if is_multi_cycle_mode and 'CYCLE' in merged_data.columns:
                remaining_cycles = sorted(merged_data['CYCLE'].unique())
                missing_cycles = [c for c in selected_cycles if c not in remaining_cycles]
                
                if missing_cycles:
                    st.warning(
                        f"⚠️ After applying filters, the following cycles have no data: {', '.join(missing_cycles)}\n\n"
                        f"Remaining cycles: {', '.join(remaining_cycles)}\n\n"
                        "This may be due to geographic filters being too restrictive for some cycles. "
                        "Consider adjusting your filters or analyzing cycles separately."
                    )
                elif len(remaining_cycles) == 1:
                    st.warning(
                        f"⚠️ After applying filters, only 1 cycle remains: {remaining_cycles[0]}\n\n"
                        "Multi-cycle analysis requires at least 2 cycles. "
                        "Consider using Single Cycle mode or adjusting your filters."
                    )
            
            # Store in session state
            set_session_state('filtered_data', filtered_data)
            set_session_state('merged_data', merged_data)
            if analysis_mode == "Multi-Cycle Trends":
                set_session_state("trend_geography_filtered", any(geographic_filters.values()))
                set_session_state("trend_source_mappings", {
                    year: loaded["metadata"].get("harmonization_mapping", {})
                    for year, loaded in cycle_data_dict.items()
                })
        
        st.success(f"✅ Filters applied and data prepared! Dataset now contains {len(filtered_data):,} records, ready for analysis.")        # Display filtered data metrics
        st.markdown(create_content_card(
            "Filtered Dataset",
            "Statistics for the geographically filtered dataset"
        ), unsafe_allow_html=True)
        
        display_data_metrics(filtered_data)
    
    # Variable analysis section with harmonization support
    merged_data = get_session_state('merged_data')
    if merged_data is not None:
        # Get available harmonized variables
        if is_multi_cycle_mode:
            use_harmonized = True
        else:
            # For single cycle, check available harmonized variables
            if crosswalk:
                available_harmonized_vars = get_available_harmonized_vars(crosswalk, cycle, merged_data)
        
        if is_multi_cycle_mode:
            numeric_columns = {
                variable for variable in available_harmonized_vars
                if has_numeric_range(variable, selected_cycles, crosswalk, cycle_var_info_dict)
            }
        else:
            numeric_columns = {
                variable for variable in merged_data.columns
                if cycle_var_info.get(variable, {}).get("numeric_ranges")
            }
            numeric_columns.update(
                variable for variable in available_harmonized_vars
                if has_numeric_range(variable, [cycle], crosswalk, {cycle: cycle_var_info})
            )
        available_harmonized_vars = [v for v in available_harmonized_vars if v not in numeric_columns]

        st.markdown(create_content_card(
            "Variable Analysis",
            "Select variables for bootstrap prevalence analysis with multi-cycle harmonization support"
        ), unsafe_allow_html=True)
        
        # Enhanced variable selection with harmonization option
        col1, col2 = st.columns([2, 1])
        
        with col1:
            st.markdown("**Variable Selection**")
            
            # Toggle for harmonized variables (only show in single-cycle mode)
            if analysis_mode == "Single Cycle" and available_harmonized_vars:
                use_harmonized = st.checkbox(
                    "Use Harmonized Variables",
                    value=get_session_state('use_harmonized', False),
                    help="Use harmonized variable names that work across multiple cycles"
                )
                set_session_state('use_harmonized', use_harmonized)
            elif is_multi_cycle_mode:
                use_harmonized = True
                st.info(f"Multi-cycle mode: Using {len(available_harmonized_vars)} harmonized variables available across all selected cycles")
            
            if use_harmonized:
                variable_options = available_harmonized_vars
                variable_labels = {}
                for var in variable_options:
                    if var in merged_desc_dict and merged_desc_dict[var]:
                        variable_labels[var] = f"{var}: {merged_desc_dict[var]}"
                    else:
                        variable_labels[var] = var
            else:
                variable_options = [col for col in merged_data.columns if not col.startswith('BSW') and col != 'CYCLE' and col not in numeric_columns]
                variable_labels = {}
                for var in variable_options:
                    if var in merged_desc_dict:
                        variable_labels[var] = f"{var}: {merged_desc_dict[var]}"
                    else:
                        variable_labels[var] = var
            
            # Add search filter
            search_term = st.text_input(
                "Search variables by code or description:",
                placeholder="e.g., health, smoking, GEN_005",
                help="Filter the variable list by keyword"
            )
            
            # Filter options based on search
            if search_term:
                filtered_options = [
                    var for var in variable_options 
                    if search_term.lower() in var.lower() or 
                       search_term.lower() in variable_labels.get(var, '').lower()
                ]
                if filtered_options:
                    st.success(f"Found {len(filtered_options)} matching variable(s)")
                else:
                    st.warning("No variables match your search")
                    filtered_options = variable_options
            else:
                filtered_options = variable_options
            
            selected_variables = st.multiselect(
                "Select variables for analysis:",
                options=filtered_options,
                format_func=lambda x: variable_labels.get(x, x),
                help="Choose one or more variables to analyze",
                key="variable_multiselect"
            )
            
            # Store selected variables in session state
            set_session_state('selected_variables', selected_variables)
            
            if selected_variables:
                st.markdown(f"**{len(selected_variables)} variable(s) selected**")
                with st.expander("View Selected Variables", expanded=False):
                    for var in selected_variables:
                        desc = merged_desc_dict.get(var, "No description available")
                        st.markdown(f"• **{var}**: {desc}")
        
        with col2:
            st.caption(
                f"The survey weight ({DEFAULT_WEIGHT_COLUMN}) is used for point estimates. "
                f"Bootstrap replicate weights ({BOOTSTRAP_PREFIX} columns) are used for "
                "standard errors, confidence intervals, and coefficients of variation."
            )

            # Analysis summary card
            mode_display = f"{len(selected_cycles)} cycles" if is_multi_cycle_mode else f"Cycle {cycle}"
            st.markdown(f"""
            <div style="background: linear-gradient(135deg, var(--light-bg) 0%, #E0F2F1 100%); 
                        padding: 1rem; border-radius: 12px; margin-top: 1rem; 
                        border-left: 4px solid var(--accent);">
                <h4 style="margin: 0 0 0.5rem 0; color: var(--primary); font-size: 0.9rem;">
                    📊 Analysis Summary
                </h4>
                <p style="margin: 0; font-size: 0.8rem; color: var(--text-light);">
                    <strong>Mode:</strong> {analysis_mode}<br>
                    <strong>Dataset:</strong> {mode_display}<br>
                    <strong>Records:</strong> {len(merged_data):,}<br>
                    <strong>Method:</strong> Bootstrap Analysis<br>
                    <strong>Harmonization:</strong> {'Enabled' if use_harmonized else 'Disabled'}
                </p>
            </div>
            """, unsafe_allow_html=True)
        
        if selected_variables:
            # Analysis options
            col1, col2 = st.columns(2)
            with col1:
                run_single = st.button("Analyze Selected Variables", type="primary")
            with col2:
                with st.expander("Batch Analysis (All Variables)"):
                    if is_multi_cycle_mode:
                        total_vars = len(available_harmonized_vars) if available_harmonized_vars else 0
                    elif use_harmonized and available_harmonized_vars:
                        total_vars = len(available_harmonized_vars)
                    else:
                        total_vars = len([col for col in merged_data.columns 
                                        if col not in ['ONT_ID', 'WTS_S', 'CYCLE'] and col not in numeric_columns and not col.startswith('GEO') and not col.startswith('BSW')])
                    
                    st.warning(f"This will process all {total_vars} available variables. Estimated time: {total_vars * 2 // 60} minutes.")
                    confirm_batch = st.checkbox(f"I understand this will process {total_vars} variables")
                    run_batch = st.button("Run Batch Analysis", disabled=not confirm_batch, type="primary")
            
            # Single variable analysis with harmonization support
            if run_single:
                set_session_state('combined_results', None)
                combined_results = []
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                start_time = time.time()
                
                for i, variable in enumerate(selected_variables):
                    progress = (i + 1) / len(selected_variables)
                    progress_bar.progress(progress)
                    
                    elapsed = time.time() - start_time
                    remaining = (elapsed / progress * (1 - progress)) if progress > 0 else 0
                    
                    status_text.markdown(f"""
                    <div style="background: var(--background-alt); padding: 1rem; border-radius: 8px; 
                               text-align: center; margin: 1rem 0;">
                        <strong>Processing Variable {i+1} of {len(selected_variables)}</strong><br>
                        <span style="color: var(--secondary); font-weight: 600;">{variable}</span><br>
                        <small>Time: {elapsed:.1f}s | ETA: {remaining:.1f}s</small>
                    </div>
                    """, unsafe_allow_html=True)
                    
                    try:
                        if is_pooling_mode:
                            if 'CYCLE' not in merged_data.columns:
                                st.error("❌ CYCLE column not found in merged data. Please apply filters again.")
                                continue
                            pool_data, pool_variable, labels_harmonized = prepare_pooled_variable(
                                merged_data,
                                variable,
                                categories,
                                cycle_variable_info=cycle_var_info_dict,
                                crosswalk=crosswalk,
                            )
                            result_df = run_cycle_pooled_analysis(
                                pool_data,
                                pool_variable,
                                standards_cycle=max(selected_cycles),
                                expected_cycles=selected_cycles,
                            )
                            result_df['Variable'] = variable
                            annotate_pooling_population(result_df, pooling_policy)
                            if labels_harmonized:
                                result_df['Label'] = result_df['Value']
                            elif categories:
                                label_cycle = max(selected_cycles)
                                result_df['Label'] = result_df['Value'].apply(
                                    lambda value: get_value_label(
                                        variable, value, label_cycle, categories
                                    )
                                )
                            combined_results.append(result_df)
                        elif analysis_mode == "Multi-Cycle Trends":
                            # Multi-cycle analysis: run analysis per cycle
                            cycle_results_list = []
                            
                            # Check what cycles are actually in merged_data
                            if 'CYCLE' not in merged_data.columns:
                                st.error("❌ CYCLE column not found in merged_data! Please apply filters first.")
                                continue
                            
                            available_cycles_in_data = sorted(merged_data['CYCLE'].unique())
                            
                            # Warn if cycles are missing
                            missing_cycles = [c for c in selected_cycles if c not in available_cycles_in_data]
                            if missing_cycles:
                                st.info(f"ℹ️ Analyzing variable '{variable}' in {len(available_cycles_in_data)} cycle(s): {', '.join(available_cycles_in_data)}")
                                if len(available_cycles_in_data) < 2:
                                    st.warning(f"⚠️ Multi-cycle comparison requires at least 2 cycles. Skipping '{variable}'.")
                                    continue
                            
                            for cycle_year in selected_cycles:
                                cycle_data = merged_data[merged_data['CYCLE'] == cycle_year].copy()
                                
                                if cycle_data.empty:
                                    st.warning(f"⚠️ No data found for cycle {cycle_year}")
                                    continue
                                
                                # Check if variable exists in this cycle's data
                                if variable not in cycle_data.columns:
                                    st.warning(f"⚠️ Variable '{variable}' not found in cycle {cycle_year}")
                                    continue
                                
                                # Run bootstrap analysis
                                result_df = run_bootstrap_analysis_for_all_values(
                                    cycle_data,
                                    variable,
                                    standards_cycle=cycle_year,
                                )
                                result_df['CYCLE'] = cycle_year
                                result_df['Variable'] = variable
                                
                                source = crosswalk[variable][cycle_year]
                                result_df["Label"] = result_df["Value"].map(
                                    lambda value: get_cycle_value_label(source, value, cycle_var_info_dict[cycle_year])
                                )

                                cycle_results_list.append(result_df)
                            
                            if cycle_results_list:
                                combined_result_df = pd.concat(cycle_results_list, ignore_index=True)
                                combined_results.append(combined_result_df)
                        else:
                            # Single cycle analysis (existing behavior)
                            if use_harmonized and crosswalk:
                                actual_varname = get_cycle_varname(variable, cycle, crosswalk)
                            else:
                                actual_varname = variable
                            
                            result_df = run_bootstrap_analysis_for_all_values(
                                merged_data,
                                actual_varname,
                                standards_cycle=cycle,
                            )
                            
                            # Add value labels from cycle-specific JSON (ALWAYS, not just for harmonized)
                            result_df['Label'] = result_df['Value'].apply(
                                lambda v: get_cycle_value_label(actual_varname, v, cycle_var_info)
                            )
                            
                            result_df['Variable'] = variable
                            combined_results.append(result_df)
                        
                    except Exception as e:
                        st.error(f"❌ Error analyzing {variable}: {str(e)}")
                
                # Store combined results
                if combined_results:
                    combined_df = pd.concat(combined_results, ignore_index=True)
                    if analysis_mode == "Multi-Cycle Trends":
                        combined_df = annotate_trend_categories(
                            combined_df, selected_cycles, crosswalk, cycle_var_info_dict,
                        )
                        combined_df = annotate_indicator_review(
                            combined_df, selected_cycles, crosswalk,
                            get_session_state("trend_source_mappings") or {}, merged_data,
                            get_session_state("trend_geography_filtered"),
                        )
                    set_session_state('combined_results', combined_df)
                    
                    st.success(f"✅ Analysis complete for {len(selected_variables)} variables!")
                
                progress_bar.empty()
                status_text.empty()
            
            # Batch analysis with harmonization support
            if run_batch:
                set_session_state('combined_results', None)
                # Get all available variables based on harmonization setting
                if is_multi_cycle_mode:
                    analysis_variables = available_harmonized_vars if available_harmonized_vars else []
                elif use_harmonized and available_harmonized_vars:
                    analysis_variables = available_harmonized_vars
                else:
                    analysis_variables = [col for col in merged_data.columns 
                                        if col not in ['ONT_ID', 'WTS_S', 'CYCLE'] and col not in numeric_columns and not col.startswith('GEO') and not col.startswith('BSW')]
                
                combined_results = []
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                start_time = time.time()
                
                for i, variable in enumerate(analysis_variables):
                    elapsed_time = time.time() - start_time
                    remaining_vars = len(analysis_variables) - i
                    eta = (elapsed_time / (i + 1)) * remaining_vars if i > 0 else 0
                    
                    status_text.text(
                        f"Processing {i+1}/{len(analysis_variables)}: {variable} "
                        f"(ETA: {eta/60:.1f} min)"
                    )
                    progress_bar.progress((i + 1) / len(analysis_variables))
                    
                    try:
                        if is_pooling_mode:
                            pool_data, pool_variable, labels_harmonized = prepare_pooled_variable(
                                merged_data,
                                variable,
                                categories,
                                cycle_variable_info=cycle_var_info_dict,
                                crosswalk=crosswalk,
                            )
                            result_df = run_cycle_pooled_analysis(
                                pool_data,
                                pool_variable,
                                standards_cycle=max(selected_cycles),
                                expected_cycles=selected_cycles,
                            )
                            result_df['Variable'] = variable
                            annotate_pooling_population(result_df, pooling_policy)
                            if labels_harmonized:
                                result_df['Label'] = result_df['Value']
                            elif categories:
                                label_cycle = max(selected_cycles)
                                result_df['Label'] = result_df['Value'].apply(
                                    lambda value: get_value_label(
                                        variable, value, label_cycle, categories
                                    )
                                )
                            combined_results.append(result_df)
                        elif analysis_mode == "Multi-Cycle Trends":
                            # Multi-cycle batch analysis
                            cycle_results_list = []
                            for cycle_year in selected_cycles:
                                cycle_data = merged_data[merged_data['CYCLE'] == cycle_year].copy()
                                if cycle_data.empty:
                                    continue
                                
                                result_df = run_bootstrap_analysis_for_all_values(
                                    cycle_data,
                                    variable,
                                    standards_cycle=cycle_year,
                                )
                                result_df['CYCLE'] = cycle_year
                                result_df['Variable'] = variable
                                
                                source = crosswalk[variable][cycle_year]
                                result_df["Label"] = result_df["Value"].map(
                                    lambda value: get_cycle_value_label(source, value, cycle_var_info_dict[cycle_year])
                                )

                                cycle_results_list.append(result_df)
                            
                            if cycle_results_list:
                                combined_result_df = pd.concat(cycle_results_list, ignore_index=True)
                                combined_results.append(combined_result_df)
                        else:
                            # Single cycle batch analysis
                            if use_harmonized and crosswalk:
                                actual_varname = get_cycle_varname(variable, cycle, crosswalk)
                            else:
                                actual_varname = variable
                            
                            result_df = run_bootstrap_analysis_for_all_values(
                                merged_data,
                                actual_varname,
                                standards_cycle=cycle,
                            )
                            
                            if use_harmonized and categories:
                                result_df['Label'] = result_df['Value'].apply(
                                    lambda v: get_value_label(variable, v, cycle, categories)
                                )
                            
                            result_df['Variable'] = variable
                            combined_results.append(result_df)
                    except Exception as e:
                        st.warning(f"Skipped {variable}: {str(e)}")
                
                if combined_results:
                    combined_df = pd.concat(combined_results, ignore_index=True)
                    if analysis_mode == "Multi-Cycle Trends":
                        combined_df = annotate_trend_categories(
                            combined_df, selected_cycles, crosswalk, cycle_var_info_dict,
                        )
                        combined_df = annotate_indicator_review(
                            combined_df, selected_cycles, crosswalk,
                            get_session_state("trend_source_mappings") or {}, merged_data,
                            get_session_state("trend_geography_filtered"),
                        )
                    set_session_state('combined_results', combined_df)
                    
                    st.success(f"Batch analysis complete! Processed {len(combined_results)} variables.")
                
                progress_bar.empty()
                status_text.empty()
        
    # Consolidated results dashboard (removed duplicate crosstab section)
    combined_results = get_session_state('combined_results')
    if combined_results is not None:
        def response_recalculator(variable, results, cycle_year=None):
            analysis_data = get_session_state('merged_data')
            if analysis_data is None:
                return None
            if cycle_year is not None:
                analysis_data = analysis_data.loc[analysis_data['CYCLE'].eq(cycle_year)]
            actual_variable = (
                get_cycle_varname(variable, cycle, crosswalk)
                if analysis_mode == "Single Cycle" and use_harmonized and crosswalk
                else variable
            )
            return partial(
                recalculate_response_domain, analysis_data, actual_variable,
                original_results=results, pooling=is_pooling_mode,
                standards_cycle=(max(selected_cycles) if is_pooling_mode else cycle_year or cycle),
                expected_cycles=(selected_cycles if is_pooling_mode else None),
                categories=categories,
                cycle_variable_info=(cycle_var_info_dict if is_pooling_mode else None),
                crosswalk=crosswalk,
            )

        st.markdown("---")
        
        # Enhanced results header with cycle info
        if is_multi_cycle_mode:
            cycles_str = ', '.join(selected_cycles)
            if is_pooling_mode:
                header_title = f"📈 Pooled Analysis Results - Cycles {cycles_str}"
                header_subtitle = "One average-period estimate using scaled weights and independent-cycle bootstrap variance"
                badge_text = f"✅ {len(selected_cycles)} Cycles Pooled"
            else:
                header_title = f"📈 Analysis Results Dashboard - Cycles {cycles_str}"
                header_subtitle = "Comprehensive multi-cycle bootstrap analysis results with harmonized variable labels"
                badge_text = f"✅ {len(selected_cycles)} Cycles Complete"
        else:
            header_title = f"📈 Analysis Results Dashboard - Cycle {cycle}"
            header_subtitle = f"Comprehensive bootstrap analysis results with {'harmonized ' if use_harmonized else ''}variable labels"
            badge_text = f"✅ Cycle {cycle} Complete"
        
        st.markdown(f"""
        <div class="content-card">
            <div style="display: flex; align-items: center; margin-bottom: 1.5rem;">
                <div style="width: 4px; height: 40px; background: var(--gradient-primary); 
                            border-radius: 2px; margin-right: 1rem;"></div>
                <div style="flex: 1;">
                    <h2 style="margin: 0; color: var(--primary); font-size: 1.8rem; font-weight: 700;">
                        {header_title}
                    </h2>
                    <p style="margin: 4px 0 0 0; color: var(--text-light); font-weight: 500;">
                        {header_subtitle}
                    </p>
                </div>
                <div style="background: var(--gradient-accent); color: white; padding: 8px 16px; 
                           border-radius: 20px; font-weight: 600; font-size: 0.9rem;">
                    {badge_text}
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
        # Tabs with Age Group Analysis
        tab1, tab2, tab3 = st.tabs([
            "📊 Results & Visualizations",
            "👥 Age Group Analysis",
            "💾 Export Data",
        ])
        
        with tab1:
            # Show visualizations and detailed results
            if analysis_mode == "Multi-Cycle Trends" and get_session_state('selected_variables'):
                # Multi-cycle: show cycle comparison visualizations
                st.subheader("Cycle Comparison Visualizations")
                for variable in get_session_state('selected_variables'):
                    var_desc = merged_desc_dict.get(variable, None)
                    display_multi_cycle_results(
                        combined_results, variable, var_desc,
                        recalculate_by_cycle=lambda year, var=variable: response_recalculator(
                            var, combined_results.loc[
                                combined_results['Variable'].eq(var) & combined_results['CYCLE'].eq(year)
                            ], year,
                        ),
                    )
                
                st.markdown("---")
            elif analysis_mode in {"Single Cycle", "Cycle Pooling"} and get_session_state('selected_variables'):
                st.subheader("Pooled Variable Analysis Results" if is_pooling_mode else "Variable Analysis Results")
                for variable in get_session_state('selected_variables'):
                    var_results = combined_results[combined_results['Variable'] == variable].copy()
                    if not var_results.empty:
                        var_desc = merged_desc_dict.get(variable, variable)
                        display_results(
                            var_results,
                            variable,
                            use_labels='Label' in var_results.columns,
                            variable_description=var_desc,
                            standards_cycle=(max(selected_cycles) if is_pooling_mode else cycle),
                            recalculate=response_recalculator(variable, var_results),
                        )
                
                st.markdown("---")
            
            # Display cross-tabulation summary
            st.subheader("Cross-Tabulation Summary")
            display_crosstab_report(combined_results)
        
        with tab2:
            # Age Group Analysis
            st.markdown("""
            <div style="background: var(--background-alt); padding: 1.5rem; border-radius: 12px; 
                        margin-bottom: 1.5rem; border-left: 4px solid var(--secondary);">
                <h4 style="margin: 0 0 0.5rem 0; color: var(--primary);">
                    👥 Age-Stratified Analysis
                </h4>
                <p style="margin: 0; color: var(--text-light); font-size: 0.9rem;">
                    Breakdown of analysis results by age groups (0-14, 15-24, 25-44, 45-64, 65+) to identify demographic patterns.
                </p>
            </div>
            """, unsafe_allow_html=True)
            
            age_analysis_enabled = st.checkbox(
                "🔍 Enable Age Group-Wise Analysis", 
                help="Perform detailed analysis stratified by age groups. This will analyze your selected variables across different age groups."
            )
            
            if age_analysis_enabled:
                merged_data_for_age = get_session_state('merged_data')
                selected_variables = get_session_state('selected_variables')
                
                if merged_data_for_age is not None and selected_variables and len(selected_variables) > 0:
                    # Check if age groups exist
                    if 'AgeGroup' not in merged_data_for_age.columns:
                        st.warning("⚠️ Age groups not found in data. Please apply filters first to generate age groups.")
                    else:
                        # Select which variable to analyze by age group
                        st.markdown("**Select Variable for Age Group Analysis:**")
                        selected_age_var = st.selectbox(
                            "Choose a variable to analyze across age groups:",
                            options=selected_variables,
                            help="Select one variable to see how results vary by age group"
                        )
                        
                        if selected_age_var:
                            age_group_results = []
                            
                            with st.spinner(f"🔄 Analyzing '{selected_age_var}' across age groups..."):
                                age_progress = st.progress(0)
                                age_status = st.empty()
                                
                                # Get unique age groups (excluding None)
                                age_groups = list(merged_data_for_age['AgeGroup'].dropna().unique())
                                age_groups = sorted(age_groups, key=lambda x: ['0-14', '15-24', '25-44', '45-64', '65+'].index(x) if x in ['0-14', '15-24', '25-44', '45-64', '65+'] else 999)
                                
                                for i, age_group in enumerate(age_groups):
                                    # Filter data for this age group
                                    group_data = merged_data_for_age[
                                        merged_data_for_age['AgeGroup'] == age_group
                                    ]
                                    
                                    if not group_data.empty:
                                        progress = (i + 1) / len(age_groups)
                                        age_progress.progress(progress)
                                        age_status.text(f"Processing age group {i+1}/{len(age_groups)}: {age_group}")
                                        
                                        # Determine the actual variable name
                                        if analysis_mode == "Single Cycle" and use_harmonized and crosswalk:
                                            actual_varname = get_cycle_varname(selected_age_var, cycle, crosswalk)
                                        else:
                                            actual_varname = selected_age_var
                                        
                                        # Run bootstrap analysis for this age group
                                        try:
                                            if is_pooling_mode:
                                                pool_data, pool_variable, labels_harmonized = prepare_pooled_variable(
                                                    group_data,
                                                    actual_varname,
                                                    categories,
                                                    cycle_variable_info=cycle_var_info_dict,
                                                    crosswalk=crosswalk,
                                                )
                                                result_df = run_cycle_pooled_analysis(
                                                    pool_data,
                                                    pool_variable,
                                                    standards_cycle=max(selected_cycles),
                                                    expected_cycles=selected_cycles,
                                                )
                                                annotate_pooling_population(result_df, pooling_policy)
                                            else:
                                                result_df = run_bootstrap_analysis_for_all_values(
                                                    group_data,
                                                    actual_varname,
                                                    standards_cycle=cycle,
                                                )
                                            result_df['AgeGroup'] = age_group
                                            result_df['Variable'] = selected_age_var
                                            
                                            # Add labels if available
                                            if is_pooling_mode and labels_harmonized:
                                                result_df['Label'] = result_df['Value']
                                            elif use_harmonized and categories:
                                                result_df['Label'] = result_df['Value'].apply(
                                                    lambda v: get_value_label(
                                                        selected_age_var,
                                                        v,
                                                        max(selected_cycles) if is_pooling_mode else cycle,
                                                        categories,
                                                    )
                                                )
                                            
                                            age_group_results.append(result_df)
                                        except Exception as e:
                                            st.warning(f"Could not analyze age group {age_group}: {str(e)}")
                                
                                age_progress.empty()
                                age_status.empty()
                            
                            if age_group_results:
                                age_group_df = pd.concat(age_group_results, ignore_index=True)
                                
                                # Display results
                                st.markdown("""
                                <div style="background: white; padding: 1.5rem; border-radius: 12px; 
                                            margin: 1rem 0; box-shadow: 0 4px 20px var(--shadow); 
                                            border-left: 4px solid var(--accent);">
                                    <h4 style="margin: 0 0 1rem 0; color: var(--primary);">
                                        📊 Age Group Cross-Tabulation Results
                                    </h4>
                                """, unsafe_allow_html=True)
                                
                                # Create cross-tabulation by age group
                                age_crosstab = pd.pivot_table(
                                    age_group_df,
                                    index='AgeGroup',
                                    columns='Value',
                                    values='Prevalence'
                                )
                                
                                # Enhanced styling for age group results
                                styled_age_crosstab = age_crosstab.style.format('{:.2f}%').background_gradient(
                                    cmap='RdYlBu_r', axis=None
                                )
                                
                                st.dataframe(styled_age_crosstab, use_container_width=True)
                                
                                # Show detailed breakdown
                                with st.expander("📋 View Detailed Age Group Breakdown", expanded=False):
                                    st.dataframe(
                                        age_group_df[['AgeGroup', 'Value', 'Prevalence', 'Weighted Population', 
                                                      'Standard Deviation', 'CI Lower', 'CI Upper', 'CV (%)']],
                                        use_container_width=True
                                    )
                                
                                # Download age group results
                                st.markdown("**💾 Download Age Group Analysis:**")
                                age_csv = age_group_df.to_csv().encode('utf-8')
                                st.download_button(
                                    label="Download Age Group Results (CSV)",
                                    data=age_csv,
                                    file_name=f"cchs_age_group_analysis_{selected_age_var}.csv",
                                    mime="text/csv",
                                    use_container_width=True
                                )
                            else:
                                st.warning("⚠️ No age group results generated. This may happen if data is insufficient for some age groups.")
                else:
                    st.info("💡 Please select variables and run analysis first, then return to this tab for age group breakdown.")
        
        with tab3:
            # Consolidated export section
            st.subheader("Export Analysis Results")
            
            col1, col2 = st.columns(2)
            
            with col1:
                st.markdown("**CSV Format**")
                csv = combined_results.to_csv().encode('utf-8')
                if is_multi_cycle_mode:
                    cycles_str = '_'.join(selected_cycles)
                    prefix = "cchs_pooled" if is_pooling_mode else "cchs_multi_cycle"
                    file_name = f"{prefix}_{cycles_str}_results.csv"
                else:
                    file_name = f"cchs_{cycle}_results.csv"
                
                st.download_button(
                    label="Download CSV",
                    data=csv,
                    file_name=file_name,
                    mime="text/csv",
                    use_container_width=True
                )
            
            with col2:
                st.markdown("**Excel Format**")
                if analysis_mode == "Multi-Cycle Trends" and is_multi_cycle(combined_results):
                    excel_data = create_multi_cycle_excel(combined_results, selected_cycles)
                    cycles_str = '_'.join(selected_cycles)
                    file_name = f"cchs_multi_cycle_{cycles_str}_results.xlsx"
                else:
                    if is_pooling_mode:
                        cycles_str = '_'.join(selected_cycles)
                        sheet_name = f"CCHS_Pooled_{cycles_str}"
                        file_name = f"cchs_pooled_{cycles_str}_results.xlsx"
                    else:
                        sheet_name = f"CCHS_{cycle}_Analysis"
                        file_name = f"cchs_{cycle}_results.xlsx"
                    excel_data = create_excel_download(combined_results, sheet_name)
                
                st.download_button(
                    label="Download Excel",
                    data=excel_data,
                    file_name=file_name,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )
        
    # Footer with cycle information
    st.markdown("---")
    if is_multi_cycle_mode:
        cycles_str = ', '.join(selected_cycles)
        harmonization_status = 'Enabled (Required)'
    else:
        cycles_str = cycle
        harmonization_status = 'Enabled' if use_harmonized else 'Disabled'
    
    st.markdown(f"""
    <div style="text-align: center; color: var(--text-light); padding: 1rem;">
        <p>{APP_BRANDING["footer_org"]} | {APP_BRANDING["header_title"]}</p>
        <p style="font-size: 0.8rem;">Mode: {analysis_mode} | Cycles: {cycles_str} | Powered by Streamlit & Bootstrap Analysis | Harmonization: {harmonization_status}</p>
    </div>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
