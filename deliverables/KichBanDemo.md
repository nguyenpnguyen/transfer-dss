# Kịch bản demo trực tiếp

Tệp này do `scripts/build_slides.py` sinh ra; mọi giá trị mong đợi được tính bằng chính mã của bản demo. Muốn sửa thì sửa script rồi chạy lại `uv run python scripts/build_slides.py`.

- **Người trình bày:** Thành viên 2 (TV2), bắt đầu khi tới slide 13.
- **Thời lượng:** khoảng 8:05 phút.
- **Ứng dụng:** `uv run streamlit run app.py`, mở `http://localhost:8501`.
- **Trạng thái ban đầu:** tải lại trang (F5) ngay trước khi demo để app về giá trị mặc định và xoá các kịch bản đã lưu; các bước dưới đây giả định làm đúng thứ tự.

## Bảng thời gian

| Bước | Thời gian | Thời lượng | Nội dung |
|:----:|:---------:|:----------:|:---------|
| 1 | 0:00–0:20 | 20 giây | Mở ứng dụng |
| 2 | 0:20–1:10 | 50 giây | Kịch bản 1: bài toán của Valencia |
| 3 | 1:10–2:10 | 60 giây | Mục tiêu và so sánh cặp |
| 4 | 2:10–3:10 | 60 giây | Xếp hạng và giải thích |
| 5 | 3:10–3:50 | 40 giây | Độ nhạy |
| 6 | 3:50–4:05 | 15 giây | Lưu kịch bản 1 |
| 7 | 4:05–4:55 | 50 giây | Minh hoạ CR ≥ 0.10 |
| 8 | 4:55–5:45 | 50 giây | Kịch bản 2: Chelsea |
| 9 | 5:45–6:25 | 40 giây | Mục tiêu khác |
| 10 | 6:25–7:05 | 40 giây | Xếp hạng kịch bản 2 |
| 11 | 7:05–7:50 | 45 giây | Đặt hai kịch bản cạnh nhau |
| 12 | 7:50–8:05 | 15 giây | Kết thúc |
| | **Tổng** | **8:05** | |

## Các bước

### Bước 1 · 0:00–0:20 · Mở ứng dụng

- **Thao tác:** Chuyển sang trình duyệt đang mở `http://localhost:8501` (app chạy sẵn; tải lại trang F5 để về trạng thái ban đầu).
- **Nói:** “Đây là giao diện của hệ thống: 6 tab đi theo ba giai đoạn ra quyết định của Simon, từ nêu bài toán, chọn mục tiêu tới xếp hạng và phân tích.”
- **Kết quả mong đợi:** 6 tab từ “① Bài toán CLB” đến “⑥ Dữ liệu & tri thức”; tab ① ở giá trị mặc định, chưa chọn CLB.

### Bước 2 · 0:20–1:10 · Kịch bản 1: bài toán của Valencia

- **Thao tác:** Ở tab “① Bài toán CLB”, ô “Nạp ví dụ có sẵn” đang là “Kịch bản 1 — Valencia CF”; bấm “Nạp ví dụ”.
- **Nói:** “Kịch bản 1: giám đốc thể thao của Valencia CF cần một tiền đạo, ngân sách 30 triệu euro và không được vượt. Hệ thống đọc đội hình hiện có: 6 tiền đạo, tuổi trung bình 28.8, 2 người sắp hết hợp đồng. Ràng buộc ngân sách do người dùng bật loại 94 người; còn 429 ứng viên.”
- **Kết quả mong đợi:** Mục “Đội hiện có ở vị trí này — Valencia CF”: Số cầu thủ **6**, Tuổi trung bình **28.8**, Hết hợp đồng trong ≤ 1 năm **2**; ô “Không vượt ngân sách” được tích; bảng “Phễu ràng buộc” dòng cuối “Không vượt ngân sách · Người dùng · 429 · 94”; tiêu đề **“Ứng viên (429)”**.

### Bước 3 · 1:10–2:10 · Mục tiêu và so sánh cặp

