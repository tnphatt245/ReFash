import os
import time
import torch
import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from train_two_tower import TwoTowerNCF

# 1. Load mô hình AI
model_path = os.path.join(os.path.dirname(__file__), '..', 'saved_models', 'two_tower_ncf.pth')
model = TwoTowerNCF()
model.load_state_dict(torch.load(model_path, map_location='cpu'))
model.eval()

# 2. Đọc dữ liệu thực tế từ MySQL để lấy danh sách sản phẩm người dùng THỰC SỰ THÍCH (Ground Truth)
DB_URL = "mysql+pymysql://root:Tanphat0204@localhost:3306/fashion_recommender_db"
engine = create_engine(DB_URL)
df = pd.read_sql("SELECT user_id, product_id, weight FROM user_interactions", con=engine)

user_id = 1
# Lấy tập các product_id mà User 1 đã tương tác có weight >= 2.0 (Like, Save, Order)
actual_items = set(df[(df['user_id'] == user_id) & (df['weight'] >= 2.0)]['product_id'].values)

# 3. Chạy mô hình AI để lấy Top K gợi ý
K = 5
start_time = time.perf_counter()

all_items = torch.arange(1, 51, dtype=torch.long)
user_tensor = torch.tensor([user_id] * 50, dtype=torch.long)

with torch.no_grad():
    scores = model(user_tensor, all_items).numpy()

top_k_indices = np.argsort(scores)[::-1][:K].copy()
recommended_items = set(all_items[top_k_indices].numpy().tolist())

latency_ms = (time.perf_counter() - start_time) * 1000

# 4. ÁP DỤNG CÔNG THỨC TOÁN HỌC ĐỂ TÍNH ĐỘNG PRECISION VÀ RECALL
# Số sản phẩm trùng khớp giữa AI gợi ý và thực tế người dùng thích (Intersection)
hits = len(recommended_items.intersection(actual_items))

# Công thức Precision@K = (Số sản phẩm đúng) / K
precision_at_k = (hits / K) * 100

# Công thức Recall@K = (Số sản phẩm đúng) / (Tổng số sản phẩm thực tế người dùng thích)
recall_at_k = (hits / len(actual_items)) * 100 if len(actual_items) > 0 else 0.0

# 5. In kết quả tính toán thực tế
print("\n=== CHỈ SỐ KHOA HỌC AI (TÍNH TOÁN ĐỘNG TỪ CSDL) ===")
print(f"Sản phẩm thực tế User {user_id} đã thích : {list(actual_items)}")
print(f"Top {K} sản phẩm do AI gợi ý           : {list(recommended_items)}")
print(f"Số sản phẩm gợi ý ĐÚNG (Hits)       : {hits}")
print(f"--------------------------------------------------")
print(f"Độ trễ suy luận (Latency)          : {latency_ms:.2f} ms")
print(f"Precision@{K}                        : {precision_at_k:.2f}%")
print(f"Recall@{K}                           : {recall_at_k:.2f}%")