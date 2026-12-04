from django.db import models
from django.contrib.auth.models import User


# ==============================================================================
# 1. BẢNG DANH MỤC SẢN PHẨM
# ==============================================================================
class DanhMuc(models.Model):
    ma_dm = models.AutoField(primary_key=True, db_column='MaDM')
    ten_dm = models.CharField(max_length=80, unique=True, db_column='TenDM', verbose_name="Tên danh mục")
    mo_ta = models.CharField(max_length=255, null=True, blank=True, db_column='MoTa', verbose_name="Mô tả")

    class Meta:
        db_table = 'danh_muc'
        verbose_name = "Danh mục"
        verbose_name_plural = "1. Danh mục sản phẩm"

    def __str__(self):
        return self.ten_dm


# ==============================================================================
# 2. BẢNG PHONG CÁCH
# ==============================================================================
class PhongCach(models.Model):
    ma_pc = models.AutoField(primary_key=True, db_column='MaPC')
    ten_phong_cach = models.CharField(max_length=50, unique=True, db_column='TenPhongCach', verbose_name="Tên phong cách")

    class Meta:
        db_table = 'phong_cach'
        verbose_name = "Phong cách"
        verbose_name_plural = "2. Danh sách phong cách"

    def __str__(self):
        return self.ten_phong_cach


# ==============================================================================
# 3. BẢNG MÀU SẮC
# ==============================================================================
class MauSac(models.Model):
    ma_mau = models.AutoField(primary_key=True, db_column='MaMau')
    ten_mau = models.CharField(max_length=40, unique=True, db_column='TenMau', verbose_name="Tên màu")
    ma_hex = models.CharField(max_length=7, null=True, blank=True, db_column='MaHex', verbose_name="Mã HEX")

    class Meta:
        db_table = 'mau_sac'
        verbose_name = "Màu sắc"
        verbose_name_plural = "3. Danh sách màu sắc"

    def __str__(self):
        return self.ten_mau


# ==============================================================================
# 4. BẢNG KÍCH CỠ
# ==============================================================================
class KichCo(models.Model):
    ma_kc = models.AutoField(primary_key=True, db_column='MaKC')
    ten_kich_co = models.CharField(max_length=20, unique=True, db_column='TenKichCo', verbose_name="Tên kích cỡ")

    class Meta:
        db_table = 'kich_co'
        verbose_name = "Kích cỡ"
        verbose_name_plural = "4. Danh sách kích cỡ"

    def __str__(self):
        return self.ten_kich_co


# ==============================================================================
# 5. BẢNG SẢN PHẨM & BẢNG TRUNG GIAN
# ==============================================================================
class SanPham(models.Model):
    TRANG_THAI_CHOICES = [
        ('DangBan', 'Đang bán'),
        ('An', 'Ẩn'),
        ('HetHang', 'Hết hàng'),
    ]

    ma_sp = models.AutoField(primary_key=True, db_column='MaSP')
    danh_muc = models.ForeignKey(DanhMuc, on_delete=models.RESTRICT, db_column='MaDM', related_name='san_pham', verbose_name="Danh mục")
    ma_tk_cap_nhat = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, db_column='MaTK_CapNhat', verbose_name="Tài khoản cập nhật")
    ten_sp = models.CharField(max_length=150, db_column='TenSP', verbose_name="Tên sản phẩm")
    gia_ban = models.DecimalField(max_digits=12, decimal_places=0, db_column='GiaBan', verbose_name="Giá bán")
    so_luong_ton = models.PositiveIntegerField(default=0, db_column='SoLuongTon', verbose_name="Số lượng tồn")
    kieu_dang = models.CharField(max_length=50, null=True, blank=True, db_column='KieuDang', verbose_name="Kiểu dáng")
    mo_ta = models.TextField(null=True, blank=True, db_column='MoTa', verbose_name="Mô tả")
    trang_thai = models.CharField(max_length=20, choices=TRANG_THAI_CHOICES, default='DangBan', db_column='TrangThai', verbose_name="Trạng thái")
    ngay_tao = models.DateTimeField(auto_now_add=True, db_column='NgayTao', verbose_name="Ngày tạo")
    ngay_cap_nhat = models.DateTimeField(auto_now=True, null=True, blank=True, db_column='NgayCapNhat', verbose_name="Ngày cập nhật")

    # Liên kết nhiều-nhiều qua Bảng Trung Gian
    phong_cach = models.ManyToManyField(PhongCach, through='SanPhamPhongCach', related_name='san_pham', blank=True)
    mau_sac = models.ManyToManyField(MauSac, through='SanPhamMauSac', related_name='san_pham', blank=True)
    kich_co = models.ManyToManyField(KichCo, through='SanPhamKichCo', related_name='san_pham', blank=True)

    class Meta:
        db_table = 'san_pham'
        verbose_name = "Sản phẩm"
        verbose_name_plural = "5. Quản lý sản phẩm"

    def __str__(self):
        return self.ten_sp


