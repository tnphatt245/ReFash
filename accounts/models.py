from django.db import models
from django.contrib.auth.models import User

class UserProfile(models.Model):
    BODY_SHAPES = [
        ('hourglass', 'Đồng hồ cát'),
        ('pear', 'Quả lê'),
        ('rectangle', 'Chữ nhật'),
        ('inverted_triangle', 'Tam giác ngược'),
        ('apple', 'Quả táo'),
    ]

    SKIN_TONES = [
        ('fair', 'Da sáng'),
        ('medium', 'Da trung tính'),
        ('dark', 'Da ngăm/Tối'),
    ]

    # 1. Khóa chính ánh xạ đúng cột MaHS trong MySQL
    ma_hs = models.AutoField(
        primary_key=True, 
        db_column='MaHS'
    )

    # 2. Khóa ngoại 1-1 ánh xạ đúng cột MaND
    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='profile',
        db_column='MaND',
        verbose_name="Tài khoản"
    )

    # 3. THÔNG TIN CÁ NHÂN & GIAO HÀNG (Mới bổ sung)
    ho_ten = models.CharField(
        max_length=255, 
        null=True, 
        blank=True, 
        db_column='HoTen',
        verbose_name="Họ và tên"
    )

    so_dien_thoai = models.CharField(
        max_length=20, 
        null=True, 
        blank=True, 
        db_column='SoDienThoai',
        verbose_name="Số điện thoại"
    )

    dia_chi = models.TextField(
        null=True, 
        blank=True, 
        db_column='DiaChi',
        verbose_name="Địa chỉ giao hàng"
    )

    # 4. KHẢO SÁT VÓC DÁNG & PHONG CÁCH
    body_shape = models.CharField(
        max_length=50, 
        choices=BODY_SHAPES, 
        null=True, 
        blank=True,
        db_column='VocDang',
        verbose_name="Vóc dáng"
    )

    skin_tone = models.CharField(
        max_length=50, 
        choices=SKIN_TONES, 
        null=True, 
        blank=True,
        db_column='TongMauDa',
        verbose_name="Tông màu da"
    )

    chieu_cao = models.FloatField(
        default=160.0, 
        null=True, 
        blank=True, 
        db_column='ChieuCao',
        verbose_name="Chiều cao (cm)"
    )

    can_nang = models.FloatField(
        default=50.0, 
        null=True, 
        blank=True, 
        db_column='CanNang',
        verbose_name="Cân nặng (kg)"
    )

    phong_cach_yeu_thich = models.CharField(
        max_length=100, 
        default='Minimalist', 
        null=True, 
        blank=True, 
        db_column='PhongCachYeuThich',
        verbose_name="Phong cách yêu thích"
    )

    # 5. NGÂN SÁCH
    ngan_sach_min = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0.00, 
        null=True, 
        blank=True, 
        db_column='NganSachMin',
        verbose_name="Ngân sách tối thiểu"
    )

    ngan_sach_max = models.DecimalField(
        max_digits=12, 
        decimal_places=2, 
        default=0.00, 
        null=True, 
        blank=True, 
        db_column='NganSachMax',
        verbose_name="Ngân sách tối đa"
    )

    # 6. NGÀY CẬP NHẬT
    updated_at = models.DateTimeField(
        auto_now=True, 
        null=True, 
        blank=True, 
        db_column='NgayCapNhat',
        verbose_name="Ngày cập nhật"
    )

    class Meta:
        db_table = 'ho_so_khao_sat'
        verbose_name = "Hồ sơ cá nhân & Khảo sát"
        verbose_name_plural = "Danh sách hồ sơ cá nhân & Khảo sát"

    def __str__(self):
        return f"Hồ sơ của {self.user.username} ({self.ho_ten or 'Chưa cập nhật tên'})"