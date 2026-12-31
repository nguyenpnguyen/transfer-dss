"""Dựng báo cáo Word: template Jinja2 → Markdown → pandoc → .docx, mọi con số tính từ chính mã trong dss/."""
import io
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import docx
import jinja2
import matplotlib.image as mpimg
import numpy as np
import pandas as pd
import pypandoc
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from dss.data import data_catalog, load_players  # noqa: E402
from dss.hierarchy import build_hierarchy  # noqa: E402
from dss.knowledge import (CONSTRAINTS, CRITERIA, GOAL_NAME, GOALS, INSIGHT_RULES, MIN_MINUTES,  # noqa: E402
                           OLD_SQUAD_AGE, POSITIONS, SAATY_SCALE, STRONG_THRESHOLD, SUGGESTION_RULES, THIN_SQUAD,
                           VALUE_CHANGE_CLIP, WEAK_THRESHOLD, YOUNG_SQUAD_AGE, Request, apply_constraints,
                           suggest_relaxation)
from dss.models import CR_THRESHOLD, RANDOM_INDEX, ahp, gaussian_target, minmax, rank_desc, topsis  # noqa: E402
from dss.pipeline import (AGREEMENT_TOP, MIN_CANDIDATES, SENSITIVITY_GRID, SENSITIVITY_RANK_CAP,  # noqa: E402
                          SENSITIVITY_TOP, TOP_N, goal_sensitivity, rank_candidates, topsis_saw_agreement)
from report_data import (DEC, LECTURE_ALTERNATIVES, LECTURE_CRITERIA, SCENARIOS, SENSITIVITY_GOAL,  # noqa: E402
                         build_context, collect_test_summary, make_figures, run_scenario, saaty_text)

# Tương đối với ROOT vì tham số pandoc của đề bài (--resource-path=report/build:report) viết tương đối.
TEMPLATE = Path("report/bao_cao.md.j2")
BUILD = Path("report/build")
FIG_DIR = BUILD / "fig"
SCREEN_DIR = Path("report/screens")
MD_OUT = BUILD / "bao_cao.md"
REFERENCE = BUILD / "reference.docx"
DOCX_OUT = Path("deliverables/BaoCao_TransferDSS.docx")
PANDOC_ARGS = [f"--reference-doc={REFERENCE.as_posix()}", "--resource-path=report/build:report",
               "-f", "markdown+tex_math_dollars+pipe_tables+raw_attribute+fenced_divs"]
N_SCREENS = 6
SCREEN_CROP_DIR = BUILD / "screens"
# Ảnh chụp toàn trang cao tới 3272 px: đặt nguyên ảnh ở cỡ chữ còn đọc được thì mỗi ảnh chiếm hơn một trang, nên chỉ
# giữ vùng mang thông tin, dạng (cao ảnh gốc, [(trái, trên, phải, dưới), ...]). Tiêu đề và thanh tab giống nhau ở mọi
# tab nên chỉ giữ ở ảnh đầu (chú thích hình đã nêu tên tab).
SCREEN_CROPS = {
    "01_baitoan": (2145, [(70, 100, 1370, 1475)]),
    "02_muctieu": (2422, [(70, 290, 1370, 615), (70, 1010, 1370, 1375), (70, 2005, 1370, 2228)]),
    "03_xephang": (3272, [(70, 288, 1370, 1345), (70, 2430, 1370, 3015)]),
    "04_kichban": (1206, [(70, 290, 1370, 1010)]),
    "05_donhay": (1150, [(70, 290, 1370, 955)]),
    "06_trithuc": (2790, [(70, 295, 1370, 1392)]),
}
SCREEN_WIDTH_PX = 1440
CROP_GAP_PX, CROP_RULE_GRAY = 14, 0.75

FONT = "Times New Roman"
TABLE_HEADER_FILL = "D9D9D9"
# Ước lượng bề rộng chữ Times New Roman 12pt trong ô bảng (twip/ký tự) và lề trái + phải của ô; chữ hoa rộng
# hơn hẳn chữ thường, và dòng tiêu đề in đậm thêm khoảng 10%.
CHAR_TWIPS, UPPER_TWIPS, BOLD_FACTOR = 125, 175, 1.1
CELL_PAD_TWIPS = 280

# Số in trên slide tr.83 (ví dụ chuẩn hoá) — giá trị tham chiếu của bài giảng, không phải đầu ra của hệ thống.
LECTURE_P83 = {
    "cost": [30, 29, 12], "cost_linear": "{0.4, 0.414, 1}", "cost_vector": "{0.3466, 0.3587, 0.8667}",
    "benefit": [174170, 74683, 22496], "benefit_linear": "{1, 0.429, 0.129}",
    "benefit_vector": "{0.913, 0.391, 0.118}",
    "target": [3, 4, 5, 6, 7], "target_x0": 4, "target_sigma": 1.581,
}
LECTURE_AHP_LABELS = ["M", "S", "G", "W"]
# Ví dụ mục 3.1 trùng ca kiểm thử giao diện "ràng buộc người dùng quá chặt" để báo cáo và demo kể cùng một chuyện.
RELAX_EXAMPLE = Request(position="Attack", budget_m=0.1, cap_budget=True, leagues=("Serie A",))
# Ví dụ mục 3.4: năm so sánh nhất quán với trọng số (4, 2, 2, 1) cộng một so sánh nhập ngược, M3 so với M4 là 1/5
# thay vì 2. Cần bốn mục tiêu: với ma trận 3 × 3, sai lệch chia đều cho cả ba cặp nên không chỉ ra được cặp sai.
INCONSISTENT_GOALS = ("M1", "M2", "M3", "M4")
INCONSISTENT_JUDGEMENTS = {("M1", "M2"): 2, ("M1", "M3"): 2, ("M1", "M4"): 4, ("M2", "M3"): 1, ("M2", "M4"): 2,
                           ("M3", "M4"): 1 / 5}
