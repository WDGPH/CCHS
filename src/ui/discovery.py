"""Display an exploratory scan of changes in CCHS prevalence."""

from itertools import combinations

import streamlit as st

from config.settings import POOLING_CYCLE_POLICIES
from src.analysis.discovery import scan_cycle_changes
from src.analysis.quality import QUALITY_FLAG_CYCLES


DISCOVERY_FDR = 0.05


def display_cycle_discovery(results, crosswalk, cycle_variable_info):
    with st.expander("Explore changes across variables"):
        comparable_cycles = sorted(
            set(results["CYCLE"]) & QUALITY_FLAG_CYCLES & POOLING_CYCLE_POLICIES.keys()
        )
        pairs = [
            (first, last) for first, last in combinations(comparable_cycles, 2)
            if POOLING_CYCLE_POLICIES[first] == POOLING_CYCLE_POLICIES[last]
        ]
        if not pairs or "Release Category" not in results:
            st.info(
                "Choose two cycles with release flags and matching survey design, "
                "minimum age, and census geography. The 2023 and 2024 cycles meet these requirements."
            )
            return

        if "Comparison permitted" in results and not results["Comparison permitted"].eq(True).any():
            st.info("The current indicator review withholds all comparisons from this scan.")
            return

        first, last = st.selectbox(
            "Cycles to compare", options=pairs, index=len(pairs) - 1,
            format_func=lambda pair: f"{pair[0]} to {pair[1]}",
        )
        st.caption(
            "This exploratory scan compares the original prevalence estimates across all analyzed "
            "variables with matching codebook descriptions and response categories. The tests use "
            "bootstrap variance and assume independent annual samples and comparable populations "
            "and filters. Review potential findings before drawing conclusions."
        )
        if not st.checkbox("Show exploratory scan"):
            return

        tested, family_size = scan_cycle_changes(results, (first, last), crosswalk, cycle_variable_info)
        if tested.empty:
            st.info(
                f"No contrasts could be tested. The scan found {family_size:,} matching response "
                "categories. Each test requires usable, releasable estimates in both cycles."
            )
            return

        tested["Flagged at 5% FDR"] = tested["Adjusted p-value (BY)"].le(DISCOVERY_FDR)
        flagged = int(tested["Flagged at 5% FDR"].sum())
        st.write(
            f"{flagged:,} flagged at 5% false discovery rate. "
            f"{len(tested):,} of {family_size:,} contrasts tested."
        )
        st.caption(
            "The Benjamini–Yekutieli adjustment covers this cycle pair and includes matching "
            "categories with missing or suppressed estimates in the correction."
        )
        st.dataframe(tested, hide_index=True)
        st.download_button(
            "Download exploratory scan (CSV)",
            tested.assign(**{"Contrasts in correction": family_size}).to_csv(index=False),
            file_name=f"cchs_discovery_{first}_{last}.csv", mime="text/csv",
        )
