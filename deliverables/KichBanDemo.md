# Kịch bản demo trực tiếp

Tệp này do `scripts/build_slides.py` sinh ra; mọi giá trị mong đợi được tính bằng chính mã của bản demo. Muốn sửa thì sửa script rồi chạy lại `uv run python scripts/build_slides.py`.

- **Người trình bày:** Thành viên 2 (TV2), bắt đầu khi tới slide 11.
- **Thời lượng:** khoảng 7:00 phút.
- **Ứng dụng:** `uv run streamlit run app.py`, mở `http://localhost:8501`.
- **Trạng thái ban đầu:** tải lại trang (F5) ngay trước khi demo để app về giá trị mặc định; các bước dưới đây giả định bắt đầu từ mặc định và làm đúng thứ tự.

## Bảng thời gian

| Bước | Thời gian | Thời lượng | Nội dung |
|:----:|:---------:|:----------:|:---------|
| 1 | 0:00–0:20 | 20 giây | Mở ứng dụng |
| 2 | 0:20–1:15 | 55 giây | Kịch bản 1: phễu lọc |
| 3 | 1:15–1:55 | 40 giây | Trọng số AHP và CR |
| 4 | 1:55–2:55 | 60 giây | Xếp hạng và “Vì sao #1” |
| 5 | 2:55–3:35 | 40 giây | So sánh top-3 |
| 6 | 3:35–4:25 | 50 giây | Độ nhạy theo C4 |
| 7 | 4:25–5:40 | 75 giây | Kịch bản 2: trung vệ trẻ |
| 8 | 5:40–6:40 | 60 giây | Minh hoạ CR ≥ 0.10 |
| 9 | 6:40–7:00 | 20 giây | Kết thúc |
| | **Tổng** | **7:00** | |

## Các bước

### Bước 1 · 0:00–0:20 · Mở ứng dụng

- **Thao tác:** Chuyển sang cửa sổ trình duyệt đang mở `http://localhost:8501` (app đã chạy sẵn, đã tải lại trang nên ở trạng thái mặc định).
- **Nói:** “Đây là giao diện của hệ thống. Thanh bên trái để nhập nhu cầu chuyển nhượng, ứng với giai đoạn tìm hiểu; 6 tab bên phải đi theo giai đoạn phân tích và lựa chọn.”
- **Kết quả mong đợi:** Thanh bên “Nhu cầu chuyển nhượng” ở giá trị mặc định (Tiền đạo, ngân sách 50, tuổi 18–32, tuổi lý tưởng 25, 900 phút); 6 tab từ “1 · Lọc ứng viên” đến “6 · Dữ liệu”.

### Bước 2 · 0:20–1:15 · Kịch bản 1: phễu lọc

- **Thao tác:** Giữ “Vị trí” = Tiền đạo; đổi “Ngân sách tối đa (triệu €)” thành **30** rồi nhấn Enter. Mở tab “1 · Lọc ứng viên”.
- **Nói:** “Kịch bản 1: một CLB tầm trung cần tiền đạo với ngân sách 30 triệu euro. Phễu áp dụng các luật theo kiểu Loại bỏ dần: luật Vị trí loại nhiều nhất, 1810 người, rồi luật Số phút thi đấu loại 304. Còn lại 278 ứng viên; cột Không bị trội cho thấy 172 người không bị ai trội hơn, nên kiểm tra trội chỉ để tham khảo.”
- **Kết quả mong đợi:** Bảng “Phễu lọc theo từng luật”: dòng “Vị trí” bị loại 1810, dòng “Số phút thi đấu” bị loại 304; tiêu đề **“Ứng viên còn lại (278)”**; dòng chú thích “… **172/278 ứng viên không bị trội** (✓) …” và cột “Không bị trội (✓)” trong bảng ứng viên.

### Bước 3 · 1:15–1:55 · Trọng số AHP và CR

