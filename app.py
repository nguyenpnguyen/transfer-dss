import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dss.data import data_catalog, load_players
from dss.hierarchy import Hierarchy, build_hierarchy
from dss.knowledge import (
    CONSTRAINTS,
    CRITERIA,
    CRITERION_CODES,
    FEET,
    GOAL_CODES,
    GOAL_NAME,
    GOALS,
    INSIGHT_RULES,
    LEAGUES,
    POSITIONS,
    SAATY_SCALE,
    SUGGESTION_RULES,
    Request,
    apply_constraints,
    explain,
    goal_available,
    nearest_saaty,
    relax_hint,
    situation,
    suggest_goals,
)
from dss.models import CR_THRESHOLD
from dss.pipeline import (
    MIN_CANDIDATES,
    SENSITIVITY_RANK_CAP,
    SENSITIVITY_TOP,
    TOP_N,
    goal_sensitivity,
    rank_candidates,
    topsis_saw_agreement,
)
from dss.presets import PRESETS

st.set_page_config(page_title="Hệ trợ giúp quyết định chuyển nhượng", layout="wide")

TAB_LABELS = ["① Bài toán CLB", "② Mục tiêu & trọng số", "③ Xếp hạng", "④ Kịch bản", "⑤ Độ nhạy",
              "⑥ Dữ liệu & tri thức"]
BIG5_CODES = ("GB1", "ES1", "L1", "IT1", "FR1")
NO_CLUB = "—"
NO_FOOT = "none"
COMPARE_MAX = 4
COMPARE_DEFAULT = 3
SCENARIO_MAX = 4
SCENARIO_TOP = 5
KIND_LABEL = {"benefit": "Lợi ích", "cost": "Chi phí", "target": "Gần giá trị mong muốn",
              "budget": "Theo ngân sách", "match": "Khớp yêu cầu"}
ORDER = {code: i for i, code in enumerate(GOAL_CODES + CRITERION_CODES)}
DEFAULTS = {
    "position": "Attack", "budget": 40.0, "own_club": NO_CLUB, "sub_positions": [], "foot": NO_FOOT,
    "use_height": False, "height": 185.0, "cap_budget": False, "use_age": False, "age_range": (18, 30),
    "use_leagues": False, "leagues": list(LEAGUES),
}


@st.cache_data
def get_players() -> pd.DataFrame:
    return load_players()


def saaty_label(value: float) -> str:
    if value < 1:
        return f"1/{round(1 / value)}"
    return str(int(value))


def judgement_key(a: str, b: str) -> str:
    return f"j_{a}_{b}"


def ordered(a: str, b: str, value: float) -> tuple[str, str, float]:
    # One slider per unordered pair, keyed in canonical order; a judgement given the other way round is inverted.
    return (a, b, value) if ORDER[a] < ORDER[b] else (b, a, 1 / value)


def apply_preset(key: str) -> None:
    preset = PRESETS[key]
    r = preset.request
    st.session_state.update({
        "position": r.position, "budget": float(r.budget_m), "own_club": r.own_club or NO_CLUB,
        "sub_positions": list(r.sub_positions), "foot": r.foot or NO_FOOT,
        "use_height": r.height is not None, "height": float(r.height or DEFAULTS["height"]),
        "cap_budget": r.cap_budget, "use_age": r.age_range is not None,
        "age_range": tuple(int(a) for a in (r.age_range or DEFAULTS["age_range"])),
        "use_leagues": r.leagues is not None, "leagues": list(r.leagues or LEAGUES),
        "goals": list(preset.goals),
    })
    for k in [k for k in st.session_state if k.startswith(("j_", "crit_on_"))] + ["compare"]:
        st.session_state.pop(k, None)
    for (a, b), v in preset.judgements.items():
        a, b, v = ordered(a, b, v)
        st.session_state[judgement_key(a, b)] = nearest_saaty(v)
    for code in preset.excluded:
        st.session_state[f"crit_on_{code}"] = False


def reset_judgements() -> None:
    for k in [k for k in st.session_state if k.startswith("j_")]:
        st.session_state[k] = 1.0


