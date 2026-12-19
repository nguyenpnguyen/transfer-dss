"""Dựng slide thuyết trình (.pptx) và kịch bản demo (.md) từ cùng ngữ cảnh số liệu với báo cáo, để ba sản phẩm khớp nhau."""
import ast
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE,
                            XL_TICK_LABEL_POSITION)
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.lang import MSO_LANGUAGE_ID
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from build_report import BUILD, build_full_context, fmt, short  # noqa: E402
from dss.data import load_players  # noqa: E402
from dss.knowledge import (CRITERIA, DEFAULT_PAIRWISE, LEAGUES, POSITIONS, SAATY_SCALE, Request,  # noqa: E402
                           apply_filters)
from dss.models import ahp  # noqa: E402
from dss.pipeline import rank_candidates, sensitivity, topsis_saw_agreement  # noqa: E402
from report_data import PALETTE, PROCESS_STEPS, PROCESS_TABS, SCENARIOS, SENS_RANK_CAP, _run_scenario  # noqa: E402

PPTX_OUT = Path("deliverables/Slide_TransferDSS.pptx")
DEMO_OUT = Path("deliverables/KichBanDemo.md")
APP = ROOT / "app.py"
README = Path("README.md")
CHECKLIST_HEADING = "## Kiểm tra trước buổi thuyết trình"

FOOTER = "Hệ trợ giúp quyết định chuyển nhượng cầu thủ"
DEMO_NOTE = "Chuyển sang demo trực tiếp (~7 phút) — xem KichBanDemo.md"

SLIDE_W, SLIDE_H = 13.333, 7.5
MARGIN = 0.6
CONTENT_W = SLIDE_W - 2 * MARGIN
TITLE_H = 1.0
TOP = 1.3
BOTTOM = 6.75
FONT = "Arial"

NAVY, GREEN, INK = "1F3A5F", "2E7D32", "222222"
MUTED, LINE, WHITE = "5B6675", "C9D3DE", "FFFFFF"
NAVY_TINT, GREEN_TINT = "EEF2F7", "EAF4EA"
SKY, STEEL, PALE = "7FA7CF", "3E6C97", "C9D6E3"
# Một màu cho mỗi vị trí, dùng chung ở mọi biểu đồ để người xem không phải đọc lại chú giải.
POS_COLOR = {"Attack": NAVY, "Midfield": SKY, "Defender": GREEN}

TITLE_PT, BODY_PT, LEAD_PT, STAT_PT, LABEL_PT, CHART_PT, FOOTER_PT = 30, 20, 22, 44, 16, 14, 12
AXIS_TITLE_PT = 18

TEST_GROUPS = {"models": "Mô hình", "knowledge": "Tri thức", "data": "Dữ liệu", "pipeline": "Điều khiển",
               "app": "Hội thoại", "report_data": "Báo cáo"}


# ---------------------------------------------------------------- định dạng số (dấu chấm thập phân như báo cáo, app)

def f2(x: float) -> str:
    return f"{x:.2f}"


def f3(x: float) -> str:
    return f"{x:.3f}"


def saaty_label(v: float) -> str:
    # Cùng cách hiển thị với thanh trượt trong app.py.
    return f"1/{round(1 / v)}" if v < 1 else str(int(v))


# ---------------------------------------------------------------- số liệu cho slide và demo

def _app_source() -> str:
    return APP.read_text(encoding="utf-8")


def _app_constant(name: str):
    # Đọc hằng số bằng ast thay vì import app.py, vì import sẽ chạy cả giao diện Streamlit.
    tree = ast.parse(_app_source())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def _top_rows(ranked: pd.DataFrame, n: int = 5) -> list[dict]:
    return [{"rank": int(r["rank"]), "name": r["name"], "club": r["current_club_name"], "age": float(r["age"]),
             "price_m": float(r["market_value_in_eur"]) / 1e6, "c": float(r["topsis"]), "saw_rank": int(r["saw_rank"])}
            for _, r in ranked.head(n).iterrows()]


def _label(ranked: pd.DataFrame, pid) -> str:
    # Nhãn của ô chọn cầu thủ trong tab So sánh (player_label trong app.py).
    return f"{ranked.loc[pid, 'name']} ({ranked.loc[pid, 'current_club_name']})"


def demo_facts(players: pd.DataFrame, ctx: dict) -> dict:
    """Giá trị app hiển thị ở từng bước demo, tính bằng chính các hàm app.py gọi, theo đúng thứ tự thao tác."""
    tab_labels = _app_constant("TAB_LABELS")
    compare_default = _app_constant("COMPARE_DEFAULT")

    default_req = Request()
    default_cands, _ = apply_filters(players, default_req)
    default_ranked = rank_candidates(default_cands, ahp(DEFAULT_PAIRWISE[default_req.position]).weights,
                                     default_req.ideal_age)
    picks = list(default_ranked.index[:compare_default])

    out = {"tabs": tab_labels, "default": default_req, "scenarios": {}}
    for key in SCENARIOS:
        ranked, funnel, w, req = _run_scenario(players, key)
        assert ranked["name"].iloc[0] == ctx[key]["sensitivity_c4"]["top1"], f"{key}: top-1 lệch với báo cáo"
        res = ahp(DEFAULT_PAIRWISE[req.position])
        rho, overlap = topsis_saw_agreement(ranked)
        sens = sensitivity(ranked, w, "C4")
        out["scenarios"][key] = {
            "req": req, "ranked": ranked, "top": _top_rows(ranked, compare_default),
            "n": len(ranked), "removed": dict(zip(funnel["Luật"], funnel["Bị loại"].astype(int))),
            "lambda_max": res.lambda_max, "ci": res.ci, "cr": res.cr, "rho": rho, "overlap": overlap,
            "c4_weight": float(w[list(c.code for c in CRITERIA).index("C4")]), "c4_stable": sens.stable,
            "c4_table": sens.table,
        }

    # Tab So sánh giữ các cầu thủ đã chọn nếu họ vẫn là ứng viên và chỉ chọn lại khi còn dưới 2 người
    # (app.py), nên sau khi đổi ngân sách sang kịch bản 1, ô chọn không tự hiện đúng top-3.
    s1 = out["scenarios"]["s1"]["ranked"]
    kept = [pid for pid in picks if pid in set(s1.index)]
    if len(kept) < len(picks) and len(kept) < 2:
        kept = list(s1.index[:compare_default])
    wanted = list(s1.index[:compare_default])
    out["compare_shown"] = [_label(s1, pid) for pid in kept]
    out["compare_add"] = [_label(s1, pid) for pid in wanted if pid not in kept]
    out["compare_remove"] = [_label(s1, pid) for pid in kept if pid not in wanted]

    # Bước minh hoạ CR ≥ 0.10 diễn ra sau kịch bản 2, khi 21 thanh trượt đang mang ma trận mặc định của hậu vệ.
    req2 = out["scenarios"]["s2"]["req"]
    base = DEFAULT_PAIRWISE[req2.position]
    edits = {(0, 1): 9.0, (1, 2): 9.0, (0, 2): 1 / 9}
    assert all(any(np.isclose(v, s) for s in SAATY_SCALE) for v in edits.values()), "Giá trị không có trên thanh trượt"
    bad = base.astype(float).copy()
    for (i, j), v in edits.items():
        bad[i, j], bad[j, i] = v, 1 / v
    res_bad = ahp(bad)
    cands2, _ = apply_filters(players, req2)
    ranked_bad = rank_candidates(cands2, res_bad.weights, req2.ideal_age)
    out["inconsistent"] = {
        "edits": [{"label": f"C{i + 1} so với C{j + 1}", "key": f"ahp_{i}_{j}", "from": saaty_label(float(base[i, j])),
                   "to": saaty_label(v)} for (i, j), v in edits.items()],
        "cr": res_bad.cr, "top1": ranked_bad["name"].iloc[0],
    }
    out["c1_vs_c2_attack"] = saaty_label(float(DEFAULT_PAIRWISE["Attack"][0, 1]))
    return out


def slide_facts(players: pd.DataFrame, ctx: dict) -> dict:
    e = ctx["extra"]
    outfield = players[players["position"].isin(POSITIONS)]
    by_league = pd.crosstab(outfield["league"], outfield["position"])[list(POSITIONS)]
    by_league = by_league.loc[by_league.sum(axis=1).sort_values().index]
    s1_removed = {r["rule"]: r["removed"] for r in e["s1_funnel"]}
    return {
        "by_league": by_league,
        "demo": demo_facts(players, ctx),
        "s1_removed": s1_removed,
        "n_leagues": len(LEAGUES),
    }


# ---------------------------------------------------------------- nguyên tố vẽ

def rgb(hexstr: str) -> RGBColor:
    return RGBColor.from_string(hexstr)


def R(text: str, **opts) -> tuple[str, dict]:
    return text, opts


# Khoảng trắng không ngắt quanh dấu so sánh và đơn vị để "CR ≥ 0.10", "w = 0.0607", "30 tr €" không bị tách dòng.
NO_BREAK = {" = ": "\u00a0=\u00a0", " ≥ ": "\u00a0≥\u00a0", " ≤ ": "\u00a0≤\u00a0", "≥ ": "≥\u00a0", "≤ ": "≤\u00a0",
            " ∈ ": "\u00a0∈\u00a0", " €": "\u00a0€", " · ": "\u00a0·\u00a0", " < ": "\u00a0<\u00a0"}


def _run(p, text: str, *, size=BODY_PT, bold=False, italic=False, color=INK) -> None:
    for old, new in NO_BREAK.items():
        text = text.replace(old, new)
    run = p.add_run()
    run.text = text
    font = run.font
    font.name, font.size, font.bold, font.italic = FONT, Pt(size), bold, italic
    font.color.rgb = rgb(color)
    font.language_id = MSO_LANGUAGE_ID.VIETNAMESE


def _bullet(p, color=GREEN, indent=0.3) -> None:
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(Inches(indent)))
    pPr.set("indent", str(-Inches(indent)))
    clr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(clr, qn("a:srgbClr")).set("val", color)
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", FONT)
    etree.SubElement(pPr, qn("a:buChar")).set("char", "•")


def fill_tf(tf, paras, *, size=BODY_PT, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
            bullets=False, after=6, margin=0.05, line=None) -> None:
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = anchor
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(after)
        if line:
            p.line_spacing = line
        for text, opts in ([para] if isinstance(para, tuple) else [(para, {})] if isinstance(para, str) else para):
            _run(p, text, size=opts.get("size", size), bold=opts.get("bold", bold), italic=opts.get("italic", False),
                 color=opts.get("color", color))
        if bullets:
            _bullet(p)


def text(slide, x, y, w, h, paras, **kw):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    fill_tf(box.text_frame, paras, **kw)
    return box


def shape(slide, kind, x, y, w, h, fill, *, line=None, radius=None, paras=None, **kw):
    sp = slide.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
    # LibreOffice bỏ qua effectLst rỗng và vẫn vẽ bóng theo p:style của theme; xoá p:style để hai trình chiếu giống nhau.
    style = sp._element.find(qn("p:style"))
    if style is not None:
        sp._element.remove(style)
    if radius is not None:
        sp.adjustments[0] = radius
    if fill:
        sp.fill.solid()
        sp.fill.fore_color.rgb = rgb(fill)
    else:
        sp.fill.background()
    if line:
        sp.line.color.rgb = rgb(line)
        sp.line.width = Pt(1.25)
    else:
        sp.line.fill.background()
    if paras is not None:
        fill_tf(sp.text_frame, paras, **kw)
    return sp


def card(slide, x, y, w, h, fill=NAVY_TINT, **kw):
    return shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill, radius=0.06, **kw)


def circle_number(slide, x, y, d, label, fill=GREEN):
    return shape(slide, MSO_SHAPE.OVAL, x, y, d, d, fill, paras=[R(label, bold=True, color=WHITE)],
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, size=BODY_PT, margin=0, after=0)


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=2.0):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    etree.SubElement(ln, qn("a:tailEnd"), type="triangle", w="med", len="med")
    return c