- **Thao tác:** Mở tab “2 · Trọng số AHP”; chỉ vào thanh trượt “C1 so với C2” (= 2) và dòng chỉ số cuối tab.
- **Nói:** “Đây là 21 so sánh cặp theo thang Saaty, nạp sẵn từ ma trận mặc định cho tiền đạo. Trọng số là vectơ riêng; CR bằng 0.010, nhỏ hơn 0.10, nên ma trận nhất quán.”
- **Kết quả mong đợi:** λmax = 7.080, CI = 0.013, **CR = 0.010**, “Trạng thái” = “✓ Nhất quán”; biểu đồ “Trọng số các tiêu chí” cao nhất ở C1.

### Bước 4 · 1:55–2:55 · Xếp hạng và “Vì sao #1”

- **Thao tác:** Mở tab “3 · Xếp hạng”; chỉ dòng đầu bảng và hai chỉ số; bấm mở “Vì sao #1 — Deniz Undav”.
- **Nói:** “TOPSIS xếp Deniz Undav đứng đầu với C sao 0.646. Mục Vì sao cho biết điểm mạnh là đóng góp ghi bàn, điểm yếu là kinh nghiệm quốc tế. SAW đồng thuận về tổng thể: Spearman 0.93, nhưng top-10 chỉ trùng 5 người.”
- **Kết quả mong đợi:** Hạng 1 **Deniz Undav** (VfB Stuttgart), C* = 0.646, Hạng SAW 11; “Spearman TOPSIS–SAW” = 0.93; “Trùng nhau trong top-10” = 5/10. Trong expander: “Điểm mạnh: Đóng góp ghi bàn”, “Điểm yếu: Kinh nghiệm quốc tế”, nhận xét: không có.

### Bước 5 · 2:55–3:35 · So sánh top-3

- **Thao tác:** Mở tab “4 · So sánh”. Ô “Chọn 2–4 cầu thủ để so sánh” đang giữ Deniz Undav (VfB Stuttgart), Ermedin Demirovic (VfB Stuttgart) từ lựa chọn trước (app giữ lựa chọn còn hợp lệ). Thêm Ansu Fati (AS Monaco) để đủ top-3.
- **Nói:** “Biểu đồ radar so sánh ba người đứng đầu trên 7 tiêu chí đã chuẩn hoá. Ansu Fati rẻ hơn, trẻ hơn và đang lên giá, nhưng ít được ra sân.”
- **Kết quả mong đợi:** Radar có 3 đường: Deniz Undav, Ermedin Demirovic, Ansu Fati; bảng số liệu gốc 3 dòng bên dưới.

### Bước 6 · 3:35–4:25 · Độ nhạy theo C4

- **Thao tác:** Mở tab “5 · Độ nhạy”; ở ô “Tiêu chí cần thay đổi trọng số” chọn “C4 Giá trị thị trường”.
- **Nói:** “Trọng số của giá trị thị trường chạy từ 0 đến 0.6, các trọng số khác co giãn theo. Deniz Undav giữ hạng 1 khi trọng số C4 nằm trong 0.00 đến 0.20; nếu CLB coi trọng giá hơn nữa thì một cầu thủ rẻ hơn vượt lên.”
- **Kết quả mong đợi:** Hộp xanh: “Top-1 (Deniz Undav) giữ vị trí số 1 khi trọng số C4 nằm trong [0.00; 0.20].”; vạch “Trọng số hiện tại” ở 0.157.

### Bước 7 · 4:25–5:40 · Kịch bản 2: trung vệ trẻ