def on_position_change() -> None:
    # Sub-position options depend on the position; a stale selection would be invalid.
    st.session_state["sub_positions"] = []


def current_judgements() -> dict[tuple[str, str], float]:
    out = {}
    for k, v in st.session_state.items():
        if k.startswith("j_"):
            _, a, b = k.split("_")
            out[(a, b)] = float(v)
    return out


def pair_sliders(codes: tuple[str, ...], names: tuple[str, ...]) -> None:
    pairs = [(i, j) for i in range(len(codes)) for j in range(i + 1, len(codes))]
    cols = st.columns(2)
    for n, (i, j) in enumerate(pairs):
        key = judgement_key(codes[i], codes[j])
        st.session_state.setdefault(key, 1.0)
        with cols[n % 2]:
            st.select_slider(f"{names[i]} so với {names[j]}", options=SAATY_SCALE, format_func=saaty_label, key=key)


def level_status(title: str, level) -> None:
    n = len(level.codes)
    if n < 3:
        return
    r = level.result
    if r.consistent:
        st.caption(f"{title}: CR = {r.cr:.3f} < {CR_THRESHOLD:.2f} ✓ nhất quán")
        return
    a, b, v = level.hint()
    name = dict(zip(level.codes, level.names))
    st.error(f"{title} chưa nhất quán (CR = {r.cr:.3f} ≥ {CR_THRESHOLD:.2f}). Cặp mâu thuẫn nhất: «{name[a]}» so với "
             f"«{name[b]}» — nên đặt khoảng {saaty_label(v)}. Kết quả xếp hạng chỉ để tham khảo.")


def player_label(players: pd.DataFrame, pid: int) -> str:
    row = players.loc[pid]
    return f"{row['name']} ({row['current_club_name']})"


def fmt_rho(rho: float) -> str:
    return "—" if np.isnan(rho) else f"{rho:.2f}"


def describe(request: Request, hierarchy: Hierarchy | None) -> str:
    parts = [POSITIONS[request.position], f"ngân sách {request.budget_m:g} tr€",
             f"CLB: {request.own_club or 'chưa chọn'}"]
    goals = ("chưa chọn" if hierarchy is None else
             ", ".join(f"{GOAL_NAME[g]} ({w:.2f})" for g, w in hierarchy.goal_weights.items()))
    return " · ".join(parts) + f" · mục tiêu: {goals}"


players = get_players()

if "initialised" not in st.session_state:
    st.session_state["initialised"] = True
    for k, v in DEFAULTS.items():
        st.session_state.setdefault(k, v)
    if st.query_params.get("preset") in PRESETS:
        apply_preset(st.query_params["preset"])

st.title("Hệ trợ giúp quyết định chuyển nhượng cầu thủ")
summary = st.empty()
tab_problem, tab_goals, tab_rank, tab_scen, tab_sens, tab_data = st.tabs(TAB_LABELS)

