import os
import json
import random
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim

from django.core.management.base import BaseCommand
from django.conf import settings
from accounts.models import UserProfile
from products.models import SanPham, TuongTac, DacTrungAnh, DanhMuc
from products.ai_engine import TwoTowerModel, BODY_SHAPE_MAP, SKIN_TONE_MAP


class Command(BaseCommand):
    help = 'Huấn luyện Mạng Nơ-ron Hai Tháp (Two-Tower AI Model) cho gợi ý sản phẩm cá nhân hóa'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("=== BẮT ĐẦU HUẤN LUYỆN MÔ HÌNH AI HAI THÁP (TWO-TOWER) ==="))

        # 1. Thu thập dữ liệu Tương tác (Implicit Feedback)
        interactions = TuongTac.objects.select_related('user', 'san_pham').all()
        if not interactions.exists():
            self.stdout.write(self.style.WARNING("Chưa có đủ dữ liệu tương tác. Khởi tạo dữ liệu mẫu..."))

        # Map danh mục & kiểu dáng sang ID nguyên
        categories = list(DanhMuc.objects.values_list('ma_dm', flat=True))
        cat_map = {c: i + 1 for i, c in enumerate(categories)}

        # Chuẩn bị dataset
        dataset = []
        all_products = list(SanPham.objects.filter(trang_thai='DangBan'))
        all_product_ids = [p.ma_sp for p in all_products]

        for inter in interactions:
            user_id = inter.user_id
            pos_sp_id = inter.san_pham_id
            
            # Mẫu tích cực (Positive Sample) = 1
            dataset.append((user_id, pos_sp_id, 1.0))
            
            # Mẫu tiêu cực ngẫu nhiên (Negative Sampling) = 0
            neg_sp_id = random.choice(all_product_ids)
            if neg_sp_id != pos_sp_id:
                dataset.append((user_id, neg_sp_id, 0.0))

        if len(dataset) == 0:
            self.stdout.write(self.style.ERROR("Không thể tạo dataset huấn luyện."))
            return

        # 2. Khởi tạo Mô hình & Optimizer
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = TwoTowerModel(embed_dim=64).to(device)
        criterion = nn.BCEWithLogitsLoss()
        optimizer = optim.Adam(model.parameters(), lr=0.001)

        model.train()
        epochs = 15
        self.stdout.write(f"Đang huấn luyện trên thiết bị: {device} | Tổng số mẫu: {len(dataset)}")

        # 3. Lặp huấn luyện (Training Loop)
        for epoch in range(epochs):
            total_loss = 0.0
            random.shuffle(dataset)

            for user_id, sp_id, label in dataset:
                # Build User Features
                profile = UserProfile.objects.filter(user_id=user_id).first()
                b_idx = BODY_SHAPE_MAP.get(str(getattr(profile, 'body_shape', '')).lower(), 0)
                s_idx = SKIN_TONE_MAP.get(str(getattr(profile, 'skin_tone', '')).lower(), 0)
                
                min_b = float(getattr(profile, 'ngan_sach_min', 0) or 0) / 1000000.0
                max_b = float(getattr(profile, 'ngan_sach_max', 0) or 0) / 1000000.0
                budget_tensor = torch.tensor([[min_b, max_b]], dtype=torch.float32).to(device)

                # History vector: Lấy vector trung bình từ các sản phẩm đã tương tác
                inter_sp_ids = TuongTac.objects.filter(user_id=user_id).values_list('san_pham_id', flat=True)
                hist_vectors = []
                for h_id in inter_sp_ids:
                    dt = DacTrungAnh.objects.filter(hinh_anh__san_pham_id=h_id).first()
                    if dt and dt.vector_dac_trung:
                        hist_vectors.append(json.loads(dt.vector_dac_trung))

                if hist_vectors:
                    avg_v = np.mean(hist_vectors, axis=0)
                else:
                    avg_v = np.zeros(2048, dtype=np.float32)

                visual_hist_tensor = torch.tensor(np.array([avg_v]), dtype=torch.float32).to(device)
                b_tensor = torch.tensor([b_idx], dtype=torch.long).to(device)
                s_tensor = torch.tensor([s_idx], dtype=torch.long).to(device)

                # Build Item Features
                sp = SanPham.objects.get(ma_sp=sp_id)
                c_idx = cat_map.get(sp.danh_muc_id, 0)
                p_val = float(sp.gia_ban or 0) / 1000000.0
                
                dt_item = DacTrungAnh.objects.filter(hinh_anh__san_pham_id=sp_id).first()
                item_vec = json.loads(dt_item.vector_dac_trung) if (dt_item and dt_item.vector_dac_trung) else np.zeros(2048, dtype=np.float32)

                cat_tensor = torch.tensor([c_idx], dtype=torch.long).to(device)
                style_tensor = torch.tensor([1], dtype=torch.long).to(device)
                price_tensor = torch.tensor([[p_val]], dtype=torch.float32).to(device)
                item_vec_tensor = torch.tensor([item_vec], dtype=torch.float32).to(device)

                # Forward & Backward Pass
                optimizer.zero_grad()
                pred_score = model(
                    (b_tensor, s_tensor, budget_tensor, visual_hist_tensor),
                    (cat_tensor, style_tensor, price_tensor, item_vec_tensor)
                )
                
                target = torch.tensor([label], dtype=torch.float32).to(device)
                loss = criterion(pred_score, target)
                loss.backward()
                optimizer.step()

                total_loss += loss.item()

            self.stdout.write(f"Epoch [{epoch+1}/{epochs}] - Loss: {total_loss / len(dataset):.4f}")

        # 4. Lưu Model Checkpoint
        model_dir = os.path.join(settings.BASE_DIR, 'saved_models')
        os.makedirs(model_dir, exist_ok=True)
        model_path = os.path.join(model_dir, 'two_tower_model.pth')
        torch.save(model.state_dict(), model_path)

        self.stdout.write(self.style.SUCCESS(f"=== HOÀN THÀNH: Đã lưu Trọng số Mô hình AI vào {model_path} ==="))