INCONSISTENT_PAIR = ("M3", "M4")
MAX_HINT_STEPS = 5


# ---------------------------------------------------------------- định dạng số

def fmt(x: float, nd: int = DEC) -> str:
    return f"{x:.{nd}f}"


def short(x: float) -> str:
    """Kiểu số trên slide: tối đa 4 chữ số thập phân, bỏ số 0 thừa."""
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def number_set(values) -> str:
    return "{" + ", ".join(short(v) for v in values) + "}"


def md_table(df: pd.DataFrame, text_cols: int = 1, align: list[str] | None = None) -> str:
    # Ô đã định dạng sẵn thành chuỗi; tắt numparse để tabulate không làm tròn lại.
    align = align or ["left"] * text_cols + ["right"] * (df.shape[1] - text_cols)
    return df.to_markdown(index=False, disable_numparse=True, colalign=align)


def vi_positions(table: str) -> str:
    for en, vi in {**POSITIONS, "Goalkeeper": "Thủ môn"}.items():
        table = table.replace(en, vi)
    return table


# ---------------------------------------------------------------- số liệu bổ sung (ngoài report_data)

def _data_facts(players: pd.DataFrame) -> dict:
    excluded = set(players["position"].unique()) - set(POSITIONS)
    assert excluded == {"Goalkeeper"}, f"Vị trí ngoài phạm vi không mong đợi: {excluded}"
    vc = players["value_change_1y_pct"]
    top = players.loc[vc.idxmax()]
    lo, hi = VALUE_CHANGE_CLIP
    return {
        "vc_max": float(vc.max()),
        "vc_max_from_m": float(top["market_value_1y_ago_eur"]) / 1e6,
        "vc_max_to_m": float(top["market_value_in_eur"]) / 1e6,
        "n_clipped": int(((vc < lo) | (vc > hi)).sum()),
        "contract_median": float(players["contract_years_left"].median()),
        "height_median": float(players["height_in_cm"].median()),
        "n_expired": int((players["contract_years_left"] <= 0).sum()),
        "n_moved": int((players["club"].notna() & players["current_club_name"].notna()
                        & (players["club"] != players["current_club_name"])).sum()),
        "n_zero_ga": int((players["ga_per90"] == 0).sum()),
    }


def _catalog_extra(players: pd.DataFrame) -> dict:
    catalog = data_catalog(players)
    missing = catalog.set_index("Cột")["Số giá trị thiếu"]
    by_code = {c.code: int(missing[c.column]) for c in CRITERIA}
    # Mục 4.2 viết rằng sau khi làm sạch chỉ còn thiếu giá trị thị trường (C7) và chân thuận (C12).
    assert [code for code, n in by_code.items() if n] == ["C7", "C12"], "Cột tiêu chí còn thiếu đã đổi"
    return {"n_columns": len(catalog), "missing": by_code}


def _normalization_check() -> dict:
    """Đối chiếu ví dụ chuẩn hoá tr.83: công thức tr.81 tái tạo số trên slide, kèm kết quả min–max của hệ thống."""
    p = LECTURE_P83
    inv = 1 / np.asarray(p["cost"], dtype=float)
    ben = np.asarray(p["benefit"], dtype=float)
    target = np.asarray(p["target"], dtype=float)
    x0 = p["target_x0"]
    sigma_mean = float(np.std(target, ddof=1))
    sigma_x0 = float(np.sqrt(((target - x0) ** 2).sum() / (len(target) - 1)))
    r_target = gaussian_target(target, x0)
    s = number_set
    cost, benefit = f"{s(p['cost'])}, giá", f"{s(p['benefit'])}, lợi ích"
    rows = [
        (cost, "Tuyến tính trên $x' = 1/x$", p["cost_linear"], s(inv / inv.max())),
        (cost, "Vectơ trên $x' = 1/x$", p["cost_vector"], s(inv / np.linalg.norm(inv))),
        (cost, "Min–max (hệ thống)", "—", s(minmax(p["cost"], benefit=False))),
        (benefit, "Tuyến tính", p["benefit_linear"], s(ben / ben.max())),
        (benefit, "Vectơ", p["benefit_vector"], s(ben / np.linalg.norm(ben))),
        (benefit, "Min–max (hệ thống)", "—", s(minmax(ben, benefit=True))),
        (f"{s(p['target'])}, không đơn điệu, $x^0 = {x0}$", "Gauss (hệ thống)",
         f"$\\sigma = {p['target_sigma']}$", f"$\\sigma = {fmt(sigma_mean)}$ → {s(r_target)}"),
    ]
    table = pd.DataFrame(rows, columns=["Dãy giá trị, loại thuộc tính", "Cách chuẩn hoá", "Slide (tr. 83)", "Tính lại"])
    return {"table": md_table(table, text_cols=4), "sigma_mean": sigma_mean, "sigma_x0": sigma_x0,
            "slide_sigma": p["target_sigma"], "x0": x0, "target_values": p["target"],
            "sq_mean": float(((target - target.mean()) ** 2).sum()), "sq_x0": float(((target - x0) ** 2).sum()),
            "m": len(target)}


