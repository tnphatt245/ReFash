import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np

# Mapping danh mục thuộc tính phục vụ Embedding Layers
BODY_SHAPE_MAP = {'hourglass': 1, 'pear': 2, 'rectangle': 3, 'inverted_triangle': 4, 'apple': 5}
SKIN_TONE_MAP = {'fair': 1, 'medium': 2, 'dark': 3}

# Cấu hình các công thức phối đồ chuẩn (Post-processing Rules)
OUTFIT_TEMPLATES = {
    'template_1': ['ao', 'quan', 'phu-kien'],            # Áo + Quần + Phụ kiện
    'template_2': ['ao', 'chan-vay', 'ao-khoac'],        # Áo + Chân váy + Áo khoác
    'template_3': ['dam', 'ao-khoac', 'phu-kien'],       # Đầm/Váy liền + Áo khoác + Phụ kiện
    'template_4': ['ao', 'quan', 'ao-khoac'],            # Áo + Quần + Áo khoác
}


class UserTower(nn.Module):
    """Tháp Mã Hóa Người Dùng (User Tower)"""
    def __init__(self, embed_dim=64):
        super(UserTower, self).__init__()
        # Embedding Layers cho thuộc tính cá nhân
        self.body_embed = nn.Embedding(num_embeddings=10, embedding_dim=8)
        self.skin_embed = nn.Embedding(num_embeddings=10, embedding_dim=4)
        
        # Dense Network kết hợp: Body(8d) + Skin(4d) + Budget(2d) + Visual_History(2048d) = 2062d
        self.fc1 = nn.Linear(8 + 4 + 2 + 2048, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, embed_dim)
        self.relu = nn.ReLU()
        self.dropout = nn.Dropout(p=0.2)

    def forward(self, body_idx, skin_idx, budget_tensor, visual_history_tensor):
        b_emb = self.body_embed(body_idx)
        s_emb = self.skin_embed(skin_idx)
        
        # Concatenate tất cả đặc trưng đầu vào
        x = torch.cat([b_emb, s_emb, budget_tensor, visual_history_tensor], dim=1)
        
        x = self.relu(self.fc1(x))
        x = self.dropout(x)
        x = self.relu(self.fc2(x))
        x = self.fc3(x)
        
        # Chuẩn hóa L2 Norm để tính Cosine Similarity bằng Tích vô hướng
        return F.normalize(x, p=2, dim=1)


class ItemTower(nn.Module):
    """Tháp Mã Hóa Sản Phẩm (Item Tower)"""
    def __init__(self, num_categories=50, num_styles=50, embed_dim=64):
        super(ItemTower, self).__init__()
        self.cat_embed = nn.Embedding(num_embeddings=num_categories, embedding_dim=8)
        self.style_embed = nn.Embedding(num_embeddings=num_styles, embedding_dim=8)
        
        # Dense Network kết hợp: Category(8d) + Style(8d) + Price(1d) + Visual_ResNet(2048d) = 2065d
        self.fc1 = nn.Linear(8 + 8 + 1 + 2048, 256)
        self.fc2 = nn.Linear(256, 128)
        self.fc3 = nn.Linear(128, embed_dim)
        self.relu = nn.ReLU()
        self.dropout = nn.Dropout(p=0.2)

    def forward(self, cat_idx, style_idx, price_tensor, visual_feature_tensor):
        c_emb = self.cat_embed(cat_idx)
        st_emb = self.style_embed(style_idx)
        
        x = torch.cat([c_emb, st_emb, price_tensor, visual_feature_tensor], dim=1)
        
        x = self.relu(self.fc1(x))
        x = self.dropout(x)
        x = self.relu(self.fc2(x))
        x = self.fc3(x)
        
        return F.normalize(x, p=2, dim=1)


class TwoTowerModel(nn.Module):
    """Mạng Nơ-ron Hai Tháp Hoàn Chỉnh"""
    def __init__(self, embed_dim=64):
        super(TwoTowerModel, self).__init__()
        self.user_tower = UserTower(embed_dim=embed_dim)
        self.item_tower = ItemTower(embed_dim=embed_dim)

    def forward(self, user_inputs, item_inputs):
        user_emb = self.user_tower(*user_inputs)
        item_emb = self.item_tower(*item_inputs)
        
        # Tích vô hướng (Dot Product) tính điểm tương hợp
        scores = torch.sum(user_emb * item_emb, dim=1)
        return scores


# =====================================================================
# XỬ LÝ HẬU KỲ (POST-PROCESSING): PHÂN NHÓM VÀ GHÉP SET TRANG PHỤC
# =====================================================================

