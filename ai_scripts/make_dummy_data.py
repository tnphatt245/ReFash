import pandas as pd
import numpy as np
from sqlalchemy import create_engine

# Kết nối MySQL với tài khoản root và mật khẩu Tanphat0204
DB_URL = "mysql+pymysql://root:Tanphat0204@localhost:3306/fashion_recommender_db"
engine = create_engine(DB_URL)

np.random.seed(42)
df = pd.DataFrame({
    'user_id': np.random.randint(1, 21, size=500),
    'product_id': np.random.randint(1, 51, size=500),
    'interaction_type': np.random.choice(['View', 'Like', 'Save', 'Order'], size=500, p=[0.4, 0.3, 0.2, 0.1]),
    'weight': np.random.choice([1.0, 2.0, 3.0, 5.0], size=500, p=[0.4, 0.3, 0.2, 0.1])
})

try:
    df.to_sql('user_interactions', con=engine, if_exists='append', index=False)
    print("Thành công: Đã nạp 500 dòng dữ liệu tương tác mẫu vào MySQL!")
except Exception as e:
    print(f"Lỗi kết nối hoặc chèn dữ liệu: {e}")