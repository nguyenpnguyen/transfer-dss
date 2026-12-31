import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# Thứ tự chụp: tab ④ cần hai kịch bản đã lưu, việc nạp kịch bản 2 đổi trạng thái của mọi tab, nên chụp nó sau cùng.
TABS = [
    ("① Bài toán CLB", "01_baitoan.png"),
    ("② Mục tiêu & trọng số", "02_muctieu.png"),
    ("③ Xếp hạng", "03_xephang.png"),
    ("⑤ Độ nhạy", "05_donhay.png"),
    ("⑥ Dữ liệu & tri thức", "06_trithuc.png"),
    ("④ Kịch bản", "04_kichban.png"),
]
SECOND_PRESET = "Kịch bản 2 — Chelsea FC"


def wait_idle(page):
    # Plotly vẽ sau khi Streamlit báo xong, nên cần thêm độ trễ cố định.
    try:
        page.wait_for_selector('[data-testid="stStatusWidget"]', state="detached", timeout=15000)
    except Exception:
        pass
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2500)


def fit_viewport_to_content(page):
    # Streamlit cuộn trong container riêng nên full_page một mình chỉ chụp 900px.
    height = page.evaluate(
        "document.querySelector('[data-testid=\"stMain\"]').scrollHeight"
    )
    page.set_viewport_size({"width": 1440, "height": max(900, height + 40)})
    wait_idle(page)


def save_two_scenarios(page):
    page.get_by_role("tab", name="④ Kịch bản").click()
    wait_idle(page)
    page.get_by_role("button", name="Lưu kịch bản hiện tại").click()
    wait_idle(page)
    page.get_by_role("tab", name="① Bài toán CLB").click()
    page.get_by_role("combobox", name="Nạp ví dụ có sẵn").click()
    page.get_by_role("option", name=SECOND_PRESET).click()
    wait_idle(page)
    page.get_by_role("button", name="Nạp ví dụ").click()
    wait_idle(page)
    page.get_by_role("tab", name="④ Kịch bản").click()
    page.get_by_role("button", name="Lưu kịch bản hiện tại").click()
    wait_idle(page)


def main(url, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url.rstrip("/") + "/?preset=s1")
        page.get_by_text("Hệ trợ giúp quyết định").first.wait_for(timeout=60000)
        wait_idle(page)
        for name, filename in TABS:
            if filename == "04_kichban.png":
                save_two_scenarios(page)
            page.get_by_role("tab", name=name).click()
            wait_idle(page)
            if filename == "03_xephang.png":
                page.get_by_text("Vì sao #1").first.click()
                wait_idle(page)
            fit_viewport_to_content(page)
            page.screenshot(path=str(out / filename), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            print("saved", out / filename)
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
