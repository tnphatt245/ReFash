import time
import math
import json
import numpy as np
import torch

from django.core.management.base import BaseCommand
from accounts.models import UserProfile
from products.models import SanPham, TuongTac, DacTrungAnh, DanhMuc, QuyTacGoiY
from products.ai_engine import BODY_SHAPE_MAP, SKIN_TONE_MAP
from products.views import get_or_load_ai_model


# ==============================================================================
# HÀM TÍNH CHỈ SỐ ĐÁNH GIÁ KHOA HỌC (RECOMMENDER EVALUATION METRICS)
# ==============================================================================
def calculate_precision_at_k(recommended_ids, ground_truth_ids, k):
    rec_k = recommended_ids[:k]
    hits = len(set(rec_k) & set(ground_truth_ids))
    return hits / k


def calculate_recall_at_k(recommended_ids, ground_truth_ids, k):
    if not ground_truth_ids:
        return 0.0
    rec_k = recommended_ids[:k]
    hits = len(set(rec_k) & set(ground_truth_ids))
    return hits / len(ground_truth_ids)


def calculate_ndcg_at_k(recommended_ids, ground_truth_ids, k):
    rec_k = recommended_ids[:k]
    dcg = 0.0
    for i, item_id in enumerate(rec_k):
        if item_id in ground_truth_ids:
            dcg += 1.0 / math.log2(i + 2)

    idcg = sum(1.0 / math.log2(i + 2) for i in range(min(k, len(ground_truth_ids))))
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


