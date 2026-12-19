"""Số liệu, bảng và biểu đồ cho báo cáo/slide, tính từ chính mã trong dss/ để khớp với bản demo."""
import re
import subprocess
import sys
import textwrap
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
from dss.knowledge import (CRITERIA, CRITERION_CODES, DEFAULT_PAIRWISE, FILTER_RULES, INSIGHT_RULES,  # noqa: E402
                           POSITIONS, Request, apply_filters, explain)
from dss.models import ahp, non_dominated, normalize, rank_desc, saw, topsis  # noqa: E402
from dss.pipeline import SENSITIVITY_RANK_CAP as SENS_RANK_CAP  # noqa: E402
from dss.pipeline import rank_candidates, sensitivity, topsis_saw_agreement  # noqa: E402

DEC = 4
KIND_VI = {"benefit": "Lợi ích (càng lớn càng tốt)", "cost": "Chi phí (càng nhỏ càng tốt)",
           "target": "Mục tiêu (gần tuổi lý tưởng)"}

SCENARIOS: dict[str, tuple[str, Request]] = {
    "s1": ("CLB tầm trung cần tiền đạo, ngân sách ≤ 30 triệu €", Request(position="Attack", max_budget_m=30)),
    "s2": ("CLB lớn cần trung vệ trẻ, ngân sách ≤ 60 triệu €",
           Request(position="Defender", sub_positions=("Centre-Back",), max_budget_m=60,
                   age_min=18, age_max=24, ideal_age=22)),
}

# Điều kiện luật viết tay vì FILTER_RULES/INSIGHT_RULES lưu dưới dạng hàm; assert bên dưới chặn lệch khi thêm luật.
RULE_TEXT = {
    "Có giá trị thị trường": "Cầu thủ có dữ liệu giá trị thị trường",
    "Vị trí": "Vị trí chính trùng vị trí cần mua",
    "Vị trí chi tiết": "Vị trí chi tiết nằm trong danh sách đã chọn (bỏ qua nếu không chọn)",
    "Ngân sách": "Giá trị thị trường ≤ ngân sách tối đa",
    "Độ tuổi": "Tuổi nằm trong khoảng [tuổi tối thiểu, tuổi tối đa]",
    "Số phút thi đấu": "Số phút thi đấu mùa 2025/26 ≥ ngưỡng tối thiểu (mặc định 900)",
    "Giải đấu": "Thi đấu ở giải đã chọn (bỏ qua nếu không chọn)",
    "Không thuộc CLB của bạn": "CLB hiện tại khác CLB của người dùng (bỏ qua nếu không nhập)",
}
INSIGHT_TEXT = {
    "Hết hợp đồng, có thể ký tự do": "Số năm hợp đồng còn lại ≤ 0",
    "Hợp đồng sắp hết: lợi thế khi đàm phán giá": "0 < số năm hợp đồng còn lại ≤ 1",
    "Đang lên giá nhanh: nên hành động sớm": "Giá trị thị trường tăng ≥ 30% trong 1 năm",
    "Giá giảm mạnh: kiểm tra nguyên nhân (chấn thương, phong độ)": "Giá trị thị trường giảm ≥ 30% trong 1 năm",
    "Rủi ro giảm phong độ, giá trị bán lại thấp": "Tuổi ≥ 31",
    "Tiềm năng phát triển, cần thời gian": "Tuổi ≤ 21",
    "Ít được ra sân ở CLB": "Tỷ lệ số phút thi đấu < 0,5",
    "Mới bứt phá mùa này, phong độ cần kiểm chứng thêm": "Số phút mùa 2024/25 < 900",
    "Đã chuyển CLB sau mùa giải 2025/26": "CLB mùa giải khác CLB hiện tại",
}
assert set(RULE_TEXT) == {r.label for r in FILTER_RULES}, "RULE_TEXT lệch với FILTER_RULES"
assert set(INSIGHT_TEXT) == {r.message for r in INSIGHT_RULES}, "INSIGHT_TEXT lệch với INSIGHT_RULES"