def picture(slide, path: Path, x, y, w, h, *, border=False, valign="middle"):
    """Đặt ảnh vừa khung (x, y, w, h) và giữ nguyên tỉ lệ; căn giữa theo chiều ngang."""
    with Image.open(path) as im:
        pw, ph = im.size
    scale = min(w / pw, h / ph)
    iw, ih = pw * scale, ph * scale
    top = y + (h - ih) / 2 if valign == "middle" else y
    pic = slide.shapes.add_picture(str(path), Inches(x + (w - iw) / 2), Inches(top), Inches(iw), Inches(ih))
    if border:
        pic.line.color.rgb = rgb(LINE)
        pic.line.width = Pt(1)
    return pic


def table(slide, x, y, widths, rows, *, row_h=0.46, size=BODY_PT, align=None, highlight=None):
    n_rows, n_cols = len(rows), len(widths)
    align = align or [PP_ALIGN.LEFT] * n_cols
    frame = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y), Inches(sum(widths)), Inches(row_h * n_rows))
    tbl = frame.table
    tbl.first_row, tbl.horz_banding = True, False
    for j, w in enumerate(widths):
        tbl.columns[j].width = Inches(w)
    for i in range(n_rows):
        tbl.rows[i].height = Inches(row_h)
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid()
            if i == 0:
                cell.fill.fore_color.rgb = rgb(NAVY)
            else:
                cell.fill.fore_color.rgb = rgb(GREEN_TINT if highlight == i else (WHITE if i % 2 else NAVY_TINT))
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = align[j]
            _run(p, str(value), size=size, bold=i == 0 or highlight == i, color=WHITE if i == 0 else INK)
    return tbl


def _style_chart(chart, title: str | None = None) -> None:
    chart.font.name = FONT
    chart.font.size = Pt(CHART_PT)
    chart.font.color.rgb = rgb(INK)
    if title:
        chart.has_title = True
        tf = chart.chart_title.text_frame
        tf.text = title
        for run in tf.paragraphs[0].runs:
            run.font.size, run.font.bold, run.font.name = Pt(LABEL_PT), True, FONT
            run.font.color.rgb = rgb(INK)
    else:
        chart.has_title = False


def _axis_title(axis, title: str) -> None:
    axis.has_title = True
    tf = axis.axis_title.text_frame
    tf.text = title
    for run in tf.paragraphs[0].runs:
        run.font.size, run.font.bold, run.font.name = Pt(AXIS_TITLE_PT), False, FONT
        run.font.color.rgb = rgb(INK)


def _quiet_axis(axis, *, gridlines: bool) -> None:
    axis.format.line.color.rgb = rgb(LINE)
    axis.has_major_gridlines = gridlines
    if gridlines:
        axis.major_gridlines.format.line.color.rgb = rgb("E1E6EC")
    axis.tick_labels.font.size = Pt(CHART_PT)
    axis.tick_labels.font.color.rgb = rgb(INK)


# ---------------------------------------------------------------- khung slide

class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(SLIDE_W), Inches(SLIDE_H)
        self.layout = self.prs.slide_layouts[5]  # "Title Only": tiêu đề là placeholder nên hiện trong dàn ý
        self.slides = []

    def new(self, title: str, *, kicker: str | None = None):
        slide = self.prs.slides.add_slide(self.layout)
        t = slide.shapes.title
        t.left, t.top, t.width, t.height = 0, 0, Inches(SLIDE_W), Inches(TITLE_H)
        t.fill.solid()
        t.fill.fore_color.rgb = rgb(NAVY)
        tf = t.text_frame
        tf.clear()
        fill_tf(tf, [R(title, bold=True, color=WHITE)], size=TITLE_PT, anchor=MSO_ANCHOR.MIDDLE, margin=MARGIN, after=0)
        if kicker:
            text(slide, SLIDE_W - MARGIN - 5.2, 0.18, 5.2, 0.64, [R(kicker, color=PALE)], size=LABEL_PT,
                 align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE, after=0)
        self._footer(slide)
        self.slides.append(slide)
        return slide

    def _footer(self, slide) -> None:
        text(slide, MARGIN, 6.98, 8.0, 0.35, [R(FOOTER, color=MUTED)], size=FOOTER_PT, anchor=MSO_ANCHOR.MIDDLE, after=0)
        box = text(slide, SLIDE_W - MARGIN - 1.5, 6.98, 1.5, 0.35, [], size=FOOTER_PT, align=PP_ALIGN.RIGHT,
                   anchor=MSO_ANCHOR.MIDDLE, after=0)
        p = box.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.RIGHT
        # Trường slidenum thay vì số viết sẵn: nhóm thêm hay đổi thứ tự slide thì số trang vẫn đúng.
        fld = etree.SubElement(p._p, qn("a:fld"), id="{5C6F0F8B-6D3A-4C51-9A47-2B7D0E9F1A11}", type="slidenum")
        rpr = etree.SubElement(fld, qn("a:rPr"), lang="vi-VN", sz=str(FOOTER_PT * 100))
        etree.SubElement(etree.SubElement(rpr, qn("a:solidFill")), qn("a:srgbClr"), val=MUTED)
        etree.SubElement(rpr, qn("a:latin"), typeface=FONT)
        etree.SubElement(fld, qn("a:t")).text = str(len(self.prs.slides))

    @staticmethod
    def notes(slide, presenter: str, sentences: list[str]) -> None:
        slide.notes_slide.notes_text_frame.text = "\n".join([f"[{presenter}]"] + sentences)


# ---------------------------------------------------------------- nội dung từng slide

