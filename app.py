import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dss.data import data_catalog, load_players
from dss.knowledge import (
    CRITERIA,
    CRITERION_CODES,
    DEFAULT_PAIRWISE,
    LEAGUES,
    POSITIONS,
    SAATY_SCALE,
    Request,
    apply_filters,
    explain,
    relax_hint,
)
from dss.models import CR_THRESHOLD, ahp
from dss.pipeline import (
    MIN_CANDIDATES,
    SENSITIVITY_RANK_CAP,
    SENSITIVITY_TOP,
    TOP_N,
    rank_candidates,
    sensitivity,
    topsis_saw_agreement,
)

st.set_page_config(page_title="Hệ trợ giúp quyết định chuyển nhượng", layout="wide")

N = len(CRITERIA)
PAIRS = [(i, j) for i in range(N) for j in range(i + 1, N)]
CRITERION_NAME = {c.code: c.name for c in CRITERIA}
TAB_LABELS = ["1 · Lọc ứng viên", "2 · Trọng số AHP", "3 · Xếp hạng", "4 · So sánh", "5 · Độ nhạy", "6 · Dữ liệu"]
COMPARE_MAX = 4
COMPARE_DEFAULT = 3


@st.cache_data
def get_players() -> pd.DataFrame:
    return load_players()


def saaty_label(value: float) -> str:
    if value < 1:
        return f"1/{round(1 / value)}"
    return str(int(value))


def nearest_saaty(value: float) -> float:
    return min(SAATY_SCALE, key=lambda s: abs(s - value))


def seed_ahp(position: str) -> None:
    # Copy through nearest_saaty: DEFAULT_PAIRWISE is shared module state and must stay untouched.
    matrix = DEFAULT_PAIRWISE[position]
    for i, j in PAIRS:
        st.session_state[f"ahp_{i}_{j}"] = nearest_saaty(float(matrix[i, j]))


def on_position_change() -> None:
    seed_ahp(st.session_state["position"])
    # Sub-position options depend on the position; a stale selection would be invalid.
    st.session_state["sub_positions"] = []


def pairwise_matrix() -> np.ndarray:
    m = np.ones((N, N))
    for i, j in PAIRS:
        v = float(st.session_state[f"ahp_{i}_{j}"])
        m[i, j], m[j, i] = v, 1 / v
    return m


def player_label(players: pd.DataFrame, pid: int) -> str:
    row = players.loc[pid]
    return f"{row['name']} ({row['current_club_name']})"


def fmt_rho(rho: float) -> str:
    return "—" if np.isnan(rho) else f"{rho:.2f}"


players = get_players()

st.title("Hệ trợ giúp quyết định chuyển nhượng cầu thủ")

if "ahp_0_1" not in st.session_state:
    seed_ahp("Attack")

with st.sidebar:
    st.header("Nhu cầu chuyển nhượng")
    position = st.selectbox(
        "Vị trí", list(POSITIONS), format_func=POSITIONS.get, key="position", on_change=on_position_change
    )
    sub_options = sorted(players.loc[players["position"] == position, "sub_position"].dropna().unique())
    sub_positions = st.multiselect("Vị trí chi tiết (để trống = tất cả)", sub_options, key="sub_positions", placeholder="Tất cả")
    budget = st.number_input("Ngân sách tối đa (triệu €)", min_value=0.0, step=1.0, value=50.0, key="budget")
    age_min, age_max = st.slider("Độ tuổi", 16, 40, (18, 32), key="age_range")
    ideal_age = st.number_input("Tuổi lý tưởng", min_value=16.0, max_value=40.0, step=1.0, value=25.0, key="ideal_age")
    min_minutes = st.number_input("Số phút tối thiểu", min_value=0, step=90, value=900, key="min_minutes")
    leagues = st.multiselect("Giải đấu", list(LEAGUES), default=list(LEAGUES), key="leagues", placeholder="Chọn giải đấu…")
    clubs = ["—"] + sorted(players["current_club_name"].dropna().unique())
    own_club = st.selectbox("CLB của bạn (loại khỏi danh sách)", clubs, key="own_club")

request = Request(
    position=position,
    sub_positions=tuple(sub_positions),
    max_budget_m=float(budget),
    age_min=float(age_min),
    age_max=float(age_max),
    ideal_age=float(ideal_age),
    min_minutes=int(min_minutes),
    leagues=tuple(leagues),
    own_club=None if own_club == "—" else own_club,
)
candidates, funnel = apply_filters(players, request)
enough = len(candidates) >= MIN_CANDIDATES
hint = None if enough else relax_hint(players, request)

result = ahp(pairwise_matrix())
inconsistent = not result.consistent
inconsistent_msg = (
    f"Ma trận so sánh chưa nhất quán (CR = {result.cr:.3f} ≥ {CR_THRESHOLD:.2f}) — nên điều chỉnh. "
    "Kết quả dưới đây chỉ để tham khảo."
)

