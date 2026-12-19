import json
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dss.data import load_players
from dss.knowledge import DEFAULT_PAIRWISE, SAATY_SCALE, Request, apply_filters
from dss.models import CR_THRESHOLD, ahp
from dss.pipeline import SENSITIVITY_RANK_CAP, rank_candidates, sensitivity, topsis_saw_agreement

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = str(ROOT / "app.py")
sys.path.insert(0, str(ROOT / "scripts"))
from report_data import SCENARIOS  # noqa: E402


def run_app():
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.run()
    return at


def test_app_runs_with_defaults():
    at = run_app()
    assert not at.exception and len(at.tabs) == 6


@pytest.mark.parametrize("pos", ["Attack", "Midfield", "Defender"])
def test_app_each_position(pos):
    at = run_app()
    at.selectbox(key="position").set_value(pos).run()
    assert not at.exception


@pytest.mark.parametrize("key, value, rule", [("budget", 0.1, "Ngân sách"), ("min_minutes", 5000, "Số phút thi đấu")])
def test_app_too_tight_filter_names_rule_to_relax(key, value, rule):
    at = run_app()
    at.number_input(key=key).set_value(value).run()
    assert not at.exception and at.warning
    assert all("nới lỏng" in w.value and f"«{rule}»" in w.value and "«Vị trí»" not in w.value for w in at.warning)


def test_app_filter_tab_shows_dominance():
    players = load_players()
    req = Request()
    candidates, _ = apply_filters(players, req)
    ranked = rank_candidates(candidates, ahp(DEFAULT_PAIRWISE[req.position]).weights, req.ideal_age)
    nd = int(ranked["non_dominated"].sum())

    at = run_app()
    tab = at.tabs[0]
    assert any(f"{nd}/{len(candidates)} ứng viên không bị trội" in c.value for c in tab.caption)
    table = tab.dataframe[-1].value
    assert (table["Không bị trội (✓)"] == "✓").sum() == nd and len(table) == len(candidates)
    assert table["Giá (tr €)"].max() <= req.max_budget_m


def test_app_sensitivity_axis_capped():
    at = run_app()
    chart = at.tabs[4].get("plotly_chart")[0]
    yaxis = json.loads(chart.proto.spec)["layout"]["yaxis"]
    cap = SENSITIVITY_RANK_CAP
    assert yaxis["range"] == [cap + 0.5, 0.5] and f"≤ {cap}" in yaxis["title"]["text"] and yaxis["tickformat"] == "d"


def test_app_inconsistent_ahp_warns_but_ranks():
    at = run_app()
    at.select_slider(key="ahp_0_1").set_value(9)
    at.select_slider(key="ahp_1_2").set_value(9)
    at.select_slider(key="ahp_0_2").set_value(SAATY_SCALE[0])
    at.run()
    assert not at.exception
    assert any("chưa nhất quán" in e.value for e in at.error)
    assert any("Hạng" in df.value.columns for df in at.dataframe)
    assert any(e.label.startswith("Vì sao #1") for e in at.expander)


def test_app_compare_needs_two_players():
    at = run_app()
    ms = at.multiselect(key="compare")
    ms.set_value(ms.value[:1]).run()
    assert any("Chọn 2–4" in i.value for i in at.info)


def test_app_compare_default_restored_after_too_few_candidates():
    at = run_app()
    default = list(at.multiselect(key="compare").value)
    at.number_input(key="budget").set_value(0.1).run()
    at.number_input(key="budget").set_value(50.0).run()
    assert not at.exception
    assert list(at.multiselect(key="compare").value) == default and len(default) == 3


def test_app_compare_selection_survives_weight_change():
    at = run_app()
    ms = at.multiselect(key="compare")
    pair = list(ms.value[:2])
    ms.set_value(pair).run()
    at.select_slider(key="ahp_0_1").set_value(SAATY_SCALE[0]).run()
    assert not at.exception
    assert list(at.multiselect(key="compare").value) == pair


def _expected(players, req, pairwise=None):
    candidates, funnel = apply_filters(players, req)
    res = ahp(DEFAULT_PAIRWISE[req.position] if pairwise is None else pairwise)
    ranked = rank_candidates(candidates, res.weights, req.ideal_age)
    rho, overlap = topsis_saw_agreement(ranked)
    return {
        "n": len(candidates), "removed": dict(zip(funnel["Luật"], funnel["Bị loại"])), "res": res,
        "ranked": ranked, "rho": f"{rho:.2f}", "overlap": f"{overlap}/10",
        "c4": sensitivity(ranked, res.weights, "C4").stable,
    }


def _metrics(block) -> dict[str, str]:
    return {m.label: m.value for m in block.metric}


def _check_ranking(at, exp):
    tab = at.tabs[2]
    table = tab.dataframe[0].value
    top = exp["ranked"].iloc[0]
    assert table["Cầu thủ"].iloc[0] == top["name"] and table["Hạng SAW"].iloc[0] == top["saw_rank"]
    assert table["C*"].iloc[0] == round(top["topsis"], 3)
    m = _metrics(tab)
    assert m["Spearman TOPSIS–SAW"] == exp["rho"] and m["Trùng nhau trong top-10"] == exp["overlap"]
    assert tab.expander[0].label == f"Vì sao #1 — {top['name']}"