# Ví dụ bài giảng tr.107 (trùng tests/test_models.py): tiêu chí M, S, G, W và 3 phương án.
LECTURE_CRITERIA = np.array([[1, 7, 1, 7], [1/7, 1, 1/3, 2], [1, 3, 1, 5], [1/7, 1/2, 1/5, 1]])
LECTURE_ALTERNATIVES = [
    np.array([[1, 1/3, 2], [3, 1, 5], [1/2, 1/5, 1]]),
    np.array([[1, 3, 1/5], [1/3, 1, 1/7], [5, 7, 1]]),
    np.array([[1, 1/5, 2], [5, 1, 7], [1/2, 1/7, 1]]),
    np.array([[1, 1/3, 1/5], [3, 1, 1/3], [5, 3, 1]]),
]

R_COLS = [f"r_{c}" for c in CRITERION_CODES]
KINDS = [c.kind for c in CRITERIA]

PALETTE = {"blue": "#2b6cb0", "orange": "#dd6b20", "green": "#2f855a", "red": "#c53030",
           "gray": "#718096", "light": "#e2e8f0", "ink": "#1a202c", "purple": "#6b46c1"}
POS_COLORS = {"Attack": PALETTE["red"], "Midfield": PALETTE["green"], "Defender": PALETTE["blue"]}


def _md(df: pd.DataFrame) -> str:
    return df.round(DEC).to_markdown(index=False)


def _weights(position: str) -> np.ndarray:
    return ahp(DEFAULT_PAIRWISE[position]).weights


def _run_scenario(players: pd.DataFrame, key: str) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, Request]:
    _, req = SCENARIOS[key]
    candidates, funnel = apply_filters(players, req)
    w = _weights(req.position)
    return rank_candidates(candidates, w, req.ideal_age), funnel, w, req


def _scenario_context(players: pd.DataFrame, key: str) -> dict:
    description, _ = SCENARIOS[key]
    ranked, funnel, w, _ = _run_scenario(players, key)
    top = ranked.head(10)
    top10 = pd.DataFrame({
        "Hạng": top["rank"], "Cầu thủ": top["name"], "CLB": top["current_club_name"],
        "Tuổi": top["age"].round(1), "Giá (tr €)": top["market_value_in_eur"] / 1e6,
        "C*": top["topsis"], "Hạng SAW": top["saw_rank"],
        "Không bị trội": top["non_dominated"].map({True: "Có", False: "Không"}),
    })
    rho, overlap = topsis_saw_agreement(ranked)
    explanations = []
    for _, row in ranked.head(3).iterrows():
        e = explain(row)
        explanations.append({"name": row["name"], "strengths": e.strengths,
                             "weaknesses": e.weaknesses, "notes": e.notes})
    sens = sensitivity(ranked, w, "C4")
    return {
        "description": description,
        "funnel": _md(funnel),
        "n_candidates": len(ranked),
        "top10": _md(top10),
        "spearman": round(rho, DEC),
        "overlap": overlap,
        "explanations": explanations,
        "sensitivity_c4": {"top1": ranked["name"].iloc[0], "a": float(sens.stable[0]), "b": float(sens.stable[1])},
    }


def _worked_example(players: pd.DataFrame) -> dict:
    ranked, _, w, req = _run_scenario(players, "s1")
    five = ranked.head(5)
    names = list(five["name"])
    # Chuẩn hoá lại chỉ trong 5 người để bảng tính tay khớp từng con số với công thức trên slide.
    X = five[[c.column for c in CRITERIA]].to_numpy(dtype=float)
    R = normalize(X, KINDS, req.ideal_age)
    V = R * w
    best, worst = V.max(axis=0), V.min(axis=0)
    s_best = np.linalg.norm(V - best, axis=1)
    s_worst = np.linalg.norm(V - worst, axis=1)
    C = topsis(R, w)
    assert np.allclose(C, s_worst / (s_best + s_worst))

    def table(M: np.ndarray, first: str = "Cầu thủ", labels=names) -> pd.DataFrame:
        df = pd.DataFrame(M, columns=list(CRITERION_CODES))
        df.insert(0, first, labels)
        return df

    ideal = pd.DataFrame([best, worst], columns=list(CRITERION_CODES))
    ideal.insert(0, "Phương án", ["A* (lý tưởng)", "A⁻ (tệ nhất)"])
    distances = pd.DataFrame({"Cầu thủ": names, "S*": s_best, "S⁻": s_worst, "C*": C})
    order = np.argsort(-C, kind="stable")
    ranking = pd.DataFrame({"Hạng": rank_desc(C)[order], "Cầu thủ": np.array(names)[order], "C*": C[order]})
    return {
        "names": names,
        "weights": [round(float(x), DEC) for x in w],
        "X": _md(table(X)), "R": _md(table(R)), "V": _md(table(V)),
        "ideal": _md(ideal), "distances": _md(distances), "ranking": _md(ranking),
        "raw_R": R.tolist(), "raw_C": C.tolist(),
        "raw_saw": saw(R, w).tolist(),
    }


