import ast
import sys
from pathlib import Path

import numpy as np
import pytest

from dss.data import load_players
from dss.knowledge import DEFAULT_PAIRWISE, apply_filters
from dss.models import ahp, topsis
from dss.pipeline import rank_candidates

sys.path.insert(0, "scripts")
from report_data import PROCESS_STEPS, PROCESS_TABS, SCENARIOS, build_context, make_figures  # noqa: E402

W_ATTACK = ahp(DEFAULT_PAIRWISE["Attack"]).weights


@pytest.fixture(scope="module")
def players():
    return load_players()


@pytest.fixture(scope="module")
def ctx(players):
    return build_context(players)


def test_lecture_verification(ctx):
    assert np.allclose(ctx["ahp_lecture"]["scores"], [0.1954, 0.5995, 0.2050], atol=1e-4)


def test_worked_example_consistent(ctx):
    w = ctx["worked"]
    assert len(w["ranking"].splitlines()) == 2 + 5
    assert np.allclose(topsis(np.array(w["raw_R"]), W_ATTACK), w["raw_C"], atol=1e-4)


def test_worked_example_golden(ctx, players):
    # Report §3.7 and slide 10 print these numbers; the example re-normalises over its own five players.
    w = ctx["worked"]
    assert np.allclose(w["raw_C"], [0.6547, 0.5673, 0.5424, 0.3968, 0.4947], atol=5e-5)
    _, req = SCENARIOS["s1"]
    candidates, _ = apply_filters(players, req)
    ranked = rank_candidates(candidates, ahp(DEFAULT_PAIRWISE[req.position]).weights, req.ideal_age)
    assert w["names"] == list(ranked["name"].head(5)) and w["names"][0] == "Deniz Undav"


def test_scenarios_nonempty(ctx):
    assert ctx["s1"]["n_candidates"] >= 10 and ctx["s2"]["n_candidates"] >= 10


def test_context_shape(ctx):
    assert ctx["data"]["missing"] == {"market_value": 121, "contract": 290, "value_change": 213, "caps": 332}
    assert set(ctx["ahp_defaults"]) == {"Attack", "Midfield", "Defender"}
    assert len(ctx["s1"]["explanations"]) == 3
    assert set(ctx["s1"]["sensitivity_c4"]) == {"top1", "a", "b"}


def test_make_figures(tmp_path, players):
    figs = make_figures(players, tmp_path)
    assert set(figs) == {"architecture", "process", "data_overview", "funnel_s1", "weights", "topsis_s1",
                         "topsis_vs_saw_s1", "sensitivity_s1", "radar_s1", "topsis_s2"}
    assert all(p.stat().st_size > 10_000 for p in figs.values())


def test_process_figure_tabs_match_app():
    tree = ast.parse(Path("app.py").read_text(encoding="utf-8"))
    labels = next(ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "TAB_LABELS" for t in n.targets))
    used = {n for *_, nums, _ in PROCESS_STEPS for n in nums}
    assert used == set(range(1, len(labels) + 1))
    assert all(f"{n} · {PROCESS_TABS[n]}" in labels for n in used)
