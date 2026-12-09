"""Results display functions for the CCHS application."""

import streamlit as st
import pandas as pd
from typing import Optional
from src.ui.components import (
    create_enhanced_chart,
    display_quality_legend,
    display_release_flag_legend,
)
from src.analysis.quality import QUALITY_FLAG_CYCLES
from src.analysis.domains import is_nonresponse_label
from src.analysis.comparability import PERMITTED, REASON, STATUS
from src.analysis.trend_categories import CATEGORY_ID, comparable_trend_rows


def is_multi_cycle(results_df: pd.DataFrame) -> bool:
    """Check if results contain multi-cycle data."""
    return 'CYCLE' in results_df.columns


def display_results(
    result_df,
    variable,
    use_labels=False,
    variable_description: Optional[str] = None,
    show_info_expander=True,
    cycle_suffix=None,
    standards_cycle: Optional[str] = None,
    recalculate=None,
):
    """Display the analysis results as a modern styled table and enhanced chart."""
    import hashlib
    
    # Generate a stable ID based on variable name and optional cycle suffix
    id_base = f"{variable}_{cycle_suffix}" if cycle_suffix else variable
    result_id = hashlib.md5(id_base.encode()).hexdigest()[:8]
    
    # Use variable description in header if available
    display_var = variable_description if variable_description else variable
    
    # Modern header with improved styling
    st.markdown(f"""
    <div class="content-card">
        <div style="display: flex; align-items: center; margin-bottom: 1.5rem;">
            <div style="width: 4px; height: 40px; background: var(--gradient-primary); 
                        border-radius: 2px; margin-right: 1rem;"></div>
            <div>
                <h3 style="margin: 0; color: var(--primary); font-size: 1.5rem; font-weight: 600;">
                    Bootstrap Analysis Results
                </h3>
                <p style="margin: 4px 0 0 0; color: var(--text-light); font-weight: 500;">
                    Variable: <span style="color: var(--secondary); font-weight: 600;">{display_var}</span>
                    {f'<br><small style="color: var(--text-light); font-size: 0.85rem;">Code: {variable}</small>' if variable_description else ''}
                </p>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # Add filtering options AFTER the header
    st.markdown("**Display Options:**")
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        filter_skips = st.checkbox(
            "🎯 Filter skip/missing",
            value=False,
            key=f"filter_skips_{result_id}",
            help="Remove 'Valid skip', 'Not stated', 'Don't know', and similar categories"
        )
    
    with col2:
        recalculate_pct = st.checkbox(
            "🔄 Recalculate %",
            value=False,
            key=f"recalc_pct_{result_id}",
            help="Recompute estimates and bootstrap uncertainty for the displayed response categories",
            disabled=recalculate is None,
        ) and recalculate is not None
    
    with col3:
        show_debug = st.checkbox(
            "🔍 Debug",
            value=False,
            key=f"debug_{result_id}",
            help="Show values for debugging"
        )

    release_flag_available = (
        'Release Category' in result_df.columns and str(standards_cycle) in QUALITY_FLAG_CYCLES
    )

    with col4:
        show_release_flags = st.checkbox(
            "🏷️ Release flags",
            value=release_flag_available,
            key=f"show_release_flags_{result_id}",
            help="Show CCHS release flags (A/E/F), counts, and effective sample size",
            disabled=not release_flag_available,
        )
    
    # Apply filtering if requested
    display_df = result_df.copy()
    original_count = len(display_df)
    filtered_count = original_count
    
    # Show debug info if requested
    if show_debug:
        st.write("**Debug Info:**")
        if 'Label' in display_df.columns:
            st.write("Label values:", display_df['Label'].tolist())
        st.write("Value column:", display_df['Value'].tolist())
    
    if filter_skips:
        # Check which column to filter on
        filter_column = None
        if 'Label' in display_df.columns and display_df['Label'].notna().any():
            filter_column = 'Label'
            st.write(f"🔍 Filtering on: {filter_column} column")
        else:
            filter_column = 'Value'
            st.write(f"🔍 Filtering on: {filter_column} column")
        
        mask = ~display_df[filter_column].apply(is_nonresponse_label)
        display_df = display_df[mask].copy()
        filtered_count = len(display_df)
        
        if filtered_count < original_count:
            st.info(f"ℹ️ Filtered: {original_count} → {filtered_count} rows ({original_count - filtered_count} removed)")
        else:
            st.warning("⚠️ No skip/missing categories detected")
    
    combined_values = []
    combined_label = ""
    if recalculate is not None and len(display_df) >= 2:
        with st.expander("Combine response categories"):
            options = display_df['Value'].tolist()
            labels = display_df.set_index('Value').get('Label', pd.Series(dtype=str))

            def format_category(value):
                label = labels.get(value)
                if pd.isna(label) or str(label) == str(value):
                    return str(value)
                return f"{label} ({value})"

            combined_values = st.multiselect(
                "Categories to combine",
                options=options,
                format_func=format_category,
                key=f"combine_categories_{result_id}",
            )
            combined_label = st.text_input(
                "Combined category label",
                key=f"combined_category_label_{result_id}",
                disabled=len(combined_values) < 2,
            ).strip()
            if combined_values and (len(combined_values) < 2 or not combined_label):
                st.caption("Select at least two categories and enter a label to combine them.")

    combining = len(combined_values) >= 2 and bool(combined_label)
    if (recalculate_pct or combining) and not display_df.empty:
        visible_values = display_df['Value'].tolist()
        retained_values = visible_values if recalculate_pct else result_df['Value'].tolist()
        try:
            if combining:
                display_df = recalculate(
                    retained_values, combined_values=combined_values, combined_label=combined_label,
                )
                visible_values.append(combined_label)
                display_df = display_df.loc[display_df['Value'].isin(visible_values)].copy()
                display_df['Value'] = display_df['Value'].astype(str)
            else:
                display_df = recalculate(retained_values)
        except ValueError as error:
            st.error(f"Cannot recalculate these results: {error}")
            return
        st.success("Recalculated estimates, bootstrap uncertainty, and applicable release flags.")
        filename_suffix = "combined_categories" if combining else "response_domain"
        cycle_name = f"_{cycle_suffix}" if cycle_suffix else ""
        st.download_button(
            "Download recalculated results (CSV)",
            display_df.to_csv(index=False).encode('utf-8'),
            file_name=f"cchs_{variable}{cycle_name}_{filename_suffix}.csv",
            mime="text/csv", key=f"recalculated_csv_{result_id}",
        )
        if combining:
            st.caption("Use this download to export the combined categories and their source codes.")

    # Add info box explaining response categories with actual data examples (only if not nested)
    if show_info_expander and not combining:
        with st.expander("ℹ️ Understanding Response Categories", expanded=False):
            st.markdown("""
        **Common Response Categories:**
        
        - **Valid Response** (e.g., Yes, No): Person was asked and provided an answer
        - **Valid Skip**: Question didn't apply (e.g., non-smokers skipping smoking questions)
        - **Not stated/Refusal**: Person declined to answer
        - **Don't know**: Person was unsure
        
        **Interpreting Percentages:**
        
        - **Default view**: Shows % of the entire population (including skips)
        - **Filtered view**: Removes skip/missing categories from display
        - **Recalculated view**: Shows % only among those who answered
        """)
        
        # Show actual example from current data
        st.markdown("**Example from your current data:**")
        
        # Get label column if available
        label_col = 'Label' if 'Label' in display_df.columns else 'Value'
        
        # Show first few rows as example
        example_rows = display_df.head(min(5, len(display_df)))
        for idx, row in example_rows.iterrows():
            label = row[label_col] if label_col in row else row['Value']
            prev = row['Prevalence']
            st.write(f"• **{label}**: {prev:.2f}% → {prev:.2f}% of entire population")
        
        # Calculate what it would be if recalculated
        total = display_df['Prevalence'].sum()
        if total > 0:
            st.markdown(f"\n**If recalculated among valid responses only:**")
            for idx, row in example_rows.iterrows():
                label = row[label_col] if label_col in row else row['Value']
                prev = row['Prevalence']
                recalc = (prev / total) * 100
                st.write(f"• **{label}**: {recalc:.1f}% → {recalc:.1f}% of those who answered")
    
    # Display quality legend
    if show_release_flags and release_flag_available:
        display_release_flag_legend()
        if recalculate_pct:
            st.caption("Release flags use the recalculated response domain. The main export contains the original analysis; use the response-domain download for these results.")
    else:
        display_quality_legend()

    # Add quality indicators to the dataframe
    def _quality_label(cv):
        if pd.isna(cv):
            return ""
        if cv < 16.6:
            return "Good"
        if cv < 33.3:
            return "Caution"
        return "Poor"

    if release_flag_available:
        release_quality = {
            "A": "Release with no warning",
            "E": "Release with caution",
            "F": "Suppress",
        }
        display_df['Quality'] = display_df['Release Category'].map(release_quality).fillna("")
    else:
        display_df['Quality'] = display_df['CV (%)'].apply(_quality_label)
    
    # Always use Label column for display in both table and plot if available
    if 'Label' in display_df.columns:
        display_df = display_df.rename(columns={'Label': 'Value Label'})
        x_labels = display_df['Value Label']
    else:
        x_labels = display_df['Value'].astype(str)
    
    # Reorder columns to put quality fields after CV
    cols = list(display_df.columns)
    if 'Quality' in cols:
        cols.remove('Quality')
        cv_idx = cols.index('CV (%)')
        cols.insert(cv_idx + 1, 'Quality')
    if not show_release_flags:
        cols = [
            col for col in cols
            if col not in {
                'Unweighted Numerator',
                'Unweighted Denominator',
                'Effective Sample Size',
                'Release Category',
                'Release Action',
                'Release Reason',
            }
        ]

    display_df = display_df[cols]
    
    # Format dictionary for styling
    format_dict = {
        'Prevalence': '{:.2f}%',
        'Weighted Population': '{:,.0f}',
        'Standard Deviation': '{:.3f}',
        'CI Lower': '{:.2f}',
        'CI Upper': '{:.2f}',
        'CV (%)': '{:.1f}%',
        'Error': '{:.3f}',
        'Effective Sample Size': '{:.1f}'
    }
    
    # Add original prevalence format if it exists
    if 'Original Prevalence' in display_df.columns:
        format_dict['Original Prevalence'] = '{:.2f}%'
    
    table_df = display_df.copy()
    for col, fmt in format_dict.items():
        if col in table_df.columns:
            table_df[col] = table_df[col].map(lambda x, f=fmt: f.format(x) if pd.notna(x) else "")

    st.dataframe(table_df, use_container_width=True, hide_index=True)
    
    # Create and display enhanced chart using the filtered/recalculated display_df
    chart_title_var = variable_description if variable_description else variable
    
    # Add note to chart title if recalculated
    if recalculate_pct and filter_skips:
        chart_title_var += " (% of valid responses)"
    elif filter_skips:
        chart_title_var += " (filtered)"
    
    # Prepare chart data - need to restore 'Label' column if it was renamed
    chart_data = display_df.copy()
    if 'Value Label' in chart_data.columns and 'Label' not in chart_data.columns:
        chart_data['Label'] = chart_data['Value Label']
    
    fig = create_enhanced_chart(chart_data, chart_title_var)
    st.pyplot(fig)
    
    # Show weighted population with unique key
    show_weighted_pop = st.checkbox("Show weighted population", key=f"weighted_pop_{result_id}")
    if show_weighted_pop:
        st.write("#### Weighted Population Distribution")
        st.dataframe(display_df[['Weighted Population']])
    
    # Recode variable names with unique keys
    if st.checkbox("Recode variable names", key=f"recode_names_{result_id}"):
        variables_in_data = list(result_df.index)
        st.write("Enter display names for each variable below:")
        rename_dict = {}
        for var in variables_in_data:
            new_name = st.text_input(f"Display name for '{var}'", value=var, key=f"rename_{result_id}_{var}")
            rename_dict[var] = new_name


def display_multi_cycle_results(results_df: pd.DataFrame, variable: str, variable_description: Optional[str] = None, recalculate_by_cycle=None):
    """Display multi-cycle analysis results with comparison visualizations."""
    from src.ui.comparisons import (
        plot_cycle_trends, 
        plot_cycle_comparison, 
        plot_cycle_ci_comparison,
        display_cycle_table
    )
    from src.analysis.comparison import compare_cycles, create_comparison_summary
    
    # Use variable description in header if available
    display_var = variable_description if variable_description else variable
    
    st.markdown(f"""
    <div class="content-card">
        <div style="display: flex; align-items: center; margin-bottom: 1.5rem;">
            <div style="width: 4px; height: 40px; background: var(--gradient-primary); 
                        border-radius: 2px; margin-right: 1rem;"></div>
            <div>
                <h3 style="margin: 0; color: var(--primary); font-size: 1.5rem; font-weight: 600;">
                    Multi-Cycle Trends Analysis Results
                </h3>
                <p style="margin: 4px 0 0 0; color: var(--text-light); font-weight: 500;">
                    Variable: <span style="color: var(--secondary); font-weight: 600;">{display_var}</span>
                    {f'<br><small style="color: var(--text-light); font-size: 0.85rem;">Code: {variable}</small>' if variable_description else ''}
                </p>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    var_results = results_df[results_df['Variable'] == variable].copy()
    
    if var_results.empty:
        st.warning(f"No results found for variable {variable}")
        return
    
    cycles = sorted(var_results['CYCLE'].unique())
    st.info(f"📊 Comparing {len(cycles)} cycle(s): {', '.join(cycles)}")
    
    if STATUS in var_results:
        review = var_results.iloc[0]
        st.caption(
            f"{review[STATUS]}. {review[REASON]} "
            f"{review['Comparison population']}. {review['Comparison geography']}. "
            f"Lookup version {review['Comparability lookup version']}."
        )
    comparable = comparable_trend_rows(var_results)
    if comparable.empty:
        if PERMITTED in var_results and not var_results[PERMITTED].any():
            st.info("The current indicator review withholds cross-cycle comparisons.")
        else:
            st.info("Cycle comparison is unavailable because no response categories were matched across cycles.")
    else:
        if len(comparable) < len(var_results):
            st.caption("Unresolved and nonresponse codes are listed in the per-cycle detail and export.")
        tab1, tab2, tab3, tab4 = st.tabs(["📊 Comparison Table", "📈 Trends", "📊 Bar Chart", "📉 Summary"])

        with tab1:
            st.subheader("Cycle Comparison Table")
            comparison_table = display_cycle_table(comparable, variable)

        with tab2:
            st.subheader("Prevalence Trends Over Cycles")
            fig_trends = plot_cycle_trends(comparable, variable, variable_description)
            if fig_trends:
                st.pyplot(fig_trends)

        with tab3:
            st.subheader("Cycle Comparison Bar Chart")
            fig_bars = plot_cycle_comparison(comparable, variable, variable_description)
            if fig_bars:
                st.pyplot(fig_bars)

        with tab4:
            st.subheader("Comparison Summary")
            summary_df = create_comparison_summary(var_results)
            if not summary_df.empty:
                st.dataframe(summary_df.style.background_gradient(
                    subset=['Change (pp)', 'Change (%)'],
                    cmap='RdYlGn'
                ).format({
                    'First Prevalence': '{:.2f}%',
                    'Last Prevalence': '{:.2f}%',
                    'Change (pp)': '{:.2f}',
                    'Change (%)': '{:.1f}%'
                }), use_container_width=True)
            else:
                st.info("Summary data not available")

    st.subheader("Detailed Results by Cycle")
    for cycle in cycles:
        with st.expander(f"Cycle {cycle} Results", expanded=False):
            cycle_results = var_results[var_results['CYCLE'] == cycle].copy()
            cycle_results = cycle_results.drop(columns=['CYCLE'])
            display_results(
                cycle_results,
                variable,
                use_labels='Label' in cycle_results.columns,
                show_info_expander=False,
                cycle_suffix=cycle,
                standards_cycle=cycle,
                recalculate=(recalculate_by_cycle(cycle) if recalculate_by_cycle else None),
            )


def display_crosstab_report(combined_df):
    """Display a crosstab (pivot) report of prevalence by variable and value."""
    import uuid
    
    is_multi = is_multi_cycle(combined_df)
    
    report_id = str(uuid.uuid4())[:8]
    if is_multi and CATEGORY_ID in combined_df:
        combined_df = comparable_trend_rows(combined_df)
        if combined_df.empty:
            st.info("No matched response categories are available for the cross-cycle crosstab.")
            return
    
    if is_multi:
        st.write("### Multi-Cycle Trends Crosstab Report (Prevalence)")
        st.info("📊 This report includes data from multiple cycles. Use filters below to focus on specific cycles.")
        
        cycles = sorted(combined_df['CYCLE'].unique())
        selected_cycles = st.multiselect(
            "Filter by cycles",
            options=cycles,
            default=cycles,
            key=f"crosstab_cycle_filter_{report_id}"
        )
        
        if selected_cycles:
            combined_df = combined_df[combined_df['CYCLE'].isin(selected_cycles)]
    else:
        st.write("### Combined Crosstab Report (Prevalence)")
    
    # Display options with unique keys using UUID
    show_weighted_pop = st.checkbox("Show weighted population in crosstab", key=f"crosstab_weighted_pop_{report_id}")
    show_percentages = st.checkbox("Show percentages", value=True, key=f"crosstab_percentages_{report_id}")
    show_confidence_intervals = st.checkbox("Show confidence intervals", value=True, key=f"crosstab_ci_{report_id}")
    
    # Always use Label if available for columns
    col_field = 'Label' if 'Label' in combined_df.columns else 'Value'
    
    if is_multi:
        pivot_index = ['Variable', 'CYCLE'] if 'CYCLE' in combined_df.columns else 'Variable'
        pivot_columns = col_field
        pivot_values = 'Prevalence'
        
        prevalence_crosstab = pd.pivot_table(
            combined_df,
            index=pivot_index,
            columns=pivot_columns,
            values=pivot_values
        )
        
        weighted_pop_crosstab = pd.pivot_table(
            combined_df,
            index=pivot_index,
            columns=pivot_columns,
            values='Weighted Population'
        ) if show_weighted_pop else None
    else:
        prevalence_crosstab = pd.pivot_table(
            combined_df,
            index='Variable',
            columns=col_field,
            values='Prevalence'
        )
        weighted_pop_crosstab = pd.pivot_table(
            combined_df,
            index='Variable',
            columns=col_field,
            values='Weighted Population'
        ) if show_weighted_pop else None
    
    if show_weighted_pop and weighted_pop_crosstab is not None:
        st.write("#### Weighted Population Crosstab")
        st.dataframe(weighted_pop_crosstab)
    
    # Let the user recode variable names (rows) for the crosstab display
    if st.checkbox("Recode variable names for crosstab display", key=f"recode_var_names_{report_id}"):
        variables_in_crosstab = list(prevalence_crosstab.index.get_level_values('Variable').unique()) if is_multi else list(prevalence_crosstab.index)
        st.write("Enter display names for each variable (row) below:")
        rename_dict = {}
        for var in variables_in_crosstab:
            new_name = st.text_input(f"Display name for '{var}'", value=var, key=f"rename_var_{report_id}_{var}")
            rename_dict[var] = new_name
        
        if is_multi:
            recoded_crosstab = prevalence_crosstab.copy()
            recoded_crosstab.index = recoded_crosstab.index.set_levels(
                [rename_dict.get(v, v) for v in recoded_crosstab.index.levels[0]], 
                level='Variable'
            )
        else:
            recoded_crosstab = prevalence_crosstab.rename(index=rename_dict)
        
        # Extra feature: recode column names if desired
        if st.checkbox("Recode column names for crosstab display", key=f"recode_cols_{report_id}"):
            columns_in_crosstab = list(recoded_crosstab.columns)
            st.write("Enter display names for each column below:")
            rename_columns_dict = {}
            for col in columns_in_crosstab:
                new_name = st.text_input(f"Display name for column '{col}'", value=col, key=f"rename_col_{report_id}_{col}")
                rename_columns_dict[col] = new_name
            
            recoded_crosstab = recoded_crosstab.rename(columns=rename_columns_dict)
        
        st.write("#### Recoded Crosstab")
        st.dataframe(recoded_crosstab)
        
        # Optionally, allow the user to download the recoded crosstab as CSV
        if st.checkbox("Download options", key=f"download_options_{report_id}"):
            csv_data = recoded_crosstab.to_csv().encode('utf-8')
            st.download_button(
                label="Download Recoded Crosstab as CSV",
                data=csv_data,
                file_name="recoded_crosstab.csv",
                mime="text/csv",
                key=f"download_recoded_crosstab_{report_id}"
            )
    else:
        st.dataframe(prevalence_crosstab)
        
        if st.checkbox("Download options", key=f"download_options_{report_id}"):
            csv_data = prevalence_crosstab.to_csv().encode('utf-8')
            st.download_button(
                label="Download Prevalence Crosstab",
                data=csv_data,
                file_name="prevalence_crosstab.csv",
                mime="text/csv",
                key=f"download_prevalence_crosstab_{report_id}"
            )
            
            if show_weighted_pop and weighted_pop_crosstab is not None:
                weighted_csv = weighted_pop_crosstab.to_csv().encode('utf-8')
                st.download_button(
                    label="Download Weighted Population Crosstab",
                    data=weighted_csv,
                    file_name="weighted_pop_crosstab.csv",
                    mime="text/csv",
                    key=f"download_weighted_crosstab_{report_id}"
                )