def _lecture_context() -> dict:
    res = ahp(LECTURE_CRITERIA)
    scores = np.column_stack([ahp(m).weights for m in LECTURE_ALTERNATIVES]) @ res.weights
    return {
        "criteria_weights": [round(float(x), DEC) for x in res.weights],
        "scores": [round(float(x), DEC) for x in scores],
        "slide_scores": [0.1966, 0.6020, 0.2014],
        "lambda_max": round(res.lambda_max, DEC),
        "cr": round(res.cr, DEC),
    }


def _ahp_defaults() -> dict:
    out = {}
    for pos in POSITIONS:
        r = ahp(DEFAULT_PAIRWISE[pos])
        table = pd.DataFrame({"Mã": list(CRITERION_CODES), "Tiêu chí": [c.name for c in CRITERIA],
                              "Trọng số": r.weights})
        out[pos] = {"weights_table": _md(table), "lambda_max": round(r.lambda_max, DEC),
                    "ci": round(r.ci, DEC), "cr": round(r.cr, DEC)}
    return out


def _data_context(players: pd.DataFrame) -> dict:
    by_league = players.groupby("league").size().rename("Số cầu thủ").reset_index().rename(columns={"league": "Giải đấu"})
    by_position = players.groupby("position").size().rename("Số cầu thủ").reset_index().rename(columns={"position": "Vị trí"})
    return {
        "n_players": len(players),
        "by_league": _md(by_league),
        "by_position": _md(by_position),
        "missing": {
            "market_value": int(players["market_value_in_eur"].isna().sum()),
            "contract": int(players["contract_years_left"].isna().sum()),
            "value_change": int(players["value_change_1y_pct"].isna().sum()),
            "caps": int(players["international_caps"].isna().sum()),
        },
        "n_minutes_900": int((players["minutes"] >= 900).sum()),
    }


def build_context(players: pd.DataFrame) -> dict:
    criteria_table = pd.DataFrame({
        "Mã": [c.code for c in CRITERIA], "Tiêu chí": [c.name for c in CRITERIA],
        "Cột": [c.column for c in CRITERIA], "Loại": [KIND_VI[c.kind] for c in CRITERIA],
    })
    return {
        "data": _data_context(players),
        "criteria_table": _md(criteria_table),
        "rules_table": _md(pd.DataFrame({"Luật lọc": [r.label for r in FILTER_RULES],
                                         "Điều kiện giữ lại": [RULE_TEXT[r.label] for r in FILTER_RULES]})),
        "insights_table": _md(pd.DataFrame({"Điều kiện": [INSIGHT_TEXT[r.message] for r in INSIGHT_RULES],
                                            "Nhận xét": [r.message for r in INSIGHT_RULES]})),
        "ahp_lecture": _lecture_context(),
        "ahp_defaults": _ahp_defaults(),
        "s1": _scenario_context(players, "s1"),
        "s2": _scenario_context(players, "s2"),
        "worked": _worked_example(players),
    }


# Bảng kiểm thử của báo cáo cuối kỳ chỉ liệt kê các nhóm kiểm thử của hệ thống; test_midterm.py kiểm thử công cụ dựng
# báo cáo giữa kỳ nên không được tính vào tổng số ca của báo cáo cuối kỳ.
FINAL_REPORT_TEST_IGNORES = ("tests/test_midterm.py",)


