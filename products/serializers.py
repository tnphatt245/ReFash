from rest_framework import serializers
from .models import SanPham, DanhMuc, MauSac, PhongCach, KichCo, HinhAnhSP

# 1. Serializer Danh Mục
class DanhMucSerializer(serializers.ModelSerializer):
    class Meta:
        model = DanhMuc
        fields = ['ma_dm', 'ten_dm', 'mo_ta']


# 2. Serializer Hình Ảnh
class HinhAnhSPSerializer(serializers.ModelSerializer):
    class Meta:
        model = HinhAnhSP
        fields = ['ma_ha', 'duong_dan', 'la_anh_chinh']


# 3. Serializer Sản Phẩm (Dùng cho cả CRUD Admin và API Recommender)
class SanPhamSerializer(serializers.ModelSerializer):
    # Lấy thông tin chi tiết Danh Mục khi ĐỌC (Read)
    ten_danh_muc = serializers.CharField(source='danh_muc.ten_dm', read_only=True)
    
    # Map đúng related_name='images' trong models.py
    images = HinhAnhSPSerializer(many=True, read_only=True)

    class Meta:
        model = SanPham
        fields = [
            'ma_sp', 
            'ten_sp', 
            'gia_ban', 
            'so_luong_ton',   # <--- Đã bổ sung số lượng tồn
            'kieu_dang', 
            'mo_ta',          # <--- Bổ sung mô tả
            'trang_thai',     # <--- Bổ sung trạng thái (DangBan, An, HetHang)
            'danh_muc',       # Cho phép nhận ID danh mục khi GHI (Create/Update)
            'ten_danh_muc',   # Trả về tên danh mục cho Frontend hiển thị
            'images',         # Danh sách tất cả ảnh của sản phẩm
            'ngay_tao', 
            'ngay_cap_nhat'
        ]