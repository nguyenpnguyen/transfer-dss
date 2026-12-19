"""Dựng báo cáo Word: template Jinja2 → Markdown → pandoc → .docx, mọi con số tính từ chính mã trong dss/."""
import io
import os
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import replace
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
from dss.knowledge import (CRITERIA, CRITERION_CODES, DEFAULT_PAIRWISE, FILTER_RULES, INSIGHT_RULES,  # noqa: E402
                           POSITIONS, SAATY_SCALE, STRONG_THRESHOLD, VALUE_CHANGE_CLIP, WEAK_THRESHOLD, Request,
                           apply_filters, suggest_relaxation)
from dss.models import (CR_THRESHOLD, RANDOM_INDEX, ahp, gaussian_target, minmax, rank_desc,  # noqa: E402
                        reweight, topsis)
from dss.pipeline import (AGREEMENT_TOP, MIN_CANDIDATES, SENSITIVITY_GRID, SENSITIVITY_RANK_CAP,  # noqa: E402
                          SENSITIVITY_TOP, TOP_N, rank_candidates, sensitivity, topsis_saw_agreement)
from report_data import (DEC, FINAL_REPORT_TEST_IGNORES, LECTURE_ALTERNATIVES, LECTURE_CRITERIA,  # noqa: E402
                         SCENARIOS, build_context, collect_test_summary, make_figures)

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
# Ảnh chụp toàn trang cao tới 2271 px: đặt nguyên ảnh ở cỡ chữ còn đọc được thì mỗi ảnh chiếm gần trọn một trang, nên
# chỉ giữ vùng mang thông tin, dạng (cao ảnh gốc, [(trái, trên, phải, dưới), ...]). Thanh bên, tiêu đề và thanh tab
# giống nhau ở mọi tab nên chỉ giữ ở ảnh đầu (chú thích hình đã nêu tên tab). Các tab còn lại chỉ giữ phần minh hoạ
# cho mục 4.5: tab AHP giữ ba hàng thanh trượt đầu và dòng λmax, CI, CR; tab Xếp hạng giữ năm dòng đầu của bảng, hai
# chỉ số đồng thuận và expander "Vì sao #1"; tab So sánh giữ radar, bỏ bảng số liệu gốc bên dưới.
SCREEN_CROPS = {
    "01_loc": (1335, [(0, 80, 1372, 878)]),
    "02_ahp": (1727, [(368, 245, 1372, 645), (368, 1448, 1372, 1526)]),
    "03_xephang": (2271, [(368, 245, 1372, 513), (368, 715, 1372, 956)]),
    "04_sosanh": (1133, [(368, 238, 1372, 773)]),
    "05_donhay": (1047, [(368, 238, 1372, 852)]),
    "06_dulieu": (1192, [(368, 245, 1372, 706)]),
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
# Ngân sách của ví dụ gợi ý nới lỏng ở mục 3.1; cùng giá trị với ca kiểm thử giao diện tương ứng.
RELAX_EXAMPLE_BUDGET_M = 0.1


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

def _scenario(players: pd.DataFrame, key: str):
    _, req = SCENARIOS[key]
    candidates, funnel = apply_filters(players, req)
    w = ahp(DEFAULT_PAIRWISE[req.position]).weights
    return rank_candidates(candidates, w, req.ideal_age), funnel, w, req


def _data_facts(players: pd.DataFrame, ranked1: pd.DataFrame) -> dict:
    excluded = set(players["position"].unique()) - set(POSITIONS)
    assert excluded == {"Goalkeeper"}, f"Vị trí ngoài phạm vi không mong đợi: {excluded}"
    vc = players["value_change_1y_pct"]
    top = players.loc[vc.idxmax()]
    lo, hi = VALUE_CHANGE_CLIP
    # Thang C5 nếu không chặn, đúng như hệ thống chuẩn hoá trên ứng viên kịch bản 1 (thiếu thì bằng 0).
    vc1 = ranked1["value_change_1y_pct"].fillna(0)
    return {
        "n_goalkeepers": int((players["position"] == "Goalkeeper").sum()),
        "n_outfield": int(players["position"].isin(POSITIONS).sum()),
        "vc_max": float(vc.max()),
        "vc_max_from_m": float(top["market_value_1y_ago_eur"]) / 1e6,
        "vc_max_to_m": float(top["market_value_in_eur"]) / 1e6,
        "n_clipped": int(((vc < lo) | (vc > hi)).sum()),
        "s1_vc_max": float(vc1.max()), "s1_vc_min": float(vc1.min()),
        "s1_r_at_hi_unclipped": float((hi - vc1.min()) / (vc1.max() - vc1.min())),
        "contract_median": float(players["contract_years_left"].median()),
        "n_expired": int((players["contract_years_left"] <= 0).sum()),
        "n_moved": int((players["club"].notna() & players["current_club_name"].notna()
                        & (players["club"] != players["current_club_name"])).sum()),
        "n_zero_ga": int((players["ga_per90"] == 0).sum()),
    }


def _worked_extra(ranked1: pd.DataFrame, w: np.ndarray, req: Request, worked: dict) -> dict:
    five = ranked1.head(5)
    names = list(five["name"])
    assert names == worked["names"], "Ví dụ tính tay lệch với report_data"
    X = five[[c.column for c in CRITERIA]].to_numpy(dtype=float)
    R = np.asarray(worked["raw_R"])
    V = R * w
    best, worst = V.max(axis=0), V.min(axis=0)
    C = np.asarray(worked["raw_C"])
    saw = np.asarray(worked["raw_saw"])
    lo, hi = VALUE_CHANGE_CLIP
    ages = X[:, CRITERION_CODES.index("C3")]
    sigma = float(np.std(ages, ddof=1))

    x_table = pd.DataFrame({
        "Cầu thủ": names,
        "C1": [short(v) for v in X[:, 0]], "C2": [short(v) for v in X[:, 1]], "C3": [short(v) for v in X[:, 2]],
        "C4 (tr €)": [short(v / 1e6) for v in X[:, 3]], "C5 (%)": [short(v) for v in X[:, 4]],
        "C6 (năm)": [short(v) for v in X[:, 5]], "C7": [short(v) for v in X[:, 6]],
    })
    # Gộp bước 4–5 và bước xếp hạng vào một bảng: chuỗi X → R → V → A*/A⁻ → S*/S⁻ → C* → hạng vẫn đủ mà bớt một bảng.
    distances = pd.DataFrame(
        zip(names, map(fmt, np.linalg.norm(V - best, axis=1)), map(fmt, np.linalg.norm(V - worst, axis=1)),
            map(fmt, C), map(str, rank_desc(C))),
        columns=["Cầu thủ", "S*", "S⁻", "C*", "Hạng"])
    # Cột "Hạng" đứng ngay sau cột điểm của nó; tiêu đề ngắn để bảng 7 cột không phải ngắt dòng ở tiêu đề.
    compare = pd.DataFrame(
        zip(names, map(fmt, C), map(str, rank_desc(C)), map(fmt, saw), map(str, rank_desc(saw)),
            map(fmt, five["topsis"]), map(str, five["rank"])),
        columns=["Cầu thủ", "C* ví dụ", "Hạng", "d SAW ví dụ", "Hạng", "C* toàn bộ", "Hạng"])
    clipped = [{"name": n, "raw": float(raw), "clipped": float(cl)}
               for n, raw, cl in zip(names, five["value_change_1y_pct"], five["value_trend_pct"])
               if pd.notna(raw) and not lo <= raw <= hi]
    imputed = [{"name": n, "fields": f} for n, f in zip(names, five["imputed"]) if f]
    full_R = five[[f"r_{c}" for c in CRITERION_CODES]].to_numpy(dtype=float)
    example_rank = rank_desc(C)
    differs = [i for i in range(len(names)) if example_rank[i] != five["rank"].iloc[i]]
    _check_worked_prose(R, example_rank, differs, rank_desc(saw))
    return {
        "x_table": md_table(x_table), "distances": md_table(distances), "compare": md_table(compare),
        "X": X.tolist(), "R": R.tolist(), "V": V.tolist(), "best": best.tolist(), "worst": worst.tolist(),
        "s_best": np.linalg.norm(V - best, axis=1).tolist(), "s_worst": np.linalg.norm(V - worst, axis=1).tolist(),
        "C": C.tolist(), "rank": example_rank.tolist(), "saw": saw.tolist(), "saw_rank": rank_desc(saw).tolist(),
        "full_R": full_R.tolist(), "differs": differs,
        "sigma_age": sigma, "z_age": ((ages - req.ideal_age) / sigma).tolist(), "ideal_age": req.ideal_age,
        "x_min": X.min(axis=0).tolist(), "x_max": X.max(axis=0).tolist(),
        "clipped": clipped, "imputed": imputed,
        "s1_c1_min": float(ranked1["ga_per90"].min()), "s1_c1_max": float(ranked1["ga_per90"].max()),
        "s1_c4_min_m": float(ranked1["market_value_in_eur"].min()) / 1e6,
        "s1_c4_max_m": float(ranked1["market_value_in_eur"].max()) / 1e6,
    }


def _check_worked_prose(R: np.ndarray, example_rank: np.ndarray, differs: list[int], saw_rank: np.ndarray) -> None:
    # Văn bản mục 3.7 diễn giải các sự kiện này bằng lời; nếu dữ liệu đổi thì build phải dừng để viết lại.
    c1, c2, c4, c5, c6 = (CRITERION_CODES.index(c) for c in ("C1", "C2", "C4", "C5", "C6"))
    assert R[0, c1] == 1 and R[0, c2] == 1 and R[0, c4] == 0, "Hồ sơ cầu thủ #1 trong ví dụ đã đổi"
    assert R[3, c1] == 0 and R[3, c4] == 1 and R[3, c5] == 1, "Hồ sơ cầu thủ #4 trong ví dụ đã đổi"
    assert example_rank[0] == 1 and example_rank[3] == len(example_rank), "Đầu/cuối bảng xếp hạng ví dụ đã đổi"
    assert differs, "Ví dụ năm cầu thủ phải có thứ tự khác bảng xếp hạng thật (mục 3.7 nêu điều này)"
    saw_first = int(np.argmin(saw_rank))
    if saw_first != int(np.argmin(example_rank)):
        assert (R[saw_first, [c4, c5, c6]] == 1).all() and R[saw_first, c2] < 1, "Hồ sơ người đứng đầu SAW đã đổi"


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


def _ahp_defaults_extra(defaults: dict) -> dict:
    results = {pos: ahp(DEFAULT_PAIRWISE[pos]) for pos in POSITIONS}
    for pos, r in results.items():
        assert round(r.cr, DEC) == defaults[pos]["cr"], f"CR mặc định của {pos} lệch với report_data"
    table = pd.DataFrame({"Mã": list(CRITERION_CODES), "Tiêu chí": [c.name for c in CRITERIA]})
    for pos, label in POSITIONS.items():
        table[label] = [fmt(w) for w in results[pos].weights]
    for name, attr in (("λmax", "lambda_max"), ("CR", "cr")):
        table.loc[len(table)] = [name, ""] + [fmt(getattr(results[pos], attr)) for pos in POSITIONS]
    codes = list(CRITERION_CODES)
    return {
        "table": md_table(table, text_cols=2),
        "weights": {pos: r.weights.tolist() for pos, r in results.items()},
        "max_weight": float(max(r.weights.max() for r in results.values())),
        "max_cr": float(max(r.cr for r in results.values())),
        "n_pairs": len(codes) * (len(codes) - 1) // 2,
    }


def _ri_table() -> str:
    ns = range(1, 10)
    df = pd.DataFrame([["RI"] + [short(RANDOM_INDEX[n]) for n in ns]], columns=["n"] + [str(n) for n in ns])
    return md_table(df)


def _relax_example(players: pd.DataFrame) -> dict:
    req = replace(Request(), max_budget_m=RELAX_EXAMPLE_BUDGET_M)
    _, funnel = apply_filters(players, req)
    worst = funnel.loc[funnel["Bị loại"].idxmax()]
    s = suggest_relaxation(players, req)
    # Mục 3.1 dùng ví dụ này để chỉ ra luật loại nhiều nhất không phải luật nên nới.
    assert s.remaining < MIN_CANDIDATES and s.rule is not None and s.rule.label != worst["Luật"], \
        "Ví dụ gợi ý nới lỏng ở mục 3.1 đã đổi"
    return {"budget": RELAX_EXAMPLE_BUDGET_M, "remaining": s.remaining, "rule": s.rule.label,
            "recovered": s.recovered, "worst": worst["Luật"], "worst_removed": int(worst["Bị loại"])}


def _default_dominance(players: pd.DataFrame) -> dict:
    """Số ứng viên không bị trội ở tab 1 với nhu cầu mặc định, đúng trạng thái của ảnh chụp Hình 4.2."""
    req = Request()
    candidates, _ = apply_filters(players, req)
    ranked = rank_candidates(candidates, ahp(DEFAULT_PAIRWISE[req.position]).weights, req.ideal_age)
    return {"n": len(candidates), "nd": int(ranked["non_dominated"].sum())}


def _catalog_extra(players: pd.DataFrame) -> dict:
    catalog = data_catalog(players)
    missing = catalog.set_index("Cột")["Số giá trị thiếu"]
    by_code = {c.code: int(missing[c.column]) for c in CRITERIA}
    assert [code for code, n in by_code.items() if n] == ["C4"], "Mục 4.2 viết chỉ C4 còn thiếu sau khi làm sạch"
    return {"n_columns": len(catalog), "missing": by_code}


R_COLS = [f"r_{c}" for c in CRITERION_CODES]


def _top10_table(ranked: pd.DataFrame) -> str:
    top = ranked.head(10)
    df = pd.DataFrame({
        "Hạng": top["rank"].astype(str), "Cầu thủ": top["name"], "CLB": top["current_club_name"],
        "Giá (tr €)": [short(v / 1e6) for v in top["market_value_in_eur"]],
        "C*": [fmt(c) for c in top["topsis"]], "Hạng SAW": top["saw_rank"].astype(str),
    })
    return md_table(df, align=["right", "left", "left"] + ["right"] * 3)


def _scenario_facts(ranked: pd.DataFrame, funnel: pd.DataFrame, w: np.ndarray, req: Request) -> dict:
    top10 = ranked.head(10)
    by_saw = ranked.sort_values(["saw_rank", "name"], kind="stable")
    saw_top = by_saw.iloc[0]
    # Thiếu hụt có trọng số (1 − r)·w: SAW bù trừ tuyến tính phần này, còn TOPSIS bình phương nó trong S*.
    deficiency = (1 - saw_top[R_COLS].to_numpy(dtype=float)) * w
    gap = (top10["saw_rank"] - top10["rank"]).abs()
    far = top10.loc[gap.idxmax()]
    rho, overlap = topsis_saw_agreement(ranked)
    saw_top10 = set(by_saw.index[:AGREEMENT_TOP])
    heaviest = int(np.argmax(w))

    j4 = CRITERION_CODES.index("C4")
    sens = sensitivity(ranked, w, "C4")
    beyond = [g for g in sens.table.index if g > sens.stable[1] + 1e-9]
    after = None
    if beyond:
        g = float(min(beyond))
        scores = topsis(ranked[R_COLS].to_numpy(dtype=float), reweight(w, j4, g))
        leader = ranked.iloc[int(np.argmax(scores))]
        after = {"weight": g, "top1_rank": int(sens.table.loc[g].iloc[0]), "leader": leader["name"],
                 "leader_price_m": float(leader["market_value_in_eur"]) / 1e6}

    removed = dict(zip(funnel["Luật"], funnel["Bị loại"].astype(int)))
    return {
        "top10_table": _top10_table(ranked),
        "top": [{"name": r["name"], "club": r["current_club_name"], "age": float(r["age"]),
                 "price_m": float(r["market_value_in_eur"]) / 1e6, "c": float(r["topsis"]),
                 "saw_rank": int(r["saw_rank"]), "r": [float(r[c]) for c in R_COLS]}
                for _, r in ranked.head(3).iterrows()],
        "c_first": float(top10["topsis"].iloc[0]), "c_tenth": float(top10["topsis"].iloc[-1]),
        "c_min": float(ranked["topsis"].min()),
        "n_nd_top10": int(top10["non_dominated"].sum()), "n_nd": int(ranked["non_dominated"].sum()),
        "share_median_top10": float(top10["minutes_share"].median()),
        "saw_top": {"name": saw_top["name"], "rank": int(saw_top["rank"]), "r": [float(saw_top[c]) for c in R_COLS],
                    "price_m": float(saw_top["market_value_in_eur"]) / 1e6,
                    "worst_code": CRITERION_CODES[int(np.argmax(deficiency))]},
        "far": {"name": far["name"], "rank": int(far["rank"]), "saw_rank": int(far["saw_rank"]),
                "r": [float(far[c]) for c in R_COLS]},
        "rho": rho, "overlap": overlap,
        "both_top10": [n for pid, n in zip(top10.index, top10["name"]) if pid in saw_top10],
        "heaviest": CRITERION_CODES[heaviest],
        "heaviest_r_min_top10": float(top10[R_COLS[heaviest]].min()),
        "price_max_top10": float(top10["market_value_in_eur"].max()) / 1e6,
        "weights": w.tolist(), "request": req, "removed": removed,
        "c4_current": float(w[j4]), "c4_after": after,
    }


def _stability(runs: dict) -> dict:
    stable = {key: {c: sensitivity(ranked, w, c).stable for c in CRITERION_CODES} for key, (ranked, w) in runs.items()}
    rows = []
    for j, c in enumerate(CRITERIA):
        row = [c.code]
        for key, (_, w) in runs.items():
            a, b = stable[key][c.code]
            row += [fmt(w[j]), f"[{fmt(a, 2)}; {fmt(b, 2)}]"]
        rows.append(row)
    columns = ["Tiêu chí", "w (KB1)", "Khoảng ổn định (KB1)", "w (KB2)", "Khoảng ổn định (KB2)"]
    return {"table": md_table(pd.DataFrame(rows, columns=columns)), "ranges": stable}


def _recompute_ms(players: pd.DataFrame, repeats: int = 5) -> float:
    """Thời gian tính lại một lượt như khi người dùng đổi đầu vào (lọc, AHP, xếp hạng, độ nhạy một tiêu chí)."""
    _, req = SCENARIOS["s1"]
    runs = []
    for _ in range(repeats):
        start = time.perf_counter()
        candidates, _ = apply_filters(players, req)
        w = ahp(DEFAULT_PAIRWISE[req.position]).weights
        sensitivity(rank_candidates(candidates, w, req.ideal_age), w, "C4")
        runs.append(time.perf_counter() - start)
    return 1000 * float(np.median(runs))


def _test_groups(tests: dict) -> dict:
    listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q",
                             *[f"--ignore={p}" for p in FINAL_REPORT_TEST_IGNORES]], cwd=ROOT,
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
    # Mục 5.5 viết rằng mọi ca kiểm thử đều đạt; build phải dừng nếu điều đó sai.
    assert tests["failed"] == 0 and passed == total, f"Kiểm thử chưa đạt hết: {passed}/{total}"
    return {"counts": dict(counts), "total": total, "passed": passed, "report_passed": report_passed}