with tab_problem:
    c0, c1 = st.columns([3, 1])
    with c0:
        st.selectbox("Nạp ví dụ có sẵn", list(PRESETS), format_func=lambda k: PRESETS[k].title, key="preset_pick")
    with c1:
        st.write("")
        st.button("Nạp ví dụ", key="load_preset", on_click=lambda: apply_preset(st.session_state["preset_pick"]))

    left, mid, right = st.columns(3)
    with left:
        st.subheader("Nhu cầu")
        clubs = [NO_CLUB] + sorted(players.loc[players["current_club_domestic_competition_id"].isin(BIG5_CODES),
                                               "current_club_name"].dropna().unique())
        st.selectbox("CLB của bạn", clubs, key="own_club")
        st.selectbox("Vị trí cần bổ sung", list(POSITIONS), format_func=POSITIONS.get, key="position",
                     on_change=on_position_change)
        st.number_input("Ngân sách dự kiến (triệu €)", min_value=0.1, step=1.0, key="budget")
    position = st.session_state["position"]
    with mid:
        st.subheader("Hồ sơ mong muốn")
        sub_options = sorted(players.loc[players["position"] == position, "sub_position"].dropna().unique())
        st.session_state["sub_positions"] = [s for s in st.session_state["sub_positions"] if s in sub_options]
        st.multiselect("Vị trí chi tiết", sub_options, key="sub_positions", placeholder="Không yêu cầu")
        st.selectbox("Chân thuận", [NO_FOOT, *FEET], format_func=lambda f: FEET.get(f, "Không yêu cầu"), key="foot")
        st.checkbox("Có yêu cầu chiều cao", key="use_height")
        st.number_input("Chiều cao mong muốn (cm)", min_value=160.0, max_value=210.0, step=1.0, key="height",
                        disabled=not st.session_state["use_height"])
    with right:
        st.subheader("Ràng buộc bắt buộc")
        st.caption("Tắt mặc định: chỉ bật khi điều kiện là bắt buộc. Điều gì chỉ là mong muốn hãy để hệ chấm điểm.")
        st.checkbox("Không vượt ngân sách", key="cap_budget")
        st.checkbox("Giới hạn độ tuổi", key="use_age")
        st.slider("Khoảng tuổi", 16, 40, key="age_range", disabled=not st.session_state["use_age"])
        st.checkbox("Giới hạn giải đấu", key="use_leagues")
        st.multiselect("Giải đấu", list(LEAGUES), key="leagues", disabled=not st.session_state["use_leagues"])

    s = st.session_state
    request = Request(
        position=position,
        budget_m=float(s["budget"]),
        own_club=None if s["own_club"] == NO_CLUB else s["own_club"],
        sub_positions=tuple(s["sub_positions"]),
        foot=None if s["foot"] == NO_FOOT else s["foot"],
        height=float(s["height"]) if s["use_height"] else None,
        cap_budget=bool(s["cap_budget"]),
        age_range=tuple(map(float, s["age_range"])) if s["use_age"] else None,
        leagues=tuple(s["leagues"]) if s["use_leagues"] else None,
    )
    sit = situation(players, request)
    candidates, funnel = apply_constraints(players, request)
    enough = len(candidates) >= MIN_CANDIDATES
    hint = None if enough else relax_hint(players, request)

    if sit.squad is not None:
        st.subheader(f"Đội hiện có ở vị trí này — {request.own_club}")
        m1, m2, m3 = st.columns(3)
        m1.metric("Số cầu thủ", sit.squad_size)
        m2.metric("Tuổi trung bình", "—" if np.isnan(sit.mean_age) else f"{sit.mean_age:.1f}")
        m3.metric("Hết hợp đồng trong ≤ 1 năm", sit.expiring)
        sq = sit.squad
        st.dataframe(pd.DataFrame({
            "Cầu thủ": sq["name"], "Tuổi": sq["age"], "Số phút": sq["minutes"],
            "Bàn thắng + kiến tạo/90'": sq["ga_per90"].round(2), "Hợp đồng còn (năm)": sq["contract_years_left"],
            "Giá (tr €)": (sq["market_value_in_eur"] / 1e6).round(1),
        }), hide_index=True, width="stretch")

    st.subheader("Phễu ràng buộc")
    st.dataframe(funnel, hide_index=True, width="stretch")
    if not enough:
        st.warning(hint)
    else:
        st.subheader(f"Ứng viên ({len(candidates)})")
        st.dataframe(pd.DataFrame({
            "Cầu thủ": candidates["name"], "CLB": candidates["current_club_name"], "Giải": candidates["league"],
            "Vị trí chi tiết": candidates["sub_position"], "Chân": candidates["foot"],
            "Cao (cm)": candidates["height_in_cm"], "Tuổi": candidates["age"],
            "Giá (tr €)": (candidates["market_value_in_eur"] / 1e6).round(1), "Số phút": candidates["minutes"],
        }), hide_index=True, width="stretch")

suggestions = {g: why for g, why in suggest_goals(sit).items() if goal_available(g, request)}
if "goals" not in st.session_state:
    st.session_state["goals"] = list(suggestions)
hierarchy: Hierarchy | None = None
ranked = None