def collect_test_summary() -> dict:
    ignores = [f"--ignore={p}" for p in (*FINAL_REPORT_TEST_IGNORES, "tests/test_report_data.py")]
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", *ignores],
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
    _box(ax, (3.0, 6.9), 4, 0.9, "Người ra quyết định\n(giám đốc thể thao, tuyển trạch)", PALETTE["ink"], 9.5)
    _box(ax, (2.5, 5.0), 5, 1.2, "Hệ con hội thoại\napp.py (Streamlit): 6 tab", PALETTE["blue"])
    _box(ax, (0.2, 2.2), 2.9, 1.5, "Hệ con quản trị\nmô hình\nmodels.py, pipeline.py\n(AHP, TOPSIS, SAW)",
         PALETTE["orange"], 8.5)
    _box(ax, (3.55, 2.2), 2.9, 1.5, "Hệ con quản trị\ntri thức\nknowledge.py\n(luật lọc, nhận xét)",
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
PROCESS_TABS = {1: "Lọc ứng viên", 2: "Trọng số AHP", 3: "Xếp hạng", 4: "So sánh", 5: "Độ nhạy", 6: "Dữ liệu"}
PROCESS_STEPS = (
    ("Tìm hiểu", "Nhập nhu cầu mua ở thanh bên:\nvị trí, ngân sách, tuổi, giải đấu\nXem dữ liệu nguồn",
     "Thanh bên: nhu cầu", (6,), PALETTE["blue"]),
    ("Phân tích", "Lọc bằng luật (hội, loại bỏ dần)\nĐánh dấu phương án bị trội\nLấy trọng số bằng AHP",
     None, (1, 2), PALETTE["orange"]),
    ("Lựa chọn", "Xếp hạng TOPSIS, đối chiếu SAW\nGiải thích, so sánh cầu thủ\nKiểm tra độ nhạy",
     None, (3, 4, 5), PALETTE["green"]),
)


def _fig_process(path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.4)
    ax.axis("off")
    for i, (title, body, sidebar, tab_nums, color) in enumerate(PROCESS_STEPS):
        tabs = "\n".join(([sidebar] if sidebar else []) + [f"Tab {n}: {PROCESS_TABS[n]}" for n in tab_nums])
        x = 0.2 + i * 3.35
        _box(ax, (x, 3.2), 3.0, 0.9, title, color, 13)
        ax.text(x + 1.5, 2.9, body, ha="center", va="top", fontsize=9.5, linespacing=1.4)
        ax.text(x + 1.5, 1.4, tabs, ha="center", va="top", fontsize=9, color=color, fontweight="bold",
                linespacing=1.4)
        if i < len(PROCESS_STEPS) - 1:
            _arrow(ax, (x + 3.05, 3.65), (x + 3.3, 3.65), both=False)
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


def _fig_funnel(funnel: pd.DataFrame, total: int, path: Path) -> Path:
    labels = ["Toàn bộ dữ liệu"] + list(funnel["Luật"])
    values = [total] + list(funnel["Còn lại"])
    fig, ax = plt.subplots(figsize=(8, 4.6))
    ys = np.arange(len(values))[::-1]
    ax.barh(ys, values, color=PALETTE["blue"], height=0.62)
    ax.set_yticks(ys, labels)
    for y, v in zip(ys, values):
        ax.text(v + total * 0.01, y, str(v), va="center", fontsize=9)
    ax.set_xlim(0, total * 1.1)
    ax.set_xlabel("Số cầu thủ còn lại")
    ax.set_title("Phễu lọc ứng viên, kịch bản 1")
    return _save(fig, path)


def _fig_weights(path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(8, 4.2))
    width = 0.27
    x = np.arange(len(CRITERIA))
    for i, pos in enumerate(POSITIONS):
        ax.bar(x + (i - 1) * width, _weights(pos), width, color=POS_COLORS[pos], label=POSITIONS[pos])
    ax.set_xticks(x, [f"{c.code}\n{textwrap.fill(c.name, 12)}" for c in CRITERIA], fontsize=7.5)
    ax.set_ylabel("Trọng số AHP")
    ax.set_title("Trọng số mặc định theo vị trí")
    ax.legend(frameon=False)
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


def _fig_topsis_vs_saw(ranked: pd.DataFrame, rho: float, path: Path) -> Path:
    n = len(ranked)
    fig, ax = plt.subplots(figsize=(5.5, 5.2))
    ax.plot([1, n], [1, n], color=PALETTE["gray"], ls="--", lw=1)
    ax.scatter(ranked["rank"], ranked["saw_rank"], s=18, color=PALETTE["blue"], alpha=0.7)
    ax.set_xlabel("Hạng TOPSIS")
    ax.set_ylabel("Hạng SAW")
    ax.set_title(f"TOPSIS và SAW, kịch bản 1 (Spearman = {rho:.3f})")
    return _save(fig, path)


def _fig_sensitivity(ranked: pd.DataFrame, w: np.ndarray, path: Path) -> Path:
    res = sensitivity(ranked, w, "C4")
    colors = [PALETTE[k] for k in ("blue", "orange", "green", "red", "purple")]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for color, col in zip(colors, res.table.columns):
        ax.plot(res.table.index, res.table[col], marker="o", ms=4, lw=1.8, color=color, label=col)
    j = CRITERION_CODES.index("C4")
    ax.axvline(float(w[j]), color=PALETTE["gray"], ls="--", lw=1)
    ax.text(float(w[j]) - 0.005, 0.3, "trọng số hiện tại ", transform=ax.get_xaxis_transform(),
            ha="right", va="center", fontsize=8.5, color=PALETTE["gray"])
    # Khi C4 tăng, top-5 tụt tới hạng 200+; cắt ở hạng 20 để vùng quanh trọng số hiện tại còn đọc được.
    ax.set_ylim(SENS_RANK_CAP + 0.5, 0.5)
    ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_xlabel("Trọng số của C4 (giá trị thị trường)")
    ax.set_ylabel("Hạng TOPSIS")
    ax.set_title("Độ nhạy của top-5 theo trọng số C4, kịch bản 1 (hiển thị tới hạng 20)")
    ax.legend(frameon=False, fontsize=8.5, loc="center left", bbox_to_anchor=(1.01, 0.5))
    return _save(fig, path)


def _fig_radar(ranked: pd.DataFrame, path: Path) -> Path:
    angles = np.linspace(0, 2 * np.pi, len(CRITERIA), endpoint=False).tolist()
    fig = plt.figure(figsize=(6.4, 5.6))
    ax = fig.add_subplot(111, polar=True)
    for color, (_, row) in zip((PALETTE["blue"], PALETTE["orange"], PALETTE["green"]), ranked.head(3).iterrows()):
        vals = [row[c] for c in R_COLS]
        ax.plot(angles + angles[:1], vals + vals[:1], color=color, lw=2, label=row["name"])
        ax.fill(angles + angles[:1], vals + vals[:1], color=color, alpha=0.12)
    ax.set_xticks(angles, [f"{c.code}\n{c.name}" for c in CRITERIA], fontsize=8)
    ax.set_ylim(0, 1)
    ax.tick_params(axis="x", pad=28)
    ax.set_yticks([0.25, 0.5, 0.75, 1.0], ["0.25", "0.5", "0.75", "1"], fontsize=7.5, color=PALETTE["gray"])
    ax.set_title("So sánh top-3 kịch bản 1 trên 7 tiêu chí (đã chuẩn hoá)", pad=22)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, fontsize=9)
    return _save(fig, path)