- **Thao tác:** Mở tab “② Mục tiêu & trọng số”; chỉ vào hai dòng 💡, ô “Mục tiêu bạn theo đuổi”, các thanh trượt và bảng trọng số.
- **Nói:** “Từ tình hình đội, cơ sở tri thức gợi ý Hiệu quả ngay và Đầu tư dài hạn; người dùng quyết định chọn cả hai. Hệ thống dựng cây: mỗi mục tiêu kéo theo tiêu chí của nó. Người dùng so sánh cặp ở hai tầng, coi đầu tư dài hạn quan trọng gấp đôi; trọng số mục tiêu là Hiệu quả ngay 0.333, Đầu tư dài hạn 0.667. Trọng số toàn cục là tích trọng số mục tiêu và trọng số trong mục tiêu.”
- **Kết quả mong đợi:** Ô “Mục tiêu bạn theo đuổi”: “Hiệu quả ngay 💡”, “Đầu tư dài hạn 💡”. Thanh trượt: “Hiệu quả ngay so với Đầu tư dài hạn” = 1/2; “Bàn thắng + kiến tạo/90' so với Tỷ lệ đá chính” = 2; “Bàn thắng + kiến tạo/90' so với Số phút mùa trước” = 3; “Tỷ lệ đá chính so với Số phút mùa trước” = 2; “Độ trẻ so với Xu hướng giá trị 1 năm” = 1. “Ma trận tiêu chí của «Hiệu quả ngay»: CR = 0.008 < 0.10 ✓ nhất quán”. Bảng dưới “Cây quyết định và trọng số”, cột “Trọng số toàn cục”: Bàn thắng + kiến tạo/90' 0.180, Tỷ lệ đá chính 0.099, Số phút mùa trước 0.054, Độ trẻ 0.333, Xu hướng giá trị 1 năm 0.333.

### Bước 4 · 2:10–3:10 · Xếp hạng và giải thích

- **Thao tác:** Mở tab “③ Xếp hạng”; chỉ dòng đầu bảng và hai chỉ số; bấm mở “Vì sao #1 — Robinio Vaz”; kéo xuống biểu đồ so sánh.
- **Nói:** “TOPSIS xếp Robinio Vaz của Olympique Marseille, 19 tuổi, giá 18 triệu, đứng đầu với C sao 0.813. Lời giải thích nói theo mục tiêu của người dùng: điểm đến từ Đầu tư dài hạn 79%, Hiệu quả ngay 21%; và so với đội: Bàn thắng + kiến tạo/90': 1.09, người tốt nhất của đội bạn (Umar Sadiq): 0.68. Hệ thống cũng nêu cái giá: yếu ở tỷ lệ đá chính, số phút mùa trước.”
- **Kết quả mong đợi:** Hạng 1 **Robinio Vaz** (Olympique Marseille), C* = 0.813, Hạng SAW 1, mục tiêu đóng góp nhiều nhất “Đầu tư dài hạn”; “Spearman TOPSIS–SAW” = 0.97; “Trùng nhau trong top-10” = 7/10. Trong expander: “Điểm đến từ: Đầu tư dài hạn 79%, Hiệu quả ngay 21%”, “Điểm yếu: Tỷ lệ đá chính, Số phút mùa trước”. Dưới cùng: biểu đồ cột nhóm 2 mục tiêu cho Robinio Vaz, Kader Meïté, Carlos Espí.

### Bước 5 · 3:10–3:50 · Độ nhạy

- **Thao tác:** Mở tab “⑤ Độ nhạy”; ô “Mục tiêu cần thay đổi trọng số” đang là “Hiệu quả ngay”.
- **Nói:** “Trọng số mục tiêu là chủ quan, nên ta thử thay đổi nó. Robinio Vaz giữ hạng 1 khi trọng số hiệu quả ngay nằm trong 0.20 đến 0.60. Nếu CLB coi trọng đá được ngay hơn nữa, từ 0.65 thì Deniz Undav lên đầu.”
- **Kết quả mong đợi:** Hộp xanh: “Top-1 (Robinio Vaz) giữ vị trí số 1 khi trọng số «Hiệu quả ngay» nằm trong [0.20; 0.60].”; vạch “Trọng số hiện tại” ở 0.333.