with tab_goals:
    st.subheader("Mục tiêu của CLB")
    available = [g.code for g in GOALS if goal_available(g.code, request)]
    st.session_state["goals"] = [g for g in st.session_state["goals"] if g in available]
    if suggestions:
        st.markdown("**Gợi ý từ tình hình của bạn** (bạn quyết định có chọn hay không):\n" + "\n".join(
            f"- 💡 *{GOAL_NAME[g]}* — {why}" for g, why in suggestions.items()))
        st.button("Chọn theo gợi ý", key="use_suggestions",
                  on_click=lambda: st.session_state.update(goals=list(suggestions)))
    else:
        st.caption("Chưa có gợi ý: chọn CLB của bạn hoặc nêu hồ sơ mong muốn ở tab ① để hệ gợi ý mục tiêu.")
    st.multiselect("Mục tiêu bạn theo đuổi", available, key="goals", placeholder="Chọn mục tiêu…",
                   format_func=lambda g: GOAL_NAME[g] + (" 💡" if g in suggestions else ""))
    if "M5" not in available:
        st.caption("Mục tiêu «Đúng hồ sơ» xuất hiện khi bạn nêu vị trí chi tiết, chân thuận hoặc chiều cao ở tab ①.")

    goals = st.session_state["goals"]
    if not goals:
        st.info("Hãy chọn ít nhất một mục tiêu: hệ sẽ dựng cây ĐÍCH → mục tiêu → tiêu chí từ lựa chọn của bạn.")
    else:
        st.subheader("Tiêu chí của từng mục tiêu")
        cols = st.columns(len(goals))
        for col, g in zip(cols, [g for g in GOAL_CODES if g in goals]):
            with col:
                st.markdown(f"**{GOAL_NAME[g]}**")
                for c in CRITERIA:
                    if c.goal == g and c.available(request):
                        st.session_state.setdefault(f"crit_on_{c.code}", True)
                        st.checkbox(c.name, key=f"crit_on_{c.code}", help=c.source)
        excluded = {k.removeprefix("crit_on_") for k, v in st.session_state.items() if k.startswith("crit_on_") and not v}
        try:
            hierarchy = build_hierarchy(request, goals, current_judgements(), excluded)
        except ValueError as e:
            st.error(str(e))

    if hierarchy is not None:
        st.subheader("So sánh cặp (thang Saaty 1–9)")
        st.caption("3 = bên trái quan trọng hơn vừa phải, 5 = hơn nhiều, 1/3 = bên phải quan trọng hơn. "
                   "Mọi cặp bắt đầu ở 1 (ngang nhau): trọng số hoàn toàn do bạn quyết định.")
        st.button("Đặt lại ngang nhau", key="reset_judgements", on_click=reset_judgements)
        if len(hierarchy.goals.codes) > 1:
            st.markdown("**Tầng 1 — các mục tiêu**")
            pair_sliders(hierarchy.goals.codes, hierarchy.goals.names)
        level_status("Ma trận các mục tiêu", hierarchy.goals)
        for g, level in zip(hierarchy.goals.codes, hierarchy.locals):
            if len(level.codes) > 1:
                st.markdown(f"**Tầng 2 — tiêu chí của «{GOAL_NAME[g]}»**")
                pair_sliders(level.codes, level.names)
            level_status(f"Ma trận tiêu chí của «{GOAL_NAME[g]}»", level)

        st.subheader("Cây quyết định và trọng số")
        w = hierarchy.weights
        labels = ["ĐÍCH"] + [GOAL_NAME[g] for g in hierarchy.goals.codes] + [c.name for c in hierarchy.criteria]
        ids = ["root"] + list(hierarchy.goals.codes) + [c.code for c in hierarchy.criteria]
        parents = [""] + ["root"] * len(hierarchy.goals.codes) + [c.goal for c in hierarchy.criteria]
        values = [1.0] + list(hierarchy.goals.weights) + list(w)
        fig = go.Figure(go.Sunburst(ids=ids, labels=labels, parents=parents, values=values, branchvalues="total",
                                    texttemplate="%{label}<br>%{value:.3f}"))
        fig.update_layout(margin=dict(t=10, b=10, l=10, r=10), height=420)
        st.plotly_chart(fig, width="stretch")
        gw = hierarchy.goal_weights
        st.dataframe(pd.DataFrame({
            "Mục tiêu": [GOAL_NAME[c.goal] for c in hierarchy.criteria],
            "Trọng số mục tiêu": [round(gw[c.goal], 3) for c in hierarchy.criteria],
            "Tiêu chí": [c.name for c in hierarchy.criteria],
            "Trọng số trong mục tiêu": [round(hierarchy.local_weights(c.goal)[c.code], 3) for c in hierarchy.criteria],
            "Trọng số toàn cục": np.round(w, 3),
        }), hide_index=True, width="stretch")