def _ahp_lecture_extra(lecture: dict) -> dict:
    crit = ahp(LECTURE_CRITERIA)
    local = [ahp(m) for m in LECTURE_ALTERNATIVES]
    scores = np.column_stack([r.weights for r in local]) @ crit.weights
    assert np.allclose(np.round(scores, DEC), lecture["scores"]), "AHP bài giảng lệch với report_data"
    slide = np.asarray(lecture["slide_scores"])
    rows = []
    for i in range(len(scores)):
        rows.append([f"A{i + 1}"] + [fmt(r.weights[i]) for r in local]
                    + [fmt(scores[i]), fmt(slide[i]), fmt(abs(round(scores[i], DEC) - slide[i]))])
    rows.append(["CR"] + [fmt(r.cr) for r in local] + ["", "", ""])
    table = pd.DataFrame(rows, columns=["Phương án"] + LECTURE_AHP_LABELS
                         + ["Điểm tổng hợp", "Slide (tr. 107)", "Chênh lệch"])
    ranking = " > ".join(f"A{i + 1}" for i in np.argsort(-scores))
    assert (np.argsort(-scores) == np.argsort(-slide)).all(), "Mục 3.4 viết thứ hạng trùng slide"
    return {
        "local_table": md_table(table),
        "max_diff": float(np.max(np.abs(np.round(scores, DEC) - slide))),
        "ranking": ranking,
    }


def _ri_table() -> str:
    ns = range(1, 10)
    df = pd.DataFrame([["RI"] + [short(RANDOM_INDEX[n]) for n in ns]], columns=["n"] + [str(n) for n in ns])
    return md_table(df)


def _pairs(n: int) -> int:
    return n * (n - 1) // 2


def _hierarchy_extra() -> dict:
    """Số phép so sánh của cây hai tầng so với một ma trận phẳng trên cùng các tiêu chí."""
    out = {}
    for key in SCENARIOS:
        p = SCENARIOS[key]
        h = build_hierarchy(p.request, p.goals, p.judgements, p.excluded)
        out[key] = {"tree": _pairs(len(h.goals.codes)) + sum(_pairs(len(lv.codes)) for lv in h.locals),
                    "flat": _pairs(len(h.criteria)), "n_criteria": len(h.criteria)}
    return out


def _inconsistency_example() -> dict:
    """Theo gợi ý sửa của hệ thống từng bước cho tới khi ma trận mục tiêu nhất quán, như người dùng làm ở tab ②."""
    names = [GOAL_NAME[g] for g in INCONSISTENT_GOALS]
    judgements = dict(INCONSISTENT_JUDGEMENTS)
    req = Request()
    first = build_hierarchy(req, INCONSISTENT_GOALS, judgements).goals
    steps = []
    level = first
    while not level.result.consistent and len(steps) < MAX_HINT_STEPS:
        a, b, value = level.hint()
        old = level.matrix[level.codes.index(a), level.codes.index(b)]
        judgements.pop((b, a), None)
        judgements[(a, b)] = value
        level = build_hierarchy(req, INCONSISTENT_GOALS, judgements).goals
        steps.append({"a": GOAL_NAME[a], "b": GOAL_NAME[b], "old": saaty_text(old), "new": saaty_text(value),
                      "cr": float(level.result.cr)})
    # Mục 3.4 viết rằng một lần sửa đúng cặp nhập sai là đủ.
    assert level.result.consistent and len(steps) == 1, "Ví dụ mục 3.4: phải nhất quán sau đúng một lần sửa"
    assert (steps[0]["a"], steps[0]["b"]) == tuple(GOAL_NAME[g] for g in INCONSISTENT_PAIR), "Cặp gợi ý đã đổi"
    return {"names": names, "cr": float(first.result.cr), "lambda_max": float(first.result.lambda_max),
            "steps": steps, "weights": level.weights.tolist()}


def _relax_example(players: pd.DataFrame) -> dict:
    _, funnel = apply_constraints(players, RELAX_EXAMPLE)
    worst = funnel.loc[funnel["Bị loại"].idxmax()]
    s = suggest_relaxation(players, RELAX_EXAMPLE)
    # Mục 3.1 dùng ví dụ này để chỉ ra rằng ràng buộc hệ thống (dù loại nhiều nhất) không bao giờ được gợi ý nới.
    assert s.remaining < MIN_CANDIDATES and s.rule is not None and not s.rule.system, "Ví dụ gợi ý nới đã đổi"
    assert worst["Loại"] == "Hệ thống", "Ví dụ mục 3.1: ràng buộc loại nhiều nhất phải là ràng buộc hệ thống"
    return {"budget": RELAX_EXAMPLE.budget_m, "leagues": list(RELAX_EXAMPLE.leagues), "remaining": s.remaining,
            "rule": s.rule.label, "recovered": s.recovered, "worst": worst["Ràng buộc"],
            "worst_removed": int(worst["Bị loại"])}


