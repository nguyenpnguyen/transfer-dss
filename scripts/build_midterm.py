"""Báo cáo và slide giữa kỳ: trình bày dự án ở mức ~80%, mọi con số tính từ chính mã trong dss/ như bản cuối kỳ."""
import argparse
import os
import sys
from pathlib import Path

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from dss.data import load_players  # noqa: E402
from dss.knowledge import CRITERIA, FILTER_RULES, LEAGUES, POSITIONS, Request  # noqa: E402
from dss.models import CR_THRESHOLD  # noqa: E402
from build_report import (BUILD, CROP_GAP_PX, CROP_RULE_GRAY, SCREEN_CROPS, SCREEN_DIR,  # noqa: E402
                          SCREEN_WIDTH_PX, _ahp_lecture_extra, _crop_screen, docx_from_markdown, fmt, md_table,
                          render_markdown, short)
from build_slides import (BODY_PT, BOTTOM, CONTENT_W, GREEN, GREEN_TINT, LABEL_PT, LEAD_PT, MARGIN,  # noqa: E402
                          MSO_ANCHOR, MSO_SHAPE, MUTED, NAVY, NAVY_TINT, PALE, PP_ALIGN, SLIDE_W, STAT_PT, STEEL,
                          TITLE_H, TOP, WHITE, Deck, Inches, R, _app_constant, arrow, card, circle_number, f2, f3,
                          fill_tf, picture, shape, table, text)
from report_data import KIND_VI, _run_scenario, build_context, make_figures  # noqa: E402

TAB_LABELS = _app_constant("TAB_LABELS")

MIDTERM_TEMPLATE = Path("report/giua_ky.md.j2")
MIDTERM_DIR = Path("deliverables/giua_ky")
MIDTERM_BUILD = BUILD / "giua_ky"
MD_OUT = BUILD / "giua_ky.md"
REPORT_OUT = MIDTERM_DIR / "BaoCaoGiuaKy_TransferDSS.docx"
SLIDE_OUT = MIDTERM_DIR / "SlideGiuaKy_TransferDSS.pptx"

# Tỷ trọng theo khối lượng công việc ước tính, cộng lại 100; % tổng là trung bình có trọng số, nên không phụ thuộc
# vào việc chia hạng mục to hay nhỏ. Tên hạng mục ngắn để vừa một dòng trên slide; chi tiết nằm ở ghi chú.
PROGRESS = [
    ("Phân tích và thiết kế", 10, 100, "Quy trình Simon, kiến trúc 4 hệ con"),
    ("Hệ con dữ liệu", 10, 100, f"Thu thập, làm sạch {len(LEAGUES)} giải hàng đầu châu Âu"),
    ("Hệ con tri thức", 10, 100, f"{len(CRITERIA)} tiêu chí, {len(FILTER_RULES)} luật lọc, luật nhận xét"),
    ("Hệ con mô hình", 20, 100, "Chuẩn hoá, Trội, AHP, TOPSIS; đã kiểm chứng AHP với bài giảng"),
    ("Giao diện Streamlit", 15, 80, f"Khung {len(TAB_LABELS)} tab đã dựng, 3 tab đầu hoàn chỉnh"),
    ("So sánh với SAW", 5, 40, "Đã có hàm SAW, chưa có tab So sánh"),
    ("Phân tích độ nhạy", 10, 50, "Đã có hàm đổi trọng số, chưa có tab Độ nhạy"),
    ("Kiểm thử, kịch bản 2", 10, 60, "Kiểm thử đơn vị xong; kịch bản 2 chưa chạy"),
    ("Báo cáo, slide cuối kỳ", 10, 50, "Đã có dàn ý và phần lớn chương 1–3"),
]

PLAN = [
    ("Tuần 1", "Hoàn thiện tab So sánh: điểm SAW, hệ số Spearman, biểu đồ radar", "Thành viên 2"),
    ("Tuần 2", "Phân tích độ nhạy: tab Độ nhạy, khoảng ổn định của top-1; hoàn thiện tab Dữ liệu", "Thành viên 2"),
    ("Tuần 3", "Chạy kịch bản 2 (trung vệ trẻ), đánh giá kết quả, bổ sung kiểm thử", "Thành viên 1"),
    ("Tuần 4", "Viết báo cáo cuối kỳ, slide, kịch bản demo; tập dượt thuyết trình", "Cả nhóm"),
]

# Hình kết quả của các phần chưa làm: bản giữa kỳ không được dùng.
FORBIDDEN_FIGS = ["topsis_vs_saw_s1.png", "sensitivity_s1.png", "radar_s1.png", "topsis_s2.png"]
# Ảnh tab 4–6 thuộc phần chưa làm; ảnh cắt "03_xephang" của bản cuối kỳ còn cột hạng SAW và chỉ số đồng thuận.
FORBIDDEN_SCREENS = ["03_xephang", "04_sosanh", "05_donhay", "06_dulieu"]

# Toạ độ trên ảnh chụp gốc 03_xephang.png (rộng 1440): bảng xếp hạng, cột "Hạng SAW" (tính trong vùng bảng) và
# expander "Vì sao #1". Bỏ cột SAW cùng dải chỉ số Spearman/trùng top-10 nằm giữa bảng và expander.
RANKING_HEIGHT_PX, (RANKING_TABLE, _) = SCREEN_CROPS["03_xephang"]
RANKING_SAW_COLUMN = (765, 859)
RANKING_EXPANDER = (368, 800, 1372, 956)