def normalize_category_group(ten_dm: str) -> str:
    """
    Chuẩn hóa tên danh mục tiếng Việt từ CSDL (vd: 'Áo sơ mi', 'Quần Jeans', 'Đầm dự tiệc')
    về 6 nhóm chuẩn của OUTFIT_TEMPLATES.
    """
    if not ten_dm:
        return 'phu-kien'
    name = ten_dm.lower().strip()

    # Ưu tiên bắt nhóm áo khoác trước vì từ khóa cũng chứa chữ 'áo'
    if any(kw in name for kw in ['khoác', 'blazer', 'cardigan', 'hoodie', 'gile', 'vest']):
        return 'ao-khoac'
    if 'áo' in name:
        return 'ao'
    if 'quần' in name:
        return 'quan'
    if 'chân váy' in name:
        return 'chan-vay'
    if any(kw in name for kw in ['đầm', 'váy', 'jumpsuit']):
        return 'dam'
    return 'phu-kien'


def group_products_by_category(ai_recommended_items):
    """
    Gom nhóm danh sách sản phẩm đã chấm điểm vào 6 nhóm trang phục chuẩn.
    """
    categorized_items = {
        'ao': [],
        'quan': [],
        'chan-vay': [],
        'dam': [],
        'ao-khoac': [],
        'phu-kien': []
    }

    for item in ai_recommended_items:
        ten_dm = item.get('ten_danh_muc') or item.get('category') or item.get('ten_dm', '')
        group_key = normalize_category_group(ten_dm)
        categorized_items[group_key].append(item)

    return categorized_items


def generate_outfit_sets(raw_ai_results, num_outfits=4):
    """
    Ghép các sản phẩm điểm AI cao nhất thành các bộ trang phục hoàn chỉnh:
    - Bắt buộc đủ Thân trên + Thân dưới (Áo + Quần / Áo + Chân váy) hoặc Đầm + Áo khoác/Phụ kiện.
    - Tuyệt đối không ghép trùng loại (váy với váy, áo khoác với áo khoác) hay ghép Áo + Giày thiếu Quần.
    """
    categorized = group_products_by_category(raw_ai_results)
    categorized_backup = {k: list(v) for k, v in categorized.items()}
    outfits = []
    used_combinations = set()

    valid_recipes = [
        {'code': 'template_1', 'required': ['ao', 'quan'], 'optional': ['phu-kien', 'ao-khoac']},
        {'code': 'template_2', 'required': ['ao', 'chan-vay'], 'optional': ['ao-khoac', 'phu-kien']},
        {'code': 'template_3', 'required': ['dam'], 'optional': ['ao-khoac', 'phu-kien']},
        {'code': 'template_4', 'required': ['ao', 'quan'], 'optional': ['ao-khoac']},
    ]

    for round_idx in range(num_outfits * 2):
        if len(outfits) >= num_outfits:
            break

        created_in_round = False

        for recipe in valid_recipes:
            if len(outfits) >= num_outfits:
                break

            req = recipe['required']
            opt = recipe['optional']

            # Bắt buộc phải có đủ các món chính (ví dụ: cả Áo và Quần)
            if not all(len(categorized[g]) > 0 for g in req):
                continue

            # Nếu là Đầm (1 món chính), phải có thêm Áo khoác hoặc Phụ kiện đi kèm
            available_opt = [g for g in opt if len(categorized[g]) > 0]
            if len(req) == 1 and len(available_opt) == 0:
                continue

            # Lấy thử ứng viên để kiểm tra trùng tổ hợp
            candidate_items = [categorized[g][0] for g in req]
            if available_opt:
                candidate_items.append(categorized[available_opt[0]][0])

            combo_key = tuple(sorted(i.get('id') or i.get('ma_sp') for i in candidate_items))
            if combo_key in used_combinations:
                # Bỏ qua phần tử đầu của nhóm chính đầu tiên để thử món tiếp theo
                categorized[req[0]].pop(0)
                continue

            # Rút chính thức khỏi hàng đợi
            current_outfit = [categorized[g].pop(0) for g in req]
            if available_opt:
                current_outfit.append(categorized[available_opt[0]].pop(0))

            used_combinations.add(combo_key)
            total_price = sum(float(i.get('price') or i.get('gia_ban') or 0) for i in current_outfit)
            scores = [int(str(i.get('match_score', '95')).replace('%', '')) for i in current_outfit]
            avg_score = int(sum(scores) / len(scores)) if scores else 95

            outfits.append({
                'outfit_id': len(outfits) + 1,
                'outfit_name': f"SET OUTFIT #{len(outfits) + 1}",
                'template_used': recipe['code'],
                'match_score': f"{avg_score}%",
                'total_price': total_price,
                'items': current_outfit
            })
            created_in_round = True

        # Nếu hết sản phẩm mới ở 1 nhóm (vd kho ít Quần) mà chưa đủ 4 bộ, nạp lại danh sách dự phòng để phối tổ hợp khác
        if not created_in_round and len(outfits) < num_outfits:
            refilled = False
            for k, v in categorized_backup.items():
                if len(categorized[k]) == 0 and len(v) > 0:
                    categorized[k] = list(v)
                    refilled = True
            if not refilled:
                break

    return outfits