def test_app_replays_demo_script():
    """deliverables/KichBanDemo.md step by step; literals are what the presenter says out loud."""
    players = load_players()
    req1, req2 = SCENARIOS["s1"][1], SCENARIOS["s2"][1]
    exp1, exp2 = _expected(players, req1), _expected(players, req2)
    at = run_app()

    # Bước 2: kịch bản 1, phễu lọc và cột trội ở tab 1.
    at.number_input(key="budget").set_value(req1.max_budget_m).run()
    tab = at.tabs[0]
    assert f"Ứng viên còn lại ({exp1['n']})" in [h.value for h in tab.subheader] and exp1["n"] == 278
    removed = tab.dataframe[0].value.set_index("Luật")["Bị loại"]
    for rule in ("Vị trí", "Số phút thi đấu"):
        assert removed[rule] == exp1["removed"][rule]
    nd = int(exp1["ranked"]["non_dominated"].sum())
    assert any(f"{nd}/{exp1['n']} ứng viên không bị trội" in c.value for c in tab.caption)

    # Bước 3: AHP mặc định của tiền đạo.
    m = _metrics(at.tabs[1])
    res = exp1["res"]
    assert (m["λmax"], m["CI"], m["CR"]) == (f"{res.lambda_max:.3f}", f"{res.ci:.3f}", f"{res.cr:.3f}")
    assert m["CR"] == "0.010" and m["Trạng thái"] == "✓ Nhất quán"

    # Bước 4: xếp hạng.
    _check_ranking(at, exp1)
    top1 = exp1["ranked"].iloc[0]
    assert (top1["name"], f"{top1['topsis']:.3f}") == ("Deniz Undav", "0.646")
    assert (exp1["rho"], exp1["overlap"]) == ("0.93", "5/10")

    # Bước 5: ô so sánh giữ hai người của lựa chọn mặc định còn là ứng viên.
    kept = list(at.multiselect(key="compare").value)
    top3 = list(exp1["ranked"].index[:3])
    assert kept == top3[:2]
    at.multiselect(key="compare").set_value(top3).run()
    assert not at.exception and not at.tabs[3].info

    # Bước 6: độ nhạy theo C4.
    at.selectbox(key="sens_criterion").set_value("C4").run()
    a, b = exp1["c4"]
    assert (f"{a:.2f}", f"{b:.2f}") == ("0.00", "0.20")
    assert any(f"Deniz Undav) giữ vị trí số 1 khi trọng số C4 nằm trong [{a:.2f}; {b:.2f}]" in i.value
               for i in at.tabs[4].info)

    # Bước 7: kịch bản 2.
    at.selectbox(key="position").set_value(req2.position).run()
    assert at.select_slider(key="ahp_0_1").value == pytest.approx(DEFAULT_PAIRWISE["Defender"][0, 1])
    at.multiselect(key="sub_positions").set_value(list(req2.sub_positions)).run()
    at.number_input(key="budget").set_value(req2.max_budget_m).run()
    at.slider(key="age_range").set_value((int(req2.age_min), int(req2.age_max))).run()
    at.number_input(key="ideal_age").set_value(req2.ideal_age).run()
    assert f"Ứng viên còn lại ({exp2['n']})" in [h.value for h in at.tabs[0].subheader] and exp2["n"] == 78
    _check_ranking(at, exp2)
    assert exp2["ranked"]["name"].iloc[0] == "Tiago Gabriel" and exp2["ranked"]["saw_rank"].iloc[0] == 1

    # Bước 8: ma trận mâu thuẫn vẫn xếp hạng, rồi khôi phục mặc định.
    edits = {(0, 1): 9, (1, 2): 9, (0, 2): SAATY_SCALE[0]}
    for (i, j), v in edits.items():
        at.select_slider(key=f"ahp_{i}_{j}").set_value(v)
    at.run()
    bad = DEFAULT_PAIRWISE[req2.position].astype(float).copy()
    for (i, j), v in edits.items():
        bad[i, j], bad[j, i] = v, 1 / v
    exp_bad = _expected(players, req2, bad)
    assert (f"{exp_bad['res'].cr:.3f}", exp_bad["ranked"]["name"].iloc[0]) == ("0.665", "Konstantinos Koulierakis")
    assert any(f"CR = 0.665 ≥ {CR_THRESHOLD:.2f}" in e.value for e in at.error)
    assert _metrics(at.tabs[1])["Trạng thái"] == "✗ Chưa nhất quán"
    assert at.tabs[2].dataframe[0].value["Cầu thủ"].iloc[0] == exp_bad["ranked"]["name"].iloc[0]
    at.button(key="ahp_reset").click().run()
    assert not at.error and _metrics(at.tabs[1])["CR"] == f"{exp2['res'].cr:.3f}" == "0.005"
    _check_ranking(at, exp2)