def make_figures(players: pd.DataFrame, out_dir: Path) -> dict[str, Path]:
    _style()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ranked1, funnel1, w1, _ = _run_scenario(players, "s1")
    ranked2, _, _, _ = _run_scenario(players, "s2")
    rho, _ = topsis_saw_agreement(ranked1)
    p = lambda name: out_dir / f"{name}.png"
    return {
        "architecture": _fig_architecture(p("architecture")),
        "process": _fig_process(p("process")),
        "data_overview": _fig_data_overview(players, p("data_overview")),
        "funnel_s1": _fig_funnel(funnel1, len(players), p("funnel_s1")),
        "weights": _fig_weights(p("weights")),
        "topsis_s1": _fig_topsis(ranked1, "Top-10 theo điểm TOPSIS, kịch bản 1 (tiền đạo)", p("topsis_s1")),
        "topsis_vs_saw_s1": _fig_topsis_vs_saw(ranked1, rho, p("topsis_vs_saw_s1")),
        "sensitivity_s1": _fig_sensitivity(ranked1, w1, p("sensitivity_s1")),
        "radar_s1": _fig_radar(ranked1, p("radar_s1")),
        "topsis_s2": _fig_topsis(ranked2, "Top-10 theo điểm TOPSIS, kịch bản 2 (trung vệ trẻ)", p("topsis_s2")),
    }


if __name__ == "__main__":
    build_dir = ROOT / "report/build/fig"
    for name, path in make_figures(load_players(), build_dir).items():
        print(name, path)