### Bước 6 · 3:50–4:05 · Lưu kịch bản 1

- **Thao tác:** Mở tab “④ Kịch bản”; bấm “Lưu kịch bản hiện tại”.
- **Nói:** “Em lưu kết quả này để lát nữa đặt cạnh kết quả của một CLB khác.”
- **Kết quả mong đợi:** Bảng top-5 có cột “Kịch bản A”: Robinio Vaz, Kader Meïté, Carlos Espí, Afonso Moreira, Santiago Hidalgo.

### Bước 7 · 4:05–4:55 · Minh hoạ CR ≥ 0.10

- **Thao tác:** Mở tab “② Mục tiêu & trọng số”; kéo thanh “Tỷ lệ đá chính so với Số phút mùa trước” từ 2 lên **7**. Đọc hộp đỏ, rồi kéo thanh “Bàn thắng + kiến tạo/90' so với Tỷ lệ đá chính” từ 2 về **1** như hệ gợi ý.
- **Nói:** “Giả sử người dùng đổi ý, coi tỷ lệ đá chính quan trọng hơn hẳn số phút mùa trước. Các so sánh mâu thuẫn nhau, CR vọt lên 0.232. Hệ thống không chỉ cảnh báo mà chỉ ra cặp mâu thuẫn nhất và giá trị nên đặt; làm theo, CR còn 0.069.”
- **Kết quả mong đợi:** Hộp đỏ “Ma trận tiêu chí của «Hiệu quả ngay» chưa nhất quán (CR = 0.232 ≥ 0.10). Cặp mâu thuẫn nhất: «Bàn thắng + kiến tạo/90'» so với «Tỷ lệ đá chính» — nên đặt khoảng 1. …”; tab ③ hiện hộp đỏ phía trên bảng. Sau khi sửa: “… CR = 0.069 < 0.10 ✓ nhất quán”, hạng 1 là Afonso Moreira.

### Bước 8 · 4:55–5:45 · Kịch bản 2: Chelsea

- **Thao tác:** Mở tab “① Bài toán CLB”; ở ô “Nạp ví dụ có sẵn” chọn “Kịch bản 2 — Chelsea FC”, bấm “Nạp ví dụ”.
- **Nói:** “Kịch bản 2: Chelsea FC cũng cần một tiền đạo với cùng 30 triệu euro. Nhưng hàng công của họ có 10 người, tuổi trung bình chỉ 21.6. Ngân sách ở đây không phải ràng buộc mà là một tiêu chí, nên còn 522 ứng viên.”
- **Kết quả mong đợi:** Số cầu thủ **10**, Tuổi trung bình **21.6**, Hết hợp đồng trong ≤ 1 năm **1**; ô “Không vượt ngân sách” không tích; **“Ứng viên (522)”**.

### Bước 9 · 5:45–6:25 · Mục tiêu khác

- **Thao tác:** Mở tab “② Mục tiêu & trọng số”.
- **Nói:** “Gợi ý lần này là Hiệu quả ngay và Kinh nghiệm. Người dùng chọn thêm tiết kiệm chi phí vì muốn dành ngân sách cho vị trí khác: đó là quyết định của con người, hệ thống tôn trọng. Trọng số mục tiêu: Hiệu quả ngay 0.200, Tiết kiệm chi phí 0.400, Kinh nghiệm 0.400.”
- **Kết quả mong đợi:** Ô “Mục tiêu bạn theo đuổi”: “Hiệu quả ngay 💡”, “Tiết kiệm chi phí”, “Kinh nghiệm 💡”. Thanh trượt: “Hiệu quả ngay so với Tiết kiệm chi phí” = 1/2; “Hiệu quả ngay so với Kinh nghiệm” = 1/2; “Tiết kiệm chi phí so với Kinh nghiệm” = 1; “Bàn thắng + kiến tạo/90' so với Tỷ lệ đá chính” = 1; “Bàn thắng + kiến tạo/90' so với Số phút mùa trước” = 1; “Tỷ lệ đá chính so với Số phút mùa trước” = 1; “Giá so với ngân sách so với Hợp đồng còn lại” = 1; “Số trận đội tuyển so với Số trận 2 mùa” = 1. “Ma trận các mục tiêu: CR = 0.000 < 0.10 ✓ nhất quán”, “Ma trận tiêu chí của «Hiệu quả ngay»: CR = 0.000 < 0.10 ✓ nhất quán”.