class SanPhamPhongCach(models.Model):
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP')
    phong_cach = models.ForeignKey(PhongCach, on_delete=models.CASCADE, db_column='MaPC')

    class Meta:
        db_table = 'sanpham_phongcach'


class SanPhamMauSac(models.Model):
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP')
    mau_sac = models.ForeignKey(MauSac, on_delete=models.CASCADE, db_column='MaMau')

    class Meta:
        db_table = 'sanpham_mausac'


class SanPhamKichCo(models.Model):
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP')
    kich_co = models.ForeignKey(KichCo, on_delete=models.CASCADE, db_column='MaKC')

    class Meta:
        db_table = 'sanpham_kichco'


# ==============================================================================
# 6. BẢNG HÌNH ẢNH SẢN PHẨM
# ==============================================================================
class HinhAnhSP(models.Model):
    ma_ha = models.AutoField(primary_key=True, db_column='MaHA')
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP', related_name='images')
    duong_dan = models.CharField(max_length=255, db_column='DuongDan', verbose_name="Đường dẫn ảnh")
    la_anh_chinh = models.BooleanField(default=False, db_column='LaAnhChinh', verbose_name="Ảnh chính")

    class Meta:
        db_table = 'hinh_anh_sp'
        verbose_name = "Hình ảnh sản phẩm"
        verbose_name_plural = "Hình ảnh sản phẩm"


# ==============================================================================
# 7. BẢNG ĐẶC TRƯNG ẢNH (AI / VISUAL EMBEDDINGS)
# ==============================================================================
class DacTrungAnh(models.Model):
    ma_dt = models.AutoField(primary_key=True, db_column='MaDT')
    hinh_anh = models.OneToOneField(HinhAnhSP, on_delete=models.CASCADE, db_column='MaHA', related_name='dac_trung')
    mau_sac = models.ForeignKey(MauSac, on_delete=models.SET_NULL, null=True, blank=True, db_column='MaMau')
    kieu_dang = models.CharField(max_length=50, null=True, blank=True, db_column='KieuDang')
    hoa_van = models.CharField(max_length=50, null=True, blank=True, db_column='HoaVan')
    vector_dac_trung = models.TextField(null=True, blank=True, db_column='VectorDacTrung')

    class Meta:
        db_table = 'dac_trung_anh'
        verbose_name = "Đặc trưng ảnh AI"
        verbose_name_plural = "Đặc trưng ảnh AI"