def _worked_extra(players: pd.DataFrame, worked: dict) -> dict:
    run = run_scenario(players, worked["scenario"])
    five = run.ranked.head(5)
    names = worked["names"]
    codes = worked["codes"]
    X = np.asarray(worked["raw_X"])
    C = np.asarray(worked["raw_C"])
    j = {c: codes.index(c) for c in codes}
    assert codes == ["C1", "C3", "C4", "C7", "C8", "C9", "C10"], "Mục 3.7 mô tả đúng bảy tiêu chí của kịch bản 2"

    x_table = pd.DataFrame({
        "Cầu thủ": names,
        "C1": [short(v) for v in X[:, j["C1"]]], "C3": [short(v) for v in X[:, j["C3"]]],
        "C4 (phút)": [f"{v:.0f}" for v in X[:, j["C4"]]],
        "Giá (tr €)": [short(v) for v in worked["prices_m"]], "C7 = giá/NS": [short(v) for v in X[:, j["C7"]]],
        "C8 (năm)": [short(v) for v in X[:, j["C8"]]],
        "C9": [f"{v:.0f}" for v in X[:, j["C9"]]], "C10": [f"{v:.0f}" for v in X[:, j["C10"]]],
    })
    example_rank = [int(r) for r in pd.Series(-C).rank(method="first").astype(int)]
    first = int(np.argmin(example_rank))
    c8 = X[:, j["C8"]]
    full_c8 = five["r_C8"].to_numpy(dtype=float)
    # Mục 3.7 giải thích độ lệch thứ hạng bằng C8: trong năm người chỉ có hai mức hợp đồng và người dẫn đầu ví dụ là
    # người duy nhất ở mức thấp, nên min–max cho riêng người đó r = 1.
    assert set(c8) == {1.0, 2.0} and c8[first] == 1.0 and (c8 == 1.0).sum() == 1, "Hồ sơ C8 của ví dụ đã đổi"
    assert max(X[:, j["C7"]]) <= 1, "Mục 3.7 viết rằng không ai trong năm người vượt ngân sách"
    assert not worked["same_order"], "Mục 3.7 viết rằng thứ tự ví dụ khác bảng xếp hạng thật"
    pool = run.ranked["contract_years"]
    return {
        "x_table": md_table(x_table), "first": first, "rank": example_rank,
        "c8_full": full_c8.tolist(), "c8_min": float(pool.min()), "c8_max": float(pool.max()),
        "budget_cap": run.request.cap_budget,
        "j": j,
    }


def _top_rows(ranked: pd.DataFrame, codes: list[str]) -> list[dict]:
    return [{"name": r["name"], "club": r["current_club_name"], "age": float(r["age"]),
             "price_m": float(r["market_value_in_eur"]) / 1e6, "c": float(r["topsis"]), "rank": int(r["rank"]),
             "saw_rank": int(r["saw_rank"]), "r": {c: float(r[f"r_{c}"]) for c in codes},
             "top_goal": r["top_goal"]}
            for _, r in ranked.head(3).iterrows()]


def _sens_after(run, goal: str, stable: tuple[float, float]) -> dict | None:
    """Người dẫn đầu ở điểm lưới đầu tiên vượt cận trên của khoảng ổn định (nếu có)."""
    beyond = [g for g in SENSITIVITY_GRID if g > stable[1] + 1e-9]
    if not beyond:
        return None
    g = float(min(beyond))
    R = run.ranked[[f"r_{c.code}" for c in run.hierarchy.criteria]].to_numpy(dtype=float)
    scores = topsis(R, run.hierarchy.with_goal_weight(goal, g))
    leader = run.ranked.iloc[int(np.argmax(scores))]
    return {"weight": g, "leader": leader["name"], "leader_age": float(leader["age"]),
            "leader_price_m": float(leader["market_value_in_eur"]) / 1e6,
            "top1_rank": int(rank_desc(scores)[0])}


def _scenario_facts(players: pd.DataFrame, key: str, ctx: dict) -> dict:
    run = run_scenario(players, key)
    ranked, h = run.ranked, run.hierarchy
    codes = [c.code for c in h.criteria]
    top10 = ranked.head(10)
    gap = (top10["saw_rank"] - top10["rank"]).abs()
    far = top10.loc[gap.idxmax()]
    rho, overlap = topsis_saw_agreement(ranked)
    assert round(rho, DEC) == ctx[key]["spearman"] and overlap == ctx[key]["overlap"], f"{key} lệch với report_data"
    saw_top10 = set(ranked.sort_values(["saw_rank", "name"]).index[:AGREEMENT_TOP])
    stable = {g: goal_sensitivity(ranked, h, g).stable for g in h.goals.codes} if len(h.goals.codes) > 1 else {}
    goal = SENSITIVITY_GOAL[key]
    squad = run.situation.squad
    regulars = squad[squad["minutes"] >= MIN_MINUTES]
    top1 = ranked.iloc[0]
    return {
        "vs": {"ga": float(top1["ga_per90"]), "best_ga": float(regulars["ga_per90"].max()),
               "age_gap": float(squad["age"].mean() - top1["age"])},
        "top": _top_rows(ranked, codes),
        "c_first": float(top10["topsis"].iloc[0]), "c_tenth": float(top10["topsis"].iloc[-1]),
        "c_min": float(ranked["topsis"].min()),
        "n_nd_top10": int(top10["non_dominated"].sum()),
        "top_goal_counts": Counter(top10["top_goal"]).most_common(),
        "far": {"name": far["name"], "rank": int(far["rank"]), "saw_rank": int(far["saw_rank"])},
        "both_top10": [n for pid, n in zip(top10.index, top10["name"]) if pid in saw_top10],
        "saw_first": ranked.sort_values(["saw_rank", "name"]).iloc[0]["name"],
        "stable": stable, "after": _sens_after(run, goal, stable[goal]),
        "goal_weights": {GOAL_NAME[g]: float(w) for g, w in h.goal_weights.items()},
        "removed": dict(zip(run.funnel["Ràng buộc"], run.funnel["Bị loại"].astype(int))),
    }


