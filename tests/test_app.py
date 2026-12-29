import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dss.data import load_players
from dss.hierarchy import build_hierarchy
from dss.knowledge import apply_constraints
from dss.pipeline import SENSITIVITY_RANK_CAP, rank_candidates
from dss.presets import PRESETS

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = str(ROOT / "app.py")


def run_app(preset: str | None = None):
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    if preset:
        at.query_params["preset"] = preset
    at.run()
    return at


@pytest.fixture(scope="module")
def players():
    return load_players()


def _expected(players, preset_key):
    p = PRESETS[preset_key]
    candidates, _ = apply_constraints(players, p.request)
    h = build_hierarchy(p.request, p.goals, p.judgements, p.excluded)
    return rank_candidates(candidates, h, p.request), h


def _ranking(at):
    return at.tabs[2].dataframe[0].value


def test_app_runs_with_defaults_and_asks_for_goals():
    at = run_app()
    assert not at.exception and len(at.tabs) == 6
    # Nothing is suggested without a club or a profile, so the app waits for the user's goals.
    assert at.multiselect(key="goals").value == []
    assert any("mục tiêu" in i.value for i in at.tabs[2].info)


@pytest.mark.parametrize("pos", ["Attack", "Midfield", "Defender"])
def test_app_each_position(pos):
    at = run_app()
    at.selectbox(key="position").set_value(pos).run()
    at.multiselect(key="goals").set_value(["M1", "M2", "M3", "M4"]).run()
    assert not at.exception and len(_ranking(at)) > 0


def test_app_preset_reproduces_pipeline(players):
    ranked, h = _expected(players, "s1")
    at = run_app("s1")
    assert not at.exception
    table = _ranking(at)
    assert table["Cầu thủ"].iloc[0] == ranked["name"].iloc[0]
    assert table["C*"].iloc[0] == round(ranked["topsis"].iloc[0], 3)
    assert at.tabs[2].expander[0].label == f"Vì sao #1 — {ranked['name'].iloc[0]}"


def test_app_goals_change_the_shortlist():
    at = run_app()
    at.multiselect(key="goals").set_value(["M2"]).run()
    young = list(_ranking(at)["Cầu thủ"].head(10))
    at.multiselect(key="goals").set_value(["M4"]).run()
    veteran = list(_ranking(at)["Cầu thủ"].head(10))
    assert len(set(young) & set(veteran)) <= 2


def test_app_budget_changes_scores_not_only_the_list():
    at = run_app()
    at.multiselect(key="goals").set_value(["M3"]).run()
    n = len(_ranking(at))
    first = _ranking(at)["Cầu thủ"].iloc[0]
    at.number_input(key="budget").set_value(2.0).run()
    assert len(_ranking(at)) == n  # budget is a criterion, so nobody is dropped …
    assert _ranking(at)["Cầu thủ"].iloc[0] != first  # … but the scores move


def test_app_club_shows_squad_and_suggestions():
    at = run_app()
    at.selectbox(key="own_club").set_value("Valencia CF").run()
    assert any("Đội hiện có" in s.value for s in at.tabs[0].subheader)
    assert any("Gợi ý" in m.value and "hết hợp đồng" in m.value for m in at.tabs[1].markdown)
    at.button(key="use_suggestions").click().run()
    assert at.multiselect(key="goals").value == ["M1", "M2"]


def test_app_profile_unlocks_profile_goal():
    at = run_app()
    assert "M5" not in at.multiselect(key="goals").options
    at.selectbox(key="foot").set_value("left").run()
    assert "Đúng hồ sơ" in " ".join(at.multiselect(key="goals").options)


def test_app_inconsistent_judgements_point_at_pair():
    at = run_app()
    at.multiselect(key="goals").set_value(["M1", "M2", "M3"]).run()
    at.select_slider(key="j_M1_M2").set_value(9)
    at.select_slider(key="j_M2_M3").set_value(9)
    at.select_slider(key="j_M1_M3").set_value(1 / 9)
    at.run()
    assert not at.exception
    assert any("Cặp mâu thuẫn nhất" in e.value for e in at.tabs[1].error)
    assert len(_ranking(at)) > 0
    at.button(key="reset_judgements").click().run()
    assert not at.tabs[1].error


def test_app_all_criteria_off_in_a_goal_is_reported():
    at = run_app()
    at.multiselect(key="goals").set_value(["M2"]).run()
    at.checkbox(key="crit_on_C5").uncheck().run()
    at.checkbox(key="crit_on_C6").uncheck().run()
    assert not at.exception and any("ít nhất một tiêu chí" in e.value for e in at.tabs[1].error)


def test_app_tight_user_constraint_names_it():
    at = run_app()
    at.multiselect(key="goals").set_value(["M1"]).run()
    at.checkbox(key="cap_budget").check()
    at.checkbox(key="use_leagues").check().run()
    at.multiselect(key="leagues").set_value(["Serie A"])
    at.number_input(key="budget").set_value(0.1).run()
    assert not at.exception and at.warning
    assert all("«Không vượt ngân sách»" in w.value and "«Đúng vị trí cần tìm»" not in w.value for w in at.warning)


def test_app_scenarios_side_by_side():
    at = run_app("s1")
    at.button(key="save_scenario").click().run()
    at.multiselect(key="goals").set_value(["M4"]).run()
    at.button(key="save_scenario").click().run()
    table = at.tabs[3].dataframe[0].value
    assert list(table.columns)[-2:] == ["Kịch bản A", "Kịch bản B"] and len(table) == 5


def test_app_sensitivity_needs_two_goals_and_caps_axis():
    at = run_app()
    at.multiselect(key="goals").set_value(["M1"]).run()
    assert any("hai mục tiêu" in i.value for i in at.tabs[4].info)
    at.multiselect(key="goals").set_value(["M1", "M2"]).run()
    chart = at.tabs[4].get("plotly_chart")[0]
    yaxis = json.loads(chart.proto.spec)["layout"]["yaxis"]
    cap = SENSITIVITY_RANK_CAP
    assert yaxis["range"] == [cap + 0.5, 0.5] and yaxis["tickformat"] == "d"
    assert any("giữ vị trí số 1" in i.value for i in at.tabs[4].info)


def test_app_compare_needs_two_players():
    at = run_app("s1")
    ms = at.multiselect(key="compare")
    ms.set_value(ms.value[:1]).run()
    assert any("Chọn 2–4" in i.value for i in at.tabs[2].info)


@pytest.mark.parametrize("preset, trace", [("s1", "bar"), ("s2", "scatterpolar")])
def test_app_compare_chart_fits_goal_count(preset, trace):
    at = run_app(preset)
    chart = at.tabs[2].get("plotly_chart")[0]
    assert {t["type"] for t in json.loads(chart.proto.spec)["data"]} == {trace}


def test_app_knowledge_tables_in_data_tab():
    at = run_app()
    titles = [s.value for s in at.tabs[5].subheader]
    assert {"Mục tiêu và tiêu chí", "Luật gợi ý mục tiêu", "Ràng buộc"} <= set(titles)
