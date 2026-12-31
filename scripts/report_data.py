"""Số liệu, bảng và biểu đồ cho báo cáo/slide, tính từ chính mã trong dss/ để khớp với bản demo."""
import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dss.data import load_players  # noqa: E402
from dss.hierarchy import Hierarchy, Level, build_hierarchy  # noqa: E402
from dss.knowledge import (CONSTRAINTS, CRITERIA, GOAL_NAME, GOALS, INSIGHT_RULES, MIN_MINUTES,  # noqa: E402
                           POSITIONS, SUGGESTION_RULES, Request, Situation, apply_constraints, explain, situation,
                           suggest_goals)
from dss.models import normalize, rank_desc, saw, topsis  # noqa: E402
from dss.pipeline import SENSITIVITY_RANK_CAP as SENS_RANK_CAP  # noqa: E402
from dss.pipeline import goal_sensitivity, rank_candidates, topsis_saw_agreement  # noqa: E402
from dss.presets import PRESETS, Preset  # noqa: E402

DEC = 4
SCENARIOS = PRESETS
KIND_VI = {"benefit": "Lợi ích (càng lớn càng tốt)", "cost": "Chi phí (càng nhỏ càng tốt)",
           "target": "Gần giá trị mong muốn (Gauss)", "budget": "Hàm giá trị theo ngân sách",
           "match": "Khớp yêu cầu (0 hoặc 1)"}
# Mục tiêu phân tích độ nhạy trùng mục tiêu tab ⑤ chọn sẵn, để hình trong báo cáo khớp ảnh chụp ứng dụng.
SENSITIVITY_GOAL = {"s1": "M1", "s2": "M4"}
WORKED_SCENARIO = "s2"

# Ví dụ bài giảng tr.107 (trùng tests/test_models.py): tiêu chí M, S, G, W và 3 phương án.
LECTURE_CRITERIA = np.array([[1, 7, 1, 7], [1/7, 1, 1/3, 2], [1, 3, 1, 5], [1/7, 1/2, 1/5, 1]])
LECTURE_ALTERNATIVES = [
    np.array([[1, 1/3, 2], [3, 1, 5], [1/2, 1/5, 1]]),
    np.array([[1, 3, 1/5], [1/3, 1, 1/7], [5, 7, 1]]),
    np.array([[1, 1/5, 2], [5, 1, 7], [1/2, 1/7, 1]]),
    np.array([[1, 1/3, 1/5], [3, 1, 1/3], [5, 3, 1]]),
]

PALETTE = {"blue": "#2b6cb0", "orange": "#dd6b20", "green": "#2f855a", "red": "#c53030",
           "gray": "#718096", "light": "#e2e8f0", "ink": "#1a202c", "purple": "#6b46c1", "teal": "#2c7a7b"}
POS_COLORS = {"Attack": PALETTE["red"], "Midfield": PALETTE["green"], "Defender": PALETTE["blue"]}
GOAL_COLORS = {"M1": PALETTE["red"], "M2": PALETTE["green"], "M3": PALETTE["orange"], "M4": PALETTE["purple"],
               "M5": PALETTE["teal"]}


def _md(df: pd.DataFrame) -> str:
    return df.round(DEC).to_markdown(index=False)


def saaty_text(v: float) -> str:
    return f"1/{round(1 / v)}" if v < 1 - 1e-9 else str(int(round(v)))


@dataclass(frozen=True)
class Run:
    preset: Preset
    situation: Situation
    funnel: pd.DataFrame
    hierarchy: Hierarchy
    ranked: pd.DataFrame

    @property
    def request(self) -> Request:
        return self.preset.request


def run_scenario(players: pd.DataFrame, key: str) -> Run:
    preset = SCENARIOS[key]
    candidates, funnel = apply_constraints(players, preset.request)
    h = build_hierarchy(preset.request, preset.goals, preset.judgements, preset.excluded)
    return Run(preset, situation(players, preset.request), funnel, h,
               rank_candidates(candidates, h, preset.request))


