import numpy as np
import pytest

from dss.data import load_players
from dss.knowledge import CRITERION_CODES, DEFAULT_PAIRWISE, Request, apply_filters
from dss.models import ahp
from dss.pipeline import rank_candidates, sensitivity, topsis_saw_agreement


@pytest.fixture(scope="module")
def players():
    return load_players()


W_ATTACK = ahp(DEFAULT_PAIRWISE["Attack"]).weights
R_COLS = [f"r_{c}" for c in CRITERION_CODES]


@pytest.fixture(scope="module")
def candidates(players):
    return apply_filters(players, Request())[0]


def test_rank_candidates_columns_and_order(candidates):
    ranked = rank_candidates(candidates, W_ATTACK, 25)
    assert set(R_COLS + ["topsis", "rank", "saw", "saw_rank", "non_dominated"]) <= set(ranked.columns)
    assert ranked["rank"].iloc[0] == 1 and ranked["rank"].is_monotonic_increasing
    assert ranked["topsis"].is_monotonic_decreasing
    assert ranked["non_dominated"].iloc[0]


def test_rank_candidates_requires_two(candidates):
    with pytest.raises(ValueError):
        rank_candidates(candidates.head(1), W_ATTACK, 25)


def test_rank_candidates_two_candidates_no_nan(candidates):
    ranked = rank_candidates(candidates.head(2), W_ATTACK, 25)
    assert not ranked[R_COLS + ["topsis", "saw"]].isna().any().any()
    assert set(ranked["rank"]) == {1, 2}


def test_rank_candidates_constant_columns_no_nan(candidates):
    c = candidates.head(5).copy()
    c["caps"], c["age"] = 0.0, 25.0
    ranked = rank_candidates(c, W_ATTACK, 25)
    assert not ranked[R_COLS + ["topsis", "saw"]].isna().any().any()
    assert (ranked["r_C7"] == 1).all() and (ranked["r_C3"] == 1).all()


def test_scenario1_top10_sensible(players):
    ranked = rank_candidates(apply_filters(players, Request(max_budget_m=30))[0], W_ATTACK, 25)
    assert ranked.head(10).minutes_share.median() > 0.5


def test_agreement_scenario1(players):
    ranked = rank_candidates(apply_filters(players, Request(max_budget_m=30))[0], W_ATTACK, 25)
    rho, overlap = topsis_saw_agreement(ranked)
    assert rho > 0.8 and 0 <= overlap <= 10


def test_sensitivity_default(candidates):
    ranked = rank_candidates(candidates, W_ATTACK, 25)
    s = sensitivity(ranked, W_ATTACK, "C4")
    assert s.table.shape[1] == 5 and np.isclose(s.table.index, W_ATTACK[3]).any()
    assert s.stable[0] <= W_ATTACK[3] <= s.stable[1]
    assert s.table.min().min() >= 1


def test_sensitivity_with_three_candidates(candidates):
    s = sensitivity(rank_candidates(candidates.head(3), W_ATTACK, 25), W_ATTACK, "C1")
    assert s.table.shape[1] == 3
