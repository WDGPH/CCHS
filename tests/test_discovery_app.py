import pytest

from src.data import loader
from tests.test_cycle_selection_state import analyze, apply_filters, synthetic_app


@pytest.mark.parametrize("cycles", [["2023", "2024"], ["2022", "2023"]])
def test_discovery_requires_comparable_cycles_and_releasable_estimates(synthetic_app, monkeypatch, cycles):
    monkeypatch.setattr(loader, "load_cycle_variable_info", lambda cycle: {
        "OUTCOME": {
            "description": "Synthetic outcome",
            "categories": {"0": "No", "1": "Yes"},
        }
    })
    app = synthetic_app.run()
    app.radio(key="analysis_mode_selector").set_value("Multi-Cycle Trends").run()
    app.multiselect(key="multi_cycle_selector").set_value(cycles).run()
    apply_filters(app)
    analyze(app)

    scan = next((cb for cb in app.checkbox if cb.label == "Show exploratory scan"), None)
    if cycles == ["2023", "2024"] and "Comparison permitted" in app.session_state["combined_results"]:
        assert scan is None
        assert any("indicator review withholds all comparisons" in message.value for message in app.info)
    elif cycles == ["2023", "2024"]:
        scan.check().run()
        assert any(
            "No contrasts could be tested. The scan found 2 matching response categories" in message.value
            for message in app.info
        )
    else:
        assert scan is None
        assert any("matching survey design" in message.value for message in app.info)
    assert not app.exception
