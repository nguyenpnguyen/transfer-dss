# Transfer DSS

Goal-driven decision support system for choosing transfer targets in Europe's big-5 leagues: the user states the club's goals, compares them pairwise (two-level AHP) and gets a TOPSIS shortlist.

## Data

The source is the Transfermarkt dataset on Kaggle, [davidcariboo/player-scores](https://www.kaggle.com/datasets/davidcariboo/player-scores) (CC0).
It is current to 6 July 2026, so the latest full season is 2025/26.

```bash
./scripts/download.sh                       # raw CSVs -> data/raw (needs kaggle CLI + credentials, ~305 MB)
uv run python scripts/build_dataset.py      # -> data/processed/players_big5.csv
```

`data/processed/players_big5.csv` has one row per player who played at least one minute in the Premier League, La Liga, Bundesliga, Serie A or Ligue 1 in 2025/26.

| Column group | Columns |
|---|---|
| Profile | `name`, `age` (on 2026-07-01), `country_of_citizenship`, `position`, `sub_position`, `foot`, `height_in_cm`, `international_caps` |
| Club | `league`, `club` (where the player played most league minutes in 2025/26), `current_club_name` (as of July 2026) |
| Contract | `contract_expiration_date`, `contract_years_left` |
| Value | `market_value_in_eur`, `market_value_1y_ago_eur`, `value_change_1y_pct`, `highest_market_value_in_eur` |
| League stats 2025/26 | `apps`, `minutes`, `minutes_share` (share of all league minutes), `goals`, `assists`, `goals_per90`, `assists_per90`, `yellow_cards`, `red_cards` |
| League stats 2024/25 | `prev_apps`, `prev_minutes`, `prev_goals`, `prev_assists` |

Known limits: league matches only (no cups or Europe), no goalkeeper stats such as clean sheets, and about 11% of players have no contract date.

## Chạy demo

```bash
uv sync                          # cài thư viện (cần internet, chỉ làm một lần)
uv run streamlit run app.py      # mở http://localhost:8501
uv run pytest                    # chạy toàn bộ kiểm thử
```

## Cài đặt trên laptop Linux

Không cần sudo.

1. Cài uv bằng installer chính thức: `curl -LsSf https://astral.sh/uv/install.sh | sh`, rồi thêm `~/.local/bin` vào `PATH`.
2. Clone repo.
3. Chạy `uv sync`. Bước này cần internet và chỉ làm một lần, trước buổi thuyết trình.
4. Chạy `uv run pytest`.
5. Chạy `uv run streamlit run app.py` và mở `http://localhost:8501`.

`data/processed/players_big5.csv` đã nằm trong git nên laptop không cần tải dữ liệu từ Kaggle.

## Kiểm tra trước buổi thuyết trình

- Tắt mạng rồi chạy lại demo để chắc chắn app chạy offline.
- Chạy thử kịch bản demo một lượt từ đầu đến cuối.
- Để trình duyệt ở mức zoom 100%.

## Cấu trúc

| Hệ con | Module | Vai trò |
|---|---|---|
| Quản trị dữ liệu | `dss/data.py`, `data/processed/players_big5.csv` | Đọc và cache dữ liệu, tính các cột tiêu chí, danh mục dữ liệu |
| Quản trị tri thức | `dss/knowledge.py`, `dss/presets.py` | Mục tiêu và tiêu chí, ràng buộc, luật gợi ý mục tiêu, luật nhận xét, 2 kịch bản mẫu |
| Quản trị mô hình | `dss/models.py`, `dss/hierarchy.py`, `dss/pipeline.py` | AHP hai tầng, hàm giá trị, TOPSIS, SAW, kiểm tra trội, độ nhạy |
| Quản trị hội thoại | `app.py` | Giao diện Streamlit gồm 6 tab |

Kiểm thử nằm trong `tests/`; `scripts/` chứa các script dựng dữ liệu, báo cáo và slide.

## Tạo báo cáo và slide

```bash
uv run python scripts/build_report.py   # -> deliverables/BaoCao_TransferDSS.docx
uv run python scripts/build_slides.py   # -> deliverables/Slide_TransferDSS.pptx, deliverables/KichBanDemo.md
```

Các script này chỉ cần các thư viện nhóm dev mà `uv sync` đã cài; `pypandoc_binary` có sẵn pandoc nên không phải cài riêng. Hai script chạy lại toàn bộ kiểm thử và dừng nếu có ca lỗi. Bản giữa kỳ đã nộp được giữ nguyên trong `deliverables/giua_ky/`.

## Công cụ phụ (cần Docker)

Chỉ dùng khi dựng lại sản phẩm, không cần cho demo.

- `bash scripts/export_pdf.sh`: xuất `deliverables/BaoCao_TransferDSS.docx` sang `deliverables/BaoCao_TransferDSS.pdf` bằng LibreOffice trong Docker, có cập nhật mục lục (số trang, liên kết) trước khi xuất. Có thể truyền đường dẫn một file `.docx` khác trong repo.
- `bash scripts/render_preview.sh deliverables/BaoCao_TransferDSS.docx` (hoặc file `.pptx`): chuyển sang PDF để xem trước, in số trang và lưu ảnh từng trang vào `report/build/preview/`. Bản xem trước không cập nhật mục lục.

Hai script dùng chung image `transfer-dss-libreoffice` dựng từ `scripts/libreoffice.Dockerfile`; lần đầu script tự build (khoảng 4 phút, cần mạng).
- `scripts/screenshots.py`: chụp 6 ảnh `report/screens/*.png` bằng Playwright trong image `mcr.microsoft.com/playwright/python:v1.66.0-noble`, nhắm vào app đang chạy. Chạy Streamlit từ thư mục gốc repo để app đọc `.streamlit/config.toml`:

  ```bash
  uv run streamlit run app.py --server.headless true --server.port 8599 &   # ghi lại PID để dừng sau
  docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/work -w /work \
    mcr.microsoft.com/playwright/python:v1.66.0-noble \
    bash -c "pip install --user --break-system-packages playwright==1.66.0 && python scripts/screenshots.py http://localhost:8599 report/screens"
  kill <PID>
  ```

  Image này không có sẵn gói Python `playwright` nên lệnh cài trước rồi mới chụp. Nếu ảnh chụp lại có chiều cao khác, `build_report.py` sẽ dừng và báo cần đo lại `SCREEN_CROPS`.

## Trước khi nộp

1. Chạy `build_report.py` và `build_slides.py` lần cuối.
2. Mở `deliverables/BaoCao_TransferDSS.docx` bằng Word, nhấp chuột phải vào MỤC LỤC → Update Field → Update entire table.
3. Điền họ tên, MSSV và giảng viên hướng dẫn ở trang bìa và bảng phân công công việc của báo cáo, và ở slide 1 của `deliverables/Slide_TransferDSS.pptx`.
4. Lưu cả hai file.
5. Xuất lại PDF từ file `.docx` đã điền tên: `bash scripts/export_pdf.sh`, hoặc trong Word chọn File → Save As → PDF.

Lưu ý: chạy lại bất kỳ script build nào cũng ghi đè các chỉnh sửa tay ở trên, nên chỉ làm các bước 2–5 sau lần build cuối cùng.