def _stability_table(facts: dict) -> str:
    rows = []
    for key in SCENARIOS:
        for g, (a, b) in facts[key]["stable"].items():
            w = facts[key]["goal_weights"][GOAL_NAME[g]]
            rows.append([f"Kịch bản {key[-1]}", GOAL_NAME[g], fmt(w, 3), f"[{fmt(a, 2)}; {fmt(b, 2)}]",
                         fmt(b - a, 2)])
    return md_table(pd.DataFrame(rows, columns=["Kịch bản", "Mục tiêu", "W hiện tại", "Khoảng ổn định của top-1",
                                                "Độ rộng"]), text_cols=2)


def _check_prose(ctx: dict, f1: dict, f2: dict) -> None:
    # Chương 5 diễn giải các sự kiện này bằng lời; nếu dữ liệu đổi thì build phải dừng để viết lại.
    s1, s2 = ctx["s1"], ctx["s2"]
    assert {g for g, _ in s1["suggestions"]} == {"Hiệu quả ngay", "Đầu tư dài hạn"}, "Gợi ý mục tiêu KB1 đã đổi"
    assert {g for g, _ in s2["suggestions"]} == {"Hiệu quả ngay", "Kinh nghiệm"}, "Gợi ý mục tiêu KB2 đã đổi"
    assert "Tiết kiệm chi phí" in s2["goals"], "KB2: mục tiêu ngoài gợi ý phải có mặt (mục 5.2)"
    assert f1["top_goal_counts"] == [("Đầu tư dài hạn", 10)], "KB1: cả top-10 phải nhận điểm nhiều nhất từ M2"
    assert dict(f2["top_goal_counts"]).keys() == {"Kinh nghiệm", "Tiết kiệm chi phí"}, "KB2: nguồn điểm top-10 đã đổi"
    assert s1["median_age_top10"] < 25 < 30 < s2["median_age_top10"], "Mục 5.3 so sánh tuổi trung vị hai top-10"
    assert ctx["cmp"]["common_top10"] == 0, "Mục 5.3 viết hai top-10 không có ai chung"
    assert s1["explanations"][0]["weaknesses"] and not s2["explanations"][0]["weaknesses"], \
        "Mục 5.1/5.2: #1 KB1 có điểm yếu, #1 KB2 không có"
    assert "Ít được ra sân ở CLB" in s1["explanations"][0]["notes"], "KB1: #1 phải có nhận xét ít được ra sân"
    assert f1["after"] is not None and f1["after"]["top1_rank"] > 1, "KB1: phải có điểm M1 làm đổi top-1"
    a, b = f1["stable"]["M1"]
    assert a < s1["sensitivity"]["current"] < b, "KB1: trọng số M1 hiện tại nằm trong khoảng ổn định"
    widths = {g: hi - lo for g, (lo, hi) in f2["stable"].items()}
    assert min(widths, key=widths.get) == "M1", "KB2: khoảng ổn định theo M1 phải hẹp nhất"
    assert f2["stable"]["M4"][1] == float(np.max(SENSITIVITY_GRID)), "KB2: top-1 giữ hạng tới W(M4) = 1"
    assert f1["vs"]["ga"] > f1["vs"]["best_ga"] and f1["vs"]["age_gap"] > 0, "KB1: #1 phải hơn đội ở C1 và trẻ hơn"
    w = f1["after"]["weight"]
    # Mục 5.4 diễn giải điểm đổi top-1 là "Hiệu quả ngay quan trọng gần gấp đôi Đầu tư dài hạn" (hai mục tiêu).
    assert 1.7 < w / (1 - w) < 2.0 and f1["after"]["leader_age"] > 25, "KB1: điểm đổi top-1 hoặc người thay đã đổi"
    assert "Rủi ro giảm phong độ, giá trị bán lại thấp" in s2["explanations"][0]["notes"], "KB2: nhận xét #1 đã đổi"


def _test_groups(tests: dict) -> dict:
    listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout
    counts = Counter(Path(line.split("::")[0]).stem.removeprefix("test_")
                     for line in listed.splitlines() if "::" in line)
    # collect_test_summary bỏ qua test_report_data.py nên chạy riêng tệp này để có kết quả của đủ mọi nhóm.
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_report_data.py"], cwd=ROOT,
                          capture_output=True, text=True)
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-1]
    m = re.search(r"(\d+) passed", tail)
    report_passed = int(m.group(1)) if m else 0
    total = sum(counts.values())
    passed = tests["passed"] + report_passed
    # Mục 5.6 viết rằng mọi ca kiểm thử đều đạt; build phải dừng nếu điều đó sai.
    assert tests["failed"] == 0 and passed == total, f"Kiểm thử chưa đạt hết: {passed}/{total}"
    return {"counts": dict(counts), "total": total, "passed": passed, "report_passed": report_passed}


