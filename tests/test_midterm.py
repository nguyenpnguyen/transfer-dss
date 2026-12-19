import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from dss.data import load_players

sys.path.insert(0, "scripts")
from build_midterm import (FORBIDDEN_FIGS, FORBIDDEN_SCREENS, MIDTERM_TEMPLATE, PROGRESS,  # noqa: E402
                           RANKING_EXPANDER, RANKING_SAW_COLUMN, RANKING_TABLE, forbidden_strings,
                           midterm_context, overall_progress)
from build_report import CROP_GAP_PX, SCREEN_DIR, render_markdown  # noqa: E402


@pytest.fixture(scope="module")
def mctx(tmp_path_factory):
    return midterm_context(load_players(), tmp_path_factory.mktemp("fig"))


@pytest.fixture(scope="module")
def md(mctx):
    return render_markdown(mctx, MIDTERM_TEMPLATE)


def test_progress_overall_about_80():
    assert 78 <= overall_progress() <= 82
    assert sum(weight for _, weight, _, _ in PROGRESS) == 100
    assert all(0 <= pct <= 100 for _, _, pct, _ in PROGRESS)
    assert any(pct == 100 for _, _, pct, _ in PROGRESS)
    assert any(pct < 100 for _, _, pct, _ in PROGRESS)


def test_midterm_context_skips_pytest(monkeypatch, tmp_path):
    def forbidden():
        pytest.fail("báo cáo giữa kỳ không được chạy lại pytest")

    monkeypatch.setattr("report_data.collect_test_summary", forbidden)
    monkeypatch.setattr("build_report.collect_test_summary", forbidden)
    midterm_context(load_players(), tmp_path)


def test_midterm_report_renders(md):
    assert "{{" not in md and "(đang viết)" not in md
    for heading in ["# 1. Giới thiệu bài toán", "# 2. Phân tích và mô hình ra quyết định",
                    "# 3. Thiết kế và phần đã cài đặt", "# 4. Kết quả sơ bộ", "# 5. Tiến độ và kế hoạch",
                    "# 6. Phân công công việc"]:
        assert heading in md
    assert "BÁO CÁO GIỮA KỲ" in md
    assert f"{overall_progress()}%" in md


def test_midterm_report_hides_unfinished(mctx, md):
    for s in forbidden_strings(mctx) + FORBIDDEN_FIGS + FORBIDDEN_SCREENS:
        assert s not in md, s


def test_ranking_screen_drops_saw_column_and_agreement_metrics(mctx):
    shot = Image.open(Path("report/build") / mctx["screens"]["xephang"])
    table_h = RANKING_TABLE[3] - RANKING_TABLE[1]
    expander_h = RANKING_EXPANDER[3] - RANKING_EXPANDER[1]
    assert shot.height == table_h + CROP_GAP_PX + expander_h
    saw_left, saw_right = RANKING_SAW_COLUMN
    table = shot.crop((0, 0, shot.width, table_h))
    full = Image.open(SCREEN_DIR / "03_xephang.png").crop(RANKING_TABLE)
    assert table.crop((0, 0, saw_left, table_h)).tobytes() == full.crop((0, 0, saw_left, table_h)).tobytes()
    after_saw = full.crop((saw_right, 0, full.width, table_h))
    assert table.crop((saw_left, 0, saw_left + after_saw.width, table_h)).tobytes() == after_saw.tobytes()


def test_forbidden_strings_cover_unfinished_results(mctx):
    strings = forbidden_strings(mctx)
    assert any("Tiago Gabriel" in s for s in strings)
    assert "0.933" in strings and "[0.00; 0.20]" in strings


def test_final_report_counts_only_its_documented_test_groups():
    from report_data import FINAL_REPORT_TEST_IGNORES
    listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q",
                             *[f"--ignore={p}" for p in FINAL_REPORT_TEST_IGNORES]],
                            capture_output=True, text=True, check=True).stdout
    groups = {Path(line.split("::")[0]).stem.removeprefix("test_") for line in listed.splitlines() if "::" in line}
    assert groups == {"models", "knowledge", "data", "pipeline", "app", "report_data"}


