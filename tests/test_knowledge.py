import numpy as np
import pandas as pd
import pytest

from dss.knowledge import (
    CRITERIA,
    CRITERION_CODES,
    DEFAULT_PAIRWISE,
    FILTER_RULES,
    POSITIONS,
    SAATY_SCALE,
    Request,
    apply_filters,
    explain,
    relax_hint,
    suggest_relaxation,
)
from dss.data import load_players
from dss.models import ahp


@pytest.fixture
def players():  # 7 cầu thủ, mỗi người kích hoạt đúng một luật lọc
    return pd.DataFrame({
        "name": list("ABCDEFG"),
        "position": ["Attack"] * 6 + ["Defender"],
        "sub_position": ["Centre-Forward"] * 7,
        "market_value_in_eur": [20e6, np.nan, 31e6, 30e6, 10e6, 10e6, 10e6],
        "age": [25, 25, 25, 25, 33, 25, 25],
        "minutes": [2000, 2000, 2000, 2000, 2000, 500, 2000],
        "league": ["La Liga"] * 7,
        "current_club_name": ["FC A", "X", "X", "X", "X", "X", "X"],
    })


def test_criteria_table():
    assert CRITERION_CODES == tuple(f"C{i}" for i in range(1, 8))
    assert tuple(c.kind for c in CRITERIA) == ("benefit", "benefit", "target", "cost", "benefit", "cost", "benefit")


@pytest.mark.parametrize("pos", list(POSITIONS))
def test_default_matrix_consistent(pos):
    r = ahp(DEFAULT_PAIRWISE[pos])
    assert DEFAULT_PAIRWISE[pos].shape == (7, 7) and r.cr < 0.10


def test_default_priorities_follow_spec():
    w = {p: ahp(DEFAULT_PAIRWISE[p]).weights for p in POSITIONS}
    assert w["Attack"].argmax() == 0 and np.argsort(w["Attack"])[-2] == 1
    assert set(np.argsort(w["Midfield"])[-2:]) == {0, 1}
    assert w["Defender"].argmax() == 1 and w["Defender"].argmin() == 0


def test_saaty_scale():
    assert len(SAATY_SCALE) == 17 and list(SAATY_SCALE) == sorted(SAATY_SCALE)
    assert SAATY_SCALE[0] == pytest.approx(1 / 9) and 1 in SAATY_SCALE and SAATY_SCALE[-1] == 9


def test_funnel_order_and_counts(players):
    cands, funnel = apply_filters(players, Request(max_budget_m=30, own_club="FC A"))
    assert list(funnel["Luật"]) == [r.label for r in FILTER_RULES]
    assert funnel["Còn lại"].is_monotonic_decreasing
    assert funnel.set_index("Luật").loc["Có giá trị thị trường", "Bị loại"] == 1
    assert list(cands.name) == ["D"]  # A ở CLB của mình, C vượt ngân sách, E quá tuổi, F ít phút, G là hậu vệ
    assert len(cands) == funnel["Còn lại"].iloc[-1]


def test_budget_is_in_millions(players):
    cands, _ = apply_filters(players, Request(max_budget_m=30))
    assert "D" in set(cands.name) and "C" not in set(cands.name)


def test_empty_selection_means_all(players):
    _, funnel = apply_filters(players, Request())
    removed = funnel.set_index("Luật")["Bị loại"]
    assert removed["Vị trí chi tiết"] == 0 and removed["Giải đấu"] == 0 and removed["Không thuộc CLB của bạn"] == 0


@pytest.fixture(scope="module")
def real_players():
    return load_players()


@pytest.mark.parametrize("over, rule, recovered", [
    (dict(max_budget_m=0.1), "Ngân sách", 365),
    (dict(min_minutes=5000), "Số phút thi đấu", 638),
    (dict(age_min=16, age_max=16), "Độ tuổi", 373),
    (dict(max_budget_m=0.5, leagues=("Ligue 1",)), "Ngân sách", 64),
])
def test_relax_names_rule_that_recovers_most(real_players, over, rule, recovered):
    request = Request(**over)
    _, funnel = apply_filters(real_players, request)
    # The funnel's biggest remover is "Vị trí" in every case, which is exactly why it must not drive the hint.
    assert funnel.loc[funnel["Bị loại"].idxmax(), "Luật"] == "Vị trí"
    s = suggest_relaxation(real_players, request)
    assert (s.remaining, s.rule.label, s.recovered) == (0, rule, recovered)
    hint = relax_hint(real_players, request)
    assert f"«{rule}»" in hint and "nới lỏng" in hint and f"có {recovered} ứng viên" in hint
    assert "«Vị trí»" not in hint


def test_relax_recovering_fewer_than_two_asks_for_more(real_players):
    request = Request(max_budget_m=0.1, age_min=16, age_max=16)
    s = suggest_relaxation(real_players, request)
    assert (s.rule.label, s.recovered) == ("Độ tuổi", 1)
    assert "Cần nới lỏng thêm điều kiện khác" in relax_hint(real_players, request)


def test_relax_no_single_rule_helps(players, real_players):
    # Position with nobody in it (fixture has no midfielders), and two independent blockers on real data.
    for data, request in ((players, Request(position="Midfield")),
                          (real_players, Request(age_min=16, age_max=16, min_minutes=5000))):
        s = suggest_relaxation(data, request)
        assert s.rule is None and s.recovered == s.remaining == 0
        hint = relax_hint(data, request)
        assert "nới lỏng nhiều điều kiện cùng lúc" in hint and "«" not in hint


def test_relax_never_proposes_problem_defining_rules(players):
    fixed = {r.label for r in FILTER_RULES if r.relax is None}
    assert fixed == {"Có giá trị thị trường", "Vị trí", "Không thuộc CLB của bạn"}
    # G, the only defender, plays for the user's club and A would return without "Vị trí": dropping either fixed
    # rule brings someone back, yet neither may be proposed.
    s = suggest_relaxation(players, Request(position="Defender", own_club="X"))
    assert s.remaining == 0 and s.rule is None


def _row(**over):
    base = {f"r_C{i}": 0.5 for i in range(1, 8)} | dict(
        contract_years_left=3.0, value_change_1y_pct=5.0, age=24.0, minutes_share=0.8,
        prev_minutes=2000, club="X", current_club_name="X", imputed="")
    return pd.Series(base | over)


def test_explain():
    e = explain(_row(r_C1=0.9, r_C4=0.1, contract_years_left=0.8, imputed="biến động giá"))
    assert e.strengths == ["Đóng góp ghi bàn"] and e.weaknesses == ["Giá trị thị trường"]
    assert e.notes == ["Hợp đồng sắp hết: lợi thế khi đàm phán giá",
                       "Thiếu dữ liệu biến động giá, đã điền giá trị mặc định"]


def test_explain_nan_fires_nothing():
    assert explain(_row(contract_years_left=np.nan, value_change_1y_pct=np.nan)).notes == []