def _check_ch5_prose(s1: dict, s2: dict, stable: dict, explanations: dict) -> None:
    # Chương 5 diễn giải các sự kiện này bằng lời; nếu dữ liệu đổi thì build phải dừng để viết lại.
    c1_name = CRITERIA[0].name
    e1, e2 = explanations["s1"], explanations["s2"]
    assert e1[0]["strengths"] == [c1_name], "KB1: #1 phải chỉ mạnh ở C1"
    assert len(e1[2]["strengths"]) == max(len(e["strengths"]) for e in e1), "KB1: #3 phải nhiều điểm mạnh nhất"
    assert "Ít được ra sân ở CLB" in e1[2]["notes"], "KB1: #3 phải có nhận xét ít được ra sân"
    assert c1_name in e2[0]["weaknesses"], "KB2: #1 phải yếu ở C1"
    assert "Mới bứt phá mùa này, phong độ cần kiểm chứng thêm" in e2[0]["notes"], "KB2: nhận xét của #1 đã đổi"
    assert s1["n_nd_top10"] == s2["n_nd_top10"] == 10, "Mục 5.1 và 5.6 viết cả top-10 hai kịch bản không bị trội"
    assert s1["saw_top"]["rank"] != 1 and s1["saw_top"]["worst_code"] == "C1", "Người đứng đầu SAW ở KB1 đã đổi"
    assert s1["far"]["r"][0] >= STRONG_THRESHOLD, "KB1: người lệch xa nhất phải mạnh ở C1"
    assert s2["saw_top"]["rank"] == 1, "KB2: TOPSIS và SAW phải cùng người đứng đầu"
    assert s1["heaviest"] == "C1" and s2["heaviest"] == "C2", "Tiêu chí nặng nhất theo vị trí đã đổi"
    assert s2["heaviest_r_min_top10"] >= STRONG_THRESHOLD > s1["heaviest_r_min_top10"], \
        "KB2 top-10 phải cùng mạnh ở tiêu chí nặng nhất, KB1 thì không"
    assert s2["removed"]["Ngân sách"] < s2["removed"]["Độ tuổi"], "KB2: tuổi phải chặt hơn ngân sách"
    assert s1["c4_after"] is not None and s1["c4_after"]["top1_rank"] > 1, "KB1: phải có điểm C4 làm đổi top-1"
    # Mục 5.3 viết top-1 đổi giữa cận trên ổn định b và điểm lưới kế tiếp, tức tăng thêm hơn (b − w) so với hiện tại.
    assert s1["c4_current"] < stable["s1"]["C4"][1] < s1["c4_after"]["weight"], \
        "KB1: trọng số C4 hiện tại, cận trên ổn định và điểm đổi top-1 phải tăng dần"
    w1 = dict(zip(CRITERION_CODES, s1["weights"]))
    for code in ("C1", "C2"):
        a, b = stable["s1"][code]
        # Lưới độ nhạy chứa trọng số hiện tại làm tròn 10 chữ số, nên cận dưới có thể nhỉnh hơn w một chút.
        assert 0 < a <= w1[code] + 1e-9 and w1[code] < a + 0.05, f"KB1: trọng số {code} phải sát cận dưới khoảng ổn định"
    assert stable["s1"]["C4"][0] == 0.0, "KB1: top-1 phải giữ hạng với mọi trọng số C4 thấp hơn hiện tại"
    grid_max = float(np.max(SENSITIVITY_GRID))
    for code in ("C5", "C6"):
        assert stable["s2"][code] == (0.0, grid_max), f"KB2: {code} phải ổn định trên cả lưới"
    for code in ("C2", "C3"):
        a, b = stable["s2"][code]
        assert b - a >= grid_max / 2, f"KB2: khoảng ổn định của {code} phải rộng"
    w2 = s2["weights"]
    assert int(np.argmin(w2)) == CRITERION_CODES.index("C1"), "KB2: C1 phải có trọng số nhỏ nhất (hậu vệ)"