def _knowledge_tables() -> dict:
    goals = pd.DataFrame({"Mã": [g.code for g in GOALS], "Mục tiêu": [g.name for g in GOALS],
                          "Ý nghĩa": [g.description for g in GOALS]})
    criteria = pd.DataFrame({
        "Mã": [c.code for c in CRITERIA], "Tiêu chí": [c.name for c in CRITERIA],
        "Mục tiêu": [c.goal for c in CRITERIA], "Cách tính": [c.source for c in CRITERIA],
        "Cách chấm": [KIND_VI[c.kind].split(" (")[0] for c in CRITERIA],
        "Vị trí": ["Mọi vị trí" if len(c.positions) == len(POSITIONS) else ", ".join(POSITIONS[p] for p in c.positions)
                   for c in CRITERIA],
    })
    constraints = pd.DataFrame({"Ràng buộc": [c.label for c in CONSTRAINTS],
                                "Loại": ["Hệ thống" if c.system else "Người dùng" for c in CONSTRAINTS],
                                "Điều kiện giữ lại": [c.condition for c in CONSTRAINTS]})
    suggestions = pd.DataFrame({"Luật": [r.code for r in SUGGESTION_RULES],
                                "Điều kiện": [r.condition for r in SUGGESTION_RULES],
                                "Gợi ý": [GOAL_NAME[r.goal] for r in SUGGESTION_RULES]})
    insights = pd.DataFrame({"Điều kiện": [r.condition for r in INSIGHT_RULES],
                             "Nhận xét": [r.message for r in INSIGHT_RULES]})
    return {"goals_table": _md(goals), "criteria_table": _md(criteria), "constraints_table": _md(constraints),
            "suggestions_table": _md(suggestions), "insights_table": _md(insights),
            "n_goals": len(GOALS), "n_criteria": len(CRITERIA), "n_constraints": len(CONSTRAINTS),
            "n_system": sum(c.system for c in CONSTRAINTS), "n_suggestions": len(SUGGESTION_RULES),
            "n_insights": len(INSIGHT_RULES)}


def _matrix_table(level: Level) -> str:
    df = pd.DataFrame([[saaty_text(v) for v in row] for row in level.matrix], columns=list(level.names))
    df.insert(0, "", list(level.names))
    df["Trọng số"] = [f"{w:.{DEC}f}" for w in level.weights]
    return df.to_markdown(index=False, disable_numparse=True)


