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
            self.stdout.write(self.style.WARNING("Chưa có đủ dữ liệu tương tác. Vui lòng tạo dữ liệu tương tác trước!"))
            return

        # Map danh mục sang ID nguyên (giới hạn <= 49 để khớp num_categories=50 của ItemTower)
        categories = list(DanhMuc.objects.values_list('ma_dm', flat=True))
        cat_map = {c: min(i + 1, 49) for i, c in enumerate(categories)}

        all_products = list(SanPham.objects.filter(trang_thai='DangBan'))
        all_product_ids = [p.ma_sp for p in all_products]
        if len(all_product_ids) < 2:
            self.stdout.write(self.style.ERROR("Cần ít nhất 2 sản phẩm đang bán để tạo mẫu huấn luyện."))
            return

        # Chuẩn bị dataset (Positive + Negative Sampling)
        dataset = []
        for inter in interactions:
            user_id = inter.user_id
            pos_sp_id = inter.san_pham_id
            if pos_sp_id not in all_product_ids:
                continue

            # Mẫu tích cực (Positive Sample) = 1
            dataset.append((user_id, pos_sp_id, 1.0))

            # Mẫu tiêu cực ngẫu nhiên (Negative Sampling) = 0
            neg_candidates = [pid for pid in all_product_ids if pid != pos_sp_id]
            if neg_candidates:
                neg_sp_id = random.choice(neg_candidates)
                dataset.append((user_id, neg_sp_id, 0.0))

        if len(dataset) == 0:
            self.stdout.write(self.style.ERROR("Không thể tạo dataset huấn luyện."))
            return

        # 2. Cache sẵn đặc trưng User và Item vào RAM trước khi chạy vòng lặp Epoch
        product_vectors = {}
        for dt in DacTrungAnh.objects.select_related('hinh_anh').all():
            if dt.vector_dac_trung and dt.hinh_anh_id:
                sp_id = dt.hinh_anh.san_pham_id
                if sp_id not in product_vectors:
                    product_vectors[sp_id] = np.array(json.loads(dt.vector_dac_trung), dtype=np.float32)

        item_features_cache = {}
        for sp in all_products:
            c_idx = cat_map.get(sp.danh_muc_id, 0)
            p_val = float(sp.gia_ban or 0) / 1000000.0
            item_vec = product_vectors.get(sp.ma_sp, np.zeros(2048, dtype=np.float32))
            item_features_cache[sp.ma_sp] = (c_idx, p_val, item_vec)

        user_ids_in_data = set(u_id for u_id, _, _ in dataset)
        user_features_cache = {}
        for u_id in user_ids_in_data:
            profile = UserProfile.objects.filter(user_id=u_id).first()
            raw_body = str(getattr(profile, 'voc_dang', None) or getattr(profile, 'body_shape', '') or '').lower().strip()
            raw_skin = str(getattr(profile, 'tong_mau_da', None) or getattr(profile, 'skin_tone', '') or '').lower().strip()

            b_idx = BODY_SHAPE_MAP.get(raw_body, 0)
            s_idx = SKIN_TONE_MAP.get(raw_skin, 0)
            min_b = float(getattr(profile, 'ngan_sach_min', 0) or 0) / 1000000.0
            max_b = float(getattr(profile, 'ngan_sach_max', 0) or 0) / 1000000.0

            inter_sp_ids = TuongTac.objects.filter(user_id=u_id).values_list('san_pham_id', flat=True)
            hist_vectors = [product_vectors[h_id] for h_id in inter_sp_ids if h_id in product_vectors]
            avg_v = np.mean(hist_vectors, axis=0) if hist_vectors else np.zeros(2048, dtype=np.float32)

            user_features_cache[u_id] = (b_idx, s_idx, min_b, max_b, avg_v)

        # 3. Khởi tạo Mô hình & Optimizer
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = TwoTowerModel(embed_dim=64).to(device)
        criterion = nn.BCEWithLogitsLoss()
        optimizer = optim.Adam(model.parameters(), lr=0.001)

        model.train()
        epochs = 15
        self.stdout.write(f"Đang huấn luyện trên thiết bị: {device} | Tổng số mẫu: {len(dataset)}")

        # 4. Lặp huấn luyện (Training Loop)
        for epoch in range(epochs):
            total_loss = 0.0
            random.shuffle(dataset)

            for user_id, sp_id, label in dataset:
                b_idx, s_idx, min_b, max_b, avg_v = user_features_cache[user_id]
                c_idx, p_val, item_vec = item_features_cache[sp_id]

                b_tensor = torch.tensor([b_idx], dtype=torch.long, device=device)
                s_tensor = torch.tensor([s_idx], dtype=torch.long, device=device)
                budget_tensor = torch.tensor([[min_b, max_b]], dtype=torch.float32, device=device)
                visual_hist_tensor = torch.tensor(np.array([avg_v]), dtype=torch.float32, device=device)

                cat_tensor = torch.tensor([c_idx], dtype=torch.long, device=device)
                style_tensor = torch.tensor([1], dtype=torch.long, device=device)
                price_tensor = torch.tensor([[p_val]], dtype=torch.float32, device=device)
                item_vec_tensor = torch.tensor(np.array([item_vec]), dtype=torch.float32, device=device)

                optimizer.zero_grad()
                pred_score = model(
                    (b_tensor, s_tensor, budget_tensor, visual_hist_tensor),
                    (cat_tensor, style_tensor, price_tensor, item_vec_tensor)
                )

                target = torch.tensor([label], dtype=torch.float32, device=device)
                loss = criterion(pred_score, target)
                loss.backward()
                optimizer.step()

                total_loss += loss.item()

            self.stdout.write(f"Epoch [{epoch+1}/{epochs}] - Loss: {total_loss / len(dataset):.4f}")

        # 5. Lưu Model Checkpoint
        model_dir = os.path.join(settings.BASE_DIR, 'saved_models')
        os.makedirs(model_dir, exist_ok=True)
        model_path = os.path.join(model_dir, 'two_tower_model.pth')
        torch.save(model.state_dict(), model_path)

        self.stdout.write(self.style.SUCCESS(f"=== HOÀN THÀNH: Đã lưu Trọng số Mô hình AI vào {model_path} ==="))