from django.contrib import admin
from .models import (
    DanhMuc, PhongCach, MauSac, KichCo, SanPham, 
    HinhAnhSP, DacTrungAnh, QuyTacGoiY, QuyTacPhoiDo, 
    Outfit, TuongTac, GoiY, DanhGiaDeXuat
)

@admin.register(DanhMuc)
class DanhMucAdmin(admin.ModelAdmin):
    list_display = ('ma_dm', 'ten_dm', 'mo_ta')
    search_fields = ('ten_dm',)

@admin.register(PhongCach)
class PhongCachAdmin(admin.ModelAdmin):
    list_display = ('ma_pc', 'ten_phong_cach')
    search_fields = ('ten_phong_cach',)

@admin.register(MauSac)
class MauSacAdmin(admin.ModelAdmin):
    list_display = ('ma_mau', 'ten_mau', 'ma_hex')
    search_fields = ('ten_mau',)

@admin.register(KichCo)
class KichCoAdmin(admin.ModelAdmin):
    list_display = ('ma_kc', 'ten_kich_co')

class HinhAnhSPInline(admin.TabularInline):
    model = HinhAnhSP
    extra = 1

@admin.register(SanPham)
class SanPhamAdmin(admin.ModelAdmin):
    list_display = ('ma_sp', 'ten_sp', 'danh_muc', 'gia_ban', 'kieu_dang', 'trang_thai', 'ngay_tao')
    list_filter = ('trang_thai', 'danh_muc')
    search_fields = ('ten_sp', 'kieu_dang')
    inlines = [HinhAnhSPInline]

@admin.register(QuyTacGoiY)
class QuyTacGoiYAdmin(admin.ModelAdmin):
    # Đã sửa kieu_dang_phu_hop -> kieu_dang, mau_sac_phu_hop -> mau_sac
    list_display = ('ma_qt', 'voc_dang', 'tong_mau_da', 'kieu_dang', 'mau_sac', 'trong_so', 'trang_thai')
    list_filter = ('voc_dang', 'tong_mau_da', 'trang_thai')

@admin.register(QuyTacPhoiDo)
class QuyTacPhoiDoAdmin(admin.ModelAdmin):
    # Đã sửa ma_qtpd -> ma_qp
    list_display = ('ma_qp', 'mau_a', 'mau_b', 'danh_muc_a', 'danh_muc_b', 'muc_tuong_thich')

@admin.register(Outfit)
class OutfitAdmin(admin.ModelAdmin):
    list_display = ('ma_of', 'user', 'ten_outfit', 'diem_tuong_thich', 'ngay_tao')

@admin.register(TuongTac)
class TuongTacAdmin(admin.ModelAdmin):
    list_display = ('ma_tt', 'user', 'san_pham', 'loai_tt', 'thoi_gian')
    list_filter = ('loai_tt',)

@admin.register(GoiY)
class GoiYAdmin(admin.ModelAdmin):
    list_display = ('ma_gy', 'user', 'san_pham', 'diem_phu_hop', 'phuong_phap', 'thoi_gian')

@admin.register(DanhGiaDeXuat)
class DanhGiaDeXuatAdmin(admin.ModelAdmin):
    list_display = ('ma_dg', 'user', 'muc_phu_hop', 'thoi_gian')