### Bước 10 · 6:25–7:05 · Xếp hạng kịch bản 2

- **Thao tác:** Mở tab “③ Xếp hạng”; bấm mở “Vì sao #1 — Robert Lewandowski”.
- **Nói:** “Kết quả hoàn toàn khác: Robert Lewandowski, 38 tuổi, giá 7 triệu, đứng đầu; điểm đến từ Kinh nghiệm 45%, Tiết kiệm chi phí 41%, Hiệu quả ngay 15%. Hệ thống vẫn nhắc rủi ro: “Rủi ro giảm phong độ, giá trị bán lại thấp”.”
- **Kết quả mong đợi:** Hạng 1 **Robert Lewandowski** (FC Barcelona), C* = 0.823; “Spearman TOPSIS–SAW” = 0.97; “Trùng nhau trong top-10” = 7/10; biểu đồ radar 3 mục tiêu cho Robert Lewandowski, Antoine Griezmann, Raúl Jiménez.

### Bước 11 · 7:05–7:50 · Đặt hai kịch bản cạnh nhau

- **Thao tác:** Mở tab “④ Kịch bản”; bấm “Lưu kịch bản hiện tại”.
- **Nói:** “Hai kịch bản cùng vị trí, cùng ngân sách, nhưng mục tiêu khác nên không có cầu thủ nào chung trong top 5. Tiêu chí và trọng số đến từ lựa chọn của người dùng, không phải do hệ thống áp đặt.”
- **Kết quả mong đợi:** Bảng top-5: cột “Kịch bản A” (Robinio Vaz, Kader Meïté, Carlos Espí, Afonso Moreira, Santiago Hidalgo), cột “Kịch bản B” (Robert Lewandowski, Antoine Griezmann, Raúl Jiménez, Andrej Kramaric, Mohamed Salah); bảng trọng số mục tiêu hai cột; dòng “Kịch bản A và Kịch bản B có 0/5 cầu thủ chung trong top-5.”

### Bước 12 · 7:50–8:05 · Kết thúc

- **Thao tác:** Chuyển về PowerPoint, sang slide 14.
- **Nói:** “Đó là toàn bộ luồng làm việc của hệ thống. Sau đây em tóm tắt kết quả hai kịch bản trên slide.”
- **Kết quả mong đợi:** Slide 14 “Kịch bản 1: Valencia CF” đang chiếu.

## Dự phòng

- **Laptop hoặc app gặp sự cố:** ở lại slide 13 (ảnh chụp tab ② và ③ của kịch bản 1) để mô tả luồng thao tác, rồi dùng slide 14–17 cho kết quả hai kịch bản; cần chi tiết thì mở các hình 4.2–4.7 và chương 5 trong báo cáo.
- **App chậm hoặc treo:** tải lại trang (F5). Nếu vẫn lỗi, dừng terminal bằng Ctrl+C rồi chạy lại `uv run streamlit run app.py`, rồi nạp lại ví dụ của kịch bản đang demo bằng nút “Nạp ví dụ”.
- **Lỡ thao tác sai:** bấm “Nạp ví dụ” để đưa kịch bản đang demo về đúng giá trị; các kịch bản đã lưu ở tab ④ vẫn giữ nguyên.

## Kiểm tra trước giờ thuyết trình

Chép từ `README.md`, mục “Kiểm tra trước buổi thuyết trình”:

- Tắt mạng rồi chạy lại demo để chắc chắn app chạy offline.
- Chạy thử kịch bản demo một lượt từ đầu đến cuối.
- Để trình duyệt ở mức zoom 100%.
