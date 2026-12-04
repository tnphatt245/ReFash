# REFASH — Hệ thống Gợi ý Thời trang Lai (Hybrid Recommender System)

Hệ thống gợi ý sản phẩm cá nhân hóa cho nền tảng thương mại điện tử thời trang **REFASH**, kết hợp mạng học sâu **Two-Tower Neural Network** (trích xuất đặc trưng thị giác từ **ResNet50**) với hệ luật tư vấn nhân trắc học (**QuyTacGoiY**) thông qua mô-đun tối ưu trọng số tự động **RuleWeightLearner**.

---

## 1. Tổng quan bài toán & Hướng tiếp cận

Trong bài toán gợi ý thời trang, các phương pháp lọc cộng tác truyền thống thường gặp hạn chế lớn khi dữ liệu tương tác thưa (cold-start), trong khi các mô hình chỉ dựa trên hình ảnh lại dễ bỏ qua các ràng buộc thực tế của người mặc như tỷ lệ cơ thể hay ngân sách chi tiêu.

Để giải quyết đồng thời cả hai khía cạnh **gu thẩm mỹ thị giác** và **tính phù hợp nhân trắc học**, hệ thống được thiết kế theo kiến trúc lai (Hybrid) gồm 3 tầng xử lý:

1. **Nhánh Học sâu (Two-Tower + ResNet50):** Nắm bắt phong cách hình ảnh, phom dáng và chất liệu sản phẩm dựa trên lịch sử tương tác thực tế của từng người dùng.
2. **Nhánh Luật nghiệp vụ (Domain Rules):** Ràng buộc sản phẩm theo vóc dáng (`QuyTacGoiY`), danh mục yêu thích, bảng màu phù hợp và khoảng ngân sách cá nhân.
3. **Bộ tổng hợp trọng số học từ dữ liệu (`RuleWeightLearner`):** Tự động học tỷ trọng đóng góp tối ưu của từng thành phần từ hành vi người dùng thay vì gán hệ số thủ công cố định.

---

## 2. Kiến trúc mô hình

### 2.1. Nhánh Deep Learning (Two-Tower & Visual Embedding)

Mỗi sản phẩm được trích xuất trước một vector đặc trưng hình ảnh 2048 chiều bằng mạng **ResNet50** (lưu tại bảng `DacTrungAnh`). Kiến trúc Two-Tower ánh xạ người dùng và sản phẩm vào cùng một không gian vector ẩn:

* **Item Tower:** Tiếp nhận mã danh mục (`danh_muc`), trạng thái sản phẩm, giá bán chuẩn hóa (đơn vị triệu VNĐ) và vector ảnh 2048 chiều để sinh ra embedding đại diện sản phẩm $e_i$.
* **User Tower:** Tiếp nhận chỉ số vóc dáng (`voc_dang`), tông da (`tong_da`), khoảng ngân sách $[B_{\min}, B_{\max}]$ và vector trung bình đặc trưng ảnh từ các sản phẩm người dùng đã tương tác để sinh ra embedding người dùng $e_u$.

Để tránh hiện tượng nhiễu chiếu tuyến tính khi tinh chỉnh trên tập dữ liệu quy mô vừa, điểm tương đồng AI thô kết hợp cả tích vô hướng từ hai tháp mạng lẫn độ tương đồng Cosine trực tiếp trên vector ảnh ResNet50 đã chuẩn hóa $L_2$:

$$
S_{\text{raw\_ai}}(u, i) = 0.4 \cdot \langle e_u, e_i \rangle + 0.6 \cdot \frac{\langle v_u, v_i \rangle}{\|v_u\|_2 \|v_i\|_2 + \epsilon}
$$

au đó, điểm $S_{\text{raw\_ai}}(u, i)$ được chuẩn hóa **Min-Max** theo từng phiên người dùng về đoạn $[0, 1]$ nhằm đồng bộ thang đo với các đặc trưng luật nhị phân.

### 2.2. Nhánh Luật nghiệp vụ (Domain Rule Features)

Với mỗi cặp người dùng $u$ và sản phẩm $i$, hệ thống trích xuất 4 tín hiệu phù hợp nghiệp vụ:

* **$x_{\text{body}} \in \{0, 1\}$:** Đạt giá trị `1.0` nếu kiểu dáng sản phẩm nằm trong tập quy tắc `QuyTacGoiY` đang kích hoạt ứng với vóc dáng của người dùng.
* **$x_{\text{style}} \in \{0, 1\}$:** Đạt giá trị `1.0` nếu sản phẩm thuộc nhóm danh mục người dùng từng yêu thích/xem chi tiết.
* **$x_{\text{color}} \in \{0, 1\}$:** Đạt giá trị `1.0` nếu màu sắc sản phẩm giao với tập màu sắc xuất hiện trong lịch sử tương tác.
* **$x_{\text{price}} \in \{0, 0.5, 1\}$:** Đạt `1.0` nếu giá bán nằm trong khoảng $[B_{\min}, B_{\max}]$, `0.0` nếu nằm ngoài khoảng, và `0.5` nếu người dùng chưa thiết lập ngân sách.