- **Thao tác:** Ở thanh bên, theo thứ tự: “Vị trí” → **Hậu vệ** (thanh trượt AHP tự nạp ma trận của hậu vệ, ô vị trí chi tiết được xoá); “Vị trí chi tiết (để trống = tất cả)” → **Centre-Back**; “Ngân sách tối đa (triệu €)” → **60**; “Độ tuổi” → kéo về **18–24**; “Tuổi lý tưởng” → **22**. Xem tab “1 · Lọc ứng viên”, rồi tab “3 · Xếp hạng”.
- **Nói:** “Kịch bản 2: CLB lớn cần trung vệ trẻ. Luật Độ tuổi loại 336 người, còn luật Ngân sách chỉ loại 8: thứ khan hiếm là trung vệ trẻ đã được đá chính. Tiago Gabriel đứng đầu theo cả TOPSIS lẫn SAW.”
- **Kết quả mong đợi:** Tab 1: **“Ứng viên còn lại (78)”**. Tab 3: hạng 1 **Tiago Gabriel** (US Lecce), Hạng SAW 1; “Spearman TOPSIS–SAW” = 0.94; “Trùng nhau trong top-10” = 9/10. Nhận xét của #1: “Hợp đồng sắp hết: lợi thế khi đàm phán giá”; “Đang lên giá nhanh: nên hành động sớm”; “Mới bứt phá mùa này, phong độ cần kiểm chứng thêm”.

### Bước 8 · 5:40–6:40 · Minh hoạ CR ≥ 0.10

- **Thao tác:** Mở tab “2 · Trọng số AHP”; kéo “C1 so với C2” từ 1/5 lên 9, “C2 so với C3” từ 2 lên 9, “C1 so với C3” từ 1/3 xuống 1/9. Mở tab “3 · Xếp hạng” cho thấy bảng vẫn còn. Quay lại tab “2 · Trọng số AHP”, bấm “Khôi phục mặc định”.
- **Nói:** “Giả sử người dùng nhập mâu thuẫn: C1 hơn C2 tuyệt đối, C2 hơn C3 tuyệt đối, nhưng C3 lại hơn C1 tuyệt đối. CR vọt lên 0.665, hệ thống cảnh báo đỏ nhưng vẫn xếp hạng để tham khảo. Bấm khôi phục mặc định thì ma trận trở lại nhất quán.”
- **Kết quả mong đợi:** Hộp đỏ “Ma trận so sánh chưa nhất quán (CR = 0.665 ≥ 0.10) — nên điều chỉnh…”, “Trạng thái” = “✗ Chưa nhất quán”; tab 3 vẫn có bảng kèm hộp đỏ (hạng 1 tạm thời là Konstantinos Koulierakis). Sau khi khôi phục: CR = 0.005, “✓ Nhất quán”, hạng 1 lại là Tiago Gabriel.

### Bước 9 · 6:40–7:00 · Kết thúc

- **Thao tác:** Chuyển về PowerPoint, sang slide 12.
- **Nói:** “Đó là toàn bộ luồng làm việc của hệ thống. Sau đây em tóm tắt kết quả hai kịch bản trên slide.”
- **Kết quả mong đợi:** Slide 12 “Kịch bản 1 và kết quả” đang chiếu.

## Dự phòng

- **Laptop hoặc app gặp sự cố:** ở lại slide 11 (lưới bốn ảnh chụp các tab 1, 2, 3, 5) để mô tả luồng thao tác, rồi dùng slide 12–14 cho kết quả hai kịch bản; cần chi tiết thì mở các hình 4.2–4.7 và chương 5 trong báo cáo. Lưu ý: ảnh chụp dùng nhu cầu mặc định (tiền đạo, ngân sách 50 tr €), nên số liệu khác hai kịch bản.
- **App chậm hoặc treo:** tải lại trang (F5). Nếu vẫn lỗi, dừng terminal bằng Ctrl+C rồi chạy lại `uv run streamlit run app.py`; sau khi tải lại phải nhập lại nhu cầu của kịch bản đang demo.
- **Lỡ thao tác sai:** bấm “Khôi phục mặc định” nếu lỗi ở thanh trượt AHP; lỗi ở thanh bên thì sửa lại đúng giá trị của bước đang làm.

## Kiểm tra trước giờ thuyết trình

Chép từ `README.md`, mục “Kiểm tra trước buổi thuyết trình”:

- Tắt mạng rồi chạy lại demo để chắc chắn app chạy offline.
- Chạy thử kịch bản demo một lượt từ đầu đến cuối.
- Để trình duyệt ở mức zoom 100%.