if hierarchy is not None and enough:
    ranked = rank_candidates(candidates, hierarchy, request)
summary.markdown(f"**Đang tìm:** {describe(request, hierarchy)}")
inconsistent_msg = "Có ma trận so sánh cặp chưa nhất quán (xem tab ②) — kết quả chỉ để tham khảo."


def needs_ranking() -> bool:
    if hierarchy is None:
        st.info("Hãy chọn ít nhất một mục tiêu ở tab ② để xếp hạng.")
        return True
    if not enough:
        st.warning(hint)
        return True
    return False


with tab_rank:
    st.subheader("Xếp hạng TOPSIS theo mục tiêu của bạn")
    if not needs_ranking():
        if not hierarchy.consistent:
            st.error(inconsistent_msg)
        top = ranked.head(TOP_N)
        st.dataframe(pd.DataFrame({
            "Hạng": top["rank"].astype(int), "Cầu thủ": top["name"], "CLB": top["current_club_name"],
            "Vị trí chi tiết": top["sub_position"], "Tuổi": top["age"].astype(int),
            "Giá (tr €)": (top["market_value_in_eur"] / 1e6).round(1), "C*": top["topsis"].round(3),
            "Hạng SAW": top["saw_rank"].astype(int), "Không bị trội (✓)": np.where(top["non_dominated"], "✓", ""),
            "Mục tiêu đóng góp nhiều nhất": top["top_goal"],
        }), hide_index=True, width="stretch")
        n_nd = int(ranked["non_dominated"].sum())
        st.caption(f"Kiểm tra trội (Pareto, trên các tiêu chí bạn chọn): {n_nd}/{len(ranked)} ứng viên không bị "
                   "trội (✓). Chỉ để tham khảo, không loại ứng viên.")
        rho, overlap = topsis_saw_agreement(ranked)
        c1, c2 = st.columns(2)
        c1.metric("Spearman TOPSIS–SAW", fmt_rho(rho))
        c2.metric("Trùng nhau trong top-10", f"{overlap}/{min(10, len(ranked))}")

        gw = hierarchy.goal_weights
        for k, (_, row) in enumerate(top.iterrows(), start=1):
            with st.expander(f"Vì sao #{k} — {row['name']}"):
                e = explain(row, hierarchy.criteria, gw, sit.squad)
                st.markdown("**Điểm đến từ:** " + ", ".join(f"{g} {share:.0%}" for g, share in e.contributions))
                st.markdown("**Điểm mạnh:** " + (", ".join(e.strengths) or "không nổi bật"))
                st.markdown("**Điểm yếu:** " + (", ".join(e.weaknesses) or "không đáng kể"))
                for line in e.squad + e.notes:
                    st.markdown(f"- {line}")

        st.subheader("So sánh cầu thủ theo mục tiêu")
        ids = list(ranked.index)
        # Streamlit drops `compare` whenever this block is not rendered, so absence means reseed. Otherwise keep the
        # user's picks that are still candidates: a weight tweak only reorders ids.
        previous = st.session_state.get("compare")
        if previous is None:
            st.session_state["compare"] = ids[:COMPARE_DEFAULT]
        else:
            kept = [pid for pid in previous if pid in set(ids)]
            if len(kept) < len(previous) and len(kept) < 2:
                kept = ids[:COMPARE_DEFAULT]
            st.session_state["compare"] = kept
        chosen = st.multiselect("Chọn 2–4 cầu thủ để so sánh", ids, format_func=lambda pid: player_label(ranked, pid),
                                max_selections=COMPARE_MAX, key="compare", placeholder="Chọn cầu thủ…")
        if len(chosen) < 2:
            st.info("Chọn 2–4 cầu thủ để so sánh.")
        else:
            theta = [GOAL_NAME[g] for g in hierarchy.goals.codes]
            fig = go.Figure()
            # Radar with fewer than three axes collapses into a line, so two goals are shown as grouped bars.
            for pid in chosen:
                r = [float(ranked.loc[pid, f"s_{g}"]) for g in hierarchy.goals.codes]
                name = ranked.loc[pid, "name"]
                if len(theta) >= 3:
                    fig.add_trace(go.Scatterpolar(r=r + r[:1], theta=theta + theta[:1], fill="toself", name=name))
                else:
                    fig.add_trace(go.Bar(x=theta, y=r, name=name))
            if len(theta) >= 3:
                fig.update_layout(polar=dict(radialaxis=dict(range=[0, 1])))
            else:
                fig.update_layout(barmode="group", yaxis=dict(range=[0, 1], title="Điểm theo mục tiêu"))
            fig.update_layout(margin=dict(t=30, b=30))
            st.plotly_chart(fig, width="stretch")

        full = pd.DataFrame({
            "Hạng": ranked["rank"].astype(int), "Cầu thủ": ranked["name"], "CLB": ranked["current_club_name"],
            "Tuổi": ranked["age"], "Giá (€)": ranked["market_value_in_eur"], "C*": ranked["topsis"],
            "Hạng SAW": ranked["saw_rank"].astype(int), "Không bị trội": ranked["non_dominated"],
            **{f"Điểm {GOAL_NAME[g]}": ranked[f"s_{g}"] for g in hierarchy.goals.codes},
        })
        st.download_button("Tải kết quả CSV", full.to_csv(index=False).encode("utf-8-sig"),
                           file_name="xep_hang_ung_vien.csv", mime="text/csv")