### 2.3. Mô-đun học trọng số `RuleWeightLearner`

Điểm xếp hạng cuối cùng của sản phẩm $i$ đối với người dùng $u$ là tổ hợp tuyến tính có ràng buộc tổng trọng số bằng $1$:

$$S_{\text{hybrid}}(u, i) = \sum_{k=1}^{5} w_k \cdot x_k(u, i), \quad \text{với } w_k = \frac{\exp(\theta_k / T)}{\sum_{j=1}^{5} \exp(\theta_j / T)}$$

* **Tham số nhiệt độ ($T = 2.5$):** Làm mượt phân phối Softmax, ngăn chặn hiện tượng một đặc trưng áp đảo hoàn toàn các tín hiệu còn lại.
* **Hàm mất mát & Tối ưu:** Huấn luyện với `BCEWithLogitsLoss` trong `80 epochs` bằng bộ tối ưu **Adam** (`lr = 0.02`), tách riêng `weight_decay = 0.03` cho nhóm tham số trọng số $\theta$ và `weight_decay = 0.0` cho các tham số hiệu chỉnh đầu ra (`scale`, `bias`) để đảm bảo đường mất mát hội tụ ổn định.

---

## 3. Quy trình Huấn luyện & Đánh giá Chống rò rỉ dữ liệu

Hệ thống được kiểm định bằng phương pháp **5-Fold Cross-Validation** trên tập dữ liệu hành vi người dùng (`TuongTac`) với cơ chế cô lập dữ liệu chặt chẽ ở từng Fold:

1. Tập tương tác dương của mỗi người dùng được chia ngẫu nhiên thành 5 phần bằng nhau (4 phần huấn luyện, 1 phần kiểm thử).
2. Toàn bộ hồ sơ sở thích phát sinh từ hành vi (`fav_cats`, `fav_colors`, vector ảnh trung bình `avg_v`) và biên chuẩn hóa Min-Max của điểm AI **chỉ được tính toán từ 4 Fold huấn luyện**, tuyệt đối không sử dụng thông tin từ Fold kiểm thử.
3. Trên tập kiểm thử, mỗi mẫu dương được xếp hạng chung với toàn bộ tập sản phẩm âm chưa tương tác của người dùng đó để phản ánh sát bài toán truy xuất Top-$N$ thực tế.

---

## 4. Kết quả Thực nghiệm

Toàn bộ biểu đồ phân tích và báo cáo chỉ số được xuất tự động tại thư mục `evaluation_outputs/` thông qua notebook `ai_scripts/generate_ml_charts.ipynb`.

### 4.1. Quá trình hội tụ hàm mất mát (`1_training_loss.png`)

Hàm mất mát trung bình trên 5-Fold giảm đều và liên tục từ **`0.5327`** ở Epoch 1 xuống **`0.4943`** tại Epoch 80, không xuất hiện dao động bất thường hay hiện tượng quá khớp (overfitting).

### 4.2. Phân bổ trọng số trước và sau khi học (`2_weight_comparison.png`)

| Thành phần đặc trưng | Ký hiệu | Trọng số thủ công (Baseline) | Trọng số học từ dữ liệu (Learned) | Chênh lệch |
| :--- | :---: | :---: | :---: | :---: |
| **Điểm Two-Tower AI** | `w_ai` | 0.4000 | **0.3918** | -0.0082 |
| **Khớp vóc dáng (`QuyTacGoiY`)** | `w_body` | 0.2500 | **0.2465** | -0.0035 |
| **Khớp danh mục yêu thích** | `w_style` | 0.1500 | **0.1548** | +0.0048 |
| **Khớp màu sắc yêu thích** | `w_color` | 0.1200 | **0.1240** | +0.0040 |
| **Khớp ngân sách cá nhân** | `w_price` | 0.0800 | **0.0828** | +0.0028 |

Bộ trọng số sau huấn luyện giữ vững vai trò chủ đạo của **Điểm Two-Tower AI (`39.18%`)** và **Khớp vóc dáng (`24.65%`)**, đồng thời tự động điều chỉnh tăng nhẹ tỷ trọng cho **Danh mục (`15.48%`)**, **Màu sắc (`12.40%`)** và **Ngân sách (`8.28%`)** để phù hợp hơn với xu hướng chọn đồ thực tế.

### 4.3. So sánh hiệu năng trên tập Test (`3_roc_curve.png` & `4_model_comparison.png`)