# ==============================================================================
# 8. BẢNG QUY TẮC GỢI Ý (RULE-BASED RECOMMENDATION)
# ==============================================================================
class QuyTacGoiY(models.Model):
    ma_qt = models.AutoField(primary_key=True, db_column='MaQT')
    voc_dang = models.CharField(max_length=30, db_column='VocDang', verbose_name="Vóc dáng")
    tong_mau_da = models.CharField(max_length=30, db_column='TongMauDa', verbose_name="Tông màu da")
    mau_sac = models.ForeignKey(MauSac, on_delete=models.SET_NULL, null=True, blank=True, db_column='MaMau', verbose_name="Màu phù hợp")
    kieu_dang = models.CharField(max_length=50, null=True, blank=True, db_column='KieuDang', verbose_name="Kiểu dáng phù hợp")
    trong_so = models.DecimalField(max_digits=3, decimal_places=2, default=1.00, db_column='TrongSo', verbose_name="Trọng số")
    trang_thai = models.CharField(max_length=20, default='HoatDong', db_column='TrangThai', verbose_name="Trạng thái")

    class Meta:
        db_table = 'quy_tac_goi_y'
        verbose_name = "Quy tắc gợi ý"
        verbose_name_plural = "6. Quy tắc gợi ý cá nhân hóa"


# ==============================================================================
# 9. BẢNG QUY TẮC PHỐI ĐỒ (OUTFIT COLOR MATCHING)
# ==============================================================================
class QuyTacPhoiDo(models.Model):
    ma_qp = models.AutoField(primary_key=True, db_column='MaQP')
    mau_a = models.ForeignKey(MauSac, on_delete=models.CASCADE, db_column='MaMauA', related_name='phoi_mau_a', verbose_name="Màu thứ nhất")
    mau_b = models.ForeignKey(MauSac, on_delete=models.CASCADE, db_column='MaMauB', related_name='phoi_mau_b', verbose_name="Màu thứ hai")
    danh_muc_a = models.ForeignKey(DanhMuc, on_delete=models.SET_NULL, null=True, blank=True, db_column='MaDM_A', related_name='phoi_dm_a')
    danh_muc_b = models.ForeignKey(DanhMuc, on_delete=models.SET_NULL, null=True, blank=True, db_column='MaDM_B', related_name='phoi_dm_b')
    muc_tuong_thich = models.DecimalField(max_digits=3, decimal_places=2, db_column='MucTuongThich', verbose_name="Mức độ hợp")

    class Meta:
        db_table = 'quy_tac_phoi_do'
        verbose_name = "Quy tắc phối đồ"
        verbose_name_plural = "7. Quy tắc phối màu outfit"


# ==============================================================================
# 10. BẢNG OUTFIT & BẢNG TRUNG GIAN
# ==============================================================================
class Outfit(models.Model):
    ma_of = models.AutoField(primary_key=True, db_column='MaOF')
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, db_column='MaND', related_name='outfits')
    ten_outfit = models.CharField(max_length=100, null=True, blank=True, db_column='TenOutfit', verbose_name="Tên outfit")
    diem_tuong_thich = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True, db_column='DiemTuongThich')
    ngay_tao = models.DateTimeField(auto_now_add=True, db_column='NgayTao')
    san_pham = models.ManyToManyField(SanPham, through='ChiTietOutfit', related_name='outfits', blank=True)

    class Meta:
        db_table = 'outfit'
        verbose_name = "Bộ outfit"
        verbose_name_plural = "8. Danh sách outfit"


class ChiTietOutfit(models.Model):
    outfit = models.ForeignKey(Outfit, on_delete=models.CASCADE, db_column='MaOF')
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP')

    class Meta:
        db_table = 'chi_tiet_outfit'


# ==============================================================================
# 11. BẢNG TƯƠNG TÁC (IMPLICIT FEEDBACK DATASET FOR AI)
# ==============================================================================
class TuongTac(models.Model):
    LOAI_TT_CHOICES = [
        ('Xem', 'Xem'),
        ('YeuThich', 'Yêu thích'),
        ('BoYeuThich', 'Bỏ yêu thích'),
        ('Luu', 'Lưu'),
        ('BoLuu', 'Bỏ lưu'),
    ]

    ma_tt = models.AutoField(primary_key=True, db_column='MaTT')
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='MaND', related_name='tuong_tac')
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP', related_name='tuong_tac')
    loai_tt = models.CharField(max_length=20, choices=LOAI_TT_CHOICES, db_column='LoaiTT')
    thoi_gian = models.DateTimeField(auto_now_add=True, db_column='ThoiGian')

    class Meta:
        db_table = 'tuong_tac'
        verbose_name = "Tương tác người dùng"
        verbose_name_plural = "9. Nhật ký tương tác"