ranked = rank_candidates(candidates, result.weights, request.ideal_age) if enough else None

tab_filter, tab_ahp, tab_rank, tab_compare, tab_sens, tab_data = st.tabs(TAB_LABELS)

with tab_filter:
    st.subheader("Phễu lọc theo từng luật")
    st.dataframe(funnel, hide_index=True, width="stretch")
    if not enough:
        st.warning(hint)
    else:
        st.subheader(f"Ứng viên còn lại ({len(candidates)})")
        # Dominance is computed on R alone, so it belongs to the analysis phase even though `ranked` also
        # carries the AHP-weighted scores.
        non_dominated = ranked.loc[candidates.index, "non_dominated"]
        n_nd = int(non_dominated.sum())
        st.caption(
            f"Kiểm tra trội (Pareto, trên ma trận chuẩn hoá): **{n_nd}/{len(candidates)} ứng viên không bị trội** "
            "(✓). Chỉ để tham khảo, không loại ứng viên."
        )
        raw = pd.DataFrame({
            "Cầu thủ": candidates["name"],
            "Không bị trội (✓)": np.where(non_dominated, "✓", ""),
            "CLB": candidates["current_club_name"],
            "Giải": candidates["league"],
            "Vị trí chi tiết": candidates["sub_position"],
            "Tuổi": candidates["age"],
            "Giá (tr €)": (candidates["market_value_in_eur"] / 1e6).round(1),
            "Số phút": candidates["minutes"],
            "Bàn/90": candidates["goals_per90"],
            "Kiến tạo/90": candidates["assists_per90"],
            "Hợp đồng còn (năm)": candidates["contract_years_left"],
            "Số trận ĐTQG": candidates["international_caps"],
        })
        st.dataframe(raw, hide_index=True, width="stretch")

with tab_ahp:
    st.subheader("So sánh cặp các tiêu chí (thang Saaty 1–9)")
    st.caption("Chọn mức độ quan trọng của tiêu chí bên trái so với tiêu chí bên phải; 1/k nghĩa là kém quan trọng hơn k lần.")
    st.button("Khôi phục mặc định", key="ahp_reset", on_click=lambda: seed_ahp(st.session_state["position"]))
    if inconsistent:
        st.error(inconsistent_msg)
    cols = st.columns(3)
    for n, (i, j) in enumerate(PAIRS):
        with cols[n % 3]:
            st.select_slider(
                f"C{i + 1} so với C{j + 1}",
                options=SAATY_SCALE,
                format_func=saaty_label,
                key=f"ahp_{i}_{j}",
                help=f"{CRITERIA[i].name} so với {CRITERIA[j].name}",
            )
    fig = go.Figure(go.Bar(
        x=[f"{c.code} {c.name}" for c in CRITERIA],
        y=result.weights,
        text=[f"{w:.3f}" for w in result.weights],
        textposition="outside",
    ))
    fig.update_layout(title="Trọng số các tiêu chí", yaxis_title="Trọng số", margin=dict(t=50, b=10))
    st.plotly_chart(fig, width="stretch")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("λmax", f"{result.lambda_max:.3f}")
    m2.metric("CI", f"{result.ci:.3f}")
    m3.metric("CR", f"{result.cr:.3f}")
    m4.metric("Trạng thái", "✗ Chưa nhất quán" if inconsistent else "✓ Nhất quán")

with tab_rank:
    st.subheader("Xếp hạng TOPSIS")
    if inconsistent:
        st.error(inconsistent_msg)
    if not enough:
        st.warning(hint)
    else:
        top = ranked.head(TOP_N)
        table = pd.DataFrame({
            "Hạng": top["rank"].astype(int),
            "Cầu thủ": top["name"],
            "CLB": top["current_club_name"],
            "Giải": top["league"],
            "Tuổi": top["age"].astype(int),
            "Giá (tr €)": (top["market_value_in_eur"] / 1e6).round(1),
            "C*": top["topsis"].round(3),
            "Hạng SAW": top["saw_rank"].astype(int),
            "Không bị trội (✓)": np.where(top["non_dominated"], "✓", ""),
        })
        st.dataframe(table, hide_index=True, width="stretch")

        rho, overlap = topsis_saw_agreement(ranked)
        c1, c2 = st.columns(2)
        c1.metric("Spearman TOPSIS–SAW", fmt_rho(rho))
        c2.metric("Trùng nhau trong top-10", f"{overlap}/{min(10, len(ranked))}")

        for k, (_, row) in enumerate(top.iterrows(), start=1):
            with st.expander(f"Vì sao #{k} — {row['name']}"):
                e = explain(row)
                st.markdown("**Điểm mạnh:** " + (", ".join(e.strengths) or "không nổi bật"))
                st.markdown("**Điểm yếu:** " + (", ".join(e.weaknesses) or "không đáng kể"))
                for note in e.notes:
                    st.markdown(f"- {note}")

        full = pd.DataFrame({
            "Hạng": ranked["rank"].astype(int),
            "Cầu thủ": ranked["name"],
            "CLB": ranked["current_club_name"],
            "Giải": ranked["league"],
            "Tuổi": ranked["age"],
            "Giá (€)": ranked["market_value_in_eur"],
            "C*": ranked["topsis"],
            "Hạng SAW": ranked["saw_rank"].astype(int),
            "Không bị trội": ranked["non_dominated"],
        })
        st.download_button(
            "Tải kết quả CSV",
            full.to_csv(index=False).encode("utf-8-sig"),
            file_name="xep_hang_ung_vien.csv",
            mime="text/csv",
        )