@pytest.fixture(scope="module")
def deck(mctx):
    from build_midterm import build_midterm_deck, midterm_slide_facts
    return build_midterm_deck(mctx, midterm_slide_facts(mctx))


def _slide_text(slide) -> str:
    return " ".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)


def _notes(slide) -> list[str]:
    return slide.notes_slide.notes_text_frame.text.split("\n")


def test_midterm_deck_shape(deck):
    assert len(deck.slides) == 11
    tags = [_notes(s)[0] for s in deck.slides]
    assert set(tags) <= {"[TV1]", "[TV2]"} and "[TV1]" in tags and "[TV2]" in tags
    for i, s in enumerate(deck.slides, start=1):
        assert 3 <= len(_notes(s)) - 1 <= 5, f"slide {i}: ghi chú cần 3–5 câu"


def test_midterm_deck_hides_unfinished(mctx, deck):
    body = " ".join(_slide_text(s) + " " + s.notes_slide.notes_text_frame.text for s in deck.slides)
    for s in forbidden_strings(mctx):
        assert s not in body, s


def test_midterm_deck_progress_matches_report(deck):
    progress_slide = _slide_text(deck.slides[9])
    assert f"{overall_progress()}%" in progress_slide
    for _, _, pct, _ in PROGRESS:
        assert f"{pct}%" in progress_slide


def _between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


def test_filtering_is_in_the_analysis_phase(md, deck):
    # Hình 2.1, bài giảng tr. 29 và báo cáo cuối kỳ đều đặt bước lọc ở giai đoạn phân tích.
    assert "lọc" not in _between(md, "*Tìm hiểu*", "*Phân tích*").lower()
    assert "lọc" in _between(md, "*Phân tích*", "*Lựa chọn*").lower()
    notes = _notes(deck.slides[3])
    understand = next(n for n in notes if "giai đoạn tìm hiểu" in n)
    assert "lọc" not in _between(understand, "giai đoạn tìm hiểu", ";")
    assert "lọc" in _between(understand, "giai đoạn phân tích", ";")


def test_report_does_not_describe_unfinished_data_tab_as_existing(md):
    assert "ghi rõ trong tab Dữ liệu" not in md


def test_process_figure_is_printed_large_enough_to_read(mctx, md):
    assert f"({mctx['fig']['process']}){{width=13cm}}" in md


def test_lecture_citations_match_final_report(md):
    assert "(bài giảng, tr. 86–87)" in md
    assert "bảng quyết định (bài giảng, tr. 78)" in md


def test_counts_in_report_prose_come_from_code(md):
    from dss.knowledge import LEAGUES
    from build_midterm import TAB_LABELS
    source = MIDTERM_TEMPLATE.read_text(encoding="utf-8")
    assert "năm giải" not in source and "sáu tab" not in source and "khung 6 tab" not in source
    assert f"{len(LEAGUES)} giải hàng đầu" in md and f"Khung giao diện {len(TAB_LABELS)} tab" in md


def test_presenter_handoffs_match_slide_tags(deck):
    second = _between(_notes(deck.slides[0])[-1], "bạn thứ hai", ".")
    tv1_titles = [s.shapes.title.text_frame.text for s in list(deck.slides)[1:] if _notes(s)[0] == "[TV1]"]
    assert any("Kế hoạch" in t for t in tv1_titles)
    assert "kế hoạch" not in second
    assert "Dữ liệu" in " ".join(_notes(deck.slides[9]))


def test_ranking_crop_refuses_a_recaptured_screenshot_of_another_size(tmp_path):
    from build_midterm import _ranking_screen
    src = tmp_path / "03_xephang.png"
    Image.new("RGB", (1440, 2000), "white").save(src)
    with pytest.raises(ValueError, match="đo lại"):
        _ranking_screen(src, tmp_path / "out.png")
