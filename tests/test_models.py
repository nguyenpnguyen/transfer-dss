import numpy as np
import pytest
from dss.models import (ahp, budget_value, gaussian_target, global_weights, inconsistent_pair, minmax,
                        non_dominated, normalize, rank_desc, reweight, saw, spearman,
                        stable_range, topsis)

LECTURE_CRITERIA = np.array([[1, 7, 1, 7], [1/7, 1, 1/3, 2], [1, 3, 1, 5], [1/7, 1/2, 1/5, 1]])
LECTURE_ALTERNATIVES = [  # theo thứ tự tiêu chí M, S, G, W — bài giảng tr.107
    np.array([[1, 1/3, 2], [3, 1, 5], [1/2, 1/5, 1]]),
    np.array([[1, 3, 1/5], [1/3, 1, 1/7], [5, 7, 1]]),
    np.array([[1, 1/5, 2], [5, 1, 7], [1/2, 1/7, 1]]),
    np.array([[1, 1/3, 1/5], [3, 1, 1/3], [5, 3, 1]]),
]
X = np.array([[0.6, 40, 24], [0.3, 10, 29], [0.9, 60, 26], [0.3, 20, 31]])
KINDS = ["benefit", "cost", "target"]
W = np.array([0.5, 0.3, 0.2])
R_EXPECTED = np.array([[0.5, 0.4, 0.949591], [0, 1, 0.437103], [1, 0, 0.949591], [0, 0.8, 0.155351]])


def test_ahp_reproduces_lecture_example():
    wc = ahp(LECTURE_CRITERIA).weights
    scores = np.column_stack([ahp(m).weights for m in LECTURE_ALTERNATIVES]) @ wc
    assert np.allclose(scores, [0.1954, 0.5995, 0.2050], atol=1e-4)
    assert np.allclose(scores, [0.1966, 0.6020, 0.2014], atol=0.005)  # số in trên slide
    assert list(rank_desc(scores)) == [3, 1, 2]


def test_ahp_lecture_criteria_consistency():
    r = ahp(LECTURE_CRITERIA)
    assert r.lambda_max == pytest.approx(4.085, abs=1e-3)
    assert r.cr == pytest.approx(0.0315, abs=1e-3)
    assert r.consistent


def test_ahp_identity_gives_equal_weights():
    r = ahp(np.ones((7, 7)))
    assert np.allclose(r.weights, 1 / 7)
    assert r.cr == pytest.approx(0, abs=1e-9)


def test_ahp_rejects_non_reciprocal():
    with pytest.raises(ValueError):
        ahp(np.array([[1, 2], [2, 1]]))


def test_ahp_flags_cyclic_preferences():
    r = ahp(np.array([[1, 9, 1/9], [1/9, 1, 9], [9, 1/9, 1]]))
    assert r.cr > 0.10 and not r.consistent


def test_gaussian_target_lecture_example():  # bài giảng tr.83: x0 = 4, σ = 1,581
    r = gaussian_target(np.array([3, 4, 5, 6, 7.0]), 4)
    assert np.allclose(r, [0.818731, 1, 0.818731, 0.449329, 0.165299], atol=1e-6)


def test_gaussian_target_zero_spread():
    assert np.allclose(gaussian_target(np.array([30.0, 30.0]), 25), 1)


def test_minmax():
    x = np.array([10.0, 20, 30])
    assert np.allclose(minmax(x, True), [0, 0.5, 1])
    assert np.allclose(minmax(x, False), [1, 0.5, 0])
    assert np.allclose(minmax(np.array([5.0, 5]), True), 1)
    assert np.allclose(minmax(np.array([5.0, 5]), False), 1)


def test_normalize_small_example():
    assert np.allclose(normalize(X, KINDS, [None, None, 25]), R_EXPECTED, atol=1e-6)


def test_topsis_small_example():
    assert np.allclose(topsis(R_EXPECTED, W), [0.509180, 0.374240, 0.636199, 0.312481], atol=1e-6)


def test_saw_small_example():
    assert np.allclose(saw(R_EXPECTED, W), [0.559918, 0.387421, 0.689918, 0.271070], atol=1e-6)


def test_topsis_identical_alternatives():
    assert np.allclose(topsis(np.ones((3, 2)), np.array([0.5, 0.5])), 0.5)


def test_rank_desc_ties():
    assert list(rank_desc(np.array([0.5, 0.9, 0.5]))) == [2, 1, 2]


def test_non_dominated_small_example():
    assert list(non_dominated(R_EXPECTED)) == [True, True, True, False]


def test_spearman():
    a = np.array([1.0, 2, 3, 4])
    assert spearman(a, a) == pytest.approx(1.0)
    assert spearman(a, a[::-1]) == pytest.approx(-1.0)


def test_reweight():
    assert np.allclose(reweight(W, 0, 0.2), [0.2, 0.48, 0.32])
    assert np.allclose(reweight(np.array([1.0, 0, 0]), 0, 0.4), [0.4, 0.3, 0.3])


def test_stable_range():
    grid = np.array([0.0, 0.1, 0.2, 0.3])
    ranks = np.array([[2, 1], [1, 2], [1, 2], [2, 1]])
    assert stable_range(grid, ranks, who=0, current=0.2) == (0.1, 0.2)


def test_budget_value_is_continuous_and_zero_past_half_over():
    r = np.array([0.0, 0.5, 1.0, 1.25, 1.5, 2.0])
    assert np.allclose(budget_value(r), [1, 0.75, 0.5, 0.25, 0, 0])


def test_normalize_budget_and_match_do_not_depend_on_other_candidates():
    X = np.array([[0.5, 1], [1.2, 0], [2.0, 1]])
    R = normalize(X, ["budget", "match"], [None, None])
    assert np.allclose(R, [[0.75, 1], [0.3, 0], [0, 1]])
    assert np.allclose(normalize(X[:1], ["budget", "match"], [None, None]), [[0.75, 1]])


def test_normalize_each_target_column_has_its_own_centre():
    X = np.column_stack([[180.0, 185, 190], [24.0, 26, 28]])
    R = normalize(X, ["target", "target"], [185, 26])
    assert R[1, 0] == 1 and R[1, 1] == 1 and R[0, 0] < 1


def test_global_weights_multiplies_goal_by_local_weight():
    w = global_weights(np.array([0.75, 0.25]), [np.array([0.5, 0.5]), np.array([0.2, 0.3, 0.5])])
    assert np.allclose(w, [0.375, 0.375, 0.05, 0.075, 0.125])
    assert w.sum() == pytest.approx(1)


def test_inconsistent_pair_points_at_the_broken_judgement():
    w0 = np.array([8, 4, 2, 1.0])
    m = w0[:, None] / w0[None, :]
    m[0, 3], m[3, 0] = 1 / 2, 2  # nhất quán phải là 8
    i, j, ratio = inconsistent_pair(m)
    assert (i, j) == (0, 3) and ratio > 1


def test_inconsistent_pair_none_for_small_matrices():
    assert inconsistent_pair(np.array([[1, 3], [1 / 3, 1]])) is None