def _chapter5_extra(players: pd.DataFrame, ctx: dict) -> dict:
    facts, runs = {}, {}
    for key in SCENARIOS:
        ranked, funnel, w, req = _scenario(players, key)
        facts[key] = _scenario_facts(ranked, funnel, w, req)
        runs[key] = (ranked, w)
        # Số liệu kịch bản trong report_data (ctx.sX) và ở đây phải là cùng một lần chạy.
        assert facts[key]["top"][0]["name"] == ctx[key]["sensitivity_c4"]["top1"], f"{key} lệch với report_data"
        assert round(facts[key]["rho"], DEC) == ctx[key]["spearman"] and facts[key]["overlap"] == ctx[key]["overlap"]
    stability = _stability(runs)
    for key in SCENARIOS:
        # Mục 5.3 lấy khoảng ổn định của C4 từ report_data còn điểm đổi top-1 từ đây; hai nguồn phải cùng một lưới.
        sens = ctx[key]["sensitivity_c4"]
        assert np.allclose((sens["a"], sens["b"]), stability["ranges"][key]["C4"]), f"{key}: khoảng ổn định C4 lệch"
    _check_ch5_prose(facts["s1"], facts["s2"], stability["ranges"],
                     {key: ctx[key]["explanations"] for key in SCENARIOS})
    return {**facts, "stability": stability["table"], "stable": stability["ranges"]}