def overall_progress() -> int:
    return round(sum(w * pct for _, w, pct, _ in PROGRESS) / sum(w for _, w, _, _ in PROGRESS))


def _rel(path: Path) -> str:
    # Đường dẫn ảnh tương đối với report/build, gốc đầu của --resource-path mà pandoc dùng.
    return Path(os.path.relpath(Path(path).resolve(), (ROOT / BUILD).resolve())).as_posix()


def _ranking_screen(src: Path, dst: Path) -> Path:
    shot = Image.open(src).convert("RGB")
    # Vùng cắt này là thứ duy nhất giấu cột hạng SAW; ảnh chụp lại có bố cục khác phải đo lại thay vì lộ âm thầm.
    if shot.size != (SCREEN_WIDTH_PX, RANKING_HEIGHT_PX):
        raise ValueError(f"{src}: kích thước {shot.width}x{shot.height} khác lúc đo vùng cắt, cần đo lại RANKING_*")
    table = shot.crop(RANKING_TABLE)
    expander = shot.crop(RANKING_EXPANDER)
    saw_left, saw_right = RANKING_SAW_COLUMN
    out = Image.new("RGB", (table.width, table.height + CROP_GAP_PX + expander.height), "white")
    out.paste(table.crop((0, 0, saw_left, table.height)), (0, 0))
    out.paste(table.crop((saw_right, 0, table.width, table.height)), (saw_left, 0))
    # Cùng quy ước với ảnh cắt của bản cuối kỳ: vạch xám đánh dấu phần đã lược bỏ.
    rule = round(CROP_RULE_GRAY * 255)
    out.paste((rule, rule, rule), (0, table.height + CROP_GAP_PX // 2 - 1, table.width, table.height + CROP_GAP_PX // 2 + 1))
    out.paste(expander, (0, table.height + CROP_GAP_PX))
    out.save(dst)
    return dst


def _screens(out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("loc", "ahp"):
        _crop_screen(next(SCREEN_DIR.glob(f"*_{name}.png")), out_dir / f"{name}.png")
    _ranking_screen(SCREEN_DIR / "03_xephang.png", out_dir / "xephang.png")
    return {name: _rel(out_dir / f"{name}.png") for name in ("loc", "ahp", "xephang")}


def _top10(ranked: pd.DataFrame) -> str:
    top = ranked.head(10)
    table = pd.DataFrame({
        "Hạng": top["rank"].astype(str), "Cầu thủ": top["name"], "CLB": top["current_club_name"],
        "Tuổi": [fmt(a, 1) for a in top["age"]], "Giá (tr €)": [short(v / 1e6) for v in top["market_value_in_eur"]],
        "C*": [fmt(c) for c in top["topsis"]],
        "Không bị trội": top["non_dominated"].map({True: "Có", False: "Không"}),
    })
    return md_table(table, text_cols=3, align=["right", "left", "left", "right", "right", "right", "center"])


def _scenario1(players: pd.DataFrame, full_s1: dict) -> dict:
    ranked, funnel, w, req = _run_scenario(players, "s1")
    top = ranked.iloc[0]
    return {
        "description": full_s1["description"],
        "position": POSITIONS[req.position], "budget": req.max_budget_m, "age_min": req.age_min,
        "age_max": req.age_max, "ideal_age": req.ideal_age, "min_minutes": req.min_minutes,
        "funnel": full_s1["funnel"], "n_candidates": len(ranked),
        "n_nondominated": int(ranked["non_dominated"].sum()),
        "top_removers": funnel.sort_values("Bị loại", ascending=False)["Luật"].head(2).tolist(),
        "spread_2_10": float(ranked["topsis"].iloc[1] - ranked["topsis"].iloc[9]),
        "top10": _top10(ranked),
        "top": [{"rank": int(r["rank"]), "name": r["name"], "club": r["current_club_name"],
                 "price_m": float(r["market_value_in_eur"]) / 1e6, "c": float(r["topsis"])}
                for _, r in ranked.head(10).iterrows()],
        "top1": {"name": top["name"], "club": top["current_club_name"], "c": float(top["topsis"])},
        "why1": full_s1["explanations"][0],
        "weights": dict(zip([c.code for c in CRITERIA], w.tolist())),
    }


def midterm_context(players: pd.DataFrame, fig_dir: Path) -> dict:
    """Chỉ đưa vào ngữ cảnh phần đã làm; kết quả phần còn lại để riêng ở "unfinished" cho kiểm tra lộ số liệu."""
    full = build_context(players)
    figures = make_figures(players, fig_dir)
    attack = full["ahp_defaults"]["Attack"]
    s1, s2 = full["s1"], full["s2"]
    return {
        "data": full["data"],
        # Bỏ cột tên biến nội bộ của bảng cuối kỳ: báo cáo giữa kỳ ngắn, người đọc chỉ cần mã, tên và loại.
        "criteria_table": md_table(pd.DataFrame({"Mã": [c.code for c in CRITERIA], "Tiêu chí": [c.name for c in CRITERIA],
                                                 "Loại": [KIND_VI[c.kind] for c in CRITERIA]}), text_cols=3),
        "rules_table": full["rules_table"],
        "defaults": Request(), "default_position": POSITIONS[Request().position],
        "n_leagues": len(LEAGUES), "n_tabs": len(TAB_LABELS),
        "n_criteria": len(CRITERIA), "n_rules": len(FILTER_RULES), "cr_threshold": CR_THRESHOLD,
        "ahp_lecture": {**full["ahp_lecture"], **_ahp_lecture_extra(full["ahp_lecture"])},
        "attack": attack,
        "s1": _scenario1(players, s1),
        "fig": {name: _rel(figures[name]) for name in ("process", "architecture")},
        "screens": _screens(Path(fig_dir) / "screens"),
        "progress": [{"item": i, "weight": w, "pct": p, "note": n} for i, w, p, n in PROGRESS],
        "overall": overall_progress(),
        "plan": [{"week": wk, "task": t, "owner": o} for wk, t, o in PLAN],
        "unfinished": {
            "s2_names": [e["name"] for e in s2["explanations"]],
            "s1_spearman": s1["spearman"],
            "s1_c4": (s1["sensitivity_c4"]["a"], s1["sensitivity_c4"]["b"]),
        },
    }


def forbidden_strings(ctx: dict) -> list[str]:
    u = ctx["unfinished"]
    a, b = u["s1_c4"]
    # Ba chữ số thập phân là chuỗi con của cách viết bốn chữ số, nên bắt được cả hai.
    return [*u["s2_names"], f"{u['s1_spearman']:.3f}", f"[{fmt(a, 2)}; {fmt(b, 2)}]"]


# ---------------------------------------------------------------- slide

def midterm_slide_facts(ctx: dict) -> dict:
    done = [p for p in ctx["progress"] if p["pct"] == 100]
    return {"n_leagues": len(LEAGUES), "tabs": [t.split(" · ", 1)[1] for t in TAB_LABELS],
            "n_done": len(done), "n_doing": len(ctx["progress"]) - len(done)}


def _image(ctx: dict, group: str, key: str) -> Path:
    return ROOT / BUILD / ctx[group][key]


def m01_cover(deck: Deck, ctx: dict, f: dict) -> list[str]:
    title = "Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá"
    slide = deck.new(title)
    band = shape(slide, MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, 4.55, NAVY)
    # Dải nền phải nằm dưới placeholder tiêu đề, nếu không sẽ che chữ.
    slide.shapes._spTree.remove(band._element)
    slide.shapes._spTree.insert(2, band._element)
    t = slide.shapes.title
    t.left, t.top, t.width, t.height = Inches(MARGIN), Inches(1.45), Inches(CONTENT_W), Inches(1.9)
    t.fill.background()
    t.text_frame.clear()
    fill_tf(t.text_frame, [R(title, bold=True, color=WHITE)], size=40, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    text(slide, MARGIN, 0.75, CONTENT_W, 0.5, [R("BÁO CÁO GIỮA KỲ · MÔN HỆ TRỢ GIÚP QUYẾT ĐỊNH", bold=True,
                                                 color=PALE)], size=18, margin=0)
    n = ctx["data"]["n_players"]
    text(slide, MARGIN, 3.45, CONTENT_W, 0.9,
         [R(f"Tiến độ khoảng {ctx['overall']}%: lọc bằng luật, trọng số AHP, xếp hạng TOPSIS trên {n} cầu thủ "
            f"của {f['n_leagues']} giải hàng đầu châu Âu", color=WHITE)], size=LEAD_PT, margin=0)
    text(slide, MARGIN, 4.95, 7.2, 1.8,
         ["Thành viên 1: …… — MSSV ……", "Thành viên 2: …… — MSSV ……", "Giảng viên hướng dẫn: ……"],
         size=BODY_PT, margin=0, after=10)
    text(slide, 6.6, 4.95, SLIDE_W - MARGIN - 6.6, 1.8,
         ["Trường Công nghệ Thông tin và Truyền thông", "Đại học Bách khoa Hà Nội", "Hà Nội, ……"],
         size=BODY_PT, color=MUTED, margin=0, after=10, align=PP_ALIGN.RIGHT)
    return [
        "Chào thầy và các bạn, nhóm em xin báo cáo giữa kỳ đề tài Hệ trợ giúp quyết định chuyển nhượng cầu thủ "
        "bóng đá.",
        f"Đến nay nhóm đã hoàn thành khoảng {ctx['overall']} phần trăm khối lượng công việc: hệ thống đã lọc, "
        "tính trọng số AHP và xếp hạng TOPSIS được trên dữ liệu thật.",
        "Em trình bày bài toán, dữ liệu, kiến trúc và tri thức; bạn thứ hai trình bày mô hình, giao diện, kết quả "
        "sơ bộ và tiến độ. Cuối cùng em trình bày kế hoạch phần còn lại.",
    ]


def m02_problem(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Bài toán chuyển nhượng")
    text(slide, MARGIN, TOP + 0.1, 7.2, 5.3, [
        [R("Người ra quyết định: ", bold=True), R("giám đốc thể thao, bộ phận tuyển trạch của CLB")],
        [R("Quyết định: ", bold=True), R("chọn cầu thủ cho một vị trí trong kỳ chuyển nhượng")],
        [R("Nửa cấu trúc: ", bold=True), R("tiêu chí đo được, nhưng mức quan trọng do người dùng đặt")],
        [R("Đa thuộc tính: ", bold=True), R("chọn một phương án trong tập ứng viên A = {A₁, …, Aₘ}")],
    ], size=BODY_PT, bullets=True, after=16)
    n, k, m = ctx["data"]["n_players"], ctx["n_criteria"], ctx["s1"]["n_candidates"]
    stats = [(str(n), "cầu thủ trong dữ liệu"), (str(k), "tiêu chí xung đột nhau"),
             (str(m), "ứng viên còn lại sau lọc (kịch bản 1)")]
    x, w, h, gap = 8.3, SLIDE_W - MARGIN - 8.3, 1.62, 0.22
    for i, (value, label) in enumerate(stats):
        y = TOP + 0.1 + i * (h + gap)
        card(slide, x, y, w, h, NAVY_TINT)
        text(slide, x + 0.25, y + 0.12, w - 0.5, 0.75, [R(value, bold=True, color=GREEN)], size=STAT_PT, margin=0,
             after=0)
        text(slide, x + 0.25, y + 0.88, w - 0.5, 0.65, [label], size=BODY_PT, margin=0, after=0)
    return [
        "Người ra quyết định là giám đốc thể thao cùng bộ phận tuyển trạch, cần chọn cầu thủ cho một vị trí còn thiếu.",
        f"Tập phương án lớn: dữ liệu có {n} cầu thủ, và ngay cả khi đã lọc theo nhu cầu của kịch bản 1 vẫn còn {m} "
        "ứng viên.",
        f"{k} tiêu chí lại xung đột nhau: cầu thủ ghi bàn tốt thường đắt, cầu thủ trẻ thì ít kinh nghiệm.",
        "Tiêu chí đo được nhưng mức quan trọng do người dùng tự đặt, nên đây là bài toán nửa cấu trúc, đúng phạm vi "
        "của hệ trợ giúp quyết định.",
    ]


def m03_goals(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Mục tiêu")
    k = ctx["n_criteria"]
    goals = [
        ("Đủ 4 hệ con của bài giảng", "Quản trị dữ liệu, tri thức, mô hình và hội thoại (tr. 158)"),
        ("Dùng phương pháp của môn", f"Bảng quyết định {k} tiêu chí: Hội, Loại bỏ dần, Trội, AHP, TOPSIS"),
        ("Theo 3 giai đoạn của Simon", "Tìm hiểu → phân tích → lựa chọn"),
        ("Kiểm chứng được", "Chạy lại ví dụ AHP của bài giảng, kiểm thử tự động"),
    ]
    w, h, gx, gy = (CONTENT_W - 0.3) / 2, 1.95, 0.3, 0.25
    for i, (head, body) in enumerate(goals):
        x, y = MARGIN + (i % 2) * (w + gx), TOP + 0.1 + (i // 2) * (h + gy)
        card(slide, x, y, w, h, NAVY_TINT)
        circle_number(slide, x + 0.25, y + 0.25, 0.6, str(i + 1))
        text(slide, x + 1.05, y + 0.22, w - 1.3, 0.5, [R(head, bold=True, color=NAVY)], size=LEAD_PT, margin=0,
             after=0)
        text(slide, x + 1.05, y + 0.78, w - 1.3, 1.1, [body], size=BODY_PT, margin=0, after=0)
    text(slide, MARGIN, TOP + 0.1 + 2 * h + 2 * gy + 0.05, CONTENT_W, 0.85, [
        [R("Mốc giữa kỳ: ", bold=True, color=GREEN),
         R("chạy trọn luồng lọc → AHP → TOPSIS trên dữ liệu thật, có giao diện cho ba bước đó")]],
        size=BODY_PT, margin=0)
    return [
        "Nhóm đặt bốn mục tiêu cho cả đề tài.",
        f"Hệ thống có đủ bốn hệ con theo bài giảng, và bài toán được mô hình hoá thành bảng quyết định {k} tiêu chí, "
        "giải bằng đúng các phương pháp của môn.",
        "Giao diện đi theo ba giai đoạn ra quyết định của Simon, và mọi kết quả phải kiểm chứng được.",
        "Mốc của giữa kỳ là chạy được trọn luồng lọc, AHP, TOPSIS trên dữ liệu thật; mốc này nhóm đã đạt.",
    ]


def m04_process_data(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Quy trình ra quyết định và dữ liệu")
    phases = [("Tìm hiểu", "Nhập nhu cầu ở thanh bên"), ("Phân tích", "Lọc ứng viên, so sánh cặp, AHP"),
              ("Lựa chọn", "Xếp hạng TOPSIS, giải thích")]
    fills = [NAVY, STEEL, GREEN]
    w, gap = (CONTENT_W - 0.3) / 3, 0.15
    for i, (phase, body) in enumerate(phases):
        x = MARGIN + i * (w + gap)
        kind = MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON
        shape(slide, kind, x, TOP + 0.05, w + (0.15 if i < 2 else 0), 0.65, fills[i],
              paras=[R(phase, bold=True, color=WHITE)], size=LEAD_PT, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.MIDDLE, after=0)
        text(slide, x + 0.1, TOP + 0.85, w - 0.2, 0.8, [body], size=BODY_PT, margin=0, after=0)
    d, miss = ctx["data"], ctx["data"]["missing"]
    y0 = TOP + 1.85
    text(slide, MARGIN, y0, CONTENT_W, 0.45, [R("Dữ liệu (Transfermarkt, Kaggle)", bold=True, color=NAVY)],
         size=LEAD_PT, margin=0, after=0)
    card(slide, MARGIN, y0 + 0.6, CONTENT_W, 2.0, GREEN_TINT)
    text(slide, MARGIN + 0.3, y0 + 0.8, CONTENT_W - 0.6, 1.7, [
        f"{d['n_players']} cầu thủ của {f['n_leagues']} giải hàng đầu châu Âu, sau khi làm sạch",
        f"Thiếu giá trị thị trường ({miss['market_value']}): loại, vì không so được với ngân sách",
        f"Thiếu hợp đồng ({miss['contract']}): lấy trung vị; thiếu biến động giá ({miss['value_change']}) "
        f"hay số trận đội tuyển ({miss['caps']}): coi là 0",
    ], size=BODY_PT, bullets=True, after=12)
    return [
        "Hệ thống đi theo ba giai đoạn ra quyết định của Simon: tìm hiểu, phân tích và lựa chọn.",
        "Ở giai đoạn tìm hiểu, người dùng nhập nhu cầu ở thanh bên; ở giai đoạn phân tích, hệ thống lọc ứng viên bằng "
        "luật và người dùng so sánh cặp các tiêu chí để có trọng số AHP; ở giai đoạn lựa chọn, hệ thống xếp hạng bằng "
        "TOPSIS.",
        f"Dữ liệu lấy từ bộ Transfermarkt trên Kaggle, gồm {d['n_players']} cầu thủ của {f['n_leagues']} giải hàng "
        "đầu châu Âu.",
        f"{miss['market_value']} cầu thủ thiếu giá trị thị trường bị loại; các ô thiếu khác được điền trung vị hoặc 0 "
        "để không loại oan ứng viên.",
    ]


def m05_architecture(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kiến trúc 4 hệ con")
    cx = SLIDE_W / 2
    card(slide, cx - 2.3, TOP, 4.6, 0.62, None, line=NAVY, paras=[R("Người ra quyết định", bold=True, color=NAVY)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=0)
    card(slide, cx - 3.8, TOP + 0.95, 7.6, 1.0, NAVY,
         paras=[R("Hệ con quản trị hội thoại", bold=True, color=WHITE),
                R(f"app.py: Streamlit, thanh bên + {len(f['tabs'])} tab", color=WHITE)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=2)
    arrow(slide, cx, TOP + 0.62, cx, TOP + 0.95)
    boxes = [
        ("Quản trị mô hình", "models.py, pipeline.py", "Chuẩn hoá, Trội, AHP, TOPSIS"),
        ("Quản trị tri thức", "knowledge.py", f"{ctx['n_criteria']} tiêu chí, {ctx['n_rules']} luật lọc, ma trận AHP"),
        ("Quản trị dữ liệu", "data.py", "Nạp, làm sạch, điền giá trị thiếu"),
    ]
    w, gap, y, h = (CONTENT_W - 0.5) / 3, 0.25, TOP + 2.35, 1.95
    for i, (head, module, body) in enumerate(boxes):
        x = MARGIN + i * (w + gap)
        card(slide, x, y, w, h, GREEN_TINT)
        text(slide, x + 0.2, y + 0.12, w - 0.4, h - 0.2, [R(head, bold=True, color=GREEN), R(module, bold=True,
                                                                                         color=NAVY), body],
             size=BODY_PT, margin=0, after=4)
        arrow(slide, cx + (x + w / 2 - cx) * 0.45, TOP + 1.95, x + w / 2, y)
    text(slide, MARGIN, BOTTOM - 0.62, CONTENT_W, 0.62,
         [R("Mô hình là hàm thuần trên NumPy: kiểm thử được độc lập với giao diện", italic=True, color=MUTED)],
         size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    return [
        "Kiến trúc theo đúng bốn hệ con của bài giảng ở trang 158, mỗi hệ con là một mô-đun Python.",
        f"Hệ con hội thoại là app.py, giao diện Streamlit gồm thanh bên và {len(f['tabs'])} tab, đứng giữa người dùng "
        "và ba hệ con còn lại.",
        f"Hệ con tri thức khai báo {ctx['n_criteria']} tiêu chí, {ctx['n_rules']} luật lọc và ma trận AHP mặc định "
        "dưới dạng dữ liệu; hệ con dữ liệu nạp, làm sạch và điền giá trị thiếu.",
        "Hệ con mô hình là các hàm thuần trên NumPy, nên nhóm kiểm thử được từng phương pháp mà không cần chạy giao "
        "diện.",
    ]


def m06_criteria_rules(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Tiêu chí và luật lọc")
    kind_vi = {"benefit": "Lợi ích", "cost": "Giá", "target": "Không đơn điệu"}
    rows = [["Mã", "Tiêu chí", "Loại"]] + [[c.code, c.name, kind_vi[c.kind]] for c in CRITERIA]
    table(slide, MARGIN, TOP + 0.05, [0.85, 3.9, 2.25], rows, row_h=0.5)
    x = 8.0
    top_removers = ctx["s1"]["top_removers"]
    text(slide, x, TOP + 0.1, SLIDE_W - MARGIN - x, BOTTOM - TOP - 0.1, [
        f"Hội: {ctx['n_rules']} luật lọc là ràng buộc cứng, phải thoả tất cả",
        "Loại bỏ dần: áp từng luật, ghi lại phễu lọc",
        f"Kịch bản 1: luật «{top_removers[0]}» loại nhiều nhất",
        "Tuổi: tốt nhất ở tuổi lý tưởng (hàm Gauss)",
        "Trội: đánh dấu ứng viên không bị trội, chỉ để tham khảo",
    ], size=BODY_PT, bullets=True, after=12)
    return [
        f"Bảng quyết định có {ctx['n_criteria']} tiêu chí thuộc đủ ba loại thuộc tính của bài giảng: lợi ích, giá và "
        "không đơn điệu.",
        "Giá trị thị trường và thời hạn hợp đồng là thuộc tính giá, vì hợp đồng càng ngắn thì càng dễ đàm phán; tuổi "
        "là thuộc tính không đơn điệu, tốt nhất ở tuổi lý tưởng do người dùng đặt.",
        f"Bước lọc dùng phương pháp Hội với {ctx['n_rules']} luật, áp dụng lần lượt theo kiểu Loại bỏ dần nên hệ "
        f"thống ghi được phễu lọc; ở kịch bản 1, luật «{top_removers[0]}» loại nhiều ứng viên nhất.",
        "Kiểm tra Trội chỉ đánh dấu để tham khảo, không loại ứng viên. Tiếp theo, bạn thứ hai trình bày phần mô hình.",
    ]


def m07_ahp_topsis(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("AHP và TOPSIS")
    thr = ctx["cr_threshold"]
    cards = [
        ("AHP: trọng số tiêu chí", ["So sánh cặp theo thang Saaty 1–9", "w: vectơ riêng ứng với λmax",
                                    f"CR = CI / RI, nhất quán khi CR < {f2(thr)}", "Mỗi vị trí có ma trận mặc định"]),
        ("TOPSIS: xếp hạng", ["Chuẩn hoá về [0, 1], v = r · w", "A*, A⁻: tốt nhất, tồi nhất theo cột",
                              "S*, S⁻: khoảng cách Euclid", "C* = S⁻ / (S*\u00a0+\u00a0S⁻), xếp giảm dần"]),
    ]
    w, gap, h = (CONTENT_W - 0.3) / 2, 0.3, 2.85
    for i, (head, lines) in enumerate(cards):
        x = MARGIN + i * (w + gap)
        card(slide, x, TOP + 0.05, w, h, NAVY_TINT)
        text(slide, x + 0.3, TOP + 0.2, w - 0.6, 0.5, [R(head, bold=True, color=NAVY)], size=LEAD_PT, margin=0,
             after=0)
        text(slide, x + 0.3, TOP + 0.85, w - 0.6, h - 0.9, lines, size=BODY_PT, bullets=True, after=10)
    lec = ctx["ahp_lecture"]
    y = TOP + h + 0.3
    card(slide, MARGIN, y, CONTENT_W, 1.35, GREEN_TINT)
    text(slide, MARGIN + 0.3, y + 0.15, CONTENT_W - 0.6, 1.1, [
        R("Kiểm chứng với ví dụ chọn nghề nghiệp của bài giảng (tr. 105–107)", bold=True, color=GREEN),
        f"Điểm tổng hợp lệch tối đa {fmt(lec['max_diff'])} so với slide, cùng thứ hạng {lec['ranking']}",
    ], size=BODY_PT, margin=0, after=8)
    return [
        "Trọng số lấy bằng AHP: người dùng so sánh từng cặp tiêu chí theo thang Saaty, trọng số là vectơ riêng ứng "
        "với giá trị riêng lớn nhất.",
        f"Độ nhất quán đo bằng CR bằng CI chia RI; ma trận được chấp nhận khi CR nhỏ hơn {f2(thr)}, nếu không giao "
        "diện cảnh báo.",
        "Xếp hạng dùng TOPSIS: chuẩn hoá, nhân trọng số, tìm phương án lý tưởng tốt nhất và tồi nhất, rồi xếp theo độ "
        "tương tự C sao.",
        f"Để chắc phần cài đặt đúng, nhóm chạy lại ví dụ chọn nghề nghiệp của bài giảng: điểm lệch tối đa "
        f"{fmt(lec['max_diff'])} do slide làm tròn trung gian, thứ hạng trùng khớp.",
    ]


def m08_interface(deck: Deck, ctx: dict, f: dict) -> list[str]:
    tabs = f["tabs"]
    d = ctx["defaults"]
    slide = deck.new("Giao diện hiện tại",
                     kicker=f"Ảnh chụp: nhu cầu mặc định ({ctx['default_position'].lower()}, "
                            f"≤ {short(d.max_budget_m)} tr €)")
    top, label_h = TITLE_H + 0.1, 0.34
    lw = 7.0
    text(slide, MARGIN, top, lw, label_h, [R(f"Thanh bên + tab {tabs[0]}", bold=True, color=NAVY)], size=LABEL_PT,
         margin=0, after=0, align=PP_ALIGN.CENTER)
    pic = picture(slide, _image(ctx, "screens", "loc"), MARGIN, top + label_h, lw, 4.3, border=True, valign="top")
    y_note = (pic.top + pic.height) / 914400 + 0.15
    text(slide, MARGIN, y_note, lw, 6.85 - y_note, [
        [R(f"Khung {len(tabs)} tab đã dựng; ", bold=True, color=GREEN),
         R(f"{tabs[3]}, {tabs[4]}, {tabs[5]} đang hoàn thiện")]], size=BODY_PT, margin=0, after=0)
    rx, rw = MARGIN + lw + 0.3, CONTENT_W - lw - 0.3
    rh = (6.85 - top - 0.1) / 2
    for i, (key, label) in enumerate([("ahp", f"Tab {tabs[1]}"), ("xephang", f"Tab {tabs[2]}")]):
        y = top + i * (rh + 0.1)
        text(slide, rx, y, rw, label_h, [R(label, bold=True, color=NAVY)], size=LABEL_PT, margin=0, after=0,
             align=PP_ALIGN.CENTER)
        picture(slide, _image(ctx, "screens", key), rx, y + label_h, rw, rh - label_h, border=True)
    return [
        f"Giao diện dùng Streamlit, khung {len(tabs)} tab đã dựng xong, ba tab đầu đã hoàn chỉnh.",
        f"Tab {tabs[0]} hiện phễu lọc theo từng luật và danh sách ứng viên kèm cột Trội; mọi thay đổi ở thanh bên được "
        "tính lại ngay.",
        f"Tab {tabs[1]} có các thanh trượt so sánh cặp và hiện ngay lambda max, CI, CR; tab {tabs[2]} cho bảng TOPSIS "
        "và phần giải thích vì sao ứng viên đứng đầu.",
        f"Ba tab {tabs[3]}, {tabs[4]} và {tabs[5]} thuộc phần còn lại, em sẽ nói ở slide tiến độ.",
    ]


def m09_results(deck: Deck, ctx: dict, f: dict) -> list[str]:
    s1 = ctx["s1"]
    slide = deck.new("Kết quả sơ bộ: kịch bản 1", kicker=s1["description"])
    rows = [["Hạng", "Cầu thủ", "CLB", "Giá (tr €)", "C*"]] + [
        [str(r["rank"]), r["name"], r["club"], short(r["price_m"]), fmt(r["c"])] for r in s1["top"][:5]]
    widths = [0.95, 2.8, 2.8, 1.45, 1.2]
    table(slide, MARGIN, TOP + 0.05, widths, rows, row_h=0.55, highlight=1,
          align=[PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    why = s1["why1"]
    y = TOP + 0.05 + 6 * 0.55 + 0.3
    text(slide, MARGIN, y, sum(widths), BOTTOM - y, [
        [R(f"Vì sao {s1['top1']['name']} đứng đầu: ", bold=True, color=GREEN),
         R(f"mạnh ở {', '.join(why['strengths']).lower()}, yếu ở {', '.join(why['weaknesses']).lower()}")],
    ], size=BODY_PT, margin=0)
    x = MARGIN + sum(widths) + 0.3
    w = SLIDE_W - MARGIN - x
    stats = [(str(s1["n_candidates"]), f"ứng viên còn lại từ {ctx['data']['n_players']}"),
             (f3(ctx["attack"]["cr"]), f"CR ma trận tiền đạo < {f2(ctx['cr_threshold'])}"),
             (f"{s1['n_nondominated']}/{s1['n_candidates']}", "ứng viên không bị trội")]
    h, gap = 1.62, 0.22
    for i, (value, label) in enumerate(stats):
        yy = TOP + 0.05 + i * (h + gap)
        card(slide, x, yy, w, h, NAVY_TINT)
        text(slide, x + 0.2, yy + 0.12, w - 0.4, 0.75, [R(value, bold=True, color=GREEN)], size=36, margin=0,
             after=0)
        text(slide, x + 0.2, yy + 0.88, w - 0.4, 0.7, [label], size=BODY_PT, margin=0, after=0)
    top1 = s1["top1"]
    return [
        f"Kịch bản 1 là một CLB tầm trung cần tiền đạo, ngân sách tối đa {s1['budget']} triệu euro, tuổi từ "
        f"{short(s1['age_min'])} đến {short(s1['age_max'])}.",
        f"Phễu lọc giữ lại {s1['n_candidates']} trong {ctx['data']['n_players']} cầu thủ; ma trận AHP mặc định cho "
        f"tiền đạo có CR bằng {f3(ctx['attack']['cr'])}, nhất quán.",
        f"TOPSIS xếp {top1['name']} của {top1['club']} đứng đầu với C sao bằng {fmt(top1['c'])}; hệ thống giải thích "
        f"cầu thủ này mạnh ở {', '.join(why['strengths']).lower()}.",
        f"Các ứng viên từ hạng 2 đến hạng 10 chỉ cách nhau {f3(s1['spread_2_10'])} điểm, nên bước tiếp theo là kiểm "
        "tra độ nhạy và đối chiếu với SAW trước khi đề xuất.",
    ]


def m10_progress(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Tiến độ hiện tại")
    rows = ctx["progress"]
    lx, lw, bx, bw, px = MARGIN, 3.35, MARGIN + 3.45, 3.3, MARGIN + 6.9
    rh = (BOTTOM - TOP - 0.1) / len(rows)
    for i, p in enumerate(rows):
        y = TOP + 0.1 + i * rh
        text(slide, lx, y, lw, rh, [p["item"]], size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
        bar_h = 0.32
        by = y + (rh - bar_h) / 2
        shape(slide, MSO_SHAPE.RECTANGLE, bx, by, bw, bar_h, PALE)
        shape(slide, MSO_SHAPE.RECTANGLE, bx, by, bw * p["pct"] / 100, bar_h, GREEN if p["pct"] == 100 else STEEL)
        text(slide, px, y, 0.95, rh, [R(f"{p['pct']}%", bold=True, color=GREEN if p["pct"] == 100 else STEEL)],
             size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.RIGHT, margin=0, after=0)
    x = 8.7
    w = SLIDE_W - MARGIN - x
    card(slide, x, TOP + 0.1, w, 3.0, NAVY_TINT)
    text(slide, x + 0.2, TOP + 0.25, w - 0.4, 1.4, [R(f"{ctx['overall']}%", bold=True, color=GREEN)], size=72,
         align=PP_ALIGN.CENTER, margin=0, after=0)
    text(slide, x + 0.25, TOP + 1.75, w - 0.5, 1.25, ["khối lượng đã hoàn thành, tính theo tỷ trọng công việc"],
         size=BODY_PT, align=PP_ALIGN.CENTER, margin=0, after=0)
    legend_y = TOP + 3.45
    for i, (fill, label) in enumerate([(GREEN, f"Đã xong: {f['n_done']} hạng mục"),
                                       (STEEL, f"Đang làm: {f['n_doing']} hạng mục")]):
        yy = legend_y + i * 0.6
        shape(slide, MSO_SHAPE.RECTANGLE, x + 0.1, yy + 0.1, 0.3, 0.3, fill)
        text(slide, x + 0.55, yy, w - 0.6, 0.5, [label], size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    done = ", ".join(p["item"].lower() for p in rows if p["pct"] == 100)
    ui = next(p for p in rows if p["item"].startswith("Giao diện"))
    return [
        f"Tính theo tỷ trọng khối lượng của từng hạng mục, nhóm đã hoàn thành khoảng {ctx['overall']} phần trăm.",
        f"{f['n_done']} hạng mục đã xong hẳn: {done}.",
        f"Giao diện đạt {ui['pct']} phần trăm vì khung đã dựng và ba tab đầu đã hoàn chỉnh.",
        "Phần còn lại tập trung vào so sánh với SAW, phân tích độ nhạy, tab Dữ liệu, kịch bản 2 và báo cáo cuối kỳ; "
        "các hàm tính toán đã có, chủ yếu còn thiếu giao diện và phần đánh giá.",
        "Kế hoạch chi tiết cho các việc này, bạn thứ nhất sẽ trình bày tiếp.",
    ]


def m11_plan(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kế hoạch và phân công")
    rows = [["Thời gian", "Công việc", "Phụ trách"]] + [[p["week"], p["task"], p["owner"]] for p in ctx["plan"]]
    table(slide, MARGIN, TOP + 0.05, [1.5, 8.0, 2.6], rows, row_h=0.78)
    y = TOP + 0.05 + 5 * 0.78 + 0.15
    text(slide, MARGIN, y, CONTENT_W, 0.5, [
        [R("Đã làm — ", bold=True, color=NAVY),
         R("Thành viên 1: dữ liệu, tri thức · Thành viên 2: mô hình, giao diện")]], size=BODY_PT, margin=0, after=0)
    card(slide, MARGIN, BOTTOM - 0.72, CONTENT_W, 0.72, GREEN,
         paras=[R("Cảm ơn thầy và các bạn đã lắng nghe — mời đặt câu hỏi", bold=True, color=WHITE)],
         size=LEAD_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=0)
    return [
        *[f"{p['week']}, {p['owner'].lower()} sẽ {p['task'][0].lower()}{p['task'][1:]}." for p in ctx["plan"]],
        "Phân công giữ như từ đầu, thành viên 1 phụ trách dữ liệu và tri thức, thành viên 2 phụ trách mô hình và giao "
        "diện; nhóm em xin cảm ơn và mong nhận câu hỏi, góp ý của thầy và các bạn.",
    ]


MIDTERM_SLIDES = [
    (m01_cover, "TV1"), (m02_problem, "TV1"), (m03_goals, "TV1"), (m04_process_data, "TV1"),
    (m05_architecture, "TV1"), (m06_criteria_rules, "TV1"), (m07_ahp_topsis, "TV2"), (m08_interface, "TV2"),
    (m09_results, "TV2"), (m10_progress, "TV2"), (m11_plan, "TV1"),
]


def build_midterm_deck(ctx: dict, facts: dict):
    deck = Deck()
    for build, presenter in MIDTERM_SLIDES:
        sentences = build(deck, ctx, facts)
        deck.notes(deck.slides[-1], presenter, sentences)
    assert len(deck.slides) == len(MIDTERM_SLIDES) == 11
    return deck.prs


def build_midterm_report(ctx: dict) -> Path:
    MD_OUT.write_text(render_markdown(ctx, MIDTERM_TEMPLATE), encoding="utf-8")
    docx_from_markdown(MD_OUT, REPORT_OUT)
    return REPORT_OUT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only", action="store_true", help="chỉ dựng báo cáo Word")
    args = parser.parse_args()
    os.chdir(ROOT)
    MIDTERM_DIR.mkdir(parents=True, exist_ok=True)
    ctx = midterm_context(load_players(), MIDTERM_BUILD)
    print(build_midterm_report(ctx))
    if not args.report_only:
        build_midterm_deck(ctx, midterm_slide_facts(ctx)).save(SLIDE_OUT)
        print(SLIDE_OUT)


if __name__ == "__main__":
    main()