| Mô hình đánh giá | AUC | Precision@10 | HitRate@10 | NDCG@10 |
| :--- | :---: | :---: | :---: | :---: |
| **Rule-Based** (Chỉ dùng luật nghiệp vụ) | 0.573 | 0.138 | 0.792 | 0.350 |
| **Two-Tower AI** (Chỉ dùng mạng học sâu) | 0.589 | 0.149 | 0.854 | 0.383 |
| **Hybrid (Learned)** (Mô hình đề xuất) | **0.626** | **0.152** | **0.915** | **0.427** |

Mô hình **Hybrid (Learned)** vượt trội hơn cả hai phương pháp đơn lẻ trên toàn bộ 4 thước đo đánh giá:
* **AUC đạt `0.626`** (tăng `+9.2%` so với Rule-Based và `+6.3%` so với Two-Tower AI đơn thuần).
* **HitRate@10 đạt `0.915`** (`91.5%` phiên gợi ý đưa được ít nhất một sản phẩm đúng gu người dùng vào Top 10 hiển thị đầu tiên).
* **NDCG@10 đạt `0.427`** (tăng `+22.0%` so với Rule-Based), cho thấy các sản phẩm phù hợp nhất được ưu tiên xếp ở những vị trí đầu danh sách.

---

## 5. Tích hợp Hệ thống & Kiến trúc API

Mô hình đã được tích hợp trực tiếp vào backend Django (`products/views.py`) và phục vụ giao diện người dùng theo thời gian thực:

* **Lưu trữ & Nạp trọng số động:** Bộ trọng số tối ưu được lưu tại `saved_models/rule_weights.json`. Hàm `get_learned_rule_weights()` sử dụng cơ chế lưu đệm theo thời gian chỉnh sửa file (`os.path.getmtime`), giúp giảm thiểu thao tác đọc ổ cứng khi tải trang nhưng vẫn tự động cập nhật ngay lập tức mỗi khi chạy lại quy trình huấn luyện mà không cần khởi động lại server.
* **Cập nhật sở thích tức thời (Real-time Personalization):** Mỗi khi người dùng xem hoặc yêu thích sản phẩm mới, vector đặc trưng thị giác trung bình và tập danh mục/màu sắc yêu thích được tổng hợp lại ngay trong luồng xử lý request.
* **Xử lý Cold-Start:** Đối với khách vãng lai chưa đăng nhập hoặc tài khoản mới chưa có lịch sử tương tác, hệ thống tự động chuyển sang cơ chế gợi ý dựa trên hồ sơ nhân trắc học và độ phổ biến sản phẩm.
* **Endpoint chính:** `GET /api/products/recommend/deep-ai/<user_id>/` (trả về danh sách sản phẩm đã xếp hạng kèm thông tin chi tiết dưới định dạng JSON, HTTP `200 OK`).

---

## 6. Cấu trúc Thư mục & Hướng dẫn Vận hành

```text
Fashion_Recommender_System/
├── ai_scripts/
│   └── generate_ml_charts.ipynb           # Notebook đánh giá 5-Fold & xuất 4 biểu đồ báo cáo
├── evaluation_outputs/
│   ├── 1_training_loss.png                # Biểu đồ hội tụ BCE Loss (80 epochs)
│   ├── 2_weight_comparison.png            # Biểu đồ so sánh trọng số Baseline vs Learned
│   ├── 3_roc_curve.png                    # Đường cong ROC của 3 mô hình
│   ├── 4_model_comparison.png             # Biểu đồ so sánh AUC, Precision@10, HitRate@10, NDCG@10
│   └── learned_weights_report.json        # Báo cáo số liệu chi tiết dạng JSON
├── frontend/                              # Giao diện người dùng (HTML/CSS/JS)
├── products/
│   ├── management/commands/
│   │   ├── seed_realistic_interactions.py # Tạo dữ liệu hồ sơ & tương tác mô phỏng
│   │   ├── train_ai_model.py              # Huấn luyện mạng Two-Tower
│   │   ├── train_rule_weights.py          # Huấn luyện bộ trọng số RuleWeightLearner
│   │   └── eval_recommendation.py         # Đánh giá hiệu năng mô hình qua CLI
│   └── views.py                           # API gợi ý Hybrid & cơ chế cache trọng số
└── saved_models/
    ├── two_tower_model.pth                # Trọng số mạng Two-Tower đã huấn luyện
    └── rule_weights.json                  # Bộ trọng số Hybrid tối ưu dùng cho Production
```

### Các lệnh vận hành nhanh

```bash
# 1. Kích hoạt môi trường ảo
venv\Scripts\activate

# 2. Huấn luyện lại mô hình Two-Tower & cập nhật trọng số Hybrid
python manage.py train_ai_model
python manage.py train_rule_weights

# 3. Khởi chạy Backend API Server (cổng 8000)
python manage.py runserver

# 4. Khởi chạy Frontend Server (mở Terminal thứ 2 tại thư mục frontend)
cd frontend
python -m http.server 5500
```