def _hierarchy_context(h: Hierarchy) -> dict:
    gw = h.goal_weights
    weights = pd.DataFrame({
        "Mục tiêu": [GOAL_NAME[c.goal] for c in h.criteria],
        "W (mục tiêu)": [gw[c.goal] for c in h.criteria],
        "Tiêu chí": [f"{c.code} {c.name}" for c in h.criteria],
        "w (trong mục tiêu)": [h.local_weights(c.goal)[c.code] for c in h.criteria],
        "w toàn cục": h.weights,
    })
    levels = [{"title": "Các mục tiêu", "table": _matrix_table(h.goals), "n": len(h.goals.codes),
               "cr": float(h.goals.result.cr), "lambda_max": float(h.goals.result.lambda_max)}]
    for g, lv in zip(h.goals.codes, h.locals):
        levels.append({"title": f"Tiêu chí của «{GOAL_NAME[g]}»", "table": _matrix_table(lv), "n": len(lv.codes),
                       "cr": float(lv.result.cr), "lambda_max": float(lv.result.lambda_max)})
    return {"goal_weights": {GOAL_NAME[g]: w for g, w in gw.items()}, "weights_table": _md(weights),
            "levels": levels, "codes": [c.code for c in h.criteria], "global": h.weights.tolist(),
            "n_pairs": sum(n * (n - 1) // 2 for n in [lv["n"] for lv in levels]),
            "max_cr": max(lv["cr"] for lv in levels)}


def _judgement_text(preset: Preset) -> list[str]:
    names = {**GOAL_NAME, **{c.code: c.name for c in CRITERIA}}
    return [f"«{names[a]}» so với «{names[b]}»: {saaty_text(v)}" for (a, b), v in preset.judgements.items()]


def _top10_table(ranked: pd.DataFrame) -> str:
    top = ranked.head(10)
    df = pd.DataFrame({
        "Hạng": top["rank"].astype(str), "Cầu thủ": top["name"], "CLB": top["current_club_name"],
        "Tuổi": [f"{a:.1f}" for a in top["age"]],
        "Giá (tr €)": [f"{v / 1e6:g}" for v in top["market_value_in_eur"]],
        "C*": [f"{c:.{DEC}f}" for c in top["topsis"]], "Hạng SAW": top["saw_rank"].astype(str),
        "Đóng góp nhiều nhất": top["top_goal"],
    })
    return df.to_markdown(index=False, disable_numparse=True,
                          colalign=["right", "left", "left", "right", "right", "right", "right", "left"])


def _scenario_context(players: pd.DataFrame, key: str) -> dict:
    run = run_scenario(players, key)
    p, req, sit, h, ranked = run.preset, run.request, run.situation, run.hierarchy, run.ranked
    rho, overlap = topsis_saw_agreement(ranked)
    goal = SENSITIVITY_GOAL[key]
    sens = goal_sensitivity(ranked, h, goal)
    explanations = []
    for _, row in ranked.head(3).iterrows():
        e = explain(row, h.criteria, h.goal_weights, sit.squad)
        explanations.append({
            "name": row["name"], "club": row["current_club_name"], "age": float(row["age"]),
            "price_m": float(row["market_value_in_eur"]) / 1e6, "c": float(row["topsis"]),
            "strengths": e.strengths, "weaknesses": e.weaknesses, "squad": e.squad, "notes": e.notes,
            "contributions": [(g, float(s)) for g, s in e.contributions],
        })
    top10 = ranked.head(10)
    return {
        "title": p.title, "club": req.own_club, "description": p.description,
        "position": POSITIONS[req.position], "budget": req.budget_m, "cap_budget": req.cap_budget,
        "squad": {"n": sit.squad_size, "mean_age": sit.mean_age, "expiring": sit.expiring},
        "median_price_m": sit.median_price_m,
        "suggestions": [(GOAL_NAME[g], why) for g, why in suggest_goals(sit).items()],
        "goals": [GOAL_NAME[g] for g in h.goals.codes], "judgements": _judgement_text(p),
        "hierarchy": _hierarchy_context(h),
        "funnel": _md(run.funnel), "n_candidates": len(ranked), "n_nd": int(ranked["non_dominated"].sum()),
        "top10": _top10_table(ranked),
        "median_age_top10": float(top10["age"].median()),
        "median_price_top10": float(top10["market_value_in_eur"].median()) / 1e6,
        "max_price_top10": float(top10["market_value_in_eur"].max()) / 1e6,
        "median_share_top10": float(top10["minutes_share"].median()),
        "explanations": explanations,
        "spearman": round(rho, DEC), "overlap": overlap,
        "sensitivity": {"goal": GOAL_NAME[goal], "current": h.goal_weights[goal], "top1": ranked["name"].iloc[0],
                        "a": float(sens.stable[0]), "b": float(sens.stable[1])},
    }


def _comparison(players: pd.DataFrame) -> dict:
    r1, r2 = run_scenario(players, "s1").ranked, run_scenario(players, "s2").ranked
    common = set(r1.index[:10]) & set(r2.index[:10])
    # Hai kịch bản xếp hạng cùng nhóm tiền đạo; thứ hạng của top-1 bên này ở bên kia cho thấy mức khác biệt.
    return {"common_top10": len(common),
            "s1_top1_in_s2": int(r2.loc[r1.index[0], "rank"]) if r1.index[0] in r2.index else None,
            "s2_top1_in_s1": int(r1.loc[r2.index[0], "rank"]) if r2.index[0] in r1.index else None}


def _worked_example(players: pd.DataFrame) -> dict:
    run = run_scenario(players, WORKED_SCENARIO)
    h, req = run.hierarchy, run.request
    five = run.ranked.head(5)
    names = list(five["name"])
    crit = h.criteria
    X = np.column_stack([c.raw(five, req).to_numpy(dtype=float) for c in crit])
    # Chuẩn hoá lại chỉ trong 5 người để bảng tính tay khớp từng con số với công thức.
    R = normalize(X, [c.kind for c in crit], [c.target(req) for c in crit])
    w = h.weights
    V = R * w
    best, worst = V.max(axis=0), V.min(axis=0)
    s_best = np.linalg.norm(V - best, axis=1)
    s_worst = np.linalg.norm(V - worst, axis=1)
    C = topsis(R, w)
    assert np.allclose(C, s_worst / (s_best + s_worst))
    codes = [c.code for c in crit]

    def table(M: np.ndarray, first: str = "Cầu thủ", labels=names) -> str:
        df = pd.DataFrame(M, columns=codes)
        df.insert(0, first, labels)
        return _md(df)

    ideal = pd.DataFrame([best, worst], columns=codes)
    ideal.insert(0, "Phương án", ["A* (lý tưởng)", "A⁻ (tệ nhất)"])
    order = np.argsort(-C, kind="stable")
    distances = pd.DataFrame({"Cầu thủ": names, "S*": s_best, "S⁻": s_worst, "C*": C, "Hạng": rank_desc(C)})
    saw_scores = saw(R, w)
    compare = pd.DataFrame({"Cầu thủ": names, "C* ví dụ": C, "Hạng ví dụ": rank_desc(C), "d SAW": saw_scores,
                            "Hạng SAW": rank_desc(saw_scores), "C* toàn bộ": five["topsis"].to_numpy(),
                            "Hạng toàn bộ": five["rank"].to_numpy()})
    j7 = codes.index("C7")
    return {
        "scenario": WORKED_SCENARIO, "names": names, "codes": codes, "weights": [round(float(x), DEC) for x in w],
        "X": table(X), "R": table(R), "V": table(V), "ideal": _md(ideal), "distances": _md(distances),
        "compare": _md(compare), "raw_X": X.tolist(), "raw_R": R.tolist(), "raw_C": C.tolist(),
        "raw_V": V.tolist(), "best": best.tolist(), "worst": worst.tolist(),
        "s_best": s_best.tolist(), "s_worst": s_worst.tolist(), "order": [names[i] for i in order],
        "budget": req.budget_m, "prices_m": (five["market_value_in_eur"] / 1e6).tolist(), "j_budget": j7,
        "x_min": X.min(axis=0).tolist(), "x_max": X.max(axis=0).tolist(),
        "same_order": bool((rank_desc(C) == five["rank"].to_numpy()).all()),
    }


def _lecture_context() -> dict:
    from dss.models import ahp
    res = ahp(LECTURE_CRITERIA)
    scores = np.column_stack([ahp(m).weights for m in LECTURE_ALTERNATIVES]) @ res.weights
    return {
        "criteria_weights": [round(float(x), DEC) for x in res.weights],
        "scores": [round(float(x), DEC) for x in scores],
        "slide_scores": [0.1966, 0.6020, 0.2014],
        "lambda_max": round(res.lambda_max, DEC),
        "cr": round(res.cr, DEC),
    }


def _data_context(players: pd.DataFrame) -> dict:
    by_league = players.groupby("league").size().rename("Số cầu thủ").reset_index().rename(columns={"league": "Giải đấu"})
    return {
        "n_players": len(players),
        "by_league": _md(by_league),
        "missing": {
            "market_value": int(players["market_value_in_eur"].isna().sum()),
            "contract": int(players["contract_years_left"].isna().sum()),
            "value_change": int(players["value_change_1y_pct"].isna().sum()),
            "caps": int(players["international_caps"].isna().sum()),
            "height": int(players["height_in_cm"].isna().sum()),
            "foot": int(players["foot"].isna().sum()),
        },
        "n_min_minutes": int((players["minutes"] >= MIN_MINUTES).sum()),
        "min_minutes": MIN_MINUTES,
        "n_goalkeepers": int((players["position"] == "Goalkeeper").sum()),
        "n_outfield": int(players["position"].isin(POSITIONS).sum()),
        "n_clubs_big5": int(players.loc[players["current_club_domestic_competition_id"].isin(
            ("GB1", "ES1", "L1", "IT1", "FR1")), "current_club_name"].nunique()),
    }


def build_context(players: pd.DataFrame) -> dict:
    return {
        "data": _data_context(players),
        "kb": _knowledge_tables(),
        "ahp_lecture": _lecture_context(),
        "s1": _scenario_context(players, "s1"),
        "s2": _scenario_context(players, "s2"),
        "cmp": _comparison(players),
        "worked": _worked_example(players),
    }


def collect_test_summary() -> dict:
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "--ignore=tests/test_report_data.py"],
                          cwd=ROOT, capture_output=True, text=True)
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    tail = "\n".join(lines[-5:])
    summary = lines[-1] if lines else ""

    def count(word: str) -> int:
        m = re.search(rf"(\d+) {word}", summary)
        return int(m.group(1)) if m else 0

    return {"passed": count("passed"), "failed": count("failed"), "output_tail": tail}


