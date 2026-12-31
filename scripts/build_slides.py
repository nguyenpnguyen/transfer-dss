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
from pptx.enum.chart import XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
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
from dss.hierarchy import build_hierarchy  # noqa: E402
from dss.knowledge import (CONSTRAINTS, CRITERIA, GOAL_NAME, GOALS, LEAGUES, POSITIONS,  # noqa: E402
                           SUGGESTION_RULES, apply_constraints)
from dss.models import budget_value  # noqa: E402
from dss.pipeline import MIN_CANDIDATES, goal_sensitivity, rank_candidates, topsis_saw_agreement  # noqa: E402
from report_data import (PROCESS_STEPS, PROCESS_TABS, SCENARIOS, SENS_RANK_CAP, SENSITIVITY_GOAL,  # noqa: E402
                         run_scenario)

PPTX_OUT = Path("deliverables/Slide_TransferDSS.pptx")
DEMO_OUT = Path("deliverables/KichBanDemo.md")
APP = ROOT / "app.py"
README = Path("README.md")
CHECKLIST_HEADING = "## Kiểm tra trước buổi thuyết trình"

FOOTER = "Hệ trợ giúp quyết định chuyển nhượng cầu thủ"
DEMO_NOTE = "Chuyển sang demo trực tiếp (~8 phút) — xem KichBanDemo.md"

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
# Cùng màu mục tiêu với hình trong báo cáo (report_data.GOAL_COLORS) để hai bản đối chiếu được.
GOAL_COLOR = {"M1": "C53030", "M2": "2F855A", "M3": "DD6B20", "M4": "6B46C1", "M5": "2B6CB0"}
LINE_COLORS = ["2B6CB0", "DD6B20", "2F855A", "C53030", "6B46C1"]

TITLE_PT, BODY_PT, LEAD_PT, STAT_PT, LABEL_PT, CHART_PT, FOOTER_PT = 30, 20, 22, 44, 16, 14, 12
AXIS_TITLE_PT = 18
SMALL_PT = 18

TEST_GROUPS = {"models": "Mô hình", "knowledge": "Tri thức", "data": "Dữ liệu", "pipeline": "Điều khiển",
               "app": "Hội thoại", "report_data": "Báo cáo"}

# Bước minh hoạ CR trong demo: ở kịch bản 1, người dùng kéo thanh so sánh cặp này lên giá trị dưới đây.
CR_DEMO = ("s1", "C3", "C4", 7.0)


# ---------------------------------------------------------------- định dạng số (dấu chấm thập phân như báo cáo, app)

def f2(x: float) -> str:
    return f"{x:.2f}"


def f3(x: float) -> str:
    return f"{x:.3f}"


def saaty_label(v: float) -> str:
    # Cùng cách hiển thị với thanh trượt trong app.py.
    return f"1/{round(1 / v)}" if v < 1 - 1e-9 else str(int(round(v)))


def shares(contributions) -> str:
    return ", ".join(f"{g} {s:.0%}" for g, s in contributions)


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
             "price_m": float(r["market_value_in_eur"]) / 1e6, "c": float(r["topsis"]), "saw_rank": int(r["saw_rank"]),
             "top_goal": r["top_goal"]}
            for _, r in ranked.head(n).iterrows()]


def _sliders(hierarchy) -> list[tuple[str, str, str]]:
    """(tầng, nhãn thanh trượt, giá trị) theo đúng thứ tự app.py vẽ ở tab ②."""
    levels = [("Tầng 1 — các mục tiêu", hierarchy.goals)]
    levels += [(f"Tầng 2 — tiêu chí của «{GOAL_NAME[g]}»", lv)
               for g, lv in zip(hierarchy.goals.codes, hierarchy.locals)]
    out = []
    for title, lv in levels:
        n = len(lv.codes)
        out += [(title, f"{lv.names[i]} so với {lv.names[j]}", saaty_label(float(lv.matrix[i, j])))
                for i in range(n) for j in range(i + 1, n)]
    return out


def _cr_demo(players: pd.DataFrame, run) -> dict:
    key, a, b, value = CR_DEMO
    p = run.preset
    edited = {k: v for k, v in p.judgements.items() if set(k) != {a, b}} | {(a, b): value}
    bad = build_hierarchy(p.request, p.goals, edited, p.excluded)
    goal, level = next((g, lv) for g, lv in zip(bad.goals.codes, bad.locals) if a in lv.codes)
    ha, hb, hv = level.hint()
    fixed_j = {k: v for k, v in edited.items() if set(k) != {ha, hb}} | {(ha, hb): hv}
    fixed = build_hierarchy(p.request, p.goals, fixed_j, p.excluded)
    fixed_level = fixed.locals[fixed.goals.codes.index(goal)]
    # Kịch bản demo nói "làm theo gợi ý một lần là nhất quán"; dữ liệu đổi mà điều đó sai thì build phải dừng.
    assert not level.result.consistent and fixed.consistent, "Bước minh hoạ CR không còn đúng một lần sửa"
    name = dict(zip(level.codes, level.names))
    i, j = level.codes.index(ha), level.codes.index(hb)
    candidates, _ = apply_constraints(players, p.request)
    after = rank_candidates(candidates, fixed, p.request)
    return {
        "goal": GOAL_NAME[goal], "edit": f"{name[a]} so với {name[b]}", "a": name[a], "b": name[b],
        "from": saaty_label(p.judgements[(a, b)]), "to": saaty_label(value), "cr": level.result.cr,
        "hint": f"«{name[ha]}» so với «{name[hb]}»", "hint_slider": f"{name[ha]} so với {name[hb]}",
        "hint_from": saaty_label(float(level.matrix[i, j])), "hint_to": saaty_label(hv),
        "cr_after": fixed_level.result.cr,
        "top1_after": after["name"].iloc[0],
    }


def demo_facts(players: pd.DataFrame, ctx: dict) -> dict:
    """Giá trị app hiển thị ở từng bước demo, tính bằng chính các hàm app.py gọi, theo đúng thứ tự thao tác."""
    out = {"tabs": _app_constant("TAB_LABELS"), "scenario_top": _app_constant("SCENARIO_TOP"), "scenarios": {}}
    for key in SCENARIOS:
        run = run_scenario(players, key)
        ranked, h = run.ranked, run.hierarchy
        assert ranked["name"].iloc[0] == ctx[key]["explanations"][0]["name"], f"{key}: top-1 lệch với báo cáo"
        rho, overlap = topsis_saw_agreement(ranked)
        # Tab ⑤ chọn sẵn mục tiêu đầu tiên; demo đọc khoảng ổn định của chính mục tiêu đó.
        goal = h.goals.codes[0]
        out["scenarios"][key] = {
            "run": run, "top": _top_rows(ranked), "n": len(ranked), "rho": rho, "overlap": overlap,
            "removed": dict(zip(run.funnel["Ràng buộc"], run.funnel["Bị loại"].astype(int))),
            "funnel": run.funnel, "sliders": _sliders(h), "levels": [h.goals, *h.locals],
            "sens_goal": goal, "sens": goal_sensitivity(ranked, h, goal),
            "ids": list(ranked.index),
        }
    assert out["scenarios"]["s1"]["sens_goal"] == SENSITIVITY_GOAL["s1"], "Tab ⑤ chọn sẵn mục tiêu khác báo cáo"
    out["cr_demo"] = _cr_demo(players, out["scenarios"][CR_DEMO[0]]["run"])
    k = out["scenario_top"]
    out["common_top"] = len(set(out["scenarios"]["s1"]["ids"][:k]) & set(out["scenarios"]["s2"]["ids"][:k]))
    return out


def slide_facts(players: pd.DataFrame, ctx: dict) -> dict:
    outfield = players[players["position"].isin(POSITIONS)]
    by_league = pd.crosstab(outfield["league"], outfield["position"])[list(POSITIONS)]
    by_league = by_league.loc[by_league.sum(axis=1).sort_values().index]
    return {"by_league": by_league, "demo": demo_facts(players, ctx), "n_leagues": len(LEAGUES)}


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

def slide_no(builder) -> int:
    return [b for b, _ in SLIDES].index(builder) + 1


def bar_chart(slide, x, y, w, h, labels, values, colors, *, title=None, number_format="0.000", horizontal=True,
              max_scale=None):
    cd = CategoryChartData()
    # Thanh ngang vẽ danh mục đầu tiên ở dưới cùng; đảo thứ tự để đọc từ trên xuống như bảng.
    order = slice(None, None, -1) if horizontal else slice(None)
    cd.categories = list(labels)[order]
    cd.add_series("", list(values)[order])
    kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
    chart = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    _style_chart(chart, title)
    plot = chart.plots[0]
    plot.gap_width, plot.vary_by_categories = 40, False
    for point, color in zip(plot.series[0].points, list(colors)[order]):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = rgb(color)
    plot.has_data_labels = True
    labels_ = plot.data_labels
    labels_.font.size, labels_.font.bold = Pt(CHART_PT), True
    labels_.number_format, labels_.number_format_is_linked = number_format, False
    labels_.position = XL_LABEL_POSITION.OUTSIDE_END
    chart.value_axis.visible = False
    chart.value_axis.has_major_gridlines = False
    chart.value_axis.minimum_scale = 0
    if max_scale is not None:
        chart.value_axis.maximum_scale = max_scale
    _quiet_axis(chart.category_axis, gridlines=False)
    chart.has_legend = False
    return chart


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
         [R(f"CLB chọn mục tiêu → cây AHP hai tầng → xếp hạng TOPSIS trên {n} cầu thủ của {f['n_leagues']} giải hàng "
            "đầu châu Âu, mùa 2025/26", color=WHITE)], size=LEAD_PT, margin=0)
    text(slide, MARGIN, 4.95, 7.2, 1.8,
         ["Thành viên 1: …… — MSSV ……", "Thành viên 2: …… — MSSV ……", "Giảng viên hướng dẫn: ……"],
         size=BODY_PT, margin=0, after=10)
    text(slide, 6.6, 4.95, SLIDE_W - MARGIN - 6.6, 1.8,
         ["Trường Công nghệ Thông tin và Truyền thông", "Đại học Bách khoa Hà Nội", "Hà Nội, 12/2026"],
         size=BODY_PT, color=MUTED, margin=0, after=10, align=PP_ALIGN.RIGHT)
    return [
        "Chào thầy và các bạn, nhóm em xin trình bày đề tài Hệ trợ giúp quyết định chuyển nhượng cầu thủ bóng đá.",
        f"Hệ thống giúp một CLB chọn cầu thủ trong {n} cầu thủ của {f['n_leagues']} giải hàng đầu châu Âu mùa "
        "2025/26: CLB chọn mục tiêu, hệ dựng cây AHP hai tầng từ lựa chọn đó rồi xếp hạng bằng TOPSIS.",
        "Em trình bày bài toán, phần điều chỉnh sau góp ý giữa kỳ và cách mô hình hoá; bạn thứ hai trình bày mô hình, "
        "demo và kết quả.",
    ]