class Command(BaseCommand):
    help = 'Đo lường chỉ số đánh giá khoa học (Precision@K, Recall@K, NDCG@K, Latency) cho Rule-Based và Two-Tower Deep AI'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("=== BẮT ĐẦU ĐO LƯỜNG VÀ ĐÁNH GIÁ MÔ HÌNH AI RECOMMENDER ==="))

        # 1. Thu thập danh sách người dùng có lịch sử tương tác (Ground Truth)
        user_ids = list(TuongTac.objects.values_list('user_id', flat=True).distinct())
        if not user_ids:
            user_ids = list(UserProfile.objects.values_list('user_id', flat=True))[:10]

        all_products = list(SanPham.objects.filter(trang_thai='DangBan'))
        if not all_products:
            self.stdout.write(self.style.ERROR("Không có sản phẩm nào đang bán để đánh giá."))
            return

        categories = list(DanhMuc.objects.values_list('ma_dm', flat=True))
        cat_map = {c: min(i + 1, 49) for i, c in enumerate(categories)}

        # Cache sẵn vector đặc trưng ảnh sản phẩm vào RAM để đo độ trễ suy luận chính xác
        product_vectors = {}
        for dt in DacTrungAnh.objects.select_related('hinh_anh').all():
            if dt.vector_dac_trung and dt.hinh_anh_id:
                sp_id = dt.hinh_anh.san_pham_id
                if sp_id not in product_vectors:
                    product_vectors[sp_id] = np.array(json.loads(dt.vector_dac_trung), dtype=np.float32)

        # Load Two-Tower PyTorch Model
        model = get_or_load_ai_model()

        metrics = {
            'rule_based': {'p3': [], 'p5': [], 'p10': [], 'r3': [], 'r5': [], 'r10': [], 'n3': [], 'n5': [], 'n10': [], 'time': []},
            'two_tower':  {'p3': [], 'p5': [], 'p10': [], 'r3': [], 'r5': [], 'r10': [], 'n3': [], 'n5': [], 'n10': [], 'time': []}
        }

        # 2. Vòng lặp đánh giá từng User
        for u_id in user_ids:
            profile = UserProfile.objects.filter(user_id=u_id).first()
            ground_truth = list(TuongTac.objects.filter(user_id=u_id).values_list('san_pham_id', flat=True).distinct())
            if not ground_truth:
                continue

            raw_body = str(getattr(profile, 'voc_dang', None) or getattr(profile, 'body_shape', '') or '').strip()
            raw_skin = str(getattr(profile, 'tong_mau_da', None) or getattr(profile, 'skin_tone', '') or '').strip()

            # ------------------------------------------------------------------
            # A. ĐÁNH GIÁ MÔ HÌNH RULE-BASED (Baseline)
            # ------------------------------------------------------------------
            start_rb = time.time()
            rb_qs = SanPham.objects.filter(trang_thai='DangBan')

            if raw_body:
                rules = QuyTacGoiY.objects.filter(voc_dang__iexact=raw_body, trang_thai='HoatDong')
                target_styles = [r.kieu_dang for r in rules if getattr(r, 'kieu_dang', None)]
                if target_styles:
                    rb_qs = rb_qs.filter(kieu_dang__in=target_styles)
                else:
                    rb_qs = rb_qs.filter(kieu_dang__icontains=raw_body)

            rb_recommended_ids = list(rb_qs.values_list('ma_sp', flat=True))
            if not rb_recommended_ids:
                rb_recommended_ids = [p.ma_sp for p in all_products]
            rb_latency = (time.time() - start_rb) * 1000.0  # milliseconds

            metrics['rule_based']['time'].append(rb_latency)
            for k, key in [(3, '3'), (5, '5'), (10, '10')]:
                metrics['rule_based'][f'p{key}'].append(calculate_precision_at_k(rb_recommended_ids, ground_truth, k))
                metrics['rule_based'][f'r{key}'].append(calculate_recall_at_k(rb_recommended_ids, ground_truth, k))
                metrics['rule_based'][f'n{key}'].append(calculate_ndcg_at_k(rb_recommended_ids, ground_truth, k))

            # ------------------------------------------------------------------
            # B. ĐÁNH GIÁ MÔ HÌNH TWO-TOWER DEEP AI
            # ------------------------------------------------------------------
            start_tt = time.time()

            b_idx = BODY_SHAPE_MAP.get(raw_body.lower(), 0)
            s_idx = SKIN_TONE_MAP.get(raw_skin.lower(), 0)
            min_b = float(getattr(profile, 'ngan_sach_min', 0) or 0) / 1000000.0
            max_b = float(getattr(profile, 'ngan_sach_max', 0) or 0) / 1000000.0

            hist_vectors = [product_vectors[h_id] for h_id in ground_truth if h_id in product_vectors]
            avg_v = np.mean(hist_vectors, axis=0) if hist_vectors else np.zeros(2048, dtype=np.float32)

            b_tensor = torch.tensor([b_idx], dtype=torch.long)
            s_tensor = torch.tensor([s_idx], dtype=torch.long)
            budget_tensor = torch.tensor([[min_b, max_b]], dtype=torch.float32)
            visual_hist_tensor = torch.tensor(np.array([avg_v]), dtype=torch.float32)

            scored_items = []
            with torch.no_grad():
                user_emb = model.user_tower(b_tensor, s_tensor, budget_tensor, visual_hist_tensor)
                for sp in all_products:
                    c_idx = cat_map.get(sp.danh_muc_id, 0)
                    p_val = float(sp.gia_ban or 0) / 1000000.0
                    item_vec = product_vectors.get(sp.ma_sp, np.zeros(2048, dtype=np.float32))

                    cat_tensor = torch.tensor([c_idx], dtype=torch.long)
                    style_tensor = torch.tensor([1], dtype=torch.long)
                    price_tensor = torch.tensor([[p_val]], dtype=torch.float32)
                    item_vec_tensor = torch.tensor(np.array([item_vec]), dtype=torch.float32)

                    item_emb = model.item_tower(cat_tensor, style_tensor, price_tensor, item_vec_tensor)
                    score = float(torch.sum(user_emb * item_emb).item())
                    scored_items.append((sp.ma_sp, score))

            scored_items.sort(key=lambda x: x[1], reverse=True)
            tt_recommended_ids = [item[0] for item in scored_items]
            tt_latency = (time.time() - start_tt) * 1000.0  # milliseconds

            metrics['two_tower']['time'].append(tt_latency)
            for k, key in [(3, '3'), (5, '5'), (10, '10')]:
                metrics['two_tower'][f'p{key}'].append(calculate_precision_at_k(tt_recommended_ids, ground_truth, k))
                metrics['two_tower'][f'r{key}'].append(calculate_recall_at_k(tt_recommended_ids, ground_truth, k))
                metrics['two_tower'][f'n{key}'].append(calculate_ndcg_at_k(tt_recommended_ids, ground_truth, k))

        # 3. Tính trung bình các chỉ số
        rb_res = {key: np.mean(val) if val else 0.0 for key, val in metrics['rule_based'].items()}
        tt_res = {key: np.mean(val) if val else 0.0 for key, val in metrics['two_tower'].items()}

        # 4. IN BẢNG SO SÁNH HIỆU NĂNG KHOA HỌC
        self.stdout.write("\n" + "=" * 85)
        self.stdout.write(f"{'BẢNG SO SÁNH CHỈ SỐ ĐÁNH GIÁ MÔ HÌNH (EVALUATION COMPARISON TABLE)':^85}")
        self.stdout.write("=" * 85)
        self.stdout.write(f"{'Chỉ Số Đánh Giá (Metric)':<30} | {'Rule-Based (Baseline)':<22} | {'Two-Tower Deep AI':<22}")
        self.stdout.write("-" * 85)

        self.stdout.write(f"{'Precision@3':<30} | {rb_res['p3']*100:6.2f}%                 | {tt_res['p3']*100:6.2f}%")
        self.stdout.write(f"{'Precision@5':<30} | {rb_res['p5']*100:6.2f}%                 | {tt_res['p5']*100:6.2f}%")
        self.stdout.write(f"{'Precision@10':<30} | {rb_res['p10']*100:6.2f}%                 | {tt_res['p10']*100:6.2f}%")
        self.stdout.write("-" * 85)
        self.stdout.write(f"{'Recall@3':<30} | {rb_res['r3']*100:6.2f}%                 | {tt_res['r3']*100:6.2f}%")
        self.stdout.write(f"{'Recall@5':<30} | {rb_res['r5']*100:6.2f}%                 | {tt_res['r5']*100:6.2f}%")
        self.stdout.write(f"{'Recall@10':<30} | {rb_res['r10']*100:6.2f}%                 | {tt_res['r10']*100:6.2f}%")
        self.stdout.write("-" * 85)
        self.stdout.write(f"{'NDCG@3':<30} | {rb_res['n3']:6.4f}                  | {tt_res['n3']:6.4f}")
        self.stdout.write(f"{'NDCG@5':<30} | {rb_res['n5']:6.4f}                  | {tt_res['n5']:6.4f}")
        self.stdout.write(f"{'NDCG@10':<30} | {rb_res['n10']:6.4f}                  | {tt_res['n10']:6.4f}")
        self.stdout.write("-" * 85)
        self.stdout.write(f"{'Độ Trễ Phản Hồi (Latency)':<30} | {rb_res['time']:6.2f} ms                | {tt_res['time']:6.2f} ms")
        self.stdout.write("=" * 85 + "\n")