# ---------------------------------------------------------------- figures

def _style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": PALETTE["gray"],
        "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 12,
        "axes.titleweight": "bold", "axes.labelcolor": PALETTE["ink"], "text.color": PALETTE["ink"],
        "figure.dpi": 100, "savefig.dpi": 200, "savefig.bbox": "tight", "savefig.facecolor": "white",
    })


def _save(fig: plt.Figure, path: Path) -> Path:
    fig.savefig(path)
    plt.close(fig)
    return path


def _box(ax, xy, w, h, text, color, fs=10, text_color="white") -> None:
    ax.add_patch(FancyBboxPatch(xy, w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc=color, ec="none"))
    ax.text(xy[0] + w / 2, xy[1] + h / 2, text, ha="center", va="center", fontsize=fs,
            color=text_color, fontweight="bold", linespacing=1.4)


def _arrow(ax, p, q, both=True, color=None) -> None:
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="<|-|>" if both else "-|>", mutation_scale=14,
                                 lw=1.6, color=color or PALETTE["gray"], shrinkA=0, shrinkB=0))


def _fig_architecture(path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 8)
    ax.axis("off")
    _box(ax, (3.0, 6.9), 4, 0.9, "Người ra quyết định\n(giám đốc thể thao của CLB)", PALETTE["ink"], 9.5)
    _box(ax, (2.5, 5.0), 5, 1.2, "Hệ con hội thoại\napp.py (Streamlit): 6 tab", PALETTE["blue"])
    _box(ax, (0.2, 2.2), 2.9, 1.5, "Hệ con quản trị\nmô hình\nmodels.py, hierarchy.py,\npipeline.py",
         PALETTE["orange"], 8.5)
    _box(ax, (3.55, 2.2), 2.9, 1.5, "Hệ con quản trị\ntri thức\nknowledge.py\n(mục tiêu, tiêu chí, luật)",
         PALETTE["green"], 8.5)
    _box(ax, (6.9, 2.2), 2.9, 1.5, "Hệ con quản trị\ndữ liệu\ndata.py\n(nạp, điền thiếu)", PALETTE["purple"], 8.5)
    _box(ax, (2.5, 0.2), 5, 1.0, "Nguồn dữ liệu\nTransfermarkt CSV (players_big5.csv)", PALETTE["gray"], 9.5)
    _arrow(ax, (5, 6.9), (5, 6.2))
    for cx in (1.65, 5.0, 8.35):
        _arrow(ax, (5 + (cx - 5) * 0.4, 5.0), (cx, 3.7))
    _arrow(ax, (6.6, 1.2), (8.35, 2.2), both=False)
    ax.text(5.12, 4.35, "gọi hàm\ntrả kết quả", ha="left", va="center", fontsize=8.5, color=PALETTE["gray"])
    ax.text(9.9, 6.55, "Hệ thống DSS", ha="right", fontsize=9, color=PALETTE["gray"], style="italic")
    ax.add_patch(FancyBboxPatch((0.05, 2.05), 9.9, 4.3, boxstyle="round,pad=0.02,rounding_size=0.2",
                                fc="none", ec=PALETTE["light"], lw=1.5, ls="--"))
    return _save(fig, path)