# ==============================================================================
# 12. BẢNG GỢI Ý SẢN PHẨM
# ==============================================================================
class GoiY(models.Model):
    ma_gy = models.AutoField(primary_key=True, db_column='MaGY')
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='MaND', related_name='goi_y')
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, null=True, blank=True, db_column='MaSP', related_name='goi_y')
    diem_phu_hop = models.DecimalField(max_digits=5, decimal_places=4, db_column='DiemPhuHop')
    thu_tu = models.IntegerField(null=True, blank=True, db_column='ThuTu')
    phuong_phap = models.CharField(max_length=30, default='KhaoSat', db_column='PhuongPhap')
    thoi_gian = models.DateTimeField(auto_now_add=True, db_column='ThoiGian')

    class Meta:
        db_table = 'goi_y'
        verbose_name = "Gợi ý sản phẩm"
        verbose_name_plural = "10. Danh sách gợi ý"


# ==============================================================================
# 13. BẢNG ĐÁNH GIÁ ĐỀ XUẤT
# ==============================================================================
class DanhGiaDeXuat(models.Model):
    ma_dg = models.AutoField(primary_key=True, db_column='MaDG')
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='MaND', related_name='danh_gia_goi_y')
    goi_y = models.ForeignKey(GoiY, on_delete=models.CASCADE, null=True, blank=True, db_column='MaGY', related_name='danh_gia')
    outfit = models.ForeignKey(Outfit, on_delete=models.CASCADE, null=True, blank=True, db_column='MaOF', related_name='danh_gia')
    muc_phu_hop = models.PositiveSmallIntegerField(db_column='MucPhuHop')
    nhan_xet = models.CharField(max_length=255, null=True, blank=True, db_column='NhanXet')
    thoi_gian = models.DateTimeField(auto_now_add=True, db_column='ThoiGian')

    class Meta:
        db_table = 'danh_gia_de_xuat'
        verbose_name = "Đánh giá đề xuất"
        verbose_name_plural = "11. Đánh giá đề xuất"


# ==============================================================================
# 14. BẢNG GIỎ HÀNG (SHOPPING CART)
# ==============================================================================
class GioHang(models.Model):
    ma_gio_hang = models.AutoField(primary_key=True, db_column='MaGH')
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='MaND', related_name='gio_hang', verbose_name="Người dùng")
    san_pham = models.ForeignKey(SanPham, on_delete=models.CASCADE, db_column='MaSP', related_name='gio_hang', verbose_name="Sản phẩm")
    mau_sac = models.CharField(max_length=50, blank=True, null=True, default='Mặc định', db_column='MauSac', verbose_name="Màu sắc")
    kich_co = models.CharField(max_length=20, blank=True, null=True, default='Freesize', db_column='KichCo', verbose_name="Kích cỡ")
    so_luong = models.PositiveIntegerField(default=1, db_column='SoLuong', verbose_name="Số lượng")
    ngay_tao = models.DateTimeField(auto_now_add=True, db_column='NgayTao', verbose_name="Ngày tạo")

    class Meta:
        db_table = 'gio_hang'
        ordering = ['-ngay_tao']
        verbose_name = "Giỏ hàng"
        verbose_name_plural = "12. Quản lý giỏ hàng"

    def __str__(self):
        return f"Giỏ hàng - User {self.user.username}: {self.san_pham.ten_sp} (x{self.so_luong})"