def _recompute_ms(players: pd.DataFrame, repeats: int = 5) -> float:
    """Thời gian tính lại một lượt như khi người dùng đổi đầu vào (ràng buộc, AHP hai tầng, xếp hạng, độ nhạy)."""
    p = SCENARIOS["s1"]
    runs = []
    for _ in range(repeats):
        start = time.perf_counter()
        candidates, _ = apply_constraints(players, p.request)
        h = build_hierarchy(p.request, p.goals, p.judgements, p.excluded)
        goal_sensitivity(rank_candidates(candidates, h, p.request), h, SENSITIVITY_GOAL["s1"])
        runs.append(time.perf_counter() - start)
    return 1000 * float(np.median(runs))


def build_extra(players: pd.DataFrame, ctx: dict) -> dict:
    facts = {key: _scenario_facts(players, key, ctx) for key in SCENARIOS}
    _check_prose(ctx, facts["s1"], facts["s2"])
    grid = np.asarray(SENSITIVITY_GRID)
    return {
        "data": _data_facts(players),
        "catalog": _catalog_extra(players),
        "norm": _normalization_check(),
        "ahp_lecture": _ahp_lecture_extra(ctx["ahp_lecture"]),
        "ri_table": _ri_table(),
        "tree": _hierarchy_extra(),
        "incons": _inconsistency_example(),
        "relax": _relax_example(players),
        "worked": _worked_extra(players, ctx["worked"]),
        "ch5": {**facts, "stability": _stability_table(facts)},
        "tests": _test_groups(ctx["tests"]),
        "recompute_ms": _recompute_ms(players),
        "kb": {"strong": STRONG_THRESHOLD, "weak": WEAK_THRESHOLD, "n_saaty": len(SAATY_SCALE),
               "thin": THIN_SQUAD, "old": OLD_SQUAD_AGE, "young": YOUNG_SQUAD_AGE,
               "n_system": sum(c.system for c in CONSTRAINTS), "n_user": sum(not c.system for c in CONSTRAINTS),
               "n_goals": len(GOALS), "n_criteria": len(CRITERIA), "n_insight": len(INSIGHT_RULES),
               "n_suggest": len(SUGGESTION_RULES)},
        "requests": {key: p.request for key, p in SCENARIOS.items()},
        "pipeline": {
            "min_candidates": MIN_CANDIDATES, "sensitivity_top": SENSITIVITY_TOP, "agreement_top": AGREEMENT_TOP,
            "top_n": TOP_N, "grid_min": float(grid.min()), "grid_max": float(grid.max()),
            "rank_cap": SENSITIVITY_RANK_CAP, "grid_step": float(np.round(grid[1] - grid[0], 10)),
            "cr_threshold": CR_THRESHOLD, "clip": VALUE_CHANGE_CLIP, "min_minutes": MIN_MINUTES,
        },
    }


def _crop_screen(src: Path, dst: Path) -> None:
    height, boxes = SCREEN_CROPS[src.stem]
    img = mpimg.imread(src)[:, :, :3]
    # Hộp cắt được đo trên đúng bộ ảnh này; ảnh chụp lại có bố cục khác phải đo lại thay vì bị cắt lệch âm thầm.
    if img.shape[:2] != (height, SCREEN_WIDTH_PX):
        raise ValueError(f"{src}: kích thước {img.shape[1]}x{img.shape[0]} khác lúc đo hộp cắt, cần đo lại SCREEN_CROPS")
    parts = [img[top:bottom, left:right] for left, top, right, bottom in boxes]
    # Vạch xám giữa hai vùng ghép cho người đọc thấy phần giữa đã được lược bỏ.
    gap = np.ones((CROP_GAP_PX, parts[0].shape[1], 3), dtype=img.dtype)
    gap[CROP_GAP_PX // 2 - 1:CROP_GAP_PX // 2 + 1] = CROP_RULE_GRAY
    stacked = [parts[0]]
    for part in parts[1:]:
        stacked += [gap, part]
    mpimg.imsave(dst, np.vstack(stacked))


def _screens() -> dict[str, str]:
    files = sorted(SCREEN_DIR.glob("*.png"))
    if len(files) != N_SCREENS:
        raise FileNotFoundError(f"Cần {N_SCREENS} ảnh chụp trong {SCREEN_DIR}, đang có {len(files)}")
    SCREEN_CROP_DIR.mkdir(parents=True, exist_ok=True)
    out = {}
    for f in files:
        dst = SCREEN_CROP_DIR / f.name
        _crop_screen(f, dst)
        # Khoá bỏ tiền tố thứ tự: 01_loc.png → "loc"; đường dẫn tương đối với report/build (gốc đầu của --resource-path).
        out[f.stem.split("_", 1)[1]] = dst.relative_to(BUILD).as_posix()
    return out


def build_full_context() -> dict:
    players = load_players()
    ctx = build_context(players)
    figures = make_figures(players, FIG_DIR)
    ctx["fig"] = {name: Path(path).relative_to(BUILD).as_posix() for name, path in figures.items()}
    ctx["tests"] = collect_test_summary()
    ctx["screens"] = _screens()
    ctx["extra"] = build_extra(players, ctx)
    return ctx


# ---------------------------------------------------------------- render

def render_markdown(ctx: dict, template: Path = TEMPLATE) -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(template.parent)),
                             undefined=jinja2.StrictUndefined, keep_trailing_newline=True,
                             trim_blocks=True, lstrip_blocks=True)
    env.filters.update(num=fmt, short=short, vi_positions=vi_positions)
    env.globals.update(num=fmt, short=short, dec=DEC)
    return env.get_template(template.name).render(**ctx)