# Tên tab phải trùng TAB_LABELS trong app.py; tests/test_report_data.py đối chiếu để hình không lệch ứng dụng.
PROCESS_TABS = {1: "① Bài toán CLB", 2: "② Mục tiêu & trọng số", 3: "③ Xếp hạng", 4: "④ Kịch bản",
                5: "⑤ Độ nhạy", 6: "⑥ Dữ liệu & tri thức"}
PROCESS_STEPS = (
    ("Tìm hiểu", "Nêu nhu cầu: CLB, vị trí, ngân sách,\nhồ sơ mong muốn, ràng buộc bắt buộc\n"
                 "Xem đội hiện có và dữ liệu nguồn", (1, 6), PALETTE["blue"]),
    ("Phân tích", "Chọn mục tiêu (có gợi ý từ tri thức)\nHệ dựng cây ĐÍCH → mục tiêu → tiêu chí\n"
                  "So sánh cặp hai tầng (AHP)", (2,), PALETTE["orange"]),
    ("Lựa chọn", "Xếp hạng TOPSIS, đối chiếu SAW\nGiải thích theo mục tiêu của bạn\n"
                 "So sánh kịch bản, kiểm tra độ nhạy", (3, 4, 5), PALETTE["green"]),
)


def _fig_process(path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.4)
    ax.axis("off")
    for i, (title, body, tab_nums, color) in enumerate(PROCESS_STEPS):
        tabs = "\n".join(f"Tab {PROCESS_TABS[n]}" for n in tab_nums)
        x = 0.2 + i * 3.35
        _box(ax, (x, 3.2), 3.0, 0.9, title, color, 13)
        ax.text(x + 1.5, 2.9, body, ha="center", va="top", fontsize=9.5, linespacing=1.4)
        ax.text(x + 1.5, 1.4, tabs, ha="center", va="top", fontsize=9, color=color, fontweight="bold",
                linespacing=1.4)
        if i < len(PROCESS_STEPS) - 1:
            _arrow(ax, (x + 3.05, 3.65), (x + 3.3, 3.65), both=False)
    return _save(fig, path)