# ==============================================================================
# 15. BẢNG ĐƠN HÀNG (ORDERS)
# ==============================================================================
class DonHang(models.Model):
    PHUONG_THUC_CHOICES = [
        ('COD', 'Thanh toán khi nhận hàng'),
        ('VietQR Chuyển Khoản', 'VietQR Chuyển Khoản'),
        ('VNPay/ATM Sandbox', 'VNPay/ATM Sandbox'),
    ]
    TRANG_THAI_CHOICES = [
        ('ChoXacNhan', 'Chờ xác nhận'),
        ('DaThanhToan', 'Đã thanh toán'),
        ('DangGiao', 'Đang giao hàng'),
        ('DaGiao', 'Đã giao hàng'),
        ('GiaoThatBai', 'Giao hàng thất bại'),
        ('HoanThanh', 'Hoàn thành'),
        ('DaHuy', 'Đã hủy'),
    ]

    ma_dh = models.AutoField(primary_key=True, db_column='MaDH')
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_column='MaND', related_name='don_hang', verbose_name="Người dùng")
    ho_ten = models.CharField(max_length=100, db_column='HoTen', verbose_name="Họ và tên")
    so_dien_thoai = models.CharField(max_length=20, db_column='SoDienThoai', verbose_name="Số điện thoại")
    dia_chi = models.TextField(db_column='DiaChi', verbose_name="Địa chỉ")
    tong_tien = models.DecimalField(max_digits=12, decimal_places=0, default=0, db_column='TongTien', verbose_name="Tổng tiền")
    phuong_thuc = models.CharField(max_length=50, choices=PHUONG_THUC_CHOICES, default='COD', db_column='PhuongThuc', verbose_name="Phương thức thanh toán")
    trang_thai = models.CharField(max_length=20, choices=TRANG_THAI_CHOICES, default='ChoXacNhan', db_column='TrangThai', verbose_name="Trạng thái")
    ma_giao_dich_vnpay = models.CharField(max_length=100, null=True, blank=True, db_column='MaGD_VNPay', verbose_name="Mã giao dịch VNPay")
    ngay_tao = models.DateTimeField(auto_now_add=True, db_column='NgayTao', verbose_name="Ngày tạo")

    class Meta:
        db_table = 'don_hang'
        ordering = ['-ngay_tao']
        verbose_name = "Đơn hàng"
        verbose_name_plural = "13. Quản lý đơn hàng"

    def __str__(self):
        return f"Đơn hàng #{self.ma_dh} - {self.user.username} ({self.tong_tien} ₫)"


# ==============================================================================
# 16. BẢNG CHI TIẾT ĐƠN HÀNG (ORDER DETAILS)
# ==============================================================================
class ChiTietDonHang(models.Model):
    ma_ct = models.AutoField(primary_key=True, db_column='MaCT')
    don_hang = models.ForeignKey(DonHang, on_delete=models.CASCADE, db_column='MaDH', related_name='chi_tiet', verbose_name="Đơn hàng")
    san_pham = models.ForeignKey(SanPham, on_delete=models.SET_NULL, null=True, db_column='MaSP', verbose_name="Sản phẩm")
    ten_sp = models.CharField(max_length=150, default='', db_column='TenSP', verbose_name="Tên sản phẩm")
    gia_ban = models.DecimalField(max_digits=12, decimal_places=0, default=0, db_column='GiaBan', verbose_name="Giá bán")
    so_luong = models.PositiveIntegerField(default=1, db_column='SoLuong', verbose_name="Số lượng")
    mau_sac = models.CharField(max_length=50, default='Mặc định', db_column='MauSac', verbose_name="Màu sắc")
    kich_co = models.CharField(max_length=20, default='Freesize', db_column='KichCo', verbose_name="Kích cỡ")

    class Meta:
        db_table = 'chi_tiet_don_hang'
        verbose_name = "Chi tiết đơn hàng"
        verbose_name_plural = "Chi tiết đơn hàng"

    def __str__(self):
        return f"Chi tiết #{self.ma_ct} - Đơn hàng #{self.don_hang.ma_dh}"