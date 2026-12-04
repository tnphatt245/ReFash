import random
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from products.models import SanPham, TuongTac


def get_attr_text(obj, field_names, default=""):
    for name in field_names:
        val = getattr(obj, name, None)
        if val is not None and str(val).strip():
            return str(val).strip().lower()
    return default


def get_price(sp):
    for name in ("gia_ban", "gia", "price"):
        val = getattr(sp, name, None)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                pass
    return 300000.0


class Command(BaseCommand):
    help = "Tạo dữ liệu tương tác mô phỏng theo quy luật hành vi (75% khớp gu, 25% khám phá)"

    def add_arguments(self, parser):
        parser.add_argument("--total", type=int, default=800, help="Tổng số lượt tương tác cần tạo")
        parser.add_argument("--keep-old", action="store_true", help="Giữ lại dữ liệu TuongTac cũ")

    def handle(self, *args, **options):
        total = options["total"]
        users = list(User.objects.all())
        products = list(SanPham.objects.filter(trang_thai="DangBan"))

        if not users or not products:
            self.stdout.write(self.style.ERROR("Thiếu User hoặc SanPham đang bán trong CSDL."))
            return

        if not options["keep_old"]:
            deleted, _ = TuongTac.objects.all().delete()
            self.stdout.write(f"Đã xóa {deleted} bản ghi tương tác ngẫu nhiên cũ.")

        # Gom nhóm đặc trưng thực tế từ danh sách sản phẩm hiện có
        all_bodies = list({get_attr_text(p, ["dang_nguoi", "kieu_dang", "form_dang"]) for p in products if get_attr_text(p, ["dang_nguoi", "kieu_dang", "form_dang"])}) or ["can doi"]
        all_styles = list({get_attr_text(p, ["phong_cach", "danh_muc", "loai_sp"]) for p in products if get_attr_text(p, ["phong_cach", "danh_muc", "loai_sp"])}) or ["casual"]
        all_colors = list({get_attr_text(p, ["mau_sac", "color"]) for p in products if get_attr_text(p, ["mau_sac", "color"])}) or ["den"]
        prices = [get_price(p) for p in products]
        median_price = sorted(prices)[len(prices) // 2]

        # Gán hồ sơ gu thẩm mỹ ổn định cho từng user theo user.id
        rng = random.Random(42)
        user_prefs = {}
        for u in users:
            user_prefs[u.id] = {
                "body": rng.choice(all_bodies),
                "style": rng.choice(all_styles),
                "color": rng.choice(all_colors),
                "prefer_low_price": (u.id % 2 == 0),
            }

        interactions = []
        per_user = max(15, total // len(users))

        for u in users:
            pref = user_prefs[u.id]
            scored_products = []
            for p in products:
                score = 0.0
                if get_attr_text(p, ["dang_nguoi", "kieu_dang", "form_dang"]) == pref["body"]:
                    score += 0.35
                if get_attr_text(p, ["phong_cach", "danh_muc", "loai_sp"]) == pref["style"]:
                    score += 0.30
                if get_attr_text(p, ["mau_sac", "color"]) == pref["color"]:
                    score += 0.20
                price_ok = (get_price(p) <= median_price) if pref["prefer_low_price"] else (get_price(p) > median_price)
                if price_ok:
                    score += 0.15
                scored_products.append((p, score))

            matched = [p for p, s in scored_products if s >= 0.35] or products
            explore = [p for p, s in scored_products if s < 0.35] or products

            for _ in range(per_user):
                if rng.random() < 0.75:
                    sp = rng.choice(matched)
                    loai_tt = rng.choices(["Xem", "YeuThich", "Luu"], weights=[0.45, 0.35, 0.20])[0]
                else:
                    sp = rng.choice(explore)
                    loai_tt = rng.choices(["Xem", "YeuThich", "Luu"], weights=[0.75, 0.15, 0.10])[0]

                interactions.append(TuongTac(user=u, san_pham=sp, loai_tt=loai_tt))

        TuongTac.objects.bulk_create(interactions)
        self.stdout.write(self.style.SUCCESS(f"Đã tạo {len(interactions)} lượt tương tác có quy luật cho {len(users)} người dùng."))