def s02_problem(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Bài toán chuyển nhượng")
    text(slide, MARGIN, TOP + 0.1, 7.2, 5.3, [
        [R("Người ra quyết định: ", bold=True), R("giám đốc thể thao, bộ phận tuyển trạch của CLB")],
        [R("Quyết định: ", bold=True), R("chọn một cầu thủ cho một vị trí trong kỳ chuyển nhượng hè 2026")],
        [R("Loại quyết định: ", bold=True), R("chiến thuật, bán cấu trúc; mục tiêu và mức ưu tiên do CLB đặt")],
        [R("Mô hình O = f(cv, uv): ", bold=True), R("cv là cầu thủ được chọn; uv là giá, hợp đồng, phong độ, "
                                                     "đội hình hiện có")],
        [R("Ra quyết định đa thuộc tính: ", bold=True), R("chọn một phương án trong tập A = {A₁, …, Aₘ}")],
    ], size=BODY_PT, bullets=True, after=14)
    kb = ctx["kb"]
    n, m = ctx["data"]["n_players"], ctx["s1"]["n_candidates"]
    stats = [(str(n), "cầu thủ ra sân mùa 2025/26"),
             (f"{kb['n_goals']} · {kb['n_criteria']}", "mục tiêu · tiêu chí để CLB chọn"),
             (str(m), "ứng viên sau ràng buộc (kịch bản 1)")]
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
        f"Tập phương án lớn: {n} cầu thủ; ngay kịch bản 1, sau các ràng buộc vẫn còn {m} ứng viên.",
        "Điều quan trọng là mỗi CLB theo đuổi mục tiêu khác nhau: có CLB cần người đá được ngay, có CLB muốn đầu tư "
        f"dài hạn hay tiết kiệm. Vì vậy hệ thống có {kb['n_goals']} mục tiêu với {kb['n_criteria']} tiêu chí để CLB "
        "chọn, và mức ưu tiên do chính CLB đặt.",
        "Đây là quyết định chiến thuật, bán cấu trúc, đúng phạm vi của hệ trợ giúp quyết định.",
    ]