def build_extra(players: pd.DataFrame, ctx: dict) -> dict:
    ranked1, funnel1, w1, req1 = _scenario(players, "s1")
    grid = np.asarray(SENSITIVITY_GRID)
    return {
        "catalog": _catalog_extra(players),
        "kb": {"strong": STRONG_THRESHOLD, "weak": WEAK_THRESHOLD, "n_filter": len(FILTER_RULES),
               "n_insight": len(INSIGHT_RULES), "n_saaty": len(SAATY_SCALE), "n_criteria": len(CRITERIA),
               "attack": DEFAULT_PAIRWISE["Attack"].tolist(),
               "fixed_rules": [r.label for r in FILTER_RULES if r.relax is None]},
        "relax": _relax_example(players),
        "default_dominance": _default_dominance(players),
        "ch5": _chapter5_extra(players, ctx),
        "tests": _test_groups(ctx["tests"]),
        "recompute_ms": _recompute_ms(players),
        "data": _data_facts(players, ranked1),
        "worked": _worked_extra(ranked1, w1, req1, ctx["worked"]),
        "norm": _normalization_check(),
        "ahp_lecture": _ahp_lecture_extra(ctx["ahp_lecture"]),
        "ahp_defaults": _ahp_defaults_extra(ctx["ahp_defaults"]),
        "ri_table": _ri_table(),
        "defaults": Request(),
        "requests": {key: req for key, (_, req) in SCENARIOS.items()},
        "s1_funnel": [{"rule": r["Luật"], "left": int(r["Còn lại"]), "removed": int(r["Bị loại"])}
                      for r in funnel1.to_dict("records")],
        "s1_nondominated": int(ranked1["non_dominated"].sum()),
        "pipeline": {
            "min_candidates": MIN_CANDIDATES, "sensitivity_top": SENSITIVITY_TOP, "agreement_top": AGREEMENT_TOP,
            "top_n": TOP_N, "grid_min": float(grid.min()), "grid_max": float(grid.max()), "rank_cap": SENSITIVITY_RANK_CAP,
            "grid_step": float(np.round(grid[1] - grid[0], 10)),
            "cr_threshold": CR_THRESHOLD, "clip": VALUE_CHANGE_CLIP,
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
