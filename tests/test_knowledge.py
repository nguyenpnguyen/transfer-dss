import numpy as np
import pandas as pd
import pytest

from dss.data import load_players
from dss.knowledge import (
    CONSTRAINTS,
    CRITERIA,
    CRITERION_CODES,
    GOAL_CODES,
    MIN_MINUTES,
    SAATY_SCALE,
    SUGGESTION_RULES,
    Request,
    apply_constraints,
    criteria_for,
    criterion,
    explain,
    goal_available,
    relax_hint,
    situation,
    squad_of,
    suggest_goals,
    suggest_relaxation,
)


@pytest.fixture
def players():  # 7 cầu thủ, mỗi người vướng đúng một ràng buộc khi bật đủ
    return pd.DataFrame({
        "name": list("ABCDEFG"),
        "position": ["Attack"] * 6 + ["Defender"],
        "sub_position": ["Centre-Forward"] * 7,
        "market_value_in_eur": [20e6, np.nan, 31e6, 30e6, 10e6, 10e6, 10e6],
        "age": [25, 25, 25, 25, 33, 25, 25],
        "minutes": [2000, 2000, 2000, 2000, 2000, 300, 2000],
        "league": ["La Liga"] * 6 + ["Serie A"],
        "current_club_name": ["FC A", "X", "X", "X", "X", "X", "X"],
    })


@pytest.fixture(scope="module")
def real_players():
    return load_players()


def test_goal_and_criterion_codes():
    assert GOAL_CODES == ("M1", "M2", "M3", "M4", "M5")
    assert CRITERION_CODES == tuple(f"C{i}" for i in range(1, 14))
    assert {c.goal for c in CRITERIA} == set(GOAL_CODES)
    kinds = {c.code: c.kind for c in CRITERIA}
    assert (kinds["C2"], kinds["C5"], kinds["C7"], kinds["C8"]) == ("cost", "cost", "budget", "cost")
    assert (kinds["C11"], kinds["C12"], kinds["C13"]) == ("match", "match", "target")


@pytest.mark.parametrize("position, expected", [
    ("Attack", ("C1", "C3", "C4")), ("Midfield", ("C1", "C3", "C4")), ("Defender", ("C2", "C3", "C4")),
])
def test_immediate_impact_criteria_depend_on_position(position, expected):
    assert tuple(c.code for c in criteria_for("M1", Request(position=position))) == expected


def test_profile_goal_exists_only_when_user_describes_a_profile():
    assert criteria_for("M5", Request()) == () and not goal_available("M5", Request())
    assert [c.code for c in criteria_for("M5", Request(sub_positions=("Centre-Forward",)))] == ["C11"]
    assert [c.code for c in criteria_for("M5", Request(foot="left", height=190))] == ["C12", "C13"]
    assert goal_available("M5", Request(foot="left"))


def test_budget_criterion_is_price_over_user_budget():
    df = pd.DataFrame({"market_value_in_eur": [10e6, 30e6]})
    assert np.allclose(criterion("C7").raw(df, Request(budget_m=20)), [0.5, 1.5])


def test_match_criteria_follow_user_profile():
    df = pd.DataFrame({"sub_position": ["Left Winger", "Centre-Forward", "Right Winger", "Centre-Forward"],
                       "foot": ["left", "both", "right", np.nan]})
    req = Request(sub_positions=("Centre-Forward",), foot="left")
    assert list(criterion("C11").raw(df, req)) == [0, 1, 0, 1]
    assert list(criterion("C12").raw(df, req)) == [1, 1, 0, 0]


def test_height_target_is_user_height():
    assert criterion("C13").target(Request(height=190)) == 190
    assert criterion("C5").target(Request(height=190)) is None


def test_request_rejects_non_positive_budget():
    with pytest.raises(ValueError):
        Request(budget_m=0)


def test_saaty_scale():
    assert len(SAATY_SCALE) == 17 and list(SAATY_SCALE) == sorted(SAATY_SCALE)
    assert SAATY_SCALE[0] == pytest.approx(1 / 9) and 1 in SAATY_SCALE and SAATY_SCALE[-1] == 9


def test_only_system_constraints_by_default(players):
    cands, funnel = apply_constraints(players, Request(own_club="FC A", budget_m=30))
    assert list(funnel["Ràng buộc"]) == [r.label for r in CONSTRAINTS if r.system]
    assert set(funnel["Loại"]) == {"Hệ thống"}
    # Budget and age are criteria now: C is over budget and E is 33, yet both remain candidates.
    assert list(cands.name) == ["C", "D", "E"]
    assert len(cands) == funnel["Còn lại"].iloc[-1]


def test_minutes_floor_is_a_system_rule(players):
    assert MIN_MINUTES == 450
    assert "F" not in set(apply_constraints(players, Request())[0].name)


def test_user_constraints_apply_only_when_ticked(players):
    req = Request(own_club="FC A", budget_m=30, cap_budget=True, age_range=(18, 30), leagues=("La Liga",))
    cands, funnel = apply_constraints(players, req)
    assert list(cands.name) == ["D"]
    user_rows = funnel[funnel["Loại"] == "Người dùng"]
    assert list(user_rows["Ràng buộc"]) == ["Không vượt ngân sách", "Khoảng tuổi", "Giải đấu"]