# ---------------------------------------------------------------- reference.docx

def _style(doc, name: str):
    # So khớp theo tên trong styles.xml: bảng ánh xạ tên của python-docx không biết tên viết hoa
    # như "Caption" của pandoc và rơi về tra theo style_id (đã bị khai tử).
    for style in doc.styles:
        if (style.element.name_val or "").lower() == name.lower():
            return style
    raise KeyError(name)


def _set_font(style) -> None:
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    # Thuộc tính *Theme ưu tiên hơn tên font cụ thể, phải xoá thì Times New Roman mới có hiệu lực.
    for attr in list(rfonts.attrib):
        del rfonts.attrib[attr]
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), FONT)


def _set_black(style) -> None:
    rpr = style.element.get_or_add_rPr()
    for color in rpr.findall(qn("w:color")):
        rpr.remove(color)
    style.font.color.rgb = RGBColor(0, 0, 0)


def _doc_defaults(doc) -> None:
    rpr = doc.styles.element.find(qn("w:docDefaults")).find(qn("w:rPrDefault")).find(qn("w:rPr"))
    rfonts = rpr.find(qn("w:rFonts"))
    for attr in list(rfonts.attrib):
        del rfonts.attrib[attr]
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), FONT)
    rpr.find(qn("w:lang")).set(qn("w:val"), "vi-VN")


def _paragraph(style, *, size=None, bold=None, italic=None, align=None, before=None, after=None,
               line=None, keep_next=None) -> None:
    if size is not None:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    pf = style.paragraph_format
    if align is not None:
        pf.alignment = align
    if before is not None:
        pf.space_before = Pt(before)
    if after is not None:
        pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if keep_next is not None:
        pf.keep_with_next = keep_next


def _border(tag: str) -> OxmlElement:
    el = OxmlElement(tag)
    for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "0"), ("w:color", "000000")):
        el.set(qn(k), v)
    return el


def _table_style(doc) -> None:
    style = _style(doc, "Table").element
    tblpr = style.find(qn("w:tblPr"))
    ind = tblpr.find(qn("w:tblInd"))
    # Thứ tự con của tblPr theo schema: jc, tblCellSpacing, tblInd, tblBorders...; Word báo lỗi file nếu sai thứ tự.
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "center")
    ind.addprevious(jc)
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_border(f"w:{edge}"))
    ind.addnext(borders)

    first_row = style.find(qn("w:tblStylePr"))
    rpr = OxmlElement("w:rPr")
    rpr.append(OxmlElement("w:b"))
    first_row.insert(0, rpr)
    tcpr = first_row.find(qn("w:tcPr"))
    shd = OxmlElement("w:shd")
    for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", TABLE_HEADER_FILL)):
        shd.set(qn(k), v)
    tcpr.find(qn("w:tcBorders")).addnext(shd)
    tcpr.find(qn("w:vAlign")).set(qn("w:val"), "center")


def _page_number_footer(section) -> None:
    section.different_first_page_header_footer = True
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for kind, text in (("begin", None), (None, "PAGE"), ("separate", None), (None, None), ("end", None)):
        run = p.add_run()
        if kind:
            fld = OxmlElement("w:fldChar")
            fld.set(qn("w:fldCharType"), kind)
            run._r.append(fld)
        elif text:
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = f" {text} "
            run._r.append(instr)
        else:
            run.text = "1"


