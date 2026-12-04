import os
import torch
import torch.nn as nn
import pandas as pd
from sqlalchemy import create_engine

class TwoTowerNCF(nn.Module):
    def __init__(self, num_users=100, num_items=100, embed_dim=32):
        super(TwoTowerNCF, self).__init__()
        self.user_embed = nn.Embedding(num_users + 1, embed_dim)
        self.user_tower = nn.Sequential(
            nn.Linear(embed_dim, 64),
            nn.ReLU(),
            nn.Linear(64, 32)
        )
        self.item_embed = nn.Embedding(num_items + 1, embed_dim)
        self.item_tower = nn.Sequential(
            nn.Linear(embed_dim, 64),
            nn.ReLU(),
            nn.Linear(64, 32)
        )
        
    def forward(self, user_ids, item_ids):
        u_vec = self.user_tower(self.user_embed(user_ids))
        i_vec = self.item_tower(self.item_embed(item_ids))
        return torch.sigmoid(torch.sum(u_vec * i_vec, dim=-1))

if __name__ == '__main__':
    # Kết nối MySQL với mật khẩu Tanphat0204
    DB_URL = "mysql+pymysql://root:Tanphat0204@localhost:3306/fashion_recommender_db"
    engine = create_engine(DB_URL)
    
    print("Đang đọc dữ liệu từ MySQL...")
    df = pd.read_sql("SELECT user_id, product_id, weight FROM user_interactions", con=engine)
    
    users = torch.tensor(df['user_id'].values, dtype=torch.long)
    items = torch.tensor(df['product_id'].values, dtype=torch.long)
    labels = torch.tensor((df['weight'].values >= 2.0).astype(float), dtype=torch.float32)

    model = TwoTowerNCF()
    criterion = nn.BCELoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01)

    print("Đang huấn luyện mô hình Two-Tower...")
    for epoch in range(10):
        optimizer.zero_grad()
        preds = model(users, items)
        loss = criterion(preds, labels)
        loss.backward()
        optimizer.step()
        print(f"Epoch {epoch+1}/10 - Loss: {loss.item():.4f}")

    # Tự động tạo thư mục saved_models nếu chưa có và lưu file weights .pth
    saved_models_dir = os.path.join(os.path.dirname(__file__), '..', 'saved_models')
    os.makedirs(saved_models_dir, exist_ok=True)
    save_path = os.path.join(saved_models_dir, 'two_tower_ncf.pth')
    
    torch.save(model.state_dict(), save_path)
    print(f"Thành công: Đã lưu file trọng số mô hình vào: {save_path}")