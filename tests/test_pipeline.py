import numpy as np
import pytest

from dss.data import load_players
from dss.hierarchy import build_hierarchy, pairwise
from dss.knowledge import Request, apply_constraints
from dss.pipeline import goal_sensitivity, rank_candidates, topsis_saw_agreement


@pytest.fixture(scope="module")
def players():
    return load_players()


REQ = Request()


@pytest.fixture(scope="module")
def candidates(players):
    return apply_constraints(players, REQ)[0]


def test_pairwise_reads_either_direction():
    m = pairwise(("A", "B", "C"), {("A", "B"): 3, ("C", "B"): 2})
    assert m[0, 1] == 3 and m[1, 0] == pytest.approx(1 / 3)
    assert m[1, 2] == pytest.approx(1 / 2) and m[0, 2] == 1


def test_no_judgements_means_equal_weights():
    h = build_hierarchy(REQ, ["M1", "M2"], {})
    assert h.goal_weights == pytest.approx({"M1": 0.5, "M2": 0.5})
    assert [c.code for c in h.criteria] == ["C1", "C3", "C4", "C5", "C6"]
    assert np.allclose(h.weights, [1 / 6, 1 / 6, 1 / 6, 1 / 4, 1 / 4])
    assert h.consistent


def test_goal_judgement_moves_weight_to_criteria_below_it():
    h = build_hierarchy(REQ, ["M1", "M2"], {("M2", "M1"): 3})
    assert h.goal_weights["M2"] == pytest.approx(0.75)
    assert h.weights[[c.code for c in h.criteria].index("C5")] == pytest.approx(0.375)


def test_goals_follow_canonical_order_and_skip_unavailable_ones():
    h = build_hierarchy(REQ, ["M5", "M3", "M1"], {})
    assert h.goals.codes == ("M1", "M3")


def test_build_rejects_empty_choices():
    with pytest.raises(ValueError):
        build_hierarchy(REQ, [], {})
    with pytest.raises(ValueError):
        build_hierarchy(REQ, ["M2"], {}, excluded={"C5", "C6"})


def test_excluded_criteria_leave_the_model():
    h = build_hierarchy(REQ, ["M1"], {}, excluded={"C4"})
    assert [c.code for c in h.criteria] == ["C1", "C3"]


def test_inconsistent_level_names_pair_and_saaty_value():
    j = {("M1", "M2"): 9, ("M2", "M3"): 9, ("M3", "M1"): 9, ("M1", "M4"): 1}
    h = build_hierarchy(REQ, ["M1", "M2", "M3", "M4"], j)
    assert not h.consistent and h.goals.hint() is not None
    a, b, value = h.goals.hint()
    assert {a, b} <= {"M1", "M2", "M3", "M4"} and a != b
    assert value in {1 / 9, 1 / 8, 1 / 7, 1 / 6, 1 / 5, 1 / 4, 1 / 3, 1 / 2, 1, 2, 3, 4, 5, 6, 7, 8, 9}
    assert build_hierarchy(REQ, ["M1", "M2"], {}).goals.hint() is None


def test_rank_candidates_columns_and_order(candidates):
    h = build_hierarchy(REQ, ["M1", "M2"], {})
    ranked = rank_candidates(candidates, h, REQ)
    assert {"r_C1", "r_C5", "s_M1", "s_M2", "topsis", "rank", "saw", "saw_rank", "non_dominated",
            "top_goal"} <= set(ranked.columns)
    assert "r_C7" not in ranked.columns
    assert ranked["rank"].iloc[0] == 1 and ranked["topsis"].is_monotonic_decreasing
    assert ranked["non_dominated"].iloc[0]
    assert ranked[["s_M1", "s_M2"]].stack().between(0, 1).all()


def test_rank_candidates_requires_two(candidates):
    with pytest.raises(ValueError):
        rank_candidates(candidates.head(1), build_hierarchy(REQ, ["M1"], {}), REQ)


def test_different_goals_give_different_shortlists(candidates):
    young = rank_candidates(candidates, build_hierarchy(REQ, ["M2"], {}), REQ)
    veteran = rank_candidates(candidates, build_hierarchy(REQ, ["M4"], {}), REQ)
    assert young["age"].head(10).median() < veteran["age"].head(10).median()
    assert len(set(young.index[:10]) & set(veteran.index[:10])) <= 2


def test_budget_input_changes_scores(players):
    low, high = Request(budget_m=5), Request(budget_m=80)
    cands = apply_constraints(players, low)[0]
    r_low = rank_candidates(cands, build_hierarchy(low, ["M3"], {}), low)["r_C7"]
    r_high = rank_candidates(cands, build_hierarchy(high, ["M3"], {}), high)["r_C7"]
    over = cands["market_value_in_eur"].between(7.5e6, 100e6)  # ≥ 1.5× the low budget, < 1.5× the high one
    assert over.sum() > 10 and (r_low[over] == 0).all() and (r_high[over] > 0).all()


def test_profile_input_rewards_matching_players(candidates):
    req = Request(sub_positions=("Left Winger",), foot="left")
    ranked = rank_candidates(candidates, build_hierarchy(req, ["M5"], {}), req)
    assert (ranked.head(10)["sub_position"] == "Left Winger").all()


def test_agreement(candidates):
    ranked = rank_candidates(candidates, build_hierarchy(REQ, ["M1", "M2"], {}), REQ)
    rho, overlap = topsis_saw_agreement(ranked)
    assert rho > 0.8 and 0 <= overlap <= 10


def test_goal_sensitivity(candidates):
    h = build_hierarchy(REQ, ["M1", "M2", "M3"], {("M1", "M2"): 2})
    ranked = rank_candidates(candidates, h, REQ)
    s = goal_sensitivity(ranked, h, "M1")
    current = h.goal_weights["M1"]
    assert s.table.shape[1] == 5 and np.isclose(s.table.index, current).any()
    assert s.stable[0] <= current <= s.stable[1] and s.table.min().min() >= 1
    assert s.table.loc[np.isclose(s.table.index, current)].iloc[0, 0] == 1


def test_goal_sensitivity_needs_two_goals(candidates):
    h = build_hierarchy(REQ, ["M1"], {})
    with pytest.raises(ValueError):
        goal_sensitivity(rank_candidates(candidates, h, REQ), h, "M1")
