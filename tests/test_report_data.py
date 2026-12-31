import ast
import sys
from pathlib import Path

import numpy as np
import pytest

from dss.data import load_players
from dss.models import budget_value, topsis

sys.path.insert(0, "scripts")
from report_data import PROCESS_STEPS, PROCESS_TABS, build_context, make_figures, run_scenario  # noqa: E402


@pytest.fixture(scope="module")
def players():
    return load_players()


@pytest.fixture(scope="module")
def ctx(players):
    return build_context(players)


def test_lecture_verification(ctx):
    assert np.allclose(ctx["ahp_lecture"]["scores"], [0.1954, 0.5995, 0.2050], atol=1e-4)


def test_worked_example_consistent(ctx, players):
    w = ctx["worked"]
    assert np.allclose(topsis(np.array(w["raw_R"]), np.array(w["weights"])), w["raw_C"], atol=1e-3)
    assert w["names"] == list(run_scenario(players, w["scenario"]).ranked["name"].head(5))


def test_worked_example_budget_column_is_absolute(ctx):
    w = ctx["worked"]
    j = w["j_budget"]
    expected = budget_value(np.array(w["prices_m"]) / w["budget"])
    assert np.allclose(np.array(w["raw_R"])[:, j], expected)


def test_scenarios_follow_their_clubs(ctx):
    s1, s2 = ctx["s1"], ctx["s2"]
    assert {g for g, _ in s1["suggestions"]} >= {"Hiệu quả ngay", "Đầu tư dài hạn"}
    assert "Kinh nghiệm" in {g for g, _ in s2["suggestions"]}
    assert s1["n_candidates"] >= 10 and s2["n_candidates"] >= 10
    assert s1["median_age_top10"] < s2["median_age_top10"]


def test_same_need_different_goals_gives_different_shortlists(ctx):
    assert ctx["cmp"]["common_top10"] <= 2


def test_context_shape(ctx):
    assert ctx["data"]["missing"] == {"market_value": 121, "contract": 290, "value_change": 213, "caps": 332,
                                      "height": 36, "foot": 33}
    assert len(ctx["s1"]["explanations"]) == 3
    assert set(ctx["s1"]["sensitivity"]) == {"goal", "current", "top1", "a", "b"}
    assert ctx["s1"]["hierarchy"]["max_cr"] < 0.1 and ctx["s2"]["hierarchy"]["max_cr"] < 0.1


def test_make_figures(tmp_path, players):
    figs = make_figures(players, tmp_path)
    assert set(figs) == {"architecture", "process", "hierarchy", "data_overview", "weights", "topsis_s1",
                         "topsis_s2", "compare", "sensitivity_s1", "topsis_vs_saw_s2", "radar_s2"}
    assert all(p.stat().st_size > 10_000 for p in figs.values())


def test_process_figure_tabs_match_app():
    tree = ast.parse(Path("app.py").read_text(encoding="utf-8"))
    labels = next(ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TAB_LABELS" for t in n.targets))
    used = {n for *_, nums, _ in PROCESS_STEPS for n in nums}
    assert used == set(range(1, len(labels) + 1))
    assert all(labels[n - 1] == PROCESS_TABS[n] for n in used)