with tab_scen:
    st.subheader("So sánh các kịch bản (what-if)")
    st.caption("Lưu lựa chọn hiện tại, đổi mục tiêu, trọng số hoặc nhu cầu rồi lưu tiếp để đặt các kết quả cạnh nhau.")
    scenarios = st.session_state.setdefault("scenarios", [])
    b1, b2 = st.columns(2)
    if b1.button("Lưu kịch bản hiện tại", key="save_scenario", disabled=ranked is None or len(scenarios) >= SCENARIO_MAX):
        scenarios.append({
            "name": f"Kịch bản {chr(ord('A') + len(scenarios))}",
            "summary": describe(request, hierarchy),
            "goal_weights": hierarchy.goal_weights,
            "top": list(ranked["name"].head(SCENARIO_TOP)),
            "ids": list(ranked.index[:SCENARIO_TOP]),
        })
    if b2.button("Xoá các kịch bản", key="clear_scenarios"):
        scenarios.clear()
    if not scenarios:
        st.info("Chưa có kịch bản nào được lưu.")
    else:
        top_table = pd.DataFrame({"Hạng": range(1, SCENARIO_TOP + 1)})
        for sc in scenarios:
            top_table[sc["name"]] = sc["top"] + [""] * (SCENARIO_TOP - len(sc["top"]))
        st.dataframe(top_table, hide_index=True, width="stretch")
        st.dataframe(pd.DataFrame(
            {sc["name"]: [round(sc["goal_weights"][g], 3) if g in sc["goal_weights"] else "—" for g in GOAL_CODES]
             for sc in scenarios}, index=[GOAL_NAME[g] for g in GOAL_CODES]).rename_axis("Trọng số mục tiêu"),
            width="stretch")
        for sc in scenarios:
            st.markdown(f"- **{sc['name']}:** {sc['summary']}")
        if len(scenarios) >= 2:
            a, b = scenarios[-2], scenarios[-1]
            common = len(set(a["ids"]) & set(b["ids"]))
            st.caption(f"{a['name']} và {b['name']} có {common}/{SCENARIO_TOP} cầu thủ chung trong top-{SCENARIO_TOP}.")