def s03_feedback(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Góp ý giữa kỳ và điều chỉnh")
    lw = 4.2
    card(slide, MARGIN, TOP + 0.05, lw, 4.25, NAVY_TINT)
    text(slide, MARGIN + 0.25, TOP + 0.2, lw - 0.5, 4.0, [
        R("Góp ý của thầy", bold=True, color=NAVY),
        R("Tiêu chí đánh giá không liên quan đến lựa chọn của người dùng, như do người dựng hệ thống tự đặt",
          italic=True),
        R("Những gì người dùng nhập chỉ là bộ lọc trước, không tham gia vào quyết định", italic=True),
    ], size=SMALL_PT, margin=0, after=14)
    rows = [
        ["Khía cạnh", "Bản giữa kỳ", "Bản cuối kỳ"],
        ["Tiêu chí", "Cố định, như nhau cho mọi người",
         "CLB chọn mục tiêu; hệ dựng cây tiêu chí theo mục tiêu, vị trí"],
        ["Trọng số", "Ma trận AHP mặc định của nhóm", "Mọi cặp bắt đầu ở 1; người dùng so sánh hai tầng"],
        ["Ngân sách, tuổi", "Luật lọc bắt buộc", "Tiêu chí được chấm điểm; chỉ thành ràng buộc khi người dùng bật"],
        ["Đội hình CLB", "Không dùng", "Gợi ý mục tiêu; giải thích so với đội hiện có"],
    ]
    x = MARGIN + lw + 0.3
    table(slide, x, TOP + 0.05, [1.75, 2.45, SLIDE_W - MARGIN - x - 4.2], rows, row_h=0.85, size=LABEL_PT)
    common = ctx["cmp"]["common_top10"]
    y = TOP + 4.6
    card(slide, MARGIN, y, CONTENT_W, BOTTOM - y, GREEN_TINT)
    text(slide, MARGIN + 0.3, y, CONTENT_W - 0.6, BOTTOM - y, [
        [R("Kiểm chứng: ", bold=True, color=GREEN),
         R(f"hai CLB cùng cần tiền đạo, cùng {short(SCENARIOS['s1'].request.budget_m)} tr € nhưng khác mục tiêu → "
           f"{common}/10 cầu thủ chung trong top-10 (slide {slide_no(s16_compare)})")],
    ], size=BODY_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    return [
        "Ở buổi giữa kỳ, thầy nhận xét rằng tiêu chí đánh giá không liên quan đến lựa chọn của người dùng, giống như "
        "người dựng hệ thống tự đặt, còn những gì người dùng nhập chỉ là bộ lọc trước chứ không tham gia vào quyết "
        "định.",
        "Nhóm sửa lại mô hình theo cấu trúc phân cấp của AHP ở trang 104 bài giảng: đích, mục tiêu, tiêu chí.",
        "Giờ CLB chọn mục tiêu và hệ thống dựng cây tiêu chí từ lựa chọn đó; mọi so sánh cặp bắt đầu ở mức ngang "
        "nhau nên trọng số hoàn toàn do người dùng quyết định.",
        "Ngân sách và tuổi chuyển thành tiêu chí được chấm điểm; chúng chỉ là ràng buộc khi người dùng chủ động bật.",
        f"Phép thử trực tiếp: hai CLB cùng nhu cầu nhưng khác mục tiêu nhận hai danh sách không trùng ai trong "
        f"top-10, như slide {slide_no(s16_compare)} sẽ trình bày.",
    ]


def s04_process(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Quá trình và môi trường ra quyết định")
    fills = [NAVY, STEEL, GREEN]
    w, gap = (CONTENT_W - 0.3) / 3, 0.15
    for i, (phase, body, tab_nums, _) in enumerate(PROCESS_STEPS):
        x = MARGIN + i * (w + gap)
        kind = MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON
        shape(slide, kind, x, TOP + 0.05, w + (0.15 if i < 2 else 0), 0.65, fills[i],
              paras=[R(phase, bold=True, color=WHITE)], size=LEAD_PT, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.MIDDLE, after=0)
        text(slide, x + 0.1, TOP + 0.85, w - 0.2, 1.35, body.split("\n"), size=LABEL_PT, margin=0, after=2)
        text(slide, x + 0.1, TOP + 2.2, w - 0.2, 0.9, [R(f"Tab {PROCESS_TABS[n]}", bold=True, color=fills[i])
                                                       for n in tab_nums], size=LABEL_PT, margin=0, after=0)
    y0 = 4.35
    text(slide, MARGIN, y0, CONTENT_W, 0.45, [R("Môi trường ra quyết định (bài giảng tr. 33)", bold=True, color=NAVY)],
         size=LEAD_PT, margin=0, after=0)
    factors = [("Tác động", "Vị trí, ngân sách → tiêu chí C7 hoặc ràng buộc"),
               ("Tổ chức", "Chiến lược CLB → mục tiêu, so sánh cặp"),
               ("Ngoại cảnh", "Thị trường → C6 xu hướng giá, C7 giá"),
               ("Thông tin", "Dữ liệu thiếu → điền mặc định, nhận xét")]
    tw, tg = (CONTENT_W - 3 * 0.25) / 4, 0.25
    for i, (head, body) in enumerate(factors):
        x = MARGIN + i * (tw + tg)
        card(slide, x, y0 + 0.55, tw, BOTTOM - y0 - 0.55, GREEN_TINT)
        text(slide, x + 0.2, y0 + 0.65, tw - 0.4, 0.4, [R(head, bold=True, color=GREEN)], size=SMALL_PT, margin=0,
             after=0)
        text(slide, x + 0.2, y0 + 1.07, tw - 0.4, BOTTOM - y0 - 1.15, [body], size=LABEL_PT, margin=0, after=0)
    return [
        "Luồng làm việc đi đúng ba giai đoạn ra quyết định của Simon, mỗi giai đoạn ứng với một số tab.",
        "Tìm hiểu ở tab Bài toán CLB: người dùng nêu CLB, vị trí, ngân sách, hồ sơ mong muốn và xem đội hiện có.",
        "Phân tích ở tab Mục tiêu và trọng số: chọn mục tiêu, hệ dựng cây và người dùng so sánh cặp hai tầng.",
        "Lựa chọn ở ba tab Xếp hạng, Kịch bản và Độ nhạy.",
        "Bốn nhóm yếu tố của môi trường ra quyết định đều có chỗ phản ánh: tổ chức là chiến lược CLB, thể hiện qua "
        "mục tiêu và so sánh cặp; ngoại cảnh là thị trường, qua xu hướng giá và giá so với ngân sách.",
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
    _style_chart(chart, f"{d['n_outfield']} cầu thủ (trừ thủ môn) theo giải, vị trí")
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
        f"{d['n_players']} cầu thủ ra sân mùa 2025/26; {d['n_goalkeepers']} thủ môn ngoài phạm vi",
        f"Thiếu giá trị thị trường ({miss['market_value']}): ràng buộc hệ thống loại",
        f"Thiếu hợp đồng ({miss['contract']}), biến động giá ({miss['value_change']}), số trận ĐTQG "
        f"({miss['caps']}), chiều cao ({miss['height']}): điền mặc định",
        f"Thiếu chân thuận ({miss['foot']}): không khớp yêu cầu nào",
        f"Biến động giá tới +{x['vc_max']:.0f}% → chặn C6 trong [{lo:.0f}; {hi:.0f}]",
    ], size=SMALL_PT, bullets=True, after=10)
    return [
        "Dữ liệu lấy từ bộ Transfermarkt công khai trên Kaggle, cập nhật ngày 6 tháng 7 năm 2026.",
        f"Bảng của nhóm có {d['n_players']} cầu thủ đã ra sân ở {f['n_leagues']} giải hàng đầu mùa 2025/26; "
        f"{d['n_goalkeepers']} thủ môn nằm ngoài phạm vi vì không có chỉ số chuyên môn, còn {d['n_outfield']} cầu thủ "
        "như biểu đồ.",
        f"{miss['market_value']} cầu thủ thiếu giá trị thị trường bị một ràng buộc hệ thống loại, vì không đánh giá "
        "được giá; các trường thiếu khác được điền giá trị mặc định.",
        f"Biến động giá có ngoại lai tới cộng {x['vc_max']:.0f} phần trăm, nên tiêu chí xu hướng giá C6 được chặn "
        f"trong khoảng {lo:.0f} đến {hi:.0f} phần trăm.",
    ]


def s06_architecture(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kiến trúc 4 hệ con")
    kb = ctx["kb"]
    n_tabs = len(f["demo"]["tabs"])
    cx = SLIDE_W / 2
    card(slide, cx - 2.3, TOP, 4.6, 0.62, None, line=NAVY, paras=[R("Người ra quyết định", bold=True, color=NAVY)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=0)
    card(slide, cx - 4.3, TOP + 0.95, 8.6, 1.0, NAVY,
         paras=[R("Hệ con quản trị hội thoại", bold=True, color=WHITE),
                R(f"app.py, presets.py: Streamlit {n_tabs} tab theo Simon, kịch bản mẫu", color=WHITE)],
         size=BODY_PT, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=2)
    arrow(slide, cx, TOP + 0.62, cx, TOP + 0.95)
    boxes = [
        ("Quản trị mô hình", "models.py, hierarchy.py, pipeline.py",
         "AHP hai tầng, hàm giá trị, TOPSIS, SAW, Trội, độ nhạy"),
        ("Quản trị tri thức", "knowledge.py",
         f"{kb['n_goals']} mục tiêu, {kb['n_criteria']} tiêu chí, {kb['n_constraints']} ràng buộc, "
         f"{kb['n_suggestions']} luật gợi ý, {kb['n_insights']} luật nhận xét"),
        ("Quản trị dữ liệu", "data.py", "Nạp, làm sạch, điền thiếu, đội hình theo CLB"),
    ]
    w, gap, y, h = (CONTENT_W - 0.5) / 3, 0.25, TOP + 2.3, 2.15
    for i, (head, module, body) in enumerate(boxes):
        x = MARGIN + i * (w + gap)
        card(slide, x, y, w, h, GREEN_TINT)
        text(slide, x + 0.2, y + 0.12, w - 0.4, h - 0.2, [
            R(head, bold=True, color=GREEN), R(module, bold=True, color=NAVY), body], size=SMALL_PT, margin=0, after=4)
        arrow(slide, cx + (x + w / 2 - cx) * 0.45, TOP + 1.95, x + w / 2, y)
    src_x = MARGIN + 2 * (w + gap)
    card(slide, src_x, BOTTOM - 0.55, w, 0.55, None, line=MUTED,
         paras=[R("players_big5.csv (Transfermarkt)", color=INK)], size=LABEL_PT, align=PP_ALIGN.CENTER,
         anchor=MSO_ANCHOR.MIDDLE, after=0, margin=0.05)
    arrow(slide, src_x + w / 2, BOTTOM - 0.55, src_x + w / 2, y + h)
    text(slide, MARGIN, BOTTOM - 0.55, 2 * w + gap, 0.55,
         [R("Hệ con mô hình chỉ dùng numpy, pandas: kiểm thử độc lập với giao diện", italic=True, color=MUTED)],
         size=LABEL_PT, anchor=MSO_ANCHOR.MIDDLE, margin=0, after=0)
    return [
        "Kiến trúc theo đúng bốn hệ con của bài giảng ở trang 158, mỗi hệ con là một nhóm mô-đun Python.",
        f"Hệ con hội thoại là giao diện Streamlit với {n_tabs} tab theo các giai đoạn của Simon, kèm hai kịch bản mẫu.",
        "Hệ con mô hình gồm AHP hai tầng, các hàm giá trị, TOPSIS, SAW, kiểm tra trội và độ nhạy, viết thành hàm "
        "thuần nên kiểm thử được độc lập.",
        f"Cơ sở tri thức khai báo dưới dạng dữ liệu: {kb['n_goals']} mục tiêu, {kb['n_criteria']} tiêu chí, "
        f"{kb['n_constraints']} ràng buộc, {kb['n_suggestions']} luật gợi ý mục tiêu và {kb['n_insights']} luật "
        "nhận xét; hệ con dữ liệu nạp, làm sạch và lấy đội hình hiện có của CLB.",
    ]


def s07_hierarchy(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Cây mục tiêu – tiêu chí do CLB chọn")
    cx, root_w, root_y = SLIDE_W / 2, 7.4, TOP - 0.15
    shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, cx - root_w / 2, root_y, root_w, 0.55, INK, radius=0.15,
          paras=[R("ĐÍCH: chọn cầu thủ phù hợp nhất với mục tiêu của CLB", bold=True, color=WHITE)], size=SMALL_PT,
          align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=0)
    gap = 0.2
    gw, gy = (CONTENT_W - 4 * gap) / 5, TOP + 0.75
    for i, g in enumerate(GOALS):
        x = MARGIN + i * (gw + gap)
        arrow(slide, cx, root_y + 0.55, x + gw / 2, gy)
        shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, gy, gw, 0.55, GOAL_COLOR[g.code], radius=0.15,
              paras=[R(f"{g.code} {g.name}", bold=True, color=WHITE)], size=15, align=PP_ALIGN.CENTER,
              anchor=MSO_ANCHOR.MIDDLE, after=0, margin=0.03)
        names = [R(f"{c.code} {c.name}", color=GOAL_COLOR[g.code]) for c in CRITERIA if c.goal == g.code]
        text(slide, x, gy + 0.65, gw, 2.0, names, size=LABEL_PT, margin=0.03, after=3)
    by_code = {c.code: c for c in CRITERIA}
    assert set(by_code["C1"].positions) == {"Attack", "Midfield"} and by_code["C2"].positions == ("Defender",)
    profile = [c.code for c in CRITERIA if c.goal == "M5"]
    n1, n2 = (len(ctx[k]["hierarchy"]["codes"]) for k in ("s1", "s2"))
    g1, g2 = (len(ctx[k]["goals"]) for k in ("s1", "s2"))
    cards = [
        ("CLB chọn mục tiêu", "Chỉ tiêu chí của các mục tiêu được chọn vào bảng quyết định"),
        ("Tiêu chí theo vị trí", f"C1 cho tiền đạo, tiền vệ; C2 cho hậu vệ; {profile[0]}–{profile[-1]} khi nêu hồ sơ"),
        ("Hai kịch bản", f"KB1: {g1} mục tiêu → {n1} tiêu chí; KB2: {g2} mục tiêu → {n2} tiêu chí"),
    ]
    w, gap, y = (CONTENT_W - 0.5) / 3, 0.25, 5.0
    for i, (head, body) in enumerate(cards):
        x = MARGIN + i * (w + gap)
        card(slide, x, y, w, BOTTOM - y, NAVY_TINT)
        text(slide, x + 0.2, y + 0.1, w - 0.4, BOTTOM - y - 0.15, [R(head, bold=True, color=NAVY), body],
             size=SMALL_PT, margin=0, after=4)
    return [
        "Đây là thay đổi chính sau giữa kỳ: cấu trúc phân cấp của AHP ở trang 104 bài giảng, gồm đích, mục tiêu và "
        "tiêu chí.",
        f"Đích là chọn cầu thủ phù hợp nhất với mục tiêu của CLB; có {ctx['kb']['n_goals']} mục tiêu, mỗi mục tiêu "
        "gom các tiêu chí đo được.",
        "Người dùng chọn mục tiêu nào thì chỉ tiêu chí của mục tiêu đó vào bảng quyết định; tiêu chí còn phụ thuộc "
        "vị trí, ví dụ hậu vệ được chấm kỷ luật thay vì bàn thắng và kiến tạo.",
        f"Kịch bản 1 chọn {g1} mục tiêu nên có {n1} tiêu chí, kịch bản 2 chọn {g2} mục tiêu nên có {n2} tiêu chí: "
        "bảng quyết định thay đổi theo lựa chọn của người dùng.",
    ]


def s08_suggestion(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Gợi ý mục tiêu từ tình hình CLB")
    rows = [["Luật", "Điều kiện", "Gợi ý"]] + [[r.code, r.condition, GOAL_NAME[r.goal]] for r in SUGGESTION_RULES]
    table(slide, MARGIN, TOP + 0.05, [0.75, 5.05, 2.0], rows, row_h=0.78, size=15)
    rule_of = {GOAL_NAME[r.goal]: r.code for r in SUGGESTION_RULES}
    x, w = MARGIN + 7.8 + 0.3, SLIDE_W - MARGIN - (MARGIN + 7.8 + 0.3)
    h, gap = 2.35, 0.2
    notes = []
    for i, key in enumerate(SCENARIOS):
        s = ctx[key]
        sq = s["squad"]
        suggested = [g for g, _ in s["suggestions"]]
        added = [g for g in s["goals"] if g not in suggested]
        dropped = [g for g in suggested if g not in s["goals"]]
        assert not dropped, "Slide 8 giả định người dùng giữ mọi gợi ý"
        choice = f"Chọn thêm: {', '.join(added)}" if added else "Chọn đúng các gợi ý"
        y = TOP + 0.05 + i * (h + gap)
        card(slide, x, y, w, h, NAVY_TINT if i == 0 else GREEN_TINT)
        text(slide, x + 0.2, y + 0.1, w - 0.4, h - 0.15, [
            R(s["club"], bold=True, color=NAVY),
            f"{sq['n']} tiền đạo · tuổi TB {sq['mean_age']:.1f} · {sq['expiring']} hết HĐ ≤ 1 năm",
            "→ " + ", ".join(f"{g} ({rule_of[g]})" for g in suggested),
            R(choice, bold=True, color=GREEN),
        ], size=LABEL_PT, margin=0, after=4)
        notes.append((s, suggested, added))
    text(slide, MARGIN, BOTTOM - 0.45, 7.8, 0.45,
         [R("Gợi ý, không áp đặt: người dùng chọn, bỏ hoặc thêm mục tiêu", italic=True, color=MUTED)],
         size=LABEL_PT, margin=0, after=0)
    (s1, sug1, _), (s2, sug2, add2) = notes
    return [
        f"Để người dùng không phải bắt đầu từ trang trắng, cơ sở tri thức có {len(SUGGESTION_RULES)} luật gợi ý mục "
        "tiêu, đọc từ đội hình hiện có của CLB và ngân sách.",
        f"{s1['club']} có hàng công {s1['squad']['mean_age']:.1f} tuổi trung bình và {s1['squad']['expiring']} người "
        f"sắp hết hợp đồng, nên hệ gợi ý {' và '.join(sug1)}.",
        f"{s2['club']} có hàng công trẻ, tuổi trung bình {s2['squad']['mean_age']:.1f}, nên hệ gợi ý "
        f"{' và '.join(sug2)}; người dùng chọn thêm {', '.join(add2)}, đây là quyết định của con người và hệ thống "
        "tôn trọng.",
    ]


def s09_constraints(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Ràng buộc và tiêu chí")
    s1 = f["demo"]["scenarios"]["s1"]
    funnel = s1["funnel"]
    n_all = ctx["data"]["n_players"]
    labels = ["Toàn bộ dữ liệu"] + list(funnel["Ràng buộc"])
    values = [n_all] + [int(v) for v in funnel["Còn lại"]]
    colors = [MUTED] + [NAVY if t == "Hệ thống" else GREEN for t in funnel["Loại"]]
    bar_chart(slide, MARGIN, TOP, 7.0, BOTTOM - TOP - 0.45, labels, values, colors,
              title="Kịch bản 1: số cầu thủ còn lại sau mỗi ràng buộc", number_format="0", max_scale=n_all * 1.18)
    legend = [[R("■ ", color=NAVY), R("Hệ thống, luôn bật    "), R("■ ", color=GREEN), R("Người dùng bật")]]
    text(slide, MARGIN, BOTTOM - 0.4, 7.0, 0.4, legend, size=LABEL_PT, align=PP_ALIGN.CENTER, margin=0, after=0)
    kb, removed = ctx["extra"]["kb"], s1["removed"]
    budget_rule = next(c.label for c in CONSTRAINTS if not c.system and "ngân sách" in c.label)
    text(slide, 7.95, TOP + 0.1, SLIDE_W - MARGIN - 7.95, BOTTOM - TOP - 0.1, [
        f"{kb['n_system']} ràng buộc hệ thống: điều kiện để bài toán có nghĩa",
        f"{kb['n_user']} ràng buộc người dùng (ngân sách, tuổi, giải): tắt mặc định",
        "Điều chỉ là mong muốn → tiêu chí được chấm điểm (C5 độ trẻ, C7 giá)",
        f"KB1 bật «{budget_rule}» (loại {removed[budget_rule]}); KB2 để ngân sách là tiêu chí C7",
        f"Còn < {MIN_CANDIDATES} ứng viên: gợi ý nới ràng buộc người dùng",
    ], size=SMALL_PT, bullets=True, after=12)
    s2 = f["demo"]["scenarios"]["s2"]
    return [
        "Phần người dùng nhập giờ được tách rõ thành ràng buộc và tiêu chí.",
        f"{kb['n_system']} ràng buộc hệ thống luôn bật vì là điều kiện để bài toán có nghĩa: có giá trị thị trường, "
        "đúng vị trí cần tìm, không phải cầu thủ của chính CLB và đủ số phút để chỉ số mỗi 90 phút đáng tin.",
        f"{kb['n_user']} ràng buộc người dùng tắt mặc định. Điều gì chỉ là mong muốn thì để hệ chấm điểm: muốn trẻ "
        "thì chọn mục tiêu đầu tư dài hạn, muốn rẻ thì có tiêu chí giá so với ngân sách.",
        f"Kịch bản 1 bật ràng buộc ngân sách nên loại thêm {removed[budget_rule]} người, còn {s1['n']}; kịch bản 2 "
        f"không bật, ngân sách chỉ là tiêu chí, nên còn {s2['n']} ứng viên.",
        f"Nếu ràng buộc người dùng làm còn dưới {MIN_CANDIDATES} ứng viên, hệ thống gợi ý nới ràng buộc giúp có lại "
        "nhiều ứng viên nhất, và không bao giờ đề nghị nới ràng buộc hệ thống.",
    ]


def s10_values(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Hàm giá trị: đưa mọi tiêu chí về [0, 1]")
    codes = {k: [c.code for c in CRITERIA if c.kind == k] for k in ("benefit", "cost", "target", "budget", "match")}
    mm = sorted(codes["benefit"] + codes["cost"], key=lambda c: int(c[1:]))
    cards = [
        ("Lợi ích / chi phí (min–max)", ["r = (x − min) / (max − min)", "r = (max − x) / (max − min)",
                                         R(f"{', '.join(mm)}", color=MUTED)]),
        ("Gần giá trị mong muốn", ["r = exp(−z²/2), z = (x − x⁰) / σ",
                                   R(f"{', '.join(codes['target'])} chiều cao, σ = độ lệch chuẩn mẫu", color=MUTED)]),
        ("Theo ngân sách (tuyệt đối)", ["ρ = giá / ngân sách", "ρ ≤ 1: r = 1 − ρ/2", "ρ > 1: r = max(0, 1.5 − ρ)",
                                        R(f"{', '.join(codes['budget'])}: không phụ thuộc ứng viên khác",
                                          color=MUTED)]),
        ("Khớp yêu cầu", ["r = 1 nếu khớp, 0 nếu không",
                          R(f"{', '.join(codes['match'])}: vị trí chi tiết, chân thuận", color=MUTED)]),
    ]
    lw, gx, gy = 7.6, 0.25, 0.25
    cw, ch = (lw - gx) / 2, (BOTTOM - TOP - gy) / 2
    for i, (head, body) in enumerate(cards):
        x, y = MARGIN + (i % 2) * (cw + gx), TOP + (i // 2) * (ch + gy)
        card(slide, x, y, cw, ch, GREEN_TINT if i == 2 else NAVY_TINT)
        text(slide, x + 0.2, y + 0.12, cw - 0.4, ch - 0.2, [R(head, bold=True, color=GREEN if i == 2 else NAVY)] + body,
             size=LABEL_PT, margin=0, after=6)
    rho = [0, 0.5, 1, 1.25, 1.5, 2]
    v = [float(x) for x in budget_value(np.array(rho))]
    assert v[2] == 0.5 and v[4] == 0, "Thẻ C7 ghi r = 0.5 tại ngân sách và 0 khi vượt 50%"
    cd = XyChartData()
    series = cd.add_series("r")
    for px, py in zip(rho, v):
        series.add_data_point(px, py)
    x0 = MARGIN + lw + 0.3
    chart = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, Inches(x0), Inches(TOP),
                                   Inches(SLIDE_W - MARGIN - x0), Inches(3.9), cd).chart
    _style_chart(chart, "Điểm C7 theo tỉ lệ giá / ngân sách")
    s = chart.plots[0].series[0]
    s.smooth = False
    s.format.line.color.rgb, s.format.line.width = rgb(GREEN), Pt(3.5)
    s.marker.style, s.marker.size = XL_MARKER_STYLE.CIRCLE, 8
    s.marker.format.fill.solid()
    s.marker.format.fill.fore_color.rgb = rgb(GREEN)
    s.marker.format.line.color.rgb = rgb(GREEN)
    xa, ya = chart.category_axis, chart.value_axis
    _quiet_axis(xa, gridlines=False)
    xa.minimum_scale, xa.maximum_scale, xa.major_unit = 0, 2, 0.5
    xa.tick_labels.number_format, xa.tick_labels.number_format_is_linked = "0.0", False
    _axis_title(xa, "ρ = giá / ngân sách")
    _quiet_axis(ya, gridlines=True)
    ya.minimum_scale, ya.maximum_scale, ya.major_unit = 0, 1, 0.25
    ya.tick_labels.number_format, ya.tick_labels.number_format_is_linked = "0.00", False
    chart.has_legend = False
    text(slide, x0, TOP + 4.05, SLIDE_W - MARGIN - x0, BOTTOM - TOP - 4.05, [
        "Vượt ngân sách vẫn được xét, điểm giảm nhanh và bằng 0 khi vượt 50%",
    ], size=LABEL_PT, margin=0, after=0)
    return [
        "Mỗi tiêu chí được đưa về thang từ 0 đến 1 bằng một hàm giá trị phù hợp với ý nghĩa của nó.",
        "Tiêu chí lợi ích và chi phí dùng min–max như bài giảng; chiều cao dùng hàm Gauss quanh chiều cao mong muốn "
        "theo ví dụ trang 83.",
        "Riêng giá so với ngân sách dùng hàm tuyệt đối: dưới ngân sách điểm từ 1 giảm về 0.5, vượt ngân sách điểm "
        "giảm nhanh và bằng 0 khi vượt 50 phần trăm. Như vậy ngân sách là tiêu chí chứ không phải bộ lọc, và điểm "
        "không phụ thuộc ai khác có trong danh sách.",
        "Hai tiêu chí khớp yêu cầu, vị trí chi tiết và chân thuận, nhận 1 nếu khớp và 0 nếu không. Tiếp theo, bạn "
        "thứ hai trình bày cách lấy trọng số.",
    ]


def s11_ahp(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("AHP hai tầng: trọng số do người dùng quyết định")
    thr = ctx["extra"]["pipeline"]["cr_threshold"]
    tree = ctx["extra"]["tree"]
    lw = 6.1
    text(slide, MARGIN, TOP + 0.05, lw, 3.75, [
        [R("Tầng 1: ", bold=True), R("so sánh cặp các mục tiêu → W(m)")],
        [R("Tầng 2: ", bold=True), R("so sánh tiêu chí trong từng mục tiêu → w(c | m)")],
        [R("Toàn cục: ", bold=True), R("w(c) = W(m) · w(c | m)")],
        f"Mọi cặp bắt đầu ở 1; CR cho từng ma trận, ngưỡng {f2(thr)}",
        f"Ít so sánh hơn: KB2 cần {tree['s2']['tree']} so sánh theo cây, {tree['s2']['flat']} nếu phẳng",
    ], size=SMALL_PT, bullets=True, after=10)
    s1 = f["demo"]["scenarios"]["s1"]["run"].hierarchy
    labels = [c.name for c in s1.criteria]
    colors = [GOAL_COLOR[c.goal] for c in s1.criteria]
    x0 = MARGIN + lw + 0.3
    bar_chart(slide, x0, TOP - 0.1, SLIDE_W - MARGIN - x0, 3.6, labels, [float(w) for w in s1.weights], colors,
              title="Kịch bản 1: trọng số toàn cục", max_scale=float(max(s1.weights)) * 1.3)
    legend = []
    for g, w in s1.goal_weights.items():
        legend += [R("■ ", color=GOAL_COLOR[g]), R(f"{GOAL_NAME[g]} W = {f3(w)}   ")]
    text(slide, x0, TOP + 3.55, SLIDE_W - MARGIN - x0, 0.4, [legend], size=CHART_PT, align=PP_ALIGN.CENTER, margin=0,
         after=0)
    inc = ctx["extra"]["incons"]
    step = inc["steps"][0]
    assert len(inc["steps"]) == 1
    y = TOP + 4.1
    card(slide, MARGIN, y, CONTENT_W, BOTTOM - y, GREEN_TINT)
    text(slide, MARGIN + 0.25, y + 0.1, CONTENT_W - 0.5, BOTTOM - y - 0.15, [
        R("Chỉ ra cặp mâu thuẫn, không chỉ cảnh báo", bold=True, color=GREEN),
        f"Ví dụ {len(inc['names'])} mục tiêu, nhập nhầm «{step['a']}» so với «{step['b']}» = {step['old']}: "
        f"CR = {f3(inc['cr'])} → hệ chỉ ra đúng cặp này, đề xuất {step['new']} → CR = {f3(step['cr'])}",
    ], size=SMALL_PT, margin=0, after=4)
    gw = {GOAL_NAME[g]: w for g, w in s1.goal_weights.items()}
    return [
        "Trọng số lấy bằng AHP theo đúng cây vừa dựng, ở hai tầng.",
        "Tầng 1, người dùng so sánh cặp các mục tiêu đã chọn; tầng 2, so sánh các tiêu chí trong từng mục tiêu. "
        "Trọng số toàn cục của một tiêu chí là tích trọng số mục tiêu và trọng số của nó trong mục tiêu.",
        "Mọi so sánh bắt đầu ở mức ngang nhau, nên nếu người dùng không nói gì thì các mục tiêu nặng như nhau: "
        "không có trọng số nào do nhóm đặt sẵn.",
        f"Ở kịch bản 1, người dùng coi đầu tư dài hạn quan trọng gấp đôi hiệu quả ngay, nên hai mục tiêu nặng "
        f"{f3(gw['Hiệu quả ngay'])} và {f3(gw['Đầu tư dài hạn'])}, như biểu đồ.",
        f"Cây còn giảm số so sánh: kịch bản 2 cần {tree['s2']['tree']} thay vì {tree['s2']['flat']}. Khi CR vượt "
        f"{f2(thr)}, hệ thống chỉ ra cặp lệch nhất và giá trị nên đặt: trong ví dụ, sửa đúng một cặp là CR về "
        f"{f3(step['cr'])}.",
    ]


def s12_topsis(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("TOPSIS, SAW và lời giải thích")
    steps = [("Hàm giá trị", "r ∈ [0, 1]"), ("Trọng số", "v = r · w"), ("A* và A⁻", "max, min theo cột"),
             ("Khoảng cách", "S*, S⁻ (Euclid)"), ("Độ tương tự", "C* = S⁻ / (S*\u00a0+\u00a0S⁻)")]
    w, gap, h = (CONTENT_W - 4 * 0.2) / 5, 0.2, 1.95
    for i, (head, formula) in enumerate(steps):
        x = MARGIN + i * (w + gap)
        card(slide, x, TOP + 0.05, w, h, NAVY_TINT)
        circle_number(slide, x + 0.2, TOP + 0.2, 0.55, str(i + 1), fill=NAVY)
        text(slide, x + 0.2, TOP + 0.85, w - 0.3, h - 0.9, [R(head, bold=True, color=NAVY), formula], size=SMALL_PT,
             margin=0, after=4)
    y = TOP + h + 0.3
    hh = BOTTOM - y
    lw = 5.9
    card(slide, MARGIN, y, lw, hh, GREEN_TINT)
    text(slide, MARGIN + 0.25, y + 0.15, lw - 0.5, hh - 0.25, [
        R("Giải thích theo mục tiêu", bold=True, color=GREEN),
        "Điểm mục tiêu s(m) = Σ w(c | m) · r(c)",
        "“Vì sao #k”: điểm đến từ mục tiêu nào, mạnh yếu ở đâu, so với đội hiện có",
        "SAW d = Σ w · r để đối chiếu",
    ], size=LABEL_PT, margin=0, after=8)
    worked, extra = ctx["worked"], ctx["extra"]["worked"]
    s2 = ctx["s2"]
    first_full = s2["explanations"][0]["name"]
    first_ex = worked["order"][0]
    assert first_ex != first_full and not worked["same_order"]
    levels = sorted({float(row[extra["j"]["C8"]]) for row in worked["raw_X"]})
    c8_ex = " và ".join(short(v) for v in levels)
    c8_pool = f"{short(extra['c8_min'])} đến {short(extra['c8_max'])}"
    rx, rw = MARGIN + lw + 0.3, CONTENT_W - lw - 0.3
    card(slide, rx, y, rw, hh, NAVY_TINT)
    text(slide, rx + 0.25, y + 0.15, rw - 0.5, hh - 0.25, [
        R("Tính tay top-5 kịch bản 2", bold=True, color=NAVY),
        f"Chuẩn hoá trên 5 người: {first_ex} đứng đầu vì C8 chỉ có {c8_ex} năm",
        f"Trên {s2['n_candidates']} ứng viên (C8 từ {c8_pool} năm): {first_full} đứng đầu",
        R("→ luôn chuẩn hoá trên toàn bộ tập; C7 dùng hàm tuyệt đối", bold=True),
    ], size=LABEL_PT, margin=0, after=8)
    return [
        "Xếp hạng chính dùng TOPSIS theo năm bước ở trang 92 của bài giảng, trên ma trận giá trị vừa tính.",
        "Để giải thích, hệ tính điểm của từng mục tiêu bằng trọng số trong mục tiêu nhân giá trị tiêu chí; từ đó "
        "biết điểm của mỗi cầu thủ đến từ mục tiêu nào. SAW được tính trên cùng dữ liệu để đối chiếu.",
        f"Báo cáo có ví dụ tính tay với top-5 kịch bản 2. Khi chuẩn hoá chỉ trên năm người, {first_ex} đứng đầu vì "
        f"số năm hợp đồng chỉ có hai mức {c8_ex} năm, min–max kéo giãn chênh lệch một năm "
        "thành cả thang điểm.",
        f"Trên toàn bộ {s2['n_candidates']} ứng viên, {first_full} đứng đầu. Bài học: thứ hạng phải lấy từ chuẩn hoá "
        "trên toàn bộ tập, và đó cũng là lý do ngân sách dùng hàm giá trị tuyệt đối.",
    ]


def s13_demo(deck: Deck, ctx: dict, f: dict) -> list[str]:
    tabs = f["demo"]["tabs"]
    slide = deck.new(f"Demo: giao diện {len(tabs)} tab", kicker=f"Ảnh chụp: {SCENARIOS['s1'].title}")
    # Tab ③ cao gấp đôi tab ② nên cột của nó hẹp hơn; hai ảnh cùng chiều cao tối đa dưới thanh tiêu đề.
    top, bottom, label_h, gx = TITLE_H + 0.1, 6.85, 0.36, 0.3
    w2 = 7.0
    for key, tab, x, w in [("muctieu", 1, MARGIN, w2), ("xephang", 2, MARGIN + w2 + gx, CONTENT_W - w2 - gx)]:
        text(slide, x, top, w, label_h, [R(f"Tab {tabs[tab]}", bold=True, color=NAVY)], size=LABEL_PT, margin=0,
             after=0, align=PP_ALIGN.CENTER)
        picture(slide, BUILD / ctx["screens"][key], x, top + label_h, w, bottom - top - label_h, border=True,
                valign="top")
    return [
        DEMO_NOTE,
        "Bây giờ em chuyển sang demo trực tiếp trên ứng dụng Streamlit đang chạy sẵn.",
        f"Giao diện có {len(tabs)} tab đi theo ba giai đoạn ra quyết định; em chạy kịch bản 1 của Valencia qua các "
        "tab, lưu lại, rồi nạp kịch bản 2 của Chelsea và đặt hai kết quả cạnh nhau.",
        "Nếu laptop gặp sự cố, nhóm dùng các ảnh chụp trên slide này và các hình 4.2–4.7 trong báo cáo.",
    ]


def _scenario_slide(deck: Deck, ctx: dict, f: dict, key: str, cards: list[list]) -> None:
    s = ctx[key]
    d = f["demo"]["scenarios"][key]
    slide = deck.new(f"Kịch bản {key[-1]}: {s['club']}")
    goals = ", ".join(f"{g} ({f2(w)})" for g, w in ctx["extra"]["ch5"][key]["goal_weights"].items())
    budget = "bật «Không vượt ngân sách»" if s["cap_budget"] else "ngân sách là tiêu chí C7"
    text(slide, MARGIN, TOP - 0.1, CONTENT_W, 0.9, [
        [R(s["description"], bold=True, color=GREEN)],
        [R(f"Mục tiêu: {goals} · {budget} → ", color=MUTED), R(f"{d['n']} ứng viên", bold=True, color=MUTED)],
    ], size=LABEL_PT, margin=0, after=4)
    rows = [["Hạng", "Cầu thủ", "CLB", "Tuổi", "Giá (tr €)", "C*", "Đóng góp chính"]]
    rows += [[r["rank"], r["name"], r["club"], f"{r['age']:.0f}", short(r["price_m"]), f3(r["c"]), r["top_goal"]]
             for r in d["top"]]
    C, L = PP_ALIGN.CENTER, PP_ALIGN.LEFT
    table(slide, MARGIN, TOP + 0.85, [0.95, 2.85, 2.85, 0.95, 1.45, 1.05, 2.03], rows, row_h=0.42, size=SMALL_PT,
          align=[C, L, L, C, C, C, L], highlight=1)
    y = TOP + 0.85 + 6 * 0.42 + 0.25
    w = (CONTENT_W - 0.3) / 2
    for i, paras in enumerate(cards):
        x = MARGIN + i * (w + 0.3)
        card(slide, x, y, w, BOTTOM - y, NAVY_TINT if i == 0 else GREEN_TINT)
        text(slide, x + 0.2, y + 0.1, w - 0.4, BOTTOM - y - 0.15, paras, size=LABEL_PT, margin=0, after=3)


def s14_scenario1(deck: Deck, ctx: dict, f: dict) -> list[str]:
    s1, ch = ctx["s1"], ctx["extra"]["ch5"]["s1"]
    e1 = s1["explanations"][0]
    warn = "Ít được ra sân ở CLB"
    assert warn in e1["notes"] and e1["weaknesses"]
    sens = s1["sensitivity"]
    _scenario_slide(deck, ctx, f, "s1", [
        [R(f"Vì sao #1 — {e1['name']}", bold=True, color=NAVY),
         f"Điểm đến từ {shares(e1['contributions'])}",
         e1["squad"][0]],
        [R("Cái giá của lựa chọn", bold=True, color=GREEN),
         f"Yếu: {', '.join(e1['weaknesses']).lower()}; nhận xét “{warn}”",
         f"Giữ hạng 1 khi W({sens['goal']}) ∈ [{f2(sens['a'])}; {f2(sens['b'])}] (slide {slide_no(s17_sensitivity)})"],
    ])
    counts = dict(ch["top_goal_counts"])
    return [
        f"Kịch bản 1 là {s1['club']}: hàng công nhiều tuổi, cần tiền đạo với ngân sách "
        f"{short(s1['budget'])} triệu euro và không được vượt. Người dùng chọn hai mục tiêu được gợi ý và coi đầu tư "
        "dài hạn quan trọng gấp đôi.",
        f"Còn {s1['n_candidates']} ứng viên. {e1['name']}, {e1['age']:.0f} tuổi, đứng đầu với C sao "
        f"{f3(e1['c'])}; cả {counts.get('Đầu tư dài hạn', 0)} người trong top-10 nhận phần điểm lớn nhất từ đầu tư "
        f"dài hạn, tuổi trung vị {s1['median_age_top10']:.1f}.",
        f"Lời giải thích nói theo mục tiêu của người dùng: điểm đến từ {shares(e1['contributions'])}; và so với đội: "
        f"{ch['vs']['ga']:.2f} bàn thắng và kiến tạo mỗi 90 phút, hơn mức {ch['vs']['best_ga']:.2f} của tiền đạo tốt "
        "nhất hiện tại.",
        f"Hệ thống cũng nói rõ cái giá: yếu ở {', '.join(e1['weaknesses']).lower()}. Nếu CLB thấy rủi ro đó lớn, họ "
        "tăng trọng số hiệu quả ngay; slide độ nhạy cho biết tăng tới đâu thì đề xuất đổi.",
    ]


def s15_scenario2(deck: Deck, ctx: dict, f: dict) -> list[str]:
    s2 = ctx["s2"]
    e1 = s2["explanations"][0]
    suggested = [g for g, _ in s2["suggestions"]]
    added = [g for g in s2["goals"] if g not in suggested]
    note = "Rủi ro giảm phong độ, giá trị bán lại thấp"
    assert note in e1["notes"] and not e1["weaknesses"] and len(added) == 1
    _scenario_slide(deck, ctx, f, "s2", [
        [R(f"Người dùng thêm «{added[0]}»", bold=True, color=NAVY),
         "ngoài hai gợi ý: quyết định của con người, hệ tôn trọng",
         "Ngân sách không bật thành ràng buộc, chỉ tác động qua C7"],
        [R(f"Vì sao #1 — {e1['name']}", bold=True, color=GREEN),
         f"Điểm đến từ {shares(e1['contributions'])}",
         f"Không điểm yếu trong tiêu chí đã chọn; nhận xét “{note}”"],
    ])
    return [
        f"Kịch bản 2 là {s2['club']}: cùng cần tiền đạo, cùng {short(s2['budget'])} triệu euro, nhưng hàng công rất "
        f"trẻ, tuổi trung bình {s2['squad']['mean_age']:.1f}.",
        f"Hệ gợi ý {' và '.join(suggested)}; người dùng thêm {added[0]} vì muốn dành ngân sách cho vị trí khác. "
        "Ngân sách không bật thành ràng buộc nên còn nhiều ứng viên hơn.",
        f"Top-10 là các tiền đạo từng trải, tuổi trung vị {s2['median_age_top10']:.1f}, giá trung vị chỉ "
        f"{short(s2['median_price_top10'])} triệu euro. {e1['name']} đứng đầu, điểm đến từ "
        f"{shares(e1['contributions'])}.",
        f"Anh ấy không có điểm yếu trong các tiêu chí đã chọn, nhưng nhận xét “{note}” nhắc người dùng rằng đầu tư "
        "dài hạn không nằm trong mục tiêu của họ.",
    ]


def s16_compare(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Cùng nhu cầu, khác mục tiêu → khác danh sách")
    lw = 7.4
    picture(slide, BUILD / ctx["fig"]["compare"], MARGIN, TOP - 0.15, lw, 4.5, valign="top")
    cmp, s1, s2 = ctx["cmp"], ctx["s1"], ctx["s2"]
    text(slide, MARGIN, TOP + 4.5, lw, BOTTOM - TOP - 4.5, [
        f"Cùng tiền đạo, cùng {short(s1['budget'])} tr €: khác biệt đến từ mục tiêu và so sánh cặp của người dùng",
    ], size=SMALL_PT, margin=0, after=0)
    stats = [
        (f"{cmp['common_top10']}/10", "cầu thủ chung trong top-10"),
        (f"#{cmp['s1_top1_in_s2']}", f"hạng của {s1['explanations'][0]['name']} (#1 KB1) trong KB2"),
        (f"#{cmp['s2_top1_in_s1']}", f"hạng của {s2['explanations'][0]['name']} (#1 KB2) trong KB1"),
        (f"{s1['median_age_top10']:.1f} / {s2['median_age_top10']:.1f}", "tuổi trung vị top-10 KB1 / KB2"),
    ]
    x = MARGIN + lw + 0.35
    w = SLIDE_W - MARGIN - x
    h, gap = 1.22, 0.16
    for i, (value, label) in enumerate(stats):
        y = TOP - 0.1 + i * (h + gap)
        card(slide, x, y, w, h, GREEN_TINT if i == 0 else NAVY_TINT)
        text(slide, x + 0.2, y + 0.05, w - 0.4, 0.62, [R(value, bold=True, color=GREEN)], size=32, margin=0, after=0)
        text(slide, x + 0.2, y + 0.66, w - 0.4, 0.55, [label], size=LABEL_PT, margin=0, after=0)
    return [
        "Đây là phép thử trực tiếp cho góp ý giữa kỳ.",
        f"Hai CLB có cùng nhu cầu bề ngoài: cùng tìm tiền đạo, cùng {short(s1['budget'])} triệu euro. Nếu tiêu chí "
        "không phụ thuộc lựa chọn của người dùng, hai danh sách sẽ trùng nhau.",
        f"Thực tế hai top-10 có {cmp['common_top10']} cầu thủ chung: người đứng đầu kịch bản 1 chỉ xếp thứ "
        f"{cmp['s1_top1_in_s2']} ở kịch bản 2, và ngược lại thứ {cmp['s2_top1_in_s1']}.",
        f"Biểu đồ cho thấy top-10 kịch bản 1 trẻ, tuổi trung vị {s1['median_age_top10']:.1f}, còn kịch bản 2 từng "
        f"trải, {s2['median_age_top10']:.1f}; mọi khác biệt đó đến từ mục tiêu và so sánh cặp mà người dùng nhập.",
    ]


def _until_cap(xs: list[float], ys: list[int], cap: int) -> list[tuple[float, float]]:
    # Báo cáo cắt trục ở hạng `cap`; tự cắt đường tại điểm vượt trục thay vì trông vào cách từng phần mềm trình
    # chiếu xử lý điểm nằm ngoài trục. Mỗi đoạn liền nằm trong trục là một danh sách điểm riêng.
    runs, cur = [], []
    for i, (x, y) in enumerate(zip(xs, ys)):
        if y <= cap:
            if not cur and i > 0:
                x0, y0 = xs[i - 1], ys[i - 1]
                cur.append((x0 + (x - x0) * (y0 - cap) / (y0 - y), float(cap)))
            cur.append((x, float(y)))
        elif cur:
            x0, y0 = xs[i - 1], ys[i - 1]
            cur.append((x0 + (x - x0) * (cap - y0) / (y - y0), float(cap)))
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return runs


def _sensitivity_chart(slide, table: pd.DataFrame, current: float, goal: str, x, y, w, h) -> None:
    xs = [float(v) for v in table.index]
    cd = XyChartData()
    owners = []
    for k, name in enumerate(table.columns):
        for run in _until_cap(xs, [int(v) for v in table[name]], SENS_RANK_CAP):
            series = cd.add_series(name)
            for px, py in run:
                series.add_data_point(px, py)
            owners.append(k)
    marker = cd.add_series(f"Trọng số hiện tại ({f3(current)})")
    marker.add_data_point(current, 0)
    marker.add_data_point(current, SENS_RANK_CAP)

    chart = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, Inches(x), Inches(y), Inches(w), Inches(h),
                                   cd).chart
    _style_chart(chart)
    plot_series = list(chart.plots[0].series)
    for series, k in zip(plot_series, owners):
        color = LINE_COLORS[k]
        series.smooth = False
        line = series.format.line
        line.color.rgb, line.width = rgb(color), Pt(3.5 if k == 0 else 2.5)
        series.marker.style, series.marker.size = XL_MARKER_STYLE.CIRCLE, 7
        series.marker.format.fill.solid()
        series.marker.format.fill.fore_color.rgb = rgb(color)
        series.marker.format.line.color.rgb = rgb(color)
    m = plot_series[-1]
    m.smooth = False
    m.marker.style = XL_MARKER_STYLE.NONE
    m.format.line.color.rgb, m.format.line.width = rgb(MUTED), Pt(2)
    m.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH

    xa, ya = chart.category_axis, chart.value_axis
    _quiet_axis(xa, gridlines=False)
    xa.minimum_scale, xa.maximum_scale, xa.major_unit = 0, 1, 0.1
    xa.tick_labels.number_format, xa.tick_labels.number_format_is_linked = "0.0", False
    _axis_title(xa, f"Trọng số «{goal}»")
    _quiet_axis(ya, gridlines=True)
    ya.minimum_scale, ya.maximum_scale, ya.major_unit = 0, SENS_RANK_CAP, 5
    # Hạng 1 nằm ở đỉnh như bảng xếp hạng; trục hoành vẫn ở dưới vì nó cắt trục tung tại giá trị lớn nhất.
    ya.reverse_order = True
    ya.crosses = XL_AXIS_CROSSES.MAXIMUM
    # Không có hạng 0: ẩn nhãn 0 để vạch trên cùng không bị đọc nhầm là một hạng.
    ya.tick_labels.number_format, ya.tick_labels.number_format_is_linked = '[=0]"";0', False
    _axis_title(ya, f"Hạng TOPSIS (≤ {SENS_RANK_CAP})")
    # Một cầu thủ có thể thành nhiều đoạn khi rơi khỏi trục rồi quay lại; chú giải chỉ giữ đoạn đầu của mỗi người.
    chart.has_legend = True
    chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
    chart.legend.font.size = Pt(CHART_PT)
    legend = chart.legend._element
    seen = set()
    for idx, k in enumerate(owners):
        if k in seen:
            entry = etree.SubElement(legend, qn("c:legendEntry"))
            etree.SubElement(entry, qn("c:idx")).set("val", str(idx))
            etree.SubElement(entry, qn("c:delete")).set("val", "1")
        seen.add(k)
    # Schema của c:legend đòi legendEntry đứng ngay sau c:legendPos.
    pos = legend.find(qn("c:legendPos"))
    for entry in legend.findall(qn("c:legendEntry")):
        legend.remove(entry)
        pos.addnext(entry)
        pos = entry


def s17_sensitivity(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Độ nhạy theo trọng số mục tiêu")
    d = f["demo"]["scenarios"]["s1"]
    sens, rep = d["sens"], ctx["s1"]["sensitivity"]
    h = d["run"].hierarchy
    goal = GOAL_NAME[d["sens_goal"]]
    a, b = sens.stable
    assert (round(a, 2), round(b, 2)) == (round(rep["a"], 2), round(rep["b"], 2)), "khoảng ổn định khác báo cáo"
    after = ctx["extra"]["ch5"]["s1"]["after"]
    fig_w, chart_h = 6.8, 4.55
    _sensitivity_chart(slide, sens.table, h.goal_weights[d["sens_goal"]], goal, MARGIN, TOP - 0.15, fig_w, chart_h)
    below = TOP - 0.15 + chart_h + 0.1
    text(slide, MARGIN, below, fig_w, BOTTOM - below, [
        [R("KB1: ", bold=True, color=GREEN),
         R(f"{rep['top1']} giữ hạng 1 khi W ∈ [{f2(a)}; {f2(b)}] (hiện tại {f3(rep['current'])}); tại "
           f"{f2(after['weight'])}, {after['leader']} lên đầu")],
    ], size=LABEL_PT, margin=0)
    x = MARGIN + fig_w + 0.3
    w = SLIDE_W - MARGIN - x
    text(slide, x, TOP - 0.1, w, 0.45, [R("Khoảng ổn định của top-1", bold=True, color=NAVY)], size=SMALL_PT, margin=0,
         after=0)
    rows = [["KB", "Mục tiêu", "W", "Khoảng"]]
    for key in SCENARIOS:
        ch = ctx["extra"]["ch5"][key]
        for g, (lo, hi) in ch["stable"].items():
            rows.append([key[-1], GOAL_NAME[g], f2(ch["goal_weights"][GOAL_NAME[g]]), f"[{f2(lo)}; {f2(hi)}]"])
    C, L = PP_ALIGN.CENTER, PP_ALIGN.LEFT
    table(slide, x, TOP + 0.4, [0.55, 2.0, 0.7, w - 3.25], rows, row_h=0.42, size=15, align=[C, L, C, C])
    y = TOP + 0.4 + len(rows) * 0.42 + 0.25
    text(slide, x, y, w, BOTTOM - y, [
        [R("TOPSIS–SAW: ", bold=True, color=NAVY),
         R(f"ρ = {f3(ctx['s1']['spearman'])} và {f3(ctx['s2']['spearman'])}; top-10 trùng "
           f"{ctx['s1']['overlap']}/10 và {ctx['s2']['overlap']}/10")],
    ], size=LABEL_PT, margin=0, after=0)
    m1 = ctx["extra"]["ch5"]["s2"]["stable"]["M1"]
    return [
        "Trọng số mục tiêu là chủ quan, nên hệ thống cho người dùng thử thay đổi trọng số của một mục tiêu, các mục "
        "tiêu còn lại co giãn theo tỷ lệ.",
        f"Ở kịch bản 1, {rep['top1']} giữ hạng 1 khi trọng số {goal.lower()} nằm trong {f2(a)} đến {f2(b)}; hiện tại "
        f"là {f3(rep['current'])}. Từ {f2(after['weight'])}, {after['leader']}, {after['leader_age']:.0f} tuổi, lên "
        "đầu: người dùng biết chính xác ở mức ưu tiên nào thì nên cân nhắc một cầu thủ đã chín muồi.",
        f"Bảng bên phải lặp lại cho mọi mục tiêu. Ở kịch bản 2, khoảng theo hiệu quả ngay chỉ từ {f2(m1[0])} đến "
        f"{f2(m1[1])}, nên kết quả nên đọc như một danh sách ngắn.",
        f"So với SAW, hệ số Spearman là {f3(ctx['s1']['spearman'])} và {f3(ctx['s2']['spearman'])}: hai phương pháp "
        "thống nhất về thứ tự tổng thể.",
    ]


def s18_verification(deck: Deck, ctx: dict, f: dict) -> list[str]:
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
        "Tính tay top-5 kịch bản 2: khớp chương trình tới 4 chữ số",
    ], size=SMALL_PT, bullets=True, after=8)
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
        text(slide, x + 0.3 + col * (w - 0.6) / 2, TOP + 2.1, (w - 0.6) / 2, 1.7, chunk, size=SMALL_PT, margin=0,
             after=6)
    text(slide, x + 0.3, TOP + 3.45, w - 0.6, BOTTOM - TOP - 3.55,
         [f"Có test cho ca dễ lỗi: < {MIN_CANDIDATES} ứng viên, chưa chọn mục tiêu, CR ≥ 0.10, 1 mục tiêu"],
         size=SMALL_PT, margin=0, after=0)
    return [
        "Nhóm kiểm chứng tính đúng đắn theo ba cách.",
        f"Thứ nhất, tái tạo ví dụ AHP chọn nghề nghiệp ở trang 105 đến 107 của bài giảng: thứ hạng "
        f"{lec_x['ranking'].replace('>', 'lớn hơn')} trùng slide, chênh lệch lớn nhất {fmt(lec_x['max_diff'])}; ví dụ "
        f"chuẩn hoá Gauss ở trang 83 cũng cho đúng sigma {norm['slide_sigma']}.",
        "Thứ hai, ví dụ tính tay top-5 kịch bản 2 trong báo cáo khớp kết quả chương trình tới 4 chữ số thập phân.",
        f"Thứ ba, cả {tests['total']} ca kiểm thử tự động đều đạt, gồm các tình huống dễ lỗi như còn quá ít ứng viên, "
        "chưa chọn mục tiêu, ma trận so sánh mâu thuẫn hay chỉ có một mục tiêu.",
    ]


def s19_limits(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Hạn chế và hướng phát triển")
    n_gk = ctx["data"]["n_goalkeepers"]
    cols = [
        ("Hạn chế", NAVY_TINT, NAVY, [
            "Chỉ có giải VĐQG, lát cắt 7/2026; giá Transfermarkt là ước tính, không có lương",
            f"Không có chỉ số phòng ngự, thủ môn: hậu vệ đánh giá gián tiếp, {n_gk} thủ môn ngoài phạm vi",
            "Luật gợi ý và ngưỡng là nhận định của nhóm, chưa qua chuyên gia",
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
        f"đánh giá gián tiếp và {n_gk} thủ môn nằm ngoài phạm vi; giá Transfermarkt cũng chỉ là ước tính.",
        "Các luật gợi ý mục tiêu và ngưỡng của chúng là nhận định của nhóm, chưa được chuyên gia kiểm định; dù vậy "
        "chúng chỉ là gợi ý, người dùng vẫn quyết định.",
        "Hướng phát triển gồm thêm ELECTRE hoặc PROMETHEE để đối chiếu không bù trừ, mở rộng thành hệ trợ giúp quyết "
        "định nhóm cho nhiều chuyên gia tuyển trạch với toán tử OWA, và bổ sung dữ liệu chi tiết hơn.",
    ]


def s20_roles(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Phân công công việc")
    ranges = presenter_ranges()
    rows = [
        ["", "Hệ con", "Báo cáo", "Thuyết trình"],
        ["Thành viên 1", "Dữ liệu, tri thức", "Chương 1, 2, 4", f"Slide {ranges['TV1']}"],
        ["Thành viên 2", "Mô hình, hội thoại", "Chương 3, 5", f"Slide {ranges['TV2']}, demo"],
        ["Cả hai", "Kiểm thử bản demo", "Chương 6", "Làm slide, hỏi đáp"],
    ]
    table(slide, MARGIN, TOP + 0.1, [2.35, 3.0, 2.6, 4.18], rows, row_h=0.62)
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
    demo_i = slide_no(s13_demo) - 1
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


def s21_conclusion(deck: Deck, ctx: dict, f: dict) -> list[str]:
    slide = deck.new("Kết luận")
    tests = ctx["extra"]["tests"]
    common = ctx["cmp"]["common_top10"]
    text(slide, MARGIN, TOP + 0.15, 7.6, BOTTOM - TOP - 0.2, [
        "CLB chọn mục tiêu; hệ dựng cây ĐÍCH → mục tiêu → tiêu chí, AHP hai tầng",
        "Ràng buộc chỉ khi người dùng bật; mong muốn được chấm bằng hàm giá trị",
        f"Cùng nhu cầu, khác mục tiêu: {common}/10 cầu thủ chung; giải thích theo mục tiêu, so với đội",
        f"Kiểm chứng: ví dụ bài giảng, tính tay, {tests['passed']}/{tests['total']} kiểm thử; độ nhạy cho biết đề "
        "xuất vững đến đâu",
    ], size=BODY_PT, bullets=True, after=16)
    x = 8.6
    card(slide, x, TOP + 0.15, SLIDE_W - MARGIN - x, BOTTOM - TOP - 0.2, NAVY,
         paras=[R("Cảm ơn thầy và các bạn đã lắng nghe!", bold=True, color=WHITE),
                R("Hỏi đáp", bold=True, color=PALE, size=36)],
         size=26, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, after=18, margin=0.3)
    return [
        "Tóm lại, sau góp ý giữa kỳ, hệ thống được dựng lại quanh lựa chọn của người dùng: CLB chọn mục tiêu, hệ "
        "dựng cây đích, mục tiêu, tiêu chí và lấy trọng số bằng AHP hai tầng từ các so sánh của người dùng.",
        "Ràng buộc chỉ áp dụng khi người dùng bật; những gì chỉ là mong muốn được chấm điểm bằng hàm giá trị.",
        f"Hai CLB cùng nhu cầu nhưng khác mục tiêu nhận hai danh sách với {common} cầu thủ chung trong top-10, kèm "
        "lời giải thích theo mục tiêu và so với đội hiện có.",
        f"Tính đúng đắn được kiểm chứng bằng ví dụ bài giảng, ví dụ tính tay và {tests['passed']} trên "
        f"{tests['total']} ca kiểm thử. Nhóm em xin cảm ơn thầy và các bạn, và sẵn sàng trả lời câu hỏi.",
    ]


# Mỗi thành viên trình bày phần hệ con mình phụ trách (bảng phân công, slide 20); demo do TV2 thực hiện.
SLIDES = [
    (s01_cover, "TV1"), (s02_problem, "TV1"), (s03_feedback, "TV1"), (s04_process, "TV1"), (s05_data, "TV1"),
    (s06_architecture, "TV1"), (s07_hierarchy, "TV1"), (s08_suggestion, "TV1"), (s09_constraints, "TV1"),
    (s10_values, "TV1"), (s11_ahp, "TV2"), (s12_topsis, "TV2"), (s13_demo, "TV2"), (s14_scenario1, "TV2"),
    (s15_scenario2, "TV2"), (s16_compare, "TV2"), (s17_sensitivity, "TV2"), (s18_verification, "TV2"),
    (s19_limits, "TV2"), (s20_roles, "TV1"), (s21_conclusion, "TV2"),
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
    assert len(deck.prs.slides) == len(SLIDES)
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
    k1, k2 = demo["scenarios"]["s1"], demo["scenarios"]["s2"]
    s1, s2 = ctx["s1"], ctx["s2"]
    e1, e2 = s1["explanations"][0], s2["explanations"][0]
    t1, t2 = k1["top"], k2["top"]
    cr = demo["cr_demo"]
    thr = ctx["extra"]["pipeline"]["cr_threshold"]
    after = ctx["extra"]["ch5"]["s1"]["after"]
    top_k = demo["scenario_top"]
    lab = {
        "pick": "Nạp ví dụ có sẵn", "load": "Nạp ví dụ", "goals": "Mục tiêu bạn theo đuổi",
        "save": "Lưu kịch bản hiện tại", "sens": "Mục tiêu cần thay đổi trọng số", "rho": "Spearman TOPSIS–SAW",
        "overlap": "Trùng nhau trong top-10", "cap": "Không vượt ngân sách", "funnel": "Phễu ràng buộc",
    }
    _check_labels(list(lab.values()) + tabs + [
        "Đội hiện có ở vị trí này", "Số cầu thủ", "Tuổi trung bình", "Hết hợp đồng trong ≤ 1 năm", "Ứng viên (",
        "Gợi ý từ tình hình của bạn", "Cây quyết định và trọng số", "Trọng số toàn cục", "nhất quán",
        "Cặp mâu thuẫn nhất", "nên đặt khoảng", "Vì sao #", "Điểm đến từ", "So sánh cầu thủ theo mục tiêu",
        "giữ vị trí số 1 khi trọng số", "Trọng số hiện tại", "So sánh các kịch bản (what-if)",
        "cầu thủ chung trong top-",
        "Kịch bản {chr(ord('A')",
    ])

    def sliders_md(d: dict) -> str:
        return "; ".join(f"“{label}” = {v}" for _, label, v in d["sliders"])

    def cr_md(d: dict) -> str:
        parts = []
        for title, lv in zip(["Ma trận các mục tiêu"] + [f"Ma trận tiêu chí của «{GOAL_NAME[g]}»"
                                                         for g in d["run"].hierarchy.goals.codes], d["levels"]):
            if len(lv.codes) >= 3:
                assert lv.result.consistent
                parts.append(f"“{title}: CR = {lv.result.cr:.3f} < {thr:.2f} ✓ nhất quán”")
        return ", ".join(parts)

    def goal_weights(key: str) -> str:
        return ", ".join(f"{g} {w:.3f}" for g, w in ctx["extra"]["ch5"][key]["goal_weights"].items())

    def chosen_md(key: str) -> str:
        suggested = {g for g, _ in ctx[key]["suggestions"]}
        return ", ".join(f"“{g}{' 💡' if g in suggested else ''}”" for g in ctx[key]["goals"])

    def chart_md(d: dict) -> str:
        n_goals = len(d["run"].hierarchy.goals.codes)
        kind = "radar" if n_goals >= 3 else "cột nhóm"
        return f"biểu đồ {kind} {n_goals} mục tiêu cho {', '.join(r['name'] for r in d['top'][:3])}"

    sq1, sq2 = s1["squad"], s2["squad"]
    rm1 = k1["removed"]
    added2 = [g for g in s2["goals"] if g not in {g for g, _ in s2["suggestions"]}]
    note2 = next(n for n in e2["notes"] if n.startswith("Rủi ro"))
    a, b = k1["sens"].stable
    sens_goal = GOAL_NAME[k1["sens_goal"]]
    names1 = ", ".join(r["name"] for r in t1[:top_k])
    names2 = ", ".join(k2["run"].ranked["name"].head(top_k))
    assert demo["common_top"] == 0, "Bước 11 nói hai kịch bản không có cầu thủ chung"
    results_slide, demo_slide = slide_no(s14_scenario1), slide_no(s13_demo)

    steps = [
        ("Mở ứng dụng", 20,
         "Chuyển sang trình duyệt đang mở `http://localhost:8501` (app chạy sẵn; tải lại trang F5 để về trạng thái "
         "ban đầu).",
         f"Đây là giao diện của hệ thống: {len(tabs)} tab đi theo ba giai đoạn ra quyết định của Simon, từ nêu bài "
         "toán, chọn mục tiêu tới xếp hạng và phân tích.",
         f"{len(tabs)} tab từ “{tabs[0]}” đến “{tabs[-1]}”; tab ① ở giá trị mặc định, chưa chọn CLB."),
        ("Kịch bản 1: bài toán của Valencia", 50,
         f"Ở tab “{tabs[0]}”, ô “{lab['pick']}” đang là “{SCENARIOS['s1'].title}”; bấm “{lab['load']}”.",
         f"Kịch bản 1: giám đốc thể thao của {s1['club']} cần một tiền đạo, ngân sách {short(s1['budget'])} triệu "
         f"euro và không được vượt. Hệ thống đọc đội hình hiện có: {sq1['n']} tiền đạo, tuổi trung bình "
         f"{sq1['mean_age']:.1f}, {sq1['expiring']} người sắp hết hợp đồng. Ràng buộc ngân sách do người dùng bật loại "
         f"{rm1[lab['cap']]} người; còn {k1['n']} ứng viên.",
         f"Mục “Đội hiện có ở vị trí này — {s1['club']}”: Số cầu thủ **{sq1['n']}**, Tuổi trung bình "
         f"**{sq1['mean_age']:.1f}**, Hết hợp đồng trong ≤ 1 năm **{sq1['expiring']}**; ô “{lab['cap']}” được tích; "
         f"bảng “{lab['funnel']}” dòng cuối “{lab['cap']} · Người dùng · {k1['n']} · {rm1[lab['cap']]}”; tiêu đề "
         f"**“Ứng viên ({k1['n']})”**."),
        ("Mục tiêu và so sánh cặp", 60,
         f"Mở tab “{tabs[1]}”; chỉ vào hai dòng 💡, ô “{lab['goals']}”, các thanh trượt và bảng trọng số.",
         f"Từ tình hình đội, cơ sở tri thức gợi ý {' và '.join(g for g, _ in s1['suggestions'])}; người dùng quyết "
         "định chọn cả hai. Hệ thống dựng cây: mỗi mục tiêu kéo theo tiêu chí của nó. Người dùng so sánh cặp ở hai "
         f"tầng, coi đầu tư dài hạn quan trọng gấp đôi; trọng số mục tiêu là {goal_weights('s1')}. Trọng số toàn cục "
         "là tích trọng số mục tiêu và trọng số trong mục tiêu.",
         f"Ô “{lab['goals']}”: {chosen_md('s1')}. Thanh trượt: {sliders_md(k1)}. {cr_md(k1)}. Bảng dưới “Cây quyết "
         f"định và trọng số”, cột “Trọng số toàn cục”: "
         + ", ".join(f"{c.name} {w:.3f}" for c, w in zip(k1["run"].hierarchy.criteria, k1["run"].hierarchy.weights))
         + "."),
        ("Xếp hạng và giải thích", 60,
         f"Mở tab “{tabs[2]}”; chỉ dòng đầu bảng và hai chỉ số; bấm mở “Vì sao #1 — {t1[0]['name']}”; kéo xuống "
         "biểu đồ so sánh.",
         f"TOPSIS xếp {t1[0]['name']} của {t1[0]['club']}, {t1[0]['age']:.0f} tuổi, giá {short(t1[0]['price_m'])} "
         f"triệu, đứng đầu với C sao {f3(t1[0]['c'])}. Lời giải thích nói theo mục tiêu của người dùng: điểm đến từ "
         f"{shares(e1['contributions'])}; và so với đội: {e1['squad'][0]}. Hệ thống cũng nêu cái giá: yếu ở "
         f"{', '.join(e1['weaknesses']).lower()}.",
         f"Hạng 1 **{t1[0]['name']}** ({t1[0]['club']}), C* = {f3(t1[0]['c'])}, Hạng SAW {t1[0]['saw_rank']}, mục "
         f"tiêu đóng góp nhiều nhất “{t1[0]['top_goal']}”; “{lab['rho']}” = {f2(k1['rho'])}; “{lab['overlap']}” = "
         f"{k1['overlap']}/10. Trong expander: “Điểm đến từ: {shares(e1['contributions'])}”, “Điểm yếu: "
         f"{', '.join(e1['weaknesses'])}”. Dưới cùng: {chart_md(k1)}."),
        ("Độ nhạy", 40,
         f"Mở tab “{tabs[4]}”; ô “{lab['sens']}” đang là “{sens_goal}”.",
         f"Trọng số mục tiêu là chủ quan, nên ta thử thay đổi nó. {t1[0]['name']} giữ hạng 1 khi trọng số "
         f"{sens_goal.lower()} nằm trong {f2(a)} đến {f2(b)}. Nếu CLB coi trọng đá được ngay hơn nữa, từ "
         f"{f2(after['weight'])} thì {after['leader']} lên đầu.",
         f"Hộp xanh: “Top-1 ({t1[0]['name']}) giữ vị trí số 1 khi trọng số «{sens_goal}» nằm trong "
         f"[{f2(a)}; {f2(b)}].”; vạch “Trọng số hiện tại” ở "
         f"{f3(k1['run'].hierarchy.goal_weights[k1['sens_goal']])}."),
        ("Lưu kịch bản 1", 15,
         f"Mở tab “{tabs[3]}”; bấm “{lab['save']}”.",
         "Em lưu kết quả này để lát nữa đặt cạnh kết quả của một CLB khác.",
         f"Bảng top-{top_k} có cột “Kịch bản A”: {names1}."),
        (f"Minh hoạ CR ≥ {f2(thr)}", 50,
         f"Mở tab “{tabs[1]}”; kéo thanh “{cr['edit']}” từ {cr['from']} lên **{cr['to']}**. Đọc hộp đỏ, rồi kéo thanh "
         f"“{cr['hint_slider']}” từ {cr['hint_from']} về **{cr['hint_to']}** như hệ gợi ý.",
         f"Giả sử người dùng đổi ý, coi {cr['a'].lower()} quan trọng hơn hẳn {cr['b'].lower()}. Các so sánh mâu "
         f"thuẫn nhau, CR vọt lên {f3(cr['cr'])}. Hệ thống không chỉ cảnh báo mà chỉ ra cặp mâu thuẫn nhất và giá trị "
         f"nên đặt; làm theo, CR còn {f3(cr['cr_after'])}.",
         f"Hộp đỏ “Ma trận tiêu chí của «{cr['goal']}» chưa nhất quán (CR = {cr['cr']:.3f} ≥ {thr:.2f}). Cặp mâu "
         f"thuẫn nhất: {cr['hint']} — nên đặt khoảng {cr['hint_to']}. …”; tab ③ hiện hộp đỏ phía trên bảng. Sau khi "
         f"sửa: “… CR = {cr['cr_after']:.3f} < {thr:.2f} ✓ nhất quán”, hạng 1 là {cr['top1_after']}."),
        ("Kịch bản 2: Chelsea", 50,
         f"Mở tab “{tabs[0]}”; ở ô “{lab['pick']}” chọn “{SCENARIOS['s2'].title}”, bấm “{lab['load']}”.",
         f"Kịch bản 2: {s2['club']} cũng cần một tiền đạo với cùng {short(s2['budget'])} triệu euro. Nhưng hàng công "
         f"của họ có {sq2['n']} người, tuổi trung bình chỉ {sq2['mean_age']:.1f}. Ngân sách ở đây không phải ràng buộc "
         f"mà là một tiêu chí, nên còn {k2['n']} ứng viên.",
         f"Số cầu thủ **{sq2['n']}**, Tuổi trung bình **{sq2['mean_age']:.1f}**, Hết hợp đồng trong ≤ 1 năm "
         f"**{sq2['expiring']}**; ô “{lab['cap']}” không tích; **“Ứng viên ({k2['n']})”**."),
        ("Mục tiêu khác", 40,
         f"Mở tab “{tabs[1]}”.",
         f"Gợi ý lần này là {' và '.join(g for g, _ in s2['suggestions'])}. Người dùng chọn thêm "
         f"{', '.join(added2).lower()} vì muốn dành ngân sách cho vị trí khác: đó là quyết định của con người, hệ "
         f"thống tôn trọng. Trọng số mục tiêu: {goal_weights('s2')}.",
         f"Ô “{lab['goals']}”: {chosen_md('s2')}. Thanh trượt: {sliders_md(k2)}. {cr_md(k2)}."),
        ("Xếp hạng kịch bản 2", 40,
         f"Mở tab “{tabs[2]}”; bấm mở “Vì sao #1 — {t2[0]['name']}”.",
         f"Kết quả hoàn toàn khác: {t2[0]['name']}, {t2[0]['age']:.0f} tuổi, giá {short(t2[0]['price_m'])} triệu, "
         f"đứng đầu; điểm đến từ {shares(e2['contributions'])}. Hệ thống vẫn nhắc rủi ro: “{note2}”.",
         f"Hạng 1 **{t2[0]['name']}** ({t2[0]['club']}), C* = {f3(t2[0]['c'])}; “{lab['rho']}” = {f2(k2['rho'])}; "
         f"“{lab['overlap']}” = {k2['overlap']}/10; {chart_md(k2)}."),
        ("Đặt hai kịch bản cạnh nhau", 45,
         f"Mở tab “{tabs[3]}”; bấm “{lab['save']}”.",
         "Hai kịch bản cùng vị trí, cùng ngân sách, nhưng mục tiêu khác nên không có cầu thủ nào chung trong top "
         f"{top_k}. Tiêu chí và trọng số đến từ lựa chọn của người dùng, không phải do hệ thống áp đặt.",
         f"Bảng top-{top_k}: cột “Kịch bản A” ({names1}), cột “Kịch bản B” ({names2}); bảng trọng số mục tiêu hai "
         f"cột; dòng “Kịch bản A và Kịch bản B có {demo['common_top']}/{top_k} cầu thủ chung trong top-{top_k}.”"),
        ("Kết thúc", 15,
         f"Chuyển về PowerPoint, sang slide {results_slide}.",
         "Đó là toàn bộ luồng làm việc của hệ thống. Sau đây em tóm tắt kết quả hai kịch bản trên slide.",
         f"Slide {results_slide} “Kịch bản 1: {s1['club']}” đang chiếu."),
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
        f"- **Người trình bày:** Thành viên 2 (TV2), bắt đầu khi tới slide {demo_slide}.",
        f"- **Thời lượng:** khoảng {mmss(total)} phút.",
        "- **Ứng dụng:** `uv run streamlit run app.py`, mở `http://localhost:8501`.",
        "- **Trạng thái ban đầu:** tải lại trang (F5) ngay trước khi demo để app về giá trị mặc định và xoá các kịch "
        "bản đã lưu; các bước dưới đây giả định làm đúng thứ tự.",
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
        f"- **Laptop hoặc app gặp sự cố:** ở lại slide {demo_slide} (ảnh chụp tab ② và ③ của kịch bản 1) để mô tả "
        f"luồng thao tác, rồi dùng slide {results_slide}–{slide_no(s17_sensitivity)} cho kết quả hai kịch bản; cần chi "
        "tiết thì mở "
        "các hình 4.2–4.7 và chương 5 trong báo cáo.",
        "- **App chậm hoặc treo:** tải lại trang (F5). Nếu vẫn lỗi, dừng terminal bằng Ctrl+C rồi chạy lại "
        "`uv run streamlit run app.py`, rồi nạp lại ví dụ của kịch bản đang demo bằng nút “Nạp ví dụ”.",
        "- **Lỡ thao tác sai:** bấm “Nạp ví dụ” để đưa kịch bản đang demo về đúng giá trị; các kịch bản đã lưu ở tab ④ "
        "vẫn giữ nguyên.",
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