with tab_compare:
    if not enough:
        st.warning(hint)
    else:
        ids = list(ranked.index)
        # Streamlit drops `compare` whenever this tab is not rendered (too few candidates), so absence means
        # reseed. Otherwise keep the user's picks that are still candidates: a weight tweak only reorders ids.
        previous = st.session_state.get("compare")
        if previous is None:
            st.session_state["compare"] = ids[:COMPARE_DEFAULT]
        else:
            kept = [pid for pid in previous if pid in set(ids)]
            if len(kept) < len(previous) and len(kept) < 2:
                kept = ids[:COMPARE_DEFAULT]
            st.session_state["compare"] = kept
        chosen = st.multiselect(
            "Chọn 2–4 cầu thủ để so sánh",
            ids,
            format_func=lambda pid: player_label(ranked, pid),
            max_selections=COMPARE_MAX,
            key="compare",
            placeholder="Chọn cầu thủ…",
        )
        if len(chosen) < 2:
            st.info("Chọn 2–4 cầu thủ để so sánh.")
        else:
            theta = [f"{c.code} {c.name}" for c in CRITERIA]
            radar = go.Figure()
            for pid in chosen:
                r = [float(ranked.loc[pid, f"r_{code}"]) for code in CRITERION_CODES]
                radar.add_trace(go.Scatterpolar(
                    r=r + r[:1], theta=theta + theta[:1], fill="toself", name=ranked.loc[pid, "name"]
                ))
            radar.update_layout(polar=dict(radialaxis=dict(range=[0, 1])), margin=dict(t=30, b=30))
            st.plotly_chart(radar, width="stretch")
            detail = ranked.loc[chosen, ["name", "current_club_name"] + [c.column for c in CRITERIA]]
            st.dataframe(
                detail.rename(columns={"name": "Cầu thủ", "current_club_name": "CLB",
                                       **{c.column: f"{c.code} {c.name}" for c in CRITERIA}}),
                hide_index=True,
                width="stretch",
            )

with tab_sens:
    if not enough:
        st.warning(hint)
    else:
        code = st.selectbox(
            "Tiêu chí cần thay đổi trọng số",
            CRITERION_CODES,
            format_func=lambda c: f"{c} {CRITERION_NAME[c]}",
            key="sens_criterion",
        )
        sens = sensitivity(ranked, result.weights, code)
        line = go.Figure()
        for name in sens.table.columns:
            line.add_trace(go.Scatter(x=sens.table.index, y=sens.table[name], mode="lines+markers", name=name))
        # Label at the bottom: rank 1 sits on the top edge, where the label would cover the leader's line.
        line.add_vline(x=float(result.weights[CRITERION_CODES.index(code)]), line_dash="dash",
                       annotation_text="Trọng số hiện tại", annotation_position="bottom right")
        cap = min(SENSITIVITY_RANK_CAP, len(ranked))
        line.update_layout(
            title=f"Thứ hạng top-{SENSITIVITY_TOP} theo trọng số {code}",
            xaxis_title=f"Trọng số {code}",
            # Reversed fixed range: rank 1 on top, and a player who drops below the cap leaves through the bottom.
            yaxis=dict(range=[cap + 0.5, 0.5], title=f"Hạng TOPSIS (≤ {cap})", nticks=8, tickformat="d"),
            margin=dict(t=50, b=10),
        )
        st.plotly_chart(line, width="stretch")
        a, b = sens.stable
        st.info(f"Top-1 ({sens.table.columns[0]}) giữ vị trí số 1 khi trọng số {code} nằm trong [{a:.2f}; {b:.2f}].")

with tab_data:
    st.subheader("Danh mục dữ liệu")
    st.dataframe(data_catalog(players), hide_index=True, width="stretch")
    st.subheader("Số cầu thủ theo giải × vị trí")
    counts = pd.crosstab(players["league"], players["position"].map(POSITIONS))
    st.dataframe(counts, width="stretch")