def test_relax_names_the_user_constraint_that_recovers_most(real_players):
    req = Request(cap_budget=True, budget_m=0.1, leagues=("Ligue 1",))
    s = suggest_relaxation(real_players, req)
    assert s.remaining < 2 and s.rule.label == "Không vượt ngân sách" and s.recovered >= 2
    hint = relax_hint(real_players, req)
    assert "«Không vượt ngân sách»" in hint and "nới lỏng" in hint and f"có {s.recovered} ứng viên" in hint


def test_relax_never_proposes_system_rules(players):
    # G is the only defender and is reachable only by dropping "Đúng vị trí"; that rule must not be proposed.
    s = suggest_relaxation(players, Request(position="Defender", leagues=("La Liga",)))
    assert s.remaining == 0 and s.rule.label == "Giải đấu"
    s = suggest_relaxation(players, Request(position="Midfield"))
    assert s.rule is None
    hint = relax_hint(players, Request(position="Midfield"))
    assert "«" not in hint and "chọn vị trí khác" in hint


@pytest.fixture
def club():
    return pd.DataFrame({
        "name": ["Old1", "Old2", "Young1", "Young2", "Young3", "Other"],
        "position": ["Attack", "Attack", "Midfield", "Midfield", "Midfield", "Attack"],
        "sub_position": ["Centre-Forward"] * 6,
        "current_club_name": ["FC A", "FC A", "FC A", "FC A", "FC A", "X"],
        "age": [31.0, 30.0, 21.0, 22.0, 23.0, 25.0],
        "contract_years_left": [0.5, 3.0, 3.0, 4.0, 4.0, 2.0],
        "market_value_in_eur": [5e6, 8e6, 10e6, 12e6, 9e6, 50e6],
        "minutes": [2000, 1500, 2000, 1800, 1600, 2500],
        "league": ["La Liga"] * 6,
    })


def test_squad_is_own_club_at_needed_position(club):
    assert list(squad_of(club, Request(own_club="FC A"))["name"]) == ["Old1", "Old2"]
    assert squad_of(club, Request()) is None


def test_old_thin_squad_suggests_impact_and_investment(club):
    goals = suggest_goals(situation(club, Request(own_club="FC A", budget_m=100)))
    assert set(goals) == {"M1", "M2"} and "hết hợp đồng" in goals["M1"]


def test_young_squad_suggests_experience(club):
    goals = suggest_goals(situation(club, Request(position="Midfield", own_club="FC A", budget_m=100)))
    assert set(goals) == {"M4"}


def test_low_budget_and_profile_suggest_cost_and_profile(club):
    # Without a club only the budget and profile rules can fire.
    goals = suggest_goals(situation(club, Request(budget_m=6, foot="left")))
    assert set(goals) == {"M3", "M5"}


def test_every_goal_has_a_suggestion_rule():
    assert {r.goal for r in SUGGESTION_RULES} == set(GOAL_CODES)


def _row(**over):
    base = {f"r_C{i}": 0.5 for i in range(1, 14)} | {f"s_{g}": 0.5 for g in GOAL_CODES} | dict(
        contract_years_left=3.0, value_change_1y_pct=5.0, age=24.0, minutes_share=0.8, ga_per90=0.9,
        prev_minutes=2000, club="X", current_club_name="X", imputed="", position="Attack")
    return pd.Series(base | over)


ATTACK_CRITERIA = criteria_for("M1", Request()) + criteria_for("M2", Request())


def test_explain_strengths_weaknesses_and_notes():
    e = explain(_row(r_C1=0.9, r_C5=0.1, contract_years_left=0.8, imputed="biến động giá"),
                ATTACK_CRITERIA, {"M1": 0.5, "M2": 0.5})
    assert e.strengths == ["Bàn thắng + kiến tạo/90'"] and e.weaknesses == ["Độ trẻ"]
    assert e.notes == ["Hợp đồng sắp hết: lợi thế khi đàm phán giá",
                       "Thiếu dữ liệu biến động giá, đã điền giá trị mặc định"]


def test_explain_ignores_criteria_the_user_did_not_choose():
    e = explain(_row(r_C9=1.0), ATTACK_CRITERIA, {"M1": 0.5, "M2": 0.5})
    assert e.strengths == []


def test_explain_contributions_by_goal():
    e = explain(_row(s_M1=0.2, s_M2=0.6), ATTACK_CRITERIA, {"M1": 0.5, "M2": 0.5})
    assert [g for g, _ in e.contributions] == ["Đầu tư dài hạn", "Hiệu quả ngay"]
    assert e.contributions[0][1] == pytest.approx(0.75)


def test_explain_compares_with_own_squad():
    squad = pd.DataFrame({"name": ["Old1", "Bench"], "ga_per90": [0.5, 2.0], "minutes": [2000, 100],
                          "minutes_share": [0.7, 0.05], "age": [31.0, 29.0]})
    e = explain(_row(ga_per90=0.9, age=24.0), ATTACK_CRITERIA, {"M1": 1.0}, squad)
    assert any("Old1" in s and "0.90" in s and "0.50" in s for s in e.squad)
    assert any("30.0" in s for s in e.squad)  # mean age of the squad


def test_explain_nan_fires_nothing():
    e = explain(_row(contract_years_left=np.nan, value_change_1y_pct=np.nan), ATTACK_CRITERIA, {"M1": 1.0})
    assert e.notes == []