def _fig_hierarchy(path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(11, 4.4))
    ax.set_xlim(0, 11)
    ax.set_ylim(0.75, 5.4)
    ax.axis("off")
    _box(ax, (1.75, 4.5), 7.5, 0.75, "ĐÍCH: chọn cầu thủ phù hợp nhất với nhu cầu của CLB", PALETTE["ink"], 11)
    width = 2.0
    for i, g in enumerate(GOALS):
        x = 0.15 + i * 2.17
        _box(ax, (x, 3.05), width, 0.75, f"{g.code} {g.name}", GOAL_COLORS[g.code], 9.5)
        _arrow(ax, (5.5, 4.5), (x + width / 2, 3.8), both=False)
        crit = [c for c in CRITERIA if c.goal == g.code]
        lines = "\n".join(f"{c.code} {textwrap.fill(c.name, 18)}" for c in crit)
        ax.text(x + width / 2, 2.85, lines, ha="center", va="top", fontsize=8.5, linespacing=1.5,
                color=GOAL_COLORS[g.code])
    ax.text(5.5, 0.85, "Người dùng chọn mục tiêu; tiêu chí của mục tiêu được chọn đi vào bảng quyết định. "
                       "C1/C2 tuỳ vị trí, C11–C13 chỉ có khi người dùng nêu hồ sơ.",
            ha="center", fontsize=8.5, color=PALETTE["gray"], style="italic")
    return _save(fig, path)


def _fig_data_overview(players: pd.DataFrame, path: Path) -> Path:
    counts = players[players["position"].isin(POSITIONS)].groupby(["league", "position"]).size().unstack(fill_value=0)
    counts = counts[list(POSITIONS)].loc[counts.sum(axis=1).sort_values().index]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    left = np.zeros(len(counts))
    for pos, label in POSITIONS.items():
        ax.barh(counts.index, counts[pos], left=left, color=POS_COLORS[pos], label=label, height=0.62)
        for y, (l, v) in enumerate(zip(left, counts[pos])):
            ax.text(l + v / 2, y, str(v), ha="center", va="center", color="white", fontsize=9, fontweight="bold")
        left += counts[pos].to_numpy()
    ax.set_xlabel("Số cầu thủ")
    ax.set_title("Số cầu thủ theo giải đấu và vị trí (không gồm thủ môn)")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    return _save(fig, path)