def build_reference(path: Path) -> None:
    raw = subprocess.run([pypandoc.get_pandoc_path(), "--print-default-data-file", "reference.docx"],
                         check=True, capture_output=True).stdout
    doc = docx.Document(io.BytesIO(raw))

    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin, section.right_margin = Cm(3), Cm(2)
    # Bản tham chiếu của pandoc không có pgMar; schema yêu cầu đủ header/footer/gutter, thiếu thì Word coi là 0.
    section.header_distance = section.footer_distance = Cm(1.25)
    section.gutter = Cm(0)
    _page_number_footer(section)

    _doc_defaults(doc)
    normal = _style(doc, "Normal")
    _set_font(normal)
    J, C, L = WD_ALIGN_PARAGRAPH.JUSTIFY, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT
    _paragraph(normal, size=13, align=J, before=0, after=6, line=1.3)
    # pandoc đặt khoảng cách riêng cho các style thân bài; ép về giống Normal.
    _paragraph(_style(doc, "Body Text"), before=0, after=6)
    # Compact là style của ô bảng: cỡ 12, giãn dòng đơn, căn trái cho chữ (số được pandoc căn phải riêng).
    _paragraph(_style(doc, "Compact"), size=12, align=L, before=2, after=2, line=1.0)

    for level, size, before, after, align in ((1, 16, 12, 18, C), (2, 14, 12, 6, L), (3, 13, 10, 6, L)):
        st = _style(doc, f"Heading {level}")
        _set_font(st)
        _set_black(st)
        _paragraph(st, size=size, bold=True, italic=False, align=align, before=before, after=after, line=1.15)
    # Chương mới sang trang bằng thuộc tính của style: một đoạn ngắt trang riêng sẽ sinh trang trắng
    # mỗi khi trang trước vừa đầy.
    _style(doc, "Heading 1").paragraph_format.page_break_before = True
    toc = _style(doc, "TOC Heading")
    _set_font(toc)
    _set_black(toc)
    _paragraph(toc, size=16, bold=True, align=C, before=0, after=12)

    for name in ("Caption", "Image Caption", "Table Caption"):
        _paragraph(_style(doc, name), size=12, italic=True, align=C, line=1.15)
    _paragraph(_style(doc, "Image Caption"), before=3, after=12)
    _paragraph(_style(doc, "Table Caption"), before=6, after=3, keep_next=True)
    # Giãn dòng bội số kéo cao cả dòng chứa ảnh, nên đoạn chứa ảnh để giãn dòng đơn.
    for name in ("Figure", "Captioned Figure"):
        _paragraph(_style(doc, name), align=C, before=6, after=0, line=1.0)

    _table_style(doc)

    cover = doc.styles.add_style("Cover", WD_STYLE_TYPE.PARAGRAPH)
    cover.base_style = normal
    _paragraph(cover, size=14, bold=True, align=C, before=0, after=6, line=1.15)

    doc.save(path)


# ---------------------------------------------------------------- hậu xử lý .docx

def _cell_text(tc) -> str:
    return "".join(el.text or "" for el in tc.iter() if el.tag in (qn("w:t"), qn("m:t")))


def _text_twips(text: str, bold: bool) -> float:
    width = sum(UPPER_TWIPS if ch.isupper() else CHAR_TWIPS for ch in text)
    return width * (BOLD_FACTOR if bold else 1.0) + CELL_PAD_TWIPS


def _column_widths(table, total: int) -> list[int]:
    """Chia bề rộng cột theo thuật toán bảng tự động của CSS: mỗi cột tối thiểu vừa từ dài nhất, phần dư
    chia theo độ dài nội dung, nên cột số không bị ngắt giữa chữ số còn cột chữ dài nhận phần lớn chỗ."""
    rows = [[_cell_text(tc) for tc in tr.iter(qn("w:tc"))] for tr in table._tbl.iter(qn("w:tr"))]
    n = len(rows[0])
    lo = [max(_text_twips(word, i == 0) for i, row in enumerate(rows) for word in row[j].split() or [""])
          for j in range(n)]
    hi = [max(_text_twips(row[j], i == 0) for i, row in enumerate(rows)) for j in range(n)]
    if sum(hi) <= total:
        return [round(h * total / sum(hi)) for h in hi]
    if sum(lo) >= total:
        return [round(x * total / sum(lo)) for x in lo]
    spare = (total - sum(lo)) / (sum(hi) - sum(lo))
    return [round(a + (b - a) * spare) for a, b in zip(lo, hi)]


def fit_tables(path: Path) -> None:
    # pandoc chia cột theo số dấu gạch của dòng phân cách, nên cột số hẹp bị ngắt giữa chữ số (0.22|97).
    doc = docx.Document(str(path))
    section = doc.sections[-1]
    total = Emu(section.page_width - section.left_margin - section.right_margin).twips
    for table in doc.tables:
        widths = _column_widths(table, total)
        tblw = table._tbl.tblPr.find(qn("w:tblW"))
        tblw.set(qn("w:type"), "dxa")
        tblw.set(qn("w:w"), str(total))
        for col, w in zip(table._tbl.tblGrid.iter(qn("w:gridCol")), widths):
            col.set(qn("w:w"), str(w))
        for tr in table._tbl.iter(qn("w:tr")):
            for tc, w in zip(tr.iter(qn("w:tc")), widths):
                tcw = tc.get_or_add_tcPr().get_or_add_tcW()
                tcw.set(qn("w:type"), "dxa")
                tcw.set(qn("w:w"), str(w))
        # Word không có khoảng cách sau bảng; đoạn văn ngay sau bảng sẽ dính sát viền dưới.
        following = table._tbl.getnext()
        if following is not None and following.tag == qn("w:p"):
            Paragraph(following, table._parent).paragraph_format.space_before = Pt(6)
    doc.save(str(path))


def docx_from_markdown(md: Path, docx: Path) -> None:
    build_reference(REFERENCE)
    pypandoc.convert_file(str(md), "docx", outputfile=str(docx), extra_args=PANDOC_ARGS)
    fit_tables(docx)


# ---------------------------------------------------------------- main

def main() -> None:
    os.chdir(ROOT)
    BUILD.mkdir(parents=True, exist_ok=True)
    DOCX_OUT.parent.mkdir(parents=True, exist_ok=True)

    ctx = build_full_context()
    MD_OUT.write_text(render_markdown(ctx), encoding="utf-8")
    docx_from_markdown(MD_OUT, DOCX_OUT)
    print(f"{MD_OUT}\n{DOCX_OUT}")


if __name__ == "__main__":
    main()