def s01_cover(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá")
    band = shape(slide, MSO_SHAPE.RECTANGLE, 0, 0, SLIDE_W, 4.55, NAVY)
    slide.shapes._spTree.remove(band._element)
    slide.shapes._spTree.insert(2, band._element)
    t = slide.shapes.title
    t.left, t.top, t.width, t.height = Inches(MARGIN), Inches(1.45), Inches(CONTENT_W), Inches(1.9)
    t.fill.background()
    tf = t.text_frame
    tf.clear()
    fill_tf(tf, [R("Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá", bold=True, color=WHITE)], size=40,
            anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    text(slide, MARGIN, 0.75, CONTENT_W, 0.5, [R("BÀI TẬP LỚN · MÔN HỆ TRỢ GIÚP QUYẾT ĐỊNH", bold=True, color=PALE)],
         size=18, margin=0)
    n = ctx["data"]["n_players"]
    text(slide, MARGIN, 3.45, CONTENT_W, 0.9,
         [R(f"Lọc bằng luật, trọng số AHP, xếp hạng TOPSIS trên {n} cầu thủ của {f['n_leagues']} giải hàng đầu "
            "châu Âu, mùa 2025/26", color=WHITE)], size=LEAD_PT, margin=0)
    text(slide, MARGIN, 4.95, 7.2, 1.8,
         ["Thành viên 1: …… — MSSV ……", "Thành viên 2: …… — MSSV ……", "Giảng viên hướng dẫn: ……"],
         size=BODY_PT, margin=0, after=10)
    text(slide, 6.6, 4.95, SLIDE_W - MARGIN - 6.6, 1.8,
         ["Trường Công nghệ Thông tin và Truyền thông", "Đại học Bách khoa Hà Nội", "Hà Nội, 12/2026"],
         size=BODY_PT, color=MUTED, margin=0, after=10, align=PP_ALIGN.RIGHT)
    return [
        "Chào thầy và các bạn, nhóm em xin trình bày đề tài Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá.",
        f"Hệ thống giúp một CLB chọn cầu thủ trong {n} cầu thủ của {f['n_leagues']} giải hàng đầu châu Âu mùa "
        "2025/26: lọc bằng luật, lấy trọng số bằng AHP và xếp hạng bằng TOPSIS.",
        "Em trình bày bài toán, dữ liệu và kiến trúc; bạn thứ hai trình bày mô hình, demo và kết quả thử nghiệm.",
    ]


def s02_problem(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Bài toán chuyển nhượng")
    text(slide, MARGIN, TOP + 0.1, 7.2, 5.3, [
        [R("Người ra quyết định: ", bold=True), R("giám đốc thể thao, bộ phận tuyển trạch của CLB")],
        [R("Quyết định: ", bold=True), R("chọn một cầu thủ cho một vị trí trong kỳ chuyển nhượng hè 2026")],
        [R("Loại quyết định: ", bold=True), R("chiến thuật, bán cấu trúc; tiêu chí đo được, mức quan trọng do người "
                                              "dùng đặt")],
        [R("Mô hình O = f(cv, uv): ", bold=True), R("cv là cầu thủ được chọn; uv là ngân sách, giá, hợp đồng, "
                                                     "phong độ")],
        [R("Ra quyết định đa thuộc tính: ", bold=True), R("chọn một phương án trong tập A = {A₁, …, Aₘ}")],
    ], size=BODY_PT, bullets=True, after=14)
    n, k, m = ctx["data"]["n_players"], ctx["extra"]["kb"]["n_criteria"], ctx["s1"]["n_candidates"]
    stats = [(str(n), "cầu thủ ra sân mùa 2025/26"), (str(k), "tiêu chí xung đột nhau"),
             (str(m), "ứng viên vẫn còn sau lọc (kịch bản 1)")]
    x, w, h, gap = 8.3, SLIDE_W - MARGIN - 8.3, 1.62, 0.22
    for i, (value, label) in enumerate(stats):
        y = TOP + 0.1 + i * (h + gap)
        card(slide, x, y, w, h, NAVY_TINT)
        text(slide, x + 0.25, y + 0.12, w - 0.5, 0.75, [R(value, bold=True, color=GREEN)], size=STAT_PT, margin=0,
             after=0)
        text(slide, x + 0.25, y + 0.88, w - 0.5, 0.65, [label], size=BODY_PT, margin=0, after=0)
    return [
        "Người ra quyết định là giám đốc thể thao cùng bộ phận tuyển trạch, cần chọn một cầu thủ cho một vị trí "
        "trong kỳ chuyển nhượng hè 2026.",
        f"Bài toán khó vì tập phương án lớn: {n} cầu thủ, và ngay kịch bản tiền đạo dưới "
        f"{short(SCENARIOS['s1'][1].max_budget_m)} triệu euro vẫn còn {m} ứng viên sau lọc.",
        f"{k} tiêu chí lại xung đột nhau, cầu thủ ghi bàn tốt thường đắt, cầu thủ trẻ thì ít kinh nghiệm.",
        "Tiêu chí đo được bằng số liệu nhưng mức quan trọng do người dùng chủ quan đặt, nên đây là quyết định "
        "chiến thuật, bán cấu trúc, đúng phạm vi của hệ trợ giúp quyết định.",
    ]


def s03_goals(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Mục tiêu")
    k, tests = ctx["extra"]["kb"]["n_criteria"], ctx["extra"]["tests"]["total"]
    goals = [
        ("Đủ 4 hệ con của bài giảng", "Quản trị dữ liệu, tri thức, mô hình và hội thoại (tr. 158)"),
        ("Dùng phương pháp của môn", f"Bảng quyết định {k} tiêu chí: Hội, Loại bỏ dần, Trội, AHP, TOPSIS, SAW"),
        ("Theo 3 giai đoạn của Simon", "Tìm hiểu → phân tích → lựa chọn, có phân tích độ nhạy"),
        ("Kiểm chứng được", f"Ví dụ bài giảng, tính tay 5 cầu thủ, {tests} ca kiểm thử tự động"),
    ]
    w, h, gx, gy = (CONTENT_W - 0.3) / 2, 1.95, 0.3, 0.25
    for i, (head, body) in enumerate(goals):
        x, y = MARGIN + (i % 2) * (w + gx), TOP + 0.1 + (i // 2) * (h + gy)
        card(slide, x, y, w, h, NAVY_TINT)
        circle_number(slide, x + 0.25, y + 0.25, 0.6, str(i + 1))
        text(slide, x + 1.05, y + 0.22, w - 1.3, 0.5, [R(head, bold=True, color=NAVY)], size=LEAD_PT, margin=0, after=0)
        text(slide, x + 1.05, y + 0.78, w - 1.3, 1.1, [body], size=BODY_PT, margin=0, after=0)
    n_gk = ctx["extra"]["data"]["n_goalkeepers"]
    text(slide, MARGIN, TOP + 0.1 + 2 * h + 2 * gy + 0.05, CONTENT_W, 0.85, [
        [R("Phạm vi: ", bold=True, color=GREEN),
         R(f"tiền đạo, tiền vệ, hậu vệ; không dự đoán giá, không dùng học máy; {n_gk} thủ môn nằm ngoài phạm vi "
           "vì dữ liệu không có chỉ số chuyên môn")]], size=BODY_PT, margin=0)
    return [
        "Nhóm đặt bốn mục tiêu.",
        "Thứ nhất, hệ thống có đủ bốn hệ con theo bài giảng; thứ hai, bài toán được mô hình hoá thành bảng "
        f"quyết định {k} tiêu chí và giải bằng đúng các phương pháp của môn.",
        "Thứ ba, giao diện đi theo ba giai đoạn ra quyết định của Simon và có phân tích độ nhạy.",
        f"Thứ tư, mọi kết quả kiểm chứng được bằng ví dụ bài giảng, ví dụ tính tay và {tests} ca kiểm thử; "
        f"{n_gk} thủ môn nằm ngoài phạm vi vì dữ liệu không có chỉ số chuyên môn cho họ.",
    ]


def s04_process(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Quá trình và môi trường ra quyết định")
    # Tên giai đoạn và tab lấy từ report_data (đã được test đối chiếu với TAB_LABELS của app.py).
    summary = {"Tìm hiểu": "Nhập nhu cầu, xem dữ liệu", "Phân tích": "Lọc, kiểm tra trội, AHP",
               "Lựa chọn": "TOPSIS, SAW, độ nhạy"}
    fills = [NAVY, STEEL, GREEN]
    w, gap = (CONTENT_W - 0.3) / 3, 0.15
    for i, (phase, _, sidebar, tab_nums, _) in enumerate(PROCESS_STEPS):
        x = MARGIN + i * (w + gap)
        kind = MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON
        shape(slide, kind, x, TOP + 0.05, w + (0.15 if i < 2 else 0), 0.65, fills[i],
              paras=[R(phase, bold=True, color=WHITE)], size=LEAD_PT, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.MIDDLE, after=0)
        text(slide, x + 0.1, TOP + 0.85, w - 0.2, 0.45, [summary[phase]], size=BODY_PT, margin=0, after=0)
        lines = ([sidebar] if sidebar else []) + [f"Tab {n}: {PROCESS_TABS[n]}" for n in tab_nums]
        text(slide, x + 0.1, TOP + 1.35, w - 0.2, 1.1, [R(s, bold=True, color=fills[i]) for s in lines],
             size=BODY_PT, margin=0, after=2)
    y0 = 4.05
    text(slide, MARGIN, y0, CONTENT_W, 0.45, [R("Môi trường ra quyết định (bài giảng tr. 33)", bold=True, color=NAVY)],
         size=LEAD_PT, margin=0, after=0)
    factors = [("Tác động", "Ngân sách, vị trí → luật lọc"), ("Tổ chức", "Chiến lược CLB → ma trận AHP, tuổi lý tưởng"),
               ("Ngoại cảnh", "Thị trường biến động → C5, C6"), ("Thông tin", "Giá ước tính, dữ liệu thiếu → gắn cờ")]
    tw, tg = (CONTENT_W - 3 * 0.25) / 4, 0.25
    for i, (head, body) in enumerate(factors):
        x = MARGIN + i * (tw + tg)
        card(slide, x, y0 + 0.6, tw, 2.05, GREEN_TINT)
        text(slide, x + 0.2, y0 + 0.75, tw - 0.4, 0.45, [R(head, bold=True, color=GREEN)], size=BODY_PT, margin=0,
             after=0)
        text(slide, x + 0.2, y0 + 1.22, tw - 0.4, 1.35, [body], size=BODY_PT, margin=0, after=0)
    return [
        "Luồng làm việc của hệ thống đi đúng ba giai đoạn ra quyết định của Simon.",
        "Giai đoạn tìm hiểu diễn ra ở thanh bên và tab Dữ liệu; phân tích ở tab Lọc ứng viên và tab Trọng số AHP; "
        "lựa chọn ở ba tab Xếp hạng, So sánh và Độ nhạy.",
        "Môi trường ra quyết định có bốn nhóm yếu tố: tác động là ngân sách và vị trí, tổ chức là chiến lược của CLB, "
        "ngoại cảnh là thị trường biến động, thông tin là dữ liệu Transfermarkt chỉ mang tính ước tính.",
        "Mỗi nhóm yếu tố đều có chỗ phản ánh trong hệ thống, như luật lọc, ma trận AHP hay các tiêu chí C5, C6.",
    ]


def s05_data(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Dữ liệu")
    d, x = ctx["data"], ctx["extra"]["data"]
    by_league = f["by_league"]
    cd = CategoryChartData()
    cd.categories = list(by_league.index)
    for pos, label in POSITIONS.items():
        cd.add_series(label, [int(v) for v in by_league[pos]])
    frame = slide.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(MARGIN), Inches(TOP), Inches(6.9),
                                   Inches(BOTTOM - TOP), cd)
    chart = frame.chart
    _style_chart(chart, f"{x['n_outfield']} cầu thủ (trừ thủ môn) theo giải, vị trí")
    plot = chart.plots[0]
    plot.gap_width, plot.overlap = 45, 100
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.font.size, labels.font.bold = Pt(CHART_PT), True
    labels.font.color.rgb = rgb(WHITE)
    labels.position = XL_LABEL_POSITION.CENTER
    for series, pos in zip(plot.series, POSITIONS):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb(POS_COLOR[pos])
    chart.value_axis.visible = False
    chart.value_axis.has_major_gridlines = False
    _quiet_axis(chart.category_axis, gridlines=False)
    chart.has_legend = True
    chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    chart.legend.font.size = Pt(CHART_PT)

    miss, (lo, hi) = d["missing"], ctx["extra"]["pipeline"]["clip"]
    text(slide, 7.85, TOP + 0.1, SLIDE_W - MARGIN - 7.85, BOTTOM - TOP - 0.1, [
        "Transfermarkt (Kaggle, CC0), cập nhật 06/07/2026",
        f"{d['n_players']} cầu thủ ra sân mùa 2025/26; {x['n_goalkeepers']} thủ môn bị loại",
        f"Thiếu giá trị thị trường ({miss['market_value']}): loại khỏi tập phương án",
        f"Thiếu hợp đồng ({miss['contract']}), biến động giá ({miss['value_change']}), số trận ĐTQG "
        f"({miss['caps']}): điền mặc định, gắn cờ",
        f"Biến động giá tới +{x['vc_max']:.0f}% → chặn C5 trong [{lo:.0f}; {hi:.0f}]",
    ], size=BODY_PT, bullets=True, after=12)
    return [
        "Dữ liệu lấy từ bộ Transfermarkt công khai trên Kaggle, cập nhật ngày 6 tháng 7 năm 2026.",
        f"Bảng của nhóm có {d['n_players']} cầu thủ đã ra sân ở {f['n_leagues']} giải hàng đầu mùa 2025/26; "
        f"{x['n_goalkeepers']} thủ môn bị loại vì không có chỉ số chuyên môn, còn lại {x['n_outfield']} cầu thủ "
        "như biểu đồ.",
        f"{miss['market_value']} cầu thủ thiếu giá trị thị trường bị loại vì không kiểm tra được ngân sách; "
        "thiếu hợp đồng, biến động giá hay số trận đội tuyển thì được điền mặc định và gắn cờ để nêu trong nhận xét.",
        f"Biến động giá có ngoại lai tới cộng {x['vc_max']:.0f} phần trăm, nên C5 được chặn trong khoảng "
        f"{lo:.0f} đến {hi:.0f} phần trăm.",
    ]


def s06_architecture(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kiến trúc 4 hệ con")
    kb = ctx["extra"]["kb"]
    n_tabs = len(f["demo"]["tabs"])
    cx = SLIDE_W / 2
    card(slide, cx - 2.3, TOP, 4.6, 0.62, None, line=NAVY, paras=[R("Người ra quyết định", bold=True, color=NAVY)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=0)
    card(slide, cx - 3.8, TOP + 0.95, 7.6, 1.0, NAVY,
         paras=[R("Hệ con quản trị hội thoại", bold=True, color=WHITE),
                R(f"app.py: giao diện Streamlit, thanh bên + {n_tabs} tab", color=WHITE)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=2)
    arrow(slide, cx, TOP + 0.62, cx, TOP + 0.95)
    boxes = [
        ("Quản trị mô hình", "models.py, pipeline.py", "AHP, chuẩn hoá, TOPSIS, SAW, Trội, độ nhạy"),
        ("Quản trị tri thức", "knowledge.py",
         f"{kb['n_criteria']} tiêu chí, {kb['n_filter']} luật lọc, {kb['n_insight']} luật nhận xét, ma trận AHP"),
        ("Quản trị dữ liệu", "data.py", "Nạp, làm sạch, điền thiếu, danh mục dữ liệu"),
    ]
    w, gap, y, h = (CONTENT_W - 0.5) / 3, 0.25, TOP + 2.35, 1.95
    for i, (head, module, body) in enumerate(boxes):
        x = MARGIN + i * (w + gap)
        card(slide, x, y, w, h, GREEN_TINT)
        text(slide, x + 0.2, y + 0.12, w - 0.4, h - 0.2, [
            R(head, bold=True, color=GREEN), R(module, bold=True, color=NAVY), body], size=BODY_PT, margin=0, after=4)
        arrow(slide, cx + (x + w / 2 - cx) * 0.45, TOP + 1.95, x + w / 2, y)
    src_x = MARGIN + 2 * (w + gap)
    card(slide, src_x, BOTTOM - 0.62, w, 0.62, None, line=MUTED,
         paras=[R("players_big5.csv (Transfermarkt)", color=INK)], size=BODY_PT - 2, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.MIDDLE, after=0, margin=0.05)
    arrow(slide, src_x + w / 2, BOTTOM - 0.62, src_x + w / 2, y + h)
    text(slide, MARGIN, BOTTOM - 0.62, 2 * w + gap, 0.62,
         [R("models.py chỉ dùng numpy, pandas: kiểm thử độc lập", italic=True, color=MUTED)],
         size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    return [
        "Kiến trúc theo đúng bốn hệ con của bài giảng ở trang 158, mỗi hệ con là một mô-đun Python.",
        f"Hệ con hội thoại là app.py, giao diện Streamlit có thanh bên và {n_tabs} tab, đứng giữa người dùng và ba "
        "hệ con còn lại.",
        "Hệ con mô hình chứa AHP, chuẩn hoá, TOPSIS, SAW, Trội và độ nhạy dưới dạng hàm thuần trên numpy, nên kiểm "
        "thử được độc lập với giao diện.",
        f"Cơ sở tri thức khai báo luật thành dữ liệu: {kb['n_filter']} luật lọc, {kb['n_insight']} luật nhận xét và "
        "ba ma trận AHP mặc định; hệ con dữ liệu nạp, làm sạch và điền giá trị thiếu.",
    ]


def s07_criteria(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Tiêu chí và chuẩn hoá")
    kind_vi = {"benefit": "Lợi ích", "cost": "Giá", "target": "Không đơn điệu"}
    rows = [["Mã", "Tiêu chí", "Loại"]] + [[c.code, c.name, kind_vi[c.kind]] for c in CRITERIA]
    table(slide, MARGIN, TOP + 0.05, [0.85, 3.9, 2.25], rows, row_h=0.5)
    x, w = 8.0, SLIDE_W - MARGIN - 8.0
    formulas = [("Lợi ích (min–max)", "r = (x − min) / (max − min)"),
                ("Giá", "r = (max − x) / (max − min)"),
                ("Không đơn điệu (C3, tuổi)", "r = exp(−z²/2), z = (x − x⁰) / σ")]
    h, gap = 1.05, 0.18
    for i, (head, formula) in enumerate(formulas):
        y = TOP + 0.05 + i * (h + gap)
        card(slide, x, y, w, h, NAVY_TINT)
        text(slide, x + 0.2, y + 0.08, w - 0.4, h - 0.1, [R(head, bold=True, color=GREEN), formula],
             size=BODY_PT, margin=0, after=2)
    lo, hi = ctx["extra"]["pipeline"]["clip"]
    n_zero = ctx["extra"]["data"]["n_zero_ga"]
    text(slide, x, TOP + 0.05 + 3 * (h + gap), w, 1.5, [
        f"C1 = 0 ở {n_zero} cầu thủ, C5 có giá trị âm: x/x* và 1/x không dùng được",
        f"C5 chặn trong [{lo:.0f}; {hi:.0f}]; cột hằng: r = 1",
    ], size=BODY_PT, bullets=True, after=8)
    return [
        f"Bảng quyết định có {len(CRITERIA)} tiêu chí, thuộc đủ ba loại thuộc tính của bài giảng.",
        "C1, C2, C5, C7 là thuộc tính lợi ích; giá trị thị trường C4 và thời hạn hợp đồng C6 là thuộc tính giá, vì "
        "hợp đồng càng ngắn thì bên mua càng dễ đàm phán; tuổi C3 là thuộc tính không đơn điệu, tốt nhất ở tuổi "
        "lý tưởng.",
        f"Nhóm dùng chuẩn hoá min–max vì C1 bằng 0 ở {n_zero} cầu thủ và C5 có giá trị âm, nên các cách x chia x sao "
        "hay một chia x của bài giảng không dùng được.",
        f"Tuổi dùng hàm Gauss theo ví dụ trang 83, và C5 được chặn trong khoảng {lo:.0f} đến {hi:.0f} để một "
        "ngoại lai không ép mọi giá trị khác về gần 0.",
    ]


def s08_filter(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Luật lọc và kiểm tra trội")
    e = ctx["extra"]
    funnel = e["s1_funnel"]
    n_all, n1 = ctx["data"]["n_players"], ctx["s1"]["n_candidates"]
    labels = ["Toàn bộ dữ liệu"] + [r["rule"] for r in funnel]
    values = [n_all] + [r["left"] for r in funnel]
    cd = CategoryChartData()
    # Danh mục đầu tiên nằm dưới cùng trong biểu đồ thanh ngang, nên đảo thứ tự để phễu đọc từ trên xuống.
    cd.categories = labels[::-1]
    cd.add_series("Còn lại", values[::-1])
    frame = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(MARGIN), Inches(TOP), Inches(7.1),
                                   Inches(BOTTOM - TOP), cd)
    chart = frame.chart
    _style_chart(chart, "Kịch bản 1: số cầu thủ còn lại sau mỗi luật")
    plot = chart.plots[0]
    plot.gap_width, plot.vary_by_categories = 40, False
    plot.series[0].format.fill.solid()
    plot.series[0].format.fill.fore_color.rgb = rgb(NAVY)
    plot.has_data_labels = True
    plot.data_labels.font.size, plot.data_labels.font.bold = Pt(CHART_PT), True
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    chart.value_axis.visible = False
    chart.value_axis.has_major_gridlines = False
    chart.value_axis.maximum_scale = n_all * 1.18
    _quiet_axis(chart.category_axis, gridlines=False)
    chart.has_legend = False

    removed = f["s1_removed"]
    nd = e["s1_nondominated"]
    text(slide, 8.0, TOP + 0.1, SLIDE_W - MARGIN - 8.0, BOTTOM - TOP - 0.1, [
        f"Hội: {e['kb']['n_filter']} luật là ràng buộc cứng, phải thoả tất cả",
        "Loại bỏ dần: áp dụng tuần tự, phễu chỉ ra luật chặt nhất",
        f"Kịch bản 1: luật Vị trí loại {removed['Vị trí']}, Số phút thi đấu loại {removed['Số phút thi đấu']}",
        f"Dưới {e['pipeline']['min_candidates']} ứng viên: gợi ý nới luật giúp có lại nhiều ứng viên nhất, không lỗi",
        f"Trội (Pareto) trên ma trận chuẩn hoá: {nd}/{n1} không bị trội → chỉ để tham khảo",
    ], size=BODY_PT, bullets=True, after=12)
    return [
        f"Giai đoạn phân tích bắt đầu bằng {e['kb']['n_filter']} luật lọc theo phương pháp Hội, vì mọi điều kiện "
        "đều là ràng buộc cứng.",
        f"Hệ thống áp dụng các luật tuần tự theo kiểu Loại bỏ dần nên ghi được phễu lọc: ở kịch bản 1, {n_all} cầu "
        f"thủ còn {n1} ứng viên; luật Vị trí loại nhiều nhất, {removed['Vị trí']} người, rồi luật Số phút thi đấu "
        f"loại {removed['Số phút thi đấu']}.",
        f"Nếu còn dưới {e['pipeline']['min_candidates']} ứng viên, hệ thống không báo lỗi mà thử bỏ riêng từng luật "
        "nới được và gợi ý luật giúp có lại nhiều ứng viên nhất; luật Vị trí không bao giờ được gợi ý vì đó là chính "
        "nhu cầu của CLB.",
        f"Kiểm tra trội làm trên ma trận chuẩn hoá; vì có tới {nd} trên {n1} ứng viên không bị trội, nhóm chỉ dùng "
        "nó để tham khảo. Tiếp theo, bạn thứ hai trình bày phần mô hình.",
    ]


def s09_ahp(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("AHP: trọng số tiêu chí")
    ad = ctx["extra"]["ahp_defaults"]
    cd = CategoryChartData()
    cd.categories = [c.code for c in CRITERIA]
    for pos, label in POSITIONS.items():
        cd.add_series(label, [round(v, 4) for v in ad["weights"][pos]])
    frame = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(MARGIN), Inches(TOP), Inches(6.8),
                                   Inches(BOTTOM - TOP), cd)
    chart = frame.chart
    _style_chart(chart, "Trọng số mặc định theo vị trí")
    plot = chart.plots[0]
    plot.gap_width, plot.overlap = 60, 0
    for series, pos in zip(plot.series, POSITIONS):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb(POS_COLOR[pos])
    va = chart.value_axis
    _quiet_axis(va, gridlines=True)
    va.tick_labels.number_format, va.tick_labels.number_format_is_linked = "0.00", False
    va.minimum_scale = 0
    _quiet_axis(chart.category_axis, gridlines=False)
    chart.category_axis.tick_labels.font.bold = True
    chart.has_legend = True
    chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    chart.legend.font.size = Pt(CHART_PT)

    cr_max = ad["max_cr"]
    thr = ctx["extra"]["pipeline"]["cr_threshold"]
    w_def = dict(zip([c.code for c in CRITERIA], ad["weights"]["Defender"]))
    text(slide, 7.7, TOP + 0.1, SLIDE_W - MARGIN - 7.7, BOTTOM - TOP - 0.1, [
        f"Thang Saaty 1–9: {ad['n_pairs']} so sánh cặp cho {len(CRITERIA)} tiêu chí",
        "Trọng số: vectơ riêng ứng với λmax",
        "CI = (λmax − n) / (n − 1)",
        f"CR = CI / RI; nhất quán khi CR < {f2(thr)}",
        f"CR ≥ {f2(thr)}: cảnh báo đỏ nhưng vẫn xếp hạng",
        f"Ma trận mặc định theo vị trí: CR lớn nhất {fmt(cr_max)}",
    ], size=BODY_PT, bullets=True, after=12)
    return [
        f"Trọng số của {len(CRITERIA)} tiêu chí được lấy bằng AHP: người dùng so sánh từng cặp tiêu chí theo thang "
        f"Saaty từ 1 đến 9, tổng cộng {ad['n_pairs']} so sánh.",
        "Trọng số là vectơ riêng ứng với giá trị riêng lớn nhất; độ nhất quán đo bằng CR bằng CI chia RI.",
        f"Nếu CR từ {f2(thr)} trở lên, giao diện cảnh báo đỏ nhưng vẫn xếp hạng để người dùng tham khảo.",
        "Để không phải nhập từ đầu, cơ sở tri thức có ma trận mặc định cho từng vị trí: tiền đạo nặng nhất ở C1, "
        f"hậu vệ nặng nhất ở C2, còn C1 của hậu vệ chỉ {fmt(w_def['C1'])} vì dữ liệu không có chỉ số phòng ngự; "
        f"CR lớn nhất chỉ {fmt(cr_max)}.",
    ]


def s10_topsis(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("TOPSIS: xếp hạng ứng viên")
    steps = [("Chuẩn hoá", "r ∈ [0, 1]"), ("Trọng số", "v = r · w"), ("A* và A⁻", "max, min theo cột"),
             ("Khoảng cách", "S*, S⁻ (Euclid)"), ("Độ tương tự", "C* = S⁻ / (S*\u00a0+\u00a0S⁻)")]
    w, gap, h = (CONTENT_W - 4 * 0.2) / 5, 0.2, 2.25
    for i, (head, formula) in enumerate(steps):
        x = MARGIN + i * (w + gap)
        card(slide, x, TOP + 0.05, w, h, NAVY_TINT)
        circle_number(slide, x + 0.2, TOP + 0.22, 0.55, str(i + 1), fill=NAVY)
        text(slide, x + 0.2, TOP + 0.9, w - 0.3, h - 0.95, [R(head, bold=True, color=NAVY), formula], size=BODY_PT,
             margin=0, after=4)
    worked, extra = ctx["worked"], ctx["extra"]["worked"]
    i1 = int(np.argmin(extra["rank"]))
    i_saw = int(np.argmin(extra["saw_rank"]))
    names = worked["names"]
    # Mục 3.7 của báo cáo dùng chính ví dụ này để minh hoạ SAW bù trừ; slide chỉ nêu khi hai phương pháp khác người đứng đầu.
    saw_line = (f"Ví dụ 5 cầu thủ: SAW xếp {names[i_saw]} đầu (d = {fmt(extra['saw'][i_saw])} > "
                f"{fmt(extra['saw'][i1])})" if i_saw != i1 else "Ví dụ 5 cầu thủ: SAW cùng người đứng đầu với TOPSIS")
    y = TOP + h + 0.3
    hh = BOTTOM - y
    lw = 5.9
    card(slide, MARGIN, y, lw, hh, GREEN_TINT)
    text(slide, MARGIN + 0.25, y + 0.15, lw - 0.5, hh - 0.25, [
        R("SAW để đối chiếu: d = Σ wⱼ · rⱼ", bold=True, color=GREEN),
        "SAW bù trừ tuyến tính; TOPSIS phạt nặng thiếu hụt dồn vào một tiêu chí",
        saw_line,
    ], size=BODY_PT, margin=0, after=8)
    rx, rw = MARGIN + lw + 0.3, CONTENT_W - lw - 0.3
    # C* của ví dụ khác C* trên slide 12 và trong demo vì min–max phụ thuộc tập ứng viên; nêu cả hai số để người
    # xem không tưởng là lệch.
    full = ctx["extra"]["ch5"]["s1"]["top"][0]
    assert full["name"] == names[i1], "Người đứng đầu ví dụ khác người đứng đầu kịch bản 1"
    card(slide, rx, y, rw, hh, GREEN_TINT)
    text(slide, rx + 0.25, y + 0.15, rw - 0.5, hh - 0.25, [
        R("Tính tay: top-5 kịch bản 1", bold=True, color=GREEN),
        f"Chuẩn hoá lại trên 5 cầu thủ: {names[i1]} có C* = {fmt(extra['C'][i1])}, hạng 1, khớp chương trình tới 4 "
        "chữ số",
        f"Trên cả {ctx['s1']['n_candidates']} ứng viên: C* = {fmt(full['c'])} (slide 12)",
    ], size=BODY_PT, margin=0, after=8)
    return [
        "Xếp hạng chính dùng TOPSIS theo đúng năm bước ở trang 92 của bài giảng.",
        "Sau chuẩn hoá và nhân trọng số, hệ thống lấy phương án lý tưởng A sao và phương án tồi nhất A trừ, tính "
        "khoảng cách Euclid tới hai phương án đó, rồi xếp hạng giảm dần theo độ tương tự C sao.",
        "SAW được tính trên cùng ma trận và trọng số để đối chiếu; khác biệt là SAW bù trừ tuyến tính, còn TOPSIS "
        "phạt nặng một thiếu hụt dồn vào một tiêu chí.",
        f"Báo cáo có ví dụ tính tay với 5 cầu thủ, chuẩn hoá lại chỉ trên 5 người này: {names[i1]} có C sao bằng "
        f"{fmt(extra['C'][i1])}, đứng đầu, khớp với chương trình khi chạy trên cùng 5 người.",
        f"Trên cả {ctx['s1']['n_candidates']} ứng viên, C sao của {names[i1]} là {fmt(full['c'])} như ở slide 12, "
        "vì chuẩn hoá min–max phụ thuộc tập ứng viên.",
    ]


def s11_demo(deck: Deck, ctx: dict, f: dict) -> list[str]:
    default, tabs = f["demo"]["default"], f["demo"]["tabs"]
    slide = deck.new(f"Demo: giao diện {len(tabs)} tab",
                     kicker=f"Ảnh chụp: nhu cầu mặc định ({POSITIONS[default.position].lower()}, "
                            f"≤ {short(default.max_budget_m)} tr €)")
    shots = [("loc", f"Thanh bên + tab {tabs[0]}"), ("ahp", f"Tab {tabs[1]}"),
             ("xephang", f"Tab {tabs[2]}"), ("donhay", f"Tab {tabs[4]}")]
    cw, gx = (CONTENT_W - 0.3) / 2, 0.3
    # Ảnh bị giới hạn bởi chiều cao, nên lưới dùng trọn từ dưới thanh tiêu đề tới sát chân trang.
    top, bottom, label_h, gy = TITLE_H + 0.1, 6.85, 0.34, 0.1
    ch = (bottom - top - gy) / 2
    for i, (key, label) in enumerate(shots):
        x, y = MARGIN + (i % 2) * (cw + gx), top + (i // 2) * (ch + gy)
        text(slide, x, y, cw, label_h, [R(label, bold=True, color=NAVY)], size=LABEL_PT, margin=0, after=0,
             align=PP_ALIGN.CENTER)
        picture(slide, BUILD / ctx["screens"][key], x, y + label_h, cw, ch - label_h, border=True)
    return [
        DEMO_NOTE,
        "Bây giờ em chuyển sang demo trực tiếp trên ứng dụng Streamlit đang chạy sẵn.",
        f"Giao diện gồm thanh bên để nhập nhu cầu và {len(tabs)} tab đi theo ba giai đoạn ra quyết định.",
        "Em chạy kịch bản 1 qua lần lượt các tab, sau đó đổi sang kịch bản 2 và minh hoạ cảnh báo khi ma trận AHP "
        "không nhất quán.",
        "Nếu laptop gặp sự cố, nhóm dùng các ảnh chụp trên slide này và các hình trong báo cáo.",
    ]


def _scenario_slide(deck: Deck, ctx: dict, f: dict, key: str, cards: list[list]) -> None:
    description, req = SCENARIOS[key]
    s = f["demo"]["scenarios"][key]
    slide = deck.new(f"Kịch bản {key[-1]} và kết quả")
    pos = POSITIONS[req.position].lower()
    where = f"{', '.join(req.sub_positions)}, " if req.sub_positions else ""
    text(slide, MARGIN, TOP - 0.05, CONTENT_W, 0.85, [
        [R(description, bold=True, color=GREEN)],
        [R(f"{where}tuổi {req.age_min:.0f}–{req.age_max:.0f} (lý tưởng {req.ideal_age:.0f}), "
           f"≥ {req.min_minutes} phút, trọng số {pos} → ", color=MUTED),
         R(f"{s['n']} ứng viên", bold=True, color=MUTED)],
    ], size=BODY_PT, margin=0, after=2)
    rows = [["Hạng", "Cầu thủ", "CLB", "Giá (tr €)", "C*", "Hạng SAW"]]
    rows += [[r["rank"], r["name"], r["club"], short(r["price_m"]), fmt(r["c"]), r["saw_rank"]]
             for r in _top_rows(s["ranked"], 5)]
    widths = [1.05, 3.3, 3.35, 1.55, 1.25, 1.62]
    C, L = PP_ALIGN.CENTER, PP_ALIGN.LEFT
    table(slide, MARGIN, TOP + 0.95, widths, rows, row_h=0.45, align=[C, L, L, C, C, C], highlight=1)
    y = TOP + 0.95 + 6 * 0.45 + 0.3
    w = (CONTENT_W - 0.3) / 2
    for i, paras in enumerate(cards):
        x = MARGIN + i * (w + 0.3)
        card(slide, x, y, w, BOTTOM - y, NAVY_TINT)
        text(slide, x + 0.2, y + 0.1, w - 0.4, BOTTOM - y - 0.15, paras, size=BODY_PT, margin=0, after=3)


def s12_scenario1(deck: Deck, ctx: dict, f: dict) -> list[str]:
    s1, ch = ctx["s1"], ctx["extra"]["ch5"]["s1"]
    top = ch["top"]
    e1, e3 = s1["explanations"][0], s1["explanations"][2]
    c1_r = top[0]["r"][0]
    # Thẻ thứ hai viết "#3 nhiều điểm mạnh nhất … ít được ra sân", như mục 5.1 của báo cáo.
    warn = "Ít được ra sân ở CLB"
    assert len(e3["strengths"]) == max(len(e["strengths"]) for e in s1["explanations"]) and warn in e3["notes"]
    _scenario_slide(deck, ctx, f, "s1", [
        [R(f"Vì sao #1 — {e1['name']}", bold=True, color=NAVY),
         f"Mạnh: {', '.join(e1['strengths']).lower()} (r = {f3(c1_r)}); yếu: {', '.join(e1['weaknesses']).lower()}"],
        [R(f"#3 {e3['name']}: {len(e3['strengths'])} điểm mạnh", bold=True, color=NAVY),
         f"nhưng {len(e3['notes'])} nhận xét cần lưu ý, như “{warn}”"],
    ])
    s = f["demo"]["scenarios"]["s1"]
    return [
        f"Kịch bản 1 là CLB tầm trung cần tiền đạo với ngân sách {short(s['req'].max_budget_m)} triệu euro, các điều "
        "kiện khác để mặc định.",
        f"Sau lọc còn {s1['n_candidates']} ứng viên; {top[0]['name']} của {top[0]['club']} đứng đầu với C sao bằng "
        f"{fmt(top[0]['c'])}, nhờ đóng góp ghi bàn, tiêu chí nặng nhất, dù yếu ở kinh nghiệm quốc tế.",
        f"{e3['name']} ở hạng 3 có nhiều điểm mạnh nhất, nhưng hệ thống nêu {len(e3['notes'])} nhận xét cần lưu ý "
        "như ít được ra sân và mới bứt phá mùa này: lời giải thích cho thấy rủi ro mà điểm số không thể hiện.",
        f"C sao của top-10 chỉ giảm từ {fmt(ch['c_first'])} xuống {fmt(ch['c_tenth'])}, nên thứ tự nhóm đầu cần đọc "
        "cùng phân tích độ nhạy.",
    ]


def s13_scenario2(deck: Deck, ctx: dict, f: dict) -> list[str]:
    s2, ch = ctx["s2"], ctx["extra"]["ch5"]["s2"]
    top = ch["top"][0]
    removed = ch["removed"]
    w_c1 = ch["weights"][0]
    e1 = s2["explanations"][0]
    assert top["saw_rank"] == 1, "Slide 13 viết #1 đứng đầu cả SAW"
    _scenario_slide(deck, ctx, f, "s2", [
        [R("Ràng buộc chặt nhất là tuổi", bold=True, color=NAVY),
         f"Luật Độ tuổi loại {removed['Độ tuổi']}, luật Ngân sách chỉ loại {removed['Ngân sách']}"],
        [R(f"#1 {top['name']}: đứng đầu cả SAW", bold=True, color=NAVY),
         f"Yếu ở C1 nhưng C1 nhẹ nhất với hậu vệ (w = {fmt(w_c1)})"],
    ])
    s = f["demo"]["scenarios"]["s2"]
    req = s["req"]
    note = next(n for n in e1["notes"] if n.startswith("Mới bứt phá"))
    return [
        f"Kịch bản 2 là CLB lớn cần trung vệ trẻ: Centre-Back, ngân sách {short(req.max_budget_m)} triệu euro, tuổi "
        f"{req.age_min:.0f} đến {req.age_max:.0f}, tuổi lý tưởng {req.ideal_age:.0f}.",
        f"Phễu lọc còn {s2['n_candidates']} ứng viên; luật Độ tuổi loại {removed['Độ tuổi']} người trong khi luật "
        f"Ngân sách chỉ loại {removed['Ngân sách']}, tức thứ khan hiếm là trung vệ trẻ đã được đá chính.",
        f"{top['name']} của {top['club']} đứng đầu theo cả TOPSIS lẫn SAW dù yếu ở đóng góp ghi bàn, vì với hậu vệ "
        f"C1 là tiêu chí nhẹ nhất, chỉ {fmt(w_c1)}.",
        f"Hệ thống vẫn nhắc rủi ro qua nhận xét: “{note}”.",
    ]


def _until_cap(xs: list[float], ys: list[int], cap: int) -> list[tuple[float, float]]:
    # Báo cáo cắt trục ở hạng `cap`; tự dừng đường tại điểm cắt thay vì trông vào cách từng phần mềm trình chiếu
    # xử lý điểm nằm ngoài trục. Đường chỉ dừng ở lần rơi đầu tiên, nên build dừng nếu có cầu thủ quay lại top-`cap`.
    assert ys[0] <= cap
    pts = [(xs[0], float(ys[0]))]
    for i in range(1, len(xs)):
        if ys[i] > cap:
            x0, y0 = xs[i - 1], ys[i - 1]
            pts.append((x0 + (xs[i] - x0) * (cap - y0) / (ys[i] - y0), float(cap)))
            assert all(y > cap for y in ys[i:]), "đường hạng quay lại top sau khi rơi khỏi trục"
            break
        pts.append((xs[i], float(ys[i])))
    return pts


LEGEND_FROM = 0.3


def _sensitivity_chart(slide, scenario: dict, sens: dict, x: float, y: float, w: float, h: float) -> None:
    table = scenario["c4_table"]
    current = scenario["c4_weight"]
    top1_range = scenario["c4_stable"]
    assert (round(top1_range[0], 2), round(top1_range[1], 2)) == (round(sens["a"], 2), round(sens["b"], 2)), \
        "khoảng ổn định khác báo cáo"
    xs = [float(v) for v in table.index]
    cd = XyChartData()
    clipped, ends = [], []
    for name in table.columns:
        pts = _until_cap(xs, [int(v) for v in table[name]], SENS_RANK_CAP)
        ends.append(pts[-1][0])
        series = cd.add_series(name)
        for px, py in pts:
            series.add_data_point(px, py)
        clipped.append(len(pts) - 1 if pts[-1][1] == SENS_RANK_CAP and pts[-1][0] not in xs else None)
    marker = cd.add_series(f"Trọng số hiện tại ({fmt(current)})")
    marker.add_data_point(current, 0)
    marker.add_data_point(current, SENS_RANK_CAP)

    frame = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    chart = frame.chart
    _style_chart(chart)
    # Cùng màu theo thứ tự hạng như hình độ nhạy trong báo cáo, để người xem đối chiếu được hai bản.
    colors = [PALETTE[k] for k in ("blue", "orange", "green", "red", "purple")]
    plot_series = list(chart.plots[0].series)
    for series, color, cut in zip(plot_series, colors, clipped):
        series.smooth = False
        line = series.format.line
        line.color.rgb, line.width = rgb(color[1:]), Pt(3.5 if series is plot_series[0] else 2.5)
        series.marker.style, series.marker.size = XL_MARKER_STYLE.CIRCLE, 8
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = rgb(color[1:])
        series.marker.format.line.color.rgb = rgb(color[1:])
        if cut is not None:
            series.points[cut].marker.style = XL_MARKER_STYLE.NONE
    m = plot_series[-1]
    m.smooth = False
    m.marker.style = XL_MARKER_STYLE.NONE
    m.format.line.color.rgb, m.format.line.width = rgb(MUTED), Pt(2)
    m.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH

    xa, ya = chart.category_axis, chart.value_axis
    _quiet_axis(xa, gridlines=False)
    xa.minimum_scale, xa.maximum_scale, xa.major_unit = 0, float(table.index.max()), 0.1
    xa.tick_labels.number_format, xa.tick_labels.number_format_is_linked = "0.0", False
    _axis_title(xa, "Trọng số của C4 (giá trị thị trường)")
    _quiet_axis(ya, gridlines=True)
    ya.minimum_scale, ya.maximum_scale, ya.major_unit = 0, SENS_RANK_CAP, 5
    # Hạng 1 nằm ở đỉnh như bảng xếp hạng; trục hoành vẫn ở dưới vì nó cắt trục tung tại giá trị lớn nhất.
    ya.reverse_order = True
    ya.crosses = XL_AXIS_CROSSES.MAXIMUM
    # Không có hạng 0: ẩn nhãn 0 để vạch trên cùng không bị đọc nhầm là một hạng.
    ya.tick_labels.number_format, ya.tick_labels.number_format_is_linked = '[=0]"";0', False
    _axis_title(ya, f"Hạng TOPSIS (≤ {SENS_RANK_CAP})")
    # Chú giải đặt đè lên nửa phải của vùng vẽ để không lấy bớt chiều cao; chỉ an toàn khi mọi đường đã rời trục
    # trước đó, nên build dừng nếu dữ liệu đổi khiến một đường kéo dài sang vùng này.
    assert max(ends) < LEGEND_FROM, f"đường độ nhạy kéo dài tới {max(ends):.2f}, chú giải sẽ che mất"
    chart.has_legend = True
    chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.RIGHT, True
    chart.legend.font.size = Pt(CHART_PT)


def s14_sensitivity(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Độ nhạy và so sánh TOPSIS–SAW")
    ch1 = ctx["extra"]["ch5"]["s1"]
    sens = ctx["s1"]["sensitivity_c4"]
    after = ch1["c4_after"]
    fig_w, chart_h = 7.9, 4.45
    s1 = f["demo"]["scenarios"]["s1"]
    assert fmt(s1["c4_weight"]) == fmt(ch1["c4_current"]), "trọng số C4 hiện tại khác báo cáo"
    _sensitivity_chart(slide, s1, sens, MARGIN, TOP - 0.1, fig_w, chart_h)
    below = TOP - 0.1 + chart_h + 0.1
    text(slide, MARGIN, below, fig_w, BOTTOM - below, [
        [R("Kịch bản 1: ", bold=True, color=GREEN),
         R(f"{sens['top1']} giữ hạng 1 khi w(C4) ∈ [{f2(sens['a'])}; {f2(sens['b'])}] (hiện tại "
           f"{fmt(ch1['c4_current'])}); tại {f2(after['weight'])}, {after['leader']} lên đầu")],
    ], size=BODY_PT, margin=0)
    x = MARGIN + fig_w + 0.35
    w = SLIDE_W - MARGIN - x
    text(slide, x, TOP + 0.05, w, 0.5, [R("TOPSIS và SAW", bold=True, color=NAVY)], size=LEAD_PT, margin=0, after=0)
    for i, key in enumerate(SCENARIOS):
        y = TOP + 0.65 + i * 1.3
        card(slide, x, y, w, 1.15, NAVY_TINT)
        text(slide, x + 0.2, y + 0.08, w - 0.4, 1.0, [
            [R(f"Kịch bản {key[-1]}: ", bold=True, color=NAVY), R(f"ρ = {f3(ctx[key]['spearman'])}", bold=True,
                                                                 color=GREEN)],
            f"top-10 trùng {ctx[key]['overlap']}/10",
        ], size=BODY_PT, margin=0, after=2)
    saw_top = ch1["saw_top"]
    text(slide, x, TOP + 3.3, w, BOTTOM - TOP - 3.3, [
        "Thống nhất thứ tự tổng thể, khác ở nhóm đầu",
        f"KB1: SAW xếp {saw_top['name']} đầu (TOPSIS #{saw_top['rank']}) vì bù trừ điểm yếu ở C1",
    ], size=BODY_PT, bullets=True, after=10)
    return [
        "Trọng số AHP là chủ quan, nên nhóm kiểm tra độ vững của kết quả bằng phân tích độ nhạy.",
        f"Ở kịch bản 1, khi trọng số giá trị thị trường C4 chạy từ 0 đến 0.6, {sens['top1']} giữ hạng 1 trong khoảng "
        f"{f2(sens['a'])} đến {f2(sens['b'])}; trọng số hiện tại là {fmt(ch1['c4_current'])}, và tại "
        f"{f2(after['weight'])} thì {after['leader']}, giá {short(after['leader_price_m'])} triệu euro, lên đầu.",
        f"So với SAW, hệ số Spearman là {f3(ctx['s1']['spearman'])} và {f3(ctx['s2']['spearman'])}, tức hai phương "
        "pháp thống nhất về thứ tự tổng thể.",
        f"Khác biệt nằm ở nhóm đầu: top-10 trùng {ctx['s1']['overlap']} người ở kịch bản 1 nhưng "
        f"{ctx['s2']['overlap']} người ở kịch bản 2, vì ở kịch bản 1 SAW cho bù trừ điểm yếu ở C1 bằng các tiêu chí "
        f"khác, nên {saw_top['name']} đứng đầu SAW nhưng chỉ thứ {saw_top['rank']} theo TOPSIS.",
    ]


def s15_verification(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kiểm chứng và kiểm thử")
    lec, lec_x = ctx["ahp_lecture"], ctx["extra"]["ahp_lecture"]
    norm = ctx["extra"]["norm"]
    text(slide, MARGIN, TOP + 0.05, 7.4, 0.5, [R("Ví dụ AHP chọn nghề nghiệp (tr. 105–107)", bold=True, color=NAVY)],
         size=LEAD_PT, margin=0, after=0)
    rows = [["Phương án", "Hệ thống", "Slide", "Chênh lệch"]]
    for i, (got, ref) in enumerate(zip(lec["scores"], lec["slide_scores"])):
        rows.append([f"A{i + 1}", fmt(got), fmt(ref), fmt(abs(got - ref))])
    C = PP_ALIGN.CENTER
    table(slide, MARGIN, TOP + 0.65, [1.8, 1.85, 1.85, 1.9], rows, row_h=0.47, align=[C, C, C, C])
    text(slide, MARGIN, TOP + 0.65 + 4 * 0.47 + 0.25, 7.4, 2.3, [
        f"Thứ hạng {lec_x['ranking']} trùng slide; lệch lớn nhất {fmt(lec_x['max_diff'])}",
        f"Gauss (tr. 83): σ = {fmt(norm['sigma_mean'])}, khớp {norm['slide_sigma']} của slide",
        "Tính tay 5 cầu thủ (chuẩn hoá lại trên 5 người): C* khớp chương trình tới 4 chữ số",
    ], size=BODY_PT, bullets=True, after=8)
    tests = ctx["extra"]["tests"]
    assert set(tests["counts"]) == set(TEST_GROUPS), "Nhóm kiểm thử đổi: cập nhật TEST_GROUPS"
    x, w = 8.4, SLIDE_W - MARGIN - 8.4
    card(slide, x, TOP + 0.05, w, BOTTOM - TOP - 0.05, GREEN_TINT)
    text(slide, x + 0.3, TOP + 0.2, w - 0.6, 0.9, [R(f"{tests['passed']}/{tests['total']}", bold=True, color=GREEN)],
         size=54, margin=0, after=0)
    text(slide, x + 0.3, TOP + 1.15, w - 0.6, 0.8, ["ca kiểm thử tự động đạt", R("uv run pytest -q", color=MUTED)],
         size=BODY_PT, margin=0, after=0)
    groups = [f"{TEST_GROUPS[g]}: {n}" for g, n in sorted(tests["counts"].items(), key=lambda kv: -kv[1])]
    half = (len(groups) + 1) // 2
    for col, chunk in enumerate((groups[:half], groups[half:])):
        text(slide, x + 0.3 + col * (w - 0.6) / 2, TOP + 2.1, (w - 0.6) / 2, 1.7, chunk, size=BODY_PT, margin=0,
             after=6)
    text(slide, x + 0.3, TOP + 3.55, w - 0.6, BOTTOM - TOP - 3.65,
         ["Có test cho các ca dễ lỗi: 2 ứng viên, cột hằng, CR ≥ 0.10, chọn dưới 2 cầu thủ"], size=BODY_PT,
         margin=0, after=0)
    return [
        "Nhóm kiểm chứng tính đúng đắn theo ba cách.",
        f"Thứ nhất, tái tạo ví dụ AHP chọn nghề nghiệp ở trang 105 đến 107 của bài giảng: thứ hạng "
        f"{lec_x['ranking'].replace('>', 'lớn hơn')} trùng slide, chênh lệch lớn nhất {fmt(lec_x['max_diff'])}, có "
        f"thể do làm tròn hoặc do phương pháp xấp xỉ; ví dụ chuẩn hoá Gauss ở trang 83 cũng cho đúng sigma "
        f"{norm['slide_sigma']}.",
        "Thứ hai, ví dụ tính tay 5 cầu thủ trong báo cáo, chuẩn hoá lại trên chính 5 người đó, khớp kết quả chương "
        "trình tới 4 chữ số thập phân.",
        f"Thứ ba, cả {tests['total']} ca kiểm thử tự động đều đạt, gồm cả các tình huống dễ gây lỗi như chỉ còn "
        "2 ứng viên, cột có giá trị bằng nhau hay ma trận AHP mâu thuẫn.",
    ]


def s16_limits(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Hạn chế và hướng phát triển")
    n_gk = ctx["extra"]["data"]["n_goalkeepers"]
    cols = [
        ("Hạn chế", NAVY_TINT, NAVY, [
            "Chỉ có giải VĐQG, lát cắt 7/2026; giá Transfermarkt là ước tính, không có lương",
            f"Không có chỉ số phòng ngự, thủ môn: hậu vệ đánh giá gián tiếp, loại {n_gk} thủ môn",
            "Ma trận mặc định là nhận định của nhóm, chưa qua chuyên gia",
        ]),
        ("Hướng phát triển", GREEN_TINT, GREEN, [
            "ELECTRE, PROMETHEE: so sánh hơn cấp, hạn chế bù trừ giữa tiêu chí",
            "GDSS cho nhiều chuyên gia tuyển trạch, tích hợp trọng số bằng OWA",
            "Dữ liệu chi tiết hơn: phòng ngự, thủ môn, cúp, lương, chấn thương",
        ]),
    ]
    w = (CONTENT_W - 0.3) / 2
    for i, (head, fill, color, items) in enumerate(cols):
        x = MARGIN + i * (w + 0.3)
        card(slide, x, TOP + 0.05, w, BOTTOM - TOP - 0.05, fill)
        text(slide, x + 0.3, TOP + 0.25, w - 0.6, 0.5, [R(head, bold=True, color=color)], size=LEAD_PT + 2, margin=0,
             after=0)
        text(slide, x + 0.3, TOP + 0.95, w - 0.6, BOTTOM - TOP - 1.1, items, size=BODY_PT, bullets=True, after=14)
    return [
        "Hệ thống còn một số hạn chế.",
        f"Dữ liệu chỉ có thống kê giải vô địch quốc gia, không có chỉ số phòng ngự và thủ môn, nên hậu vệ chỉ được "
        f"đánh giá gián tiếp và {n_gk} thủ môn bị loại; giá Transfermarkt cũng chỉ là ước tính.",
        "Ma trận AHP mặc định là nhận định của nhóm, chưa được chuyên gia kiểm định.",
        "Hướng phát triển gồm thêm ELECTRE hoặc PROMETHEE để đối chiếu không bù trừ, mở rộng thành hệ trợ giúp quyết "
        "định nhóm cho nhiều chuyên gia tuyển trạch với toán tử OWA, và bổ sung dữ liệu chi tiết hơn.",
    ]


def s17_roles(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Phân công công việc")
    ranges = presenter_ranges()
    rows = [
        ["", "Hệ con", "Báo cáo", "Thuyết trình"],
        ["Thành viên 1", "Dữ liệu, tri thức", "Chương 1, 2, 4", f"Slide {ranges['TV1']}"],
        ["Thành viên 2", "Mô hình, hội thoại", "Chương 3, 5", f"Slide {ranges['TV2']}, demo"],
        ["Cả hai", "Kiểm thử bản demo", "Chương 6", "Làm slide, hỏi đáp"],
    ]
    table(slide, MARGIN, TOP + 0.1, [2.35, 3.25, 2.95, 3.58], rows, row_h=0.62)
    y = TOP + 0.1 + 4 * 0.62 + 0.55
    text(slide, MARGIN, y, CONTENT_W, 0.45, [R("Thứ tự trình bày", bold=True, color=NAVY)], size=LEAD_PT, margin=0,
         after=0)
    n = len(SLIDES)
    gap = 0.06
    w = (CONTENT_W - (n - 1) * gap) / n
    fills = {"TV1": NAVY, "TV2": GREEN}
    for i, (_, who) in enumerate(SLIDES, start=1):
        shape(slide, MSO_SHAPE.RECTANGLE, MARGIN + (i - 1) * (w + gap), y + 0.6, w, 0.62, fills[who],
              paras=[R(str(i), bold=True, color=WHITE)], size=LABEL_PT, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.MIDDLE, after=0, margin=0)
    demo_i = [b for b, _ in SLIDES].index(s11_demo)
    text(slide, MARGIN + demo_i * (w + gap) - 0.6, y + 1.27, w + 1.2, 0.4, [R("↑ demo", bold=True, color=GREEN)],
         size=LABEL_PT, align=PP_ALIGN.CENTER, margin=0, after=0)
    legend = [[R("■ ", color=NAVY), R("Thành viên 1    "), R("■ ", color=GREEN), R("Thành viên 2")]]
    text(slide, SLIDE_W - MARGIN - 5.0, y + 1.27, 5.0, 0.4, legend, size=LABEL_PT, align=PP_ALIGN.RIGHT, margin=0,
         after=0)
    return [
        "Công việc được chia theo bốn hệ con của hệ thống và theo các chương của báo cáo.",
        "Thành viên 1 phụ trách hệ con dữ liệu và tri thức, cùng chương 1, 2 và 4 của báo cáo.",
        "Thành viên 2 phụ trách hệ con mô hình và giao diện, cùng chương 3 và 5.",
        "Chương 6, slide và kiểm thử bản demo do cả hai cùng làm; phần kết luận xin mời bạn thứ hai.",
    ]


def s18_conclusion(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kết luận")
    tests = ctx["extra"]["tests"]
    n_tabs = len(f["demo"]["tabs"])
    text(slide, MARGIN, TOP + 0.15, 7.4, BOTTOM - TOP - 0.2, [
        f"HTGQĐ hướng mô hình chạy được: đủ 4 hệ con, giao diện {n_tabs} tab theo 3 giai đoạn của Simon",
        "Kết hợp Hội, Loại bỏ dần, Trội, AHP, TOPSIS, SAW, kèm giải thích và độ nhạy",
        f"Kiểm chứng bằng ví dụ bài giảng, tính tay 5 cầu thủ, {tests['passed']}/{tests['total']} ca kiểm thử đạt",
        "Độ nhạy và SAW tách đề xuất vững (kịch bản 2) khỏi đề xuất mong manh (kịch bản 1)",
    ], size=BODY_PT, bullets=True, after=16)
    x = 8.5
    card(slide, x, TOP + 0.15, SLIDE_W - MARGIN - x, BOTTOM - TOP - 0.2, NAVY,
         paras=[R("Cảm ơn thầy và các bạn đã lắng nghe!", bold=True, color=WHITE),
                R("Hỏi đáp", bold=True, color=PALE, size=36)],
         size=26, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=18, margin=0.3)
    return [
        "Tóm lại, nhóm đã xây dựng một hệ trợ giúp quyết định hướng mô hình chạy được, đủ bốn hệ con của bài giảng "
        "và đi đúng ba giai đoạn ra quyết định của Simon.",
        "Hệ thống kết hợp Hội, Loại bỏ dần, Trội, AHP, TOPSIS và SAW, có giải thích kết quả và phân tích độ nhạy.",
        f"Tính đúng đắn được kiểm chứng bằng ví dụ của bài giảng, ví dụ tính tay và {tests['passed']} trên "
        f"{tests['total']} ca kiểm thử đạt; độ nhạy và SAW cho biết đề xuất nào vững, đề xuất nào mong manh.",
        "Nhóm em xin cảm ơn thầy và các bạn đã lắng nghe, và sẵn sàng trả lời câu hỏi.",
    ]


# Thứ tự slide theo mục 6.15 của spec; mỗi thành viên trình bày phần hệ con mình phụ trách (bảng phân công, slide 17).
SLIDES = [
    (s01_cover, "TV1"), (s02_problem, "TV1"), (s03_goals, "TV1"), (s04_process, "TV1"), (s05_data, "TV1"),
    (s06_architecture, "TV1"), (s07_criteria, "TV1"), (s08_filter, "TV1"), (s09_ahp, "TV2"), (s10_topsis, "TV2"),
    (s11_demo, "TV2"), (s12_scenario1, "TV2"), (s13_scenario2, "TV2"), (s14_sensitivity, "TV2"),
    (s15_verification, "TV2"), (s16_limits, "TV2"), (s17_roles, "TV1"), (s18_conclusion, "TV2"),
]


def presenter_ranges() -> dict[str, str]:
    out = {}
    for who in ("TV1", "TV2"):
        nums = [i for i, (_, p) in enumerate(SLIDES, start=1) if p == who]
        runs, start = [], nums[0]
        for a, b in zip(nums, nums[1:] + [None]):
            if b != a + 1:
                runs.append(f"{start}–{a}" if a > start else str(a))
                start = b
        out[who] = ", ".join(runs)
    return out


def build_deck(ctx: dict, f: dict) -> Presentation:
    deck = Deck()
    for builder, presenter in SLIDES:
        sentences = builder(deck, ctx, f)
        deck.notes(deck.slides[-1], presenter, sentences)
    assert len(deck.prs.slides) == 18, "Spec mục 6.15 yêu cầu đúng 18 slide"
    core = deck.prs.core_properties
    core.title = "Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá"
    core.author = core.last_modified_by = "Nhóm thực hiện"
    core.language = "vi-VN"
    return deck.prs


# ---------------------------------------------------------------- kịch bản demo

def _readme_checklist() -> str:
    readme = README.read_text(encoding="utf-8")
    m = re.search(rf"^{re.escape(CHECKLIST_HEADING)}\n(.*?)(?=^## |\Z)", readme, flags=re.M | re.S)
    if not m:
        raise ValueError(f"README.md thiếu mục '{CHECKLIST_HEADING}'")
    return m.group(1).strip()


def _check_labels(labels: list[str]) -> None:
    # Kịch bản gọi widget bằng nhãn hiển thị; build dừng nếu app.py đổi nhãn để kịch bản không chỉ tới nút không có.
    src = _app_source()
    missing = [s for s in labels if s not in src]
    assert not missing, f"Nhãn không còn trong app.py: {missing}"


def demo_script(ctx: dict, f: dict) -> str:
    demo = f["demo"]
    tabs = demo["tabs"]
    d0 = demo["default"]
    k1, k2 = demo["scenarios"]["s1"], demo["scenarios"]["s2"]
    r1, r2 = k1["req"], k2["req"]
    t1, t2 = k1["top"], k2["top"]
    e1 = ctx["s1"]["explanations"][0]
    e2 = ctx["s2"]["explanations"][0]
    bad = demo["inconsistent"]
    n_pairs = ctx["extra"]["ahp_defaults"]["n_pairs"]
    a, b = k1["c4_stable"]
    pos1, pos2 = POSITIONS[r1.position], POSITIONS[r2.position]
    sub = ", ".join(r2.sub_positions)
    lab = {
        "pos": "Vị trí", "sub": "Vị trí chi tiết (để trống = tất cả)", "budget": "Ngân sách tối đa (triệu €)",
        "age": "Độ tuổi", "ideal": "Tuổi lý tưởng", "reset": "Khôi phục mặc định",
        "compare": "Chọn 2–4 cầu thủ để so sánh", "sens": "Tiêu chí cần thay đổi trọng số",
        "rho": "Spearman TOPSIS–SAW", "overlap": "Trùng nhau trong top-10", "status": "Trạng thái",
    }
    _check_labels(list(lab.values()) + tabs + [
        "Nhu cầu chuyển nhượng", "Phễu lọc theo từng luật", "Ứng viên còn lại", "Vì sao #", "✓ Nhất quán",
        "✗ Chưa nhất quán", "Ma trận so sánh chưa nhất quán", "Trọng số hiện tại", "giữ vị trí số 1 khi trọng số",
        "Không bị trội (✓)", "ứng viên không bị trội",
        'f"C{i + 1} so với C{j + 1}"', "Trọng số các tiêu chí",
    ])

    def notes_md(e: dict) -> str:
        return "; ".join(f"“{n}”" for n in e["notes"]) or "không có"

    thr = ctx["extra"]["pipeline"]["cr_threshold"]
    sw = lambda v: "nhất quán" if v < thr else "chưa nhất quán"  # noqa: E731
    nd1 = int(k1["ranked"]["non_dominated"].sum())
    assert sw(k1["cr"]) == sw(k2["cr"]) == "nhất quán" and sw(bad["cr"]) == "chưa nhất quán"
    add = ", ".join(demo["compare_add"])
    shown = ", ".join(demo["compare_shown"])
    compare_action = (f"Ô “{lab['compare']}” đang giữ {shown} từ lựa chọn trước (app giữ lựa chọn còn hợp lệ). "
                      + (f"Thêm {add} để đủ top-3." if add else "Ô đã đúng top-3."))
    if demo["compare_remove"]:
        compare_action += f" Bỏ {', '.join(demo['compare_remove'])}."
    edits = ", ".join(f"“{x['label']}” từ {x['from']} lên {x['to']}" if x["to"] == "9" else
                      f"“{x['label']}” từ {x['from']} xuống {x['to']}" for x in bad["edits"])

    steps = [
        ("Mở ứng dụng", 20,
         "Chuyển sang cửa sổ trình duyệt đang mở `http://localhost:8501` (app đã chạy sẵn, đã tải lại trang nên ở "
         "trạng thái mặc định).",
         f"Đây là giao diện của hệ thống. Thanh bên trái để nhập nhu cầu chuyển nhượng, ứng với giai đoạn tìm hiểu; "
         f"{len(tabs)} tab bên phải đi theo giai đoạn phân tích và lựa chọn.",
         f"Thanh bên “Nhu cầu chuyển nhượng” ở giá trị mặc định ({POSITIONS[d0.position]}, ngân sách "
         f"{short(d0.max_budget_m)}, tuổi {d0.age_min:.0f}–{d0.age_max:.0f}, tuổi lý tưởng {d0.ideal_age:.0f}, "
         f"{d0.min_minutes} phút); {len(tabs)} tab từ “{tabs[0]}” đến “{tabs[-1]}”."),
        ("Kịch bản 1: phễu lọc", 55,
         f"Giữ “{lab['pos']}” = {pos1}; đổi “{lab['budget']}” thành **{short(r1.max_budget_m)}** rồi nhấn Enter. "
         f"Mở tab “{tabs[0]}”.",
         f"Kịch bản 1: một CLB tầm trung cần {pos1.lower()} với ngân sách {short(r1.max_budget_m)} triệu euro. Phễu "
         f"áp dụng các luật theo kiểu Loại bỏ dần: luật Vị trí loại nhiều nhất, {k1['removed']['Vị trí']} người, rồi "
         f"luật Số phút thi đấu loại {k1['removed']['Số phút thi đấu']}. Còn lại {k1['n']} ứng viên; cột Không bị "
         f"trội cho thấy {nd1} người không bị ai trội hơn, nên kiểm tra trội chỉ để tham khảo.",
         f"Bảng “Phễu lọc theo từng luật”: dòng “Vị trí” bị loại {k1['removed']['Vị trí']}, dòng “Số phút thi đấu” "
         f"bị loại {k1['removed']['Số phút thi đấu']}; tiêu đề **“Ứng viên còn lại ({k1['n']})”**; dòng chú thích "
         f"“… **{nd1}/{k1['n']} ứng viên không bị trội** (✓) …” và cột “Không bị trội (✓)” trong bảng ứng viên."),
        ("Trọng số AHP và CR", 40,
         f"Mở tab “{tabs[1]}”; chỉ vào thanh trượt “C1 so với C2” (= {demo['c1_vs_c2_attack']}) và dòng chỉ số cuối "
         "tab.",
         f"Đây là {n_pairs} so sánh cặp theo thang Saaty, nạp sẵn từ ma trận mặc định cho {pos1.lower()}. Trọng số "
         f"là vectơ riêng; CR bằng {f3(k1['cr'])}, nhỏ hơn {f2(thr)}, nên ma trận nhất quán.",
         f"λmax = {f3(k1['lambda_max'])}, CI = {f3(k1['ci'])}, **CR = {f3(k1['cr'])}**, “{lab['status']}” = "
         "“✓ Nhất quán”; biểu đồ “Trọng số các tiêu chí” cao nhất ở C1."),
        ("Xếp hạng và “Vì sao #1”", 60,
         f"Mở tab “{tabs[2]}”; chỉ dòng đầu bảng và hai chỉ số; bấm mở “Vì sao #1 — {t1[0]['name']}”.",
         f"TOPSIS xếp {t1[0]['name']} đứng đầu với C sao {f3(t1[0]['c'])}. Mục Vì sao cho biết điểm mạnh là "
         f"{', '.join(e1['strengths']).lower()}, điểm yếu là {', '.join(e1['weaknesses']).lower()}. SAW đồng thuận "
         f"về tổng thể: Spearman {f2(k1['rho'])}, nhưng top-10 chỉ trùng {k1['overlap']} người.",
         f"Hạng 1 **{t1[0]['name']}** ({t1[0]['club']}), C* = {f3(t1[0]['c'])}, Hạng SAW {t1[0]['saw_rank']}; "
         f"“{lab['rho']}” = {f2(k1['rho'])}; “{lab['overlap']}” = {k1['overlap']}/10. Trong expander: “Điểm mạnh: "
         f"{', '.join(e1['strengths'])}”, “Điểm yếu: {', '.join(e1['weaknesses'])}”, nhận xét: {notes_md(e1)}."),
        ("So sánh top-3", 40,
         f"Mở tab “{tabs[3]}”. {compare_action}",
         f"Biểu đồ radar so sánh ba người đứng đầu trên {len(CRITERIA)} tiêu chí đã chuẩn hoá. {t1[2]['name']} rẻ "
         "hơn, trẻ hơn và đang lên giá, nhưng ít được ra sân.",
         f"Radar có 3 đường: {', '.join(r['name'] for r in t1)}; bảng số liệu gốc 3 dòng bên dưới."),
        ("Độ nhạy theo C4", 50,
         f"Mở tab “{tabs[4]}”; ở ô “{lab['sens']}” chọn “C4 Giá trị thị trường”.",
         f"Trọng số của giá trị thị trường chạy từ 0 đến 0.6, các trọng số khác co giãn theo. {t1[0]['name']} giữ "
         f"hạng 1 khi trọng số C4 nằm trong {f2(a)} đến {f2(b)}; nếu CLB coi trọng giá hơn nữa thì một cầu thủ rẻ hơn "
         "vượt lên.",
         f"Hộp xanh: “Top-1 ({t1[0]['name']}) giữ vị trí số 1 khi trọng số C4 nằm trong [{f2(a)}; {f2(b)}].”; vạch "
         f"“Trọng số hiện tại” ở {f3(k1['c4_weight'])}."),
        ("Kịch bản 2: trung vệ trẻ", 75,
         f"Ở thanh bên, theo thứ tự: “{lab['pos']}” → **{pos2}** (thanh trượt AHP tự nạp ma trận của {pos2.lower()}, "
         f"ô vị trí chi tiết được xoá); “{lab['sub']}” → **{sub}**; “{lab['budget']}” → **{short(r2.max_budget_m)}**; "
         f"“{lab['age']}” → kéo về **{r2.age_min:.0f}–{r2.age_max:.0f}**; “{lab['ideal']}” → "
         f"**{r2.ideal_age:.0f}**. Xem tab “{tabs[0]}”, rồi tab “{tabs[2]}”.",
         f"Kịch bản 2: CLB lớn cần trung vệ trẻ. Luật Độ tuổi loại {k2['removed']['Độ tuổi']} người, còn luật Ngân "
         f"sách chỉ loại {k2['removed']['Ngân sách']}: thứ khan hiếm là trung vệ trẻ đã được đá chính. "
         f"{t2[0]['name']} đứng đầu theo cả TOPSIS lẫn SAW.",
         f"Tab 1: **“Ứng viên còn lại ({k2['n']})”**. Tab 3: hạng 1 **{t2[0]['name']}** ({t2[0]['club']}), Hạng SAW "
         f"{t2[0]['saw_rank']}; “{lab['rho']}” = {f2(k2['rho'])}; “{lab['overlap']}” = {k2['overlap']}/10. Nhận xét "
         f"của #1: {notes_md(e2)}."),
        ("Minh hoạ CR ≥ 0.10", 60,
         f"Mở tab “{tabs[1]}”; kéo {edits}. Mở tab “{tabs[2]}” cho thấy bảng vẫn còn. Quay lại tab “{tabs[1]}”, bấm "
         f"“{lab['reset']}”.",
         f"Giả sử người dùng nhập mâu thuẫn: C1 hơn C2 tuyệt đối, C2 hơn C3 tuyệt đối, nhưng C3 lại hơn C1 tuyệt "
         f"đối. CR vọt lên {f3(bad['cr'])}, hệ thống cảnh báo đỏ nhưng vẫn xếp hạng để tham khảo. Bấm khôi phục mặc "
         "định thì ma trận trở lại nhất quán.",
         f"Hộp đỏ “Ma trận so sánh chưa nhất quán (CR = {f3(bad['cr'])} ≥ {f2(thr)}) — nên điều chỉnh…”, "
         f"“{lab['status']}”"
         f" = “✗ Chưa nhất quán”; tab 3 vẫn có bảng kèm hộp đỏ (hạng 1 tạm thời là {bad['top1']}). Sau khi khôi "
         f"phục: CR = {f3(k2['cr'])}, “✓ Nhất quán”, hạng 1 lại là {t2[0]['name']}."),
        ("Kết thúc", 20,
         "Chuyển về PowerPoint, sang slide 12.",
         "Đó là toàn bộ luồng làm việc của hệ thống. Sau đây em tóm tắt kết quả hai kịch bản trên slide.",
         "Slide 12 “Kịch bản 1 và kết quả” đang chiếu."),
    ]

    def mmss(sec: int) -> str:
        return f"{sec // 60}:{sec % 60:02d}"

    total = sum(s[1] for s in steps)
    lines = [
        "# Kịch bản demo trực tiếp",
        "",
        "Tệp này do `scripts/build_slides.py` sinh ra; mọi giá trị mong đợi được tính bằng chính mã của bản demo. "
        "Muốn sửa thì sửa script rồi chạy lại `uv run python scripts/build_slides.py`.",
        "",
        f"- **Người trình bày:** Thành viên 2 (TV2), bắt đầu khi tới slide 11.",
        f"- **Thời lượng:** khoảng {mmss(total)} phút.",
        "- **Ứng dụng:** `uv run streamlit run app.py`, mở `http://localhost:8501`.",
        "- **Trạng thái ban đầu:** tải lại trang (F5) ngay trước khi demo để app về giá trị mặc định; các bước dưới "
        "đây giả định bắt đầu từ mặc định và làm đúng thứ tự.",
        "",
        "## Bảng thời gian",
        "",
        "| Bước | Thời gian | Thời lượng | Nội dung |",
        "|:----:|:---------:|:----------:|:---------|",
    ]
    t = 0
    for i, (name, sec, *_rest) in enumerate(steps, start=1):
        lines.append(f"| {i} | {mmss(t)}–{mmss(t + sec)} | {sec} giây | {name} |")
        t += sec
    lines += [f"| | **Tổng** | **{mmss(total)}** | |", "", "## Các bước", ""]
    t = 0
    for i, (name, sec, action, say, expect) in enumerate(steps, start=1):
        lines += [
            f"### Bước {i} · {mmss(t)}–{mmss(t + sec)} · {name}",
            "",
            f"- **Thao tác:** {action}",
            f"- **Nói:** “{say}”",
            f"- **Kết quả mong đợi:** {expect}",
            "",
        ]
        t += sec
    lines += [
        "## Dự phòng",
        "",
        "- **Laptop hoặc app gặp sự cố:** ở lại slide 11 (lưới bốn ảnh chụp các tab 1, 2, 3, 5) để mô tả luồng thao "
        "tác, rồi dùng slide 12–14 cho kết quả hai kịch bản; cần chi tiết thì mở các hình 4.2–4.7 và chương 5 trong "
        "báo cáo. Lưu ý: ảnh chụp dùng nhu cầu mặc định "
        f"({POSITIONS[d0.position].lower()}, ngân sách {short(d0.max_budget_m)} tr €), nên số liệu khác hai kịch bản.",
        "- **App chậm hoặc treo:** tải lại trang (F5). Nếu vẫn lỗi, dừng terminal bằng Ctrl+C rồi chạy lại "
        "`uv run streamlit run app.py`; sau khi tải lại phải nhập lại nhu cầu của kịch bản đang demo.",
        "- **Lỡ thao tác sai:** bấm “Khôi phục mặc định” nếu lỗi ở thanh trượt AHP; lỗi ở thanh bên thì sửa lại đúng "
        "giá trị của bước đang làm.",
        "",
        "## Kiểm tra trước giờ thuyết trình",
        "",
        f"Chép từ `README.md`, mục “{CHECKLIST_HEADING.removeprefix('## ')}”:",
        "",
        _readme_checklist(),
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def main() -> None:
    os.chdir(ROOT)
    PPTX_OUT.parent.mkdir(parents=True, exist_ok=True)
    ctx = build_full_context()
    facts = slide_facts(load_players(), ctx)
    build_deck(ctx, facts).save(PPTX_OUT)
    DEMO_OUT.write_text(demo_script(ctx, facts), encoding="utf-8")
    print(f"{PPTX_OUT}\n{DEMO_OUT}")


if __name__ == "__main__":
    main()