def _fig_weights(runs: dict[str, Run], path: Path) -> Path:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), sharex=True)
    for ax, (key, run) in zip(axes, runs.items()):
        h = run.hierarchy
        labels = [f"{c.code} {c.name}" for c in h.criteria][::-1]
        w = h.weights[::-1]
        colors = [GOAL_COLORS[c.goal] for c in h.criteria][::-1]
        ax.barh(labels, w, color=colors, height=0.6)
        for y, v in enumerate(w):
            ax.text(v + 0.005, y, f"{v:.3f}", va="center", fontsize=8.5)
        ax.set_title(f"Kịch bản {key[-1]}: " + ", ".join(GOAL_NAME[g] for g in h.goals.codes), fontsize=10)
        ax.tick_params(axis="y", labelsize=8.5)
    axes[0].set_xlim(0, max(r.hierarchy.weights.max() for r in runs.values()) * 1.25)
    for ax in axes:
        ax.set_xlabel("Trọng số toàn cục")
    fig.tight_layout()
    return _save(fig, path)


def _fig_topsis(ranked: pd.DataFrame, title: str, path: Path) -> Path:
    top = ranked.head(10)
    labels = [f"{n} ({c})" for n, c in zip(top["name"], top["current_club_name"])]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ys = np.arange(len(top))[::-1]
    ax.barh(ys, top["topsis"], color=PALETTE["blue"], height=0.62)
    ax.set_yticks(ys, labels)
    for y, v in zip(ys, top["topsis"]):
        ax.text(v + 0.005, y, f"{v:.3f}", va="center", fontsize=9)
    ax.set_xlim(0, top["topsis"].max() * 1.12)
    ax.set_xlabel("Điểm TOPSIS (C*)")
    ax.set_title(title)
    return _save(fig, path)


def _fig_compare(runs: dict[str, Run], path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 4.8))
    pool = runs["s2"].ranked
    ax.scatter(pool["age"], pool["market_value_in_eur"] / 1e6, s=10, color=PALETTE["light"], label="Ứng viên khác")
    for (key, run), color, marker in zip(runs.items(), (PALETTE["green"], PALETTE["purple"]), ("o", "s")):
        top = run.ranked.head(10)
        ax.scatter(top["age"], top["market_value_in_eur"] / 1e6, s=46, color=color, marker=marker,
                   label=f"Top-10 kịch bản {key[-1]} ({run.request.own_club})")
    ax.axhline(runs["s1"].request.budget_m, color=PALETTE["gray"], ls="--", lw=1)
    ax.text(ax.get_xlim()[1], runs["s1"].request.budget_m, " ngân sách", va="center", fontsize=8.5,
            color=PALETTE["gray"])
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlabel("Tuổi")
    ax.set_ylabel("Giá trị thị trường (tr €, thang log)")
    ax.set_title("Cùng nhóm tiền đạo, cùng ngân sách: mục tiêu khác cho danh sách khác")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    return _save(fig, path)


def _fig_sensitivity(run: Run, goal: str, path: Path) -> Path:
    res = goal_sensitivity(run.ranked, run.hierarchy, goal)
    colors = [PALETTE[k] for k in ("blue", "orange", "green", "red", "purple")]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for color, col in zip(colors, res.table.columns):
        ax.plot(res.table.index, res.table[col], marker="o", ms=4, lw=1.8, color=color, label=col)
    current = run.hierarchy.goal_weights[goal]
    ax.axvline(current, color=PALETTE["gray"], ls="--", lw=1)
    ax.text(current - 0.005, 0.3, "trọng số hiện tại ", transform=ax.get_xaxis_transform(),
            ha="right", va="center", fontsize=8.5, color=PALETTE["gray"])
    # Khi trọng số đổi mạnh, top-5 có thể tụt tới hạng 200+; cắt ở hạng 20 để vùng quanh trọng số hiện tại còn đọc được.
    ax.set_ylim(SENS_RANK_CAP + 0.5, 0.5)
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_xlabel(f"Trọng số của mục tiêu «{GOAL_NAME[goal]}» (các mục tiêu khác co giãn theo tỷ lệ)")
    ax.set_ylabel("Hạng TOPSIS")
    ax.set_title(f"Độ nhạy của top-5 kịch bản 1 theo «{GOAL_NAME[goal]}» (hiển thị tới hạng 20)")
    ax.legend(frameon=False, fontsize=8.5, loc="center left", bbox_to_anchor=(1.01, 0.5))
    return _save(fig, path)