with tab_sens:
    st.subheader("Độ nhạy theo trọng số mục tiêu")
    if not needs_ranking():
        if len(hierarchy.goals.codes) < 2:
            st.info("Cần chọn ít nhất hai mục tiêu để phân tích độ nhạy.")
        else:
            codes = hierarchy.goals.codes
            if st.session_state.get("sens_goal") not in codes:
                st.session_state["sens_goal"] = codes[0]
            goal = st.selectbox("Mục tiêu cần thay đổi trọng số", codes, format_func=GOAL_NAME.get, key="sens_goal")
            sens = goal_sensitivity(ranked, hierarchy, goal)
            line = go.Figure()
            for name in sens.table.columns:
                line.add_trace(go.Scatter(x=sens.table.index, y=sens.table[name], mode="lines+markers", name=name))
            # Label at the bottom: rank 1 sits on the top edge, where the label would cover the leader's line.
            line.add_vline(x=hierarchy.goal_weights[goal], line_dash="dash", annotation_text="Trọng số hiện tại",
                           annotation_position="bottom right")
            cap = min(SENSITIVITY_RANK_CAP, len(ranked))
            line.update_layout(
                title=f"Thứ hạng top-{SENSITIVITY_TOP} khi trọng số «{GOAL_NAME[goal]}» thay đổi",
                xaxis_title=f"Trọng số «{GOAL_NAME[goal]}» (các mục tiêu khác co giãn theo tỷ lệ)",
                # Reversed fixed range: rank 1 on top, and a player who drops below the cap leaves through the bottom.
                yaxis=dict(range=[cap + 0.5, 0.5], title=f"Hạng TOPSIS (≤ {cap})", nticks=8, tickformat="d"),
                margin=dict(t=50, b=10),
            )
            st.plotly_chart(line, width="stretch")
            a, b = sens.stable
            st.info(f"Top-1 ({sens.table.columns[0]}) giữ vị trí số 1 khi trọng số «{GOAL_NAME[goal]}» nằm trong "
                    f"[{a:.2f}; {b:.2f}].")

with tab_data:
    st.subheader("Mục tiêu và tiêu chí")
    st.dataframe(pd.DataFrame({
        "Mục tiêu": [GOAL_NAME[c.goal] for c in CRITERIA], "Mã": [c.code for c in CRITERIA],
        "Tiêu chí": [c.name for c in CRITERIA], "Cách chấm": [KIND_LABEL[c.kind] for c in CRITERIA],
        "Cách tính": [c.source for c in CRITERIA],
        "Vị trí áp dụng": [", ".join(POSITIONS[p] for p in c.positions) for c in CRITERIA],
    }), hide_index=True, width="stretch")
    st.subheader("Luật gợi ý mục tiêu")
    st.dataframe(pd.DataFrame({"Luật": [r.code for r in SUGGESTION_RULES],
                               "Điều kiện": [r.condition for r in SUGGESTION_RULES],
                               "Gợi ý": [GOAL_NAME[r.goal] for r in SUGGESTION_RULES]}), hide_index=True, width="stretch")
    st.subheader("Ràng buộc")
    st.dataframe(pd.DataFrame({"Ràng buộc": [c.label for c in CONSTRAINTS],
                               "Loại": ["Hệ thống (luôn bật)" if c.system else "Người dùng (tuỳ chọn)"
                                        for c in CONSTRAINTS],
                               "Điều kiện giữ lại": [c.condition for c in CONSTRAINTS]}), hide_index=True, width="stretch")
    st.subheader("Luật nhận xét")
    st.dataframe(pd.DataFrame({"Điều kiện": [r.condition for r in INSIGHT_RULES],
                               "Nhận xét": [r.message for r in INSIGHT_RULES]}), hide_index=True, width="stretch")
    st.subheader("Danh mục dữ liệu")
    st.dataframe(data_catalog(players), hide_index=True, width="stretch")
    st.subheader("Số cầu thủ theo giải × vị trí")
    st.dataframe(pd.crosstab(players["league"], players["position"].map(POSITIONS)), width="stretch")