def _fig_topsis_vs_saw(ranked: pd.DataFrame, rho: float, title: str, path: Path) -> Path:
    n = len(ranked)
    fig, ax = plt.subplots(figsize=(5.5, 5.2))
    ax.plot([1, n], [1, n], color=PALETTE["gray"], ls="--", lw=1)
    ax.scatter(ranked["rank"], ranked["saw_rank"], s=14, color=PALETTE["blue"], alpha=0.6)
    ax.set_xlabel("Hạng TOPSIS")
    ax.set_ylabel("Hạng SAW")
    ax.set_title(f"{title} (Spearman = {rho:.3f})")
    return _save(fig, path)


def _fig_radar(run: Run, path: Path) -> Path:
    goals = run.hierarchy.goals.codes
    angles = np.linspace(0, 2 * np.pi, len(goals), endpoint=False).tolist()
    fig = plt.figure(figsize=(6.4, 5.6))
    ax = fig.add_subplot(111, polar=True)
    for color, (_, row) in zip((PALETTE["blue"], PALETTE["orange"], PALETTE["green"]), run.ranked.head(3).iterrows()):
        vals = [float(row[f"s_{g}"]) for g in goals]
        ax.plot(angles + angles[:1], vals + vals[:1], color=color, lw=2, label=row["name"])
        ax.fill(angles + angles[:1], vals + vals[:1], color=color, alpha=0.12)
    ax.set_xticks(angles, [GOAL_NAME[g] for g in goals], fontsize=9)
    ax.set_ylim(0, 1)
    ax.tick_params(axis="x", pad=18)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0], ["0.25", "0.5", "0.75", "1"], fontsize=7.5, color=PALETTE["gray"])
    ax.set_title("Điểm theo mục tiêu của top-3 kịch bản 2", pad=22)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, fontsize=9)
    return _save(fig, path)


def make_figures(players: pd.DataFrame, out_dir: Path) -> dict[str, Path]:
    _style()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = {key: run_scenario(players, key) for key in SCENARIOS}
    rho2, _ = topsis_saw_agreement(runs["s2"].ranked)
    p = lambda name: out_dir / f"{name}.png"
    return {
        "architecture": _fig_architecture(p("architecture")),
        "process": _fig_process(p("process")),
        "hierarchy": _fig_hierarchy(p("hierarchy")),
        "data_overview": _fig_data_overview(players, p("data_overview")),
        "weights": _fig_weights(runs, p("weights")),
        "topsis_s1": _fig_topsis(runs["s1"].ranked, "Top-10 theo TOPSIS, kịch bản 1 (Valencia CF)", p("topsis_s1")),
        "topsis_s2": _fig_topsis(runs["s2"].ranked, "Top-10 theo TOPSIS, kịch bản 2 (Chelsea FC)", p("topsis_s2")),
        "compare": _fig_compare(runs, p("compare")),
        "sensitivity_s1": _fig_sensitivity(runs["s1"], SENSITIVITY_GOAL["s1"], p("sensitivity_s1")),
        "topsis_vs_saw_s2": _fig_topsis_vs_saw(runs["s2"].ranked, rho2, "TOPSIS và SAW, kịch bản 2",
                                               p("topsis_vs_saw_s2")),
        "radar_s2": _fig_radar(runs["s2"], p("radar_s2")),
    }


if __name__ == "__main__":
    build_dir = ROOT / "report/build/fig"
    for name, path in make_figures(load_players(), build_dir).items():
        print(name, path)
