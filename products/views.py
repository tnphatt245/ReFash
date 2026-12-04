import random
import openpyxl
import traceback
import hashlib
import hmac
import urllib.parse
from datetime import datetime
import json
import numpy as np
import os
import torch
import traceback


from django.conf import settings
from django.db import transaction
from django.core.files.storage import FileSystemStorage
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework import status
from django.contrib.auth.models import User
from accounts.models import UserProfile
from django.db.models import Q, Count, Sum
from django.db.models.functions import TruncMonth
from django.http import JsonResponse

from .models import *
from .serializers import SanPhamSerializer
from products.ai_engine import TwoTowerModel, BODY_SHAPE_MAP, SKIN_TONE_MAP, generate_outfit_sets

# ==============================================================================
# CẤU HÌNH VNPAY SANDBOX (Thay bằng thông số thực tế từ Merchant Admin)
# ==============================================================================
VNPAY_TMN_CODE = "TMN_CODE_CUA_BAN"
VNPAY_HASH_SECRET = "HASH_SECRET_CUA_BAN"
VNPAY_URL = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
VNPAY_RETURN_URL = "http://127.0.0.1:8000/api/products/vnpay/return/"


# ==============================================================================
# HÀM BỔ TRỢ: XỬ LÝ DANH MỤC, UPLOAD ẢNH & VNPAY URL
# ==============================================================================

_RULE_WEIGHTS_CACHE = {"mtime": None, "weights": None}


def get_learned_rule_weights():
    default_w = {
        "w_ai": 0.40,
        "w_body": 0.25,
        "w_style": 0.15,
        "w_color": 0.12,
        "w_price": 0.08,
    }
    weights_file = os.path.join(settings.BASE_DIR, "saved_models", "rule_weights.json")

    if os.path.exists(weights_file):
        try:
            mtime = os.path.getmtime(weights_file)
            if _RULE_WEIGHTS_CACHE["mtime"] == mtime and _RULE_WEIGHTS_CACHE["weights"] is not None:
                return _RULE_WEIGHTS_CACHE["weights"]

            with open(weights_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            # Hỗ trợ đọc cả dạng {"weights": {...}} lẫn dạng phẳng {...}
            raw_w = data.get("weights", data) if isinstance(data, dict) else {}
            merged_w = {k: float(raw_w.get(k, default_w[k])) for k in default_w}

            _RULE_WEIGHTS_CACHE["mtime"] = mtime
            _RULE_WEIGHTS_CACHE["weights"] = merged_w
            print("[REFASH AI] Đã nạp trọng số Hybrid:", merged_w)
            return merged_w
        except Exception as e:
            print("[REFASH AI] Lỗi đọc rule_weights.json, dùng mặc định:", e)

    return default_w

def get_user_body_shape(profile):
    if not profile:
        return ''
    return str(getattr(profile, 'voc_dang', None) or getattr(profile, 'body_shape', '') or '').strip()

def get_user_skin_tone(profile):
    if not profile:
        return ''
    return str(getattr(profile, 'tong_mau_da', None) or getattr(profile, 'skin_tone', '') or '').strip()

def get_or_create_danh_muc(dm_input):
    """
    Tìm DanhMuc dựa trên ID (số) hoặc Tên (chuỗi).
    Nếu không tìm thấy, lấy danh mục đầu tiên hoặc tự tạo danh mục mặc định.
    """
    if not dm_input:
        return DanhMuc.objects.first() or DanhMuc.objects.create(ten_dm="Mặc định")

    if str(dm_input).isdigit():
        dm = DanhMuc.objects.filter(ma_dm=int(dm_input)).first()
        if dm:
            return dm

    dm_str = str(dm_input).strip()
    dm = DanhMuc.objects.filter(ten_dm__iexact=dm_str).first()
    if dm:
        return dm

    return DanhMuc.objects.create(ten_dm=dm_str)


def save_uploaded_image(request, sp):
    """
    Hỗ trợ lưu NHIỀU ẢNH gửi từ máy tính hoặc URL ảnh.
    Tự động cập nhật ảnh mới làm ảnh chính khi thêm/sửa sản phẩm.
    """
    fs = FileSystemStorage()

    uploaded_files = (
        request.FILES.getlist('images') or 
        request.FILES.getlist('image_files') or 
        request.FILES.getlist('image_file')
    )

    image_url = (
        request.data.get('image_url') or 
        request.data.get('hinh_anh') or 
        request.data.get('image')
    )

    if uploaded_files or image_url:
        HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).update(la_anh_chinh=False)

    has_main_image = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).exists()

    if uploaded_files:
        for idx, img_file in enumerate(uploaded_files):
            filename = fs.save(f"products/{img_file.name}", img_file)
            file_url = request.build_absolute_uri(fs.url(filename))
            
            is_main = (not has_main_image) and (idx == 0)
            if is_main:
                has_main_image = True

            HinhAnhSP.objects.create(san_pham=sp, duong_dan=file_url, la_anh_chinh=is_main)

    if image_url:
        is_main = not has_main_image
        HinhAnhSP.objects.create(san_pham=sp, duong_dan=str(image_url), la_anh_chinh=is_main)


def format_product_list(products):
    """
    Format danh sách sản phẩm chuẩn trả về cho Frontend.
    """
    data = []
    for sp in products:
        main_image = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
        img_url = main_image.duong_dan if (main_image and hasattr(main_image, 'duong_dan')) else 'https://via.placeholder.com/300'
        
        data.append({
            'id': sp.ma_sp,
            'name': sp.ten_sp,
            'price': float(sp.gia_ban or 0),
            'so_luong_ton': getattr(sp, 'so_luong_ton', 0),
            'category': sp.danh_muc.ten_dm if (sp.danh_muc and hasattr(sp.danh_muc, 'ten_dm')) else 'Mặc định',
            'style': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do',
            'image': img_url,
            'match_score': '95%'
        })
    return data


def generate_vnpay_url(don_hang, request):
    """
    Tạo URL thanh toán an toàn chuyển sang cổng VNPay
    """
    vnp_params = {
        'vnp_Version': '2.1.0',
        'vnp_Command': 'pay',
        'vnp_TmnCode': VNPAY_TMN_CODE,
        'vnp_Amount': int(don_hang.tong_tien * 100),
        'vnp_CurrCode': 'VND',
        'vnp_TxnRef': str(don_hang.ma_dh),
        'vnp_OrderInfo': f"Thanh toan don hang #{don_hang.ma_dh} tai REFASH Studio",
        'vnp_OrderType': 'billpayment',
        'vnp_Locale': 'vn',
        'vnp_ReturnUrl': VNPAY_RETURN_URL,
        'vnp_IpAddr': request.META.get('REMOTE_ADDR', '127.0.0.1'),
        'vnp_CreateDate': datetime.now().strftime('%Y%m%d%H%M%S'),
    }

    sorted_params = sorted(vnp_params.items())
    query_string = urllib.parse.urlencode(sorted_params)
    
    hasher = hmac.new(VNPAY_HASH_SECRET.encode('utf-8'), query_string.encode('utf-8'), hashlib.sha512)
    vnp_secure_hash = hasher.hexdigest()

    return f"{VNPAY_URL}?{query_string}&vnp_SecureHash={vnp_secure_hash}"


# ==============================================================================
# 1. API GỢI Ý SẢN PHẨM TRANG CHỦ
# ==============================================================================

@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def recommend_products_api(request, user_id):
    try:
        all_active_products = SanPham.objects.filter(trang_thai='DangBan')
        
        profile = UserProfile.objects.filter(user_id=user_id).first() if user_id > 0 else None
        
        if not profile:
            return Response({
                'status': 'success',
                'message': 'Chưa có khảo sát, hiển thị sản phẩm mặc định.',
                'user_profile': {'body_shape': 'Chưa khảo sát', 'skin_tone': 'Chưa khảo sát'},
                'recommendations': format_product_list(all_active_products[:12])
            }, status=status.HTTP_200_OK)

        queryset = all_active_products
        
        min_b = float(profile.ngan_sach_min) if getattr(profile, 'ngan_sach_min', None) else 0
        max_b = float(profile.ngan_sach_max) if getattr(profile, 'ngan_sach_max', None) else 0
        if max_b > 0:
            budget_qs = queryset.filter(gia_ban__gte=min_b, gia_ban__lte=max_b)
            if budget_qs.exists():
                queryset = budget_qs

        body_shape_val = get_user_body_shape(profile)
        skin_tone_val = get_user_skin_tone(profile)

        rules = QuyTacGoiY.objects.filter(
            voc_dang__iexact=body_shape_val,
            trang_thai='HoatDong'
        )
        target_styles = [r.kieu_dang for r in rules if getattr(r, 'kieu_dang', None)]

        if target_styles:
            style_qs = queryset.filter(kieu_dang__in=target_styles)
            if style_qs.exists():
                queryset = style_qs

        if not queryset.exists():
            queryset = all_active_products

        return Response({
            'status': 'success',
            'user_profile': {
                'body_shape': body_shape_val or 'Chưa khảo sát',
                'skin_tone': skin_tone_val or 'Chưa khảo sát',
                'min_budget': min_b,
                'max_budget': max_b,
            },
            'recommendations': format_product_list(queryset[:12])
        }, status=status.HTTP_200_OK)

    except Exception:
        fallback_products = SanPham.objects.filter(trang_thai='DangBan')[:12]
        return Response({
            'status': 'success',
            'user_profile': {'body_shape': 'Chưa khảo sát', 'skin_tone': 'Chưa khảo sát'},
            'recommendations': format_product_list(fallback_products)
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 2. API CHI TIẾT SẢN PHẨM
# ==============================================================================
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def product_detail_api(request, product_id):
    try:
        try:
            sp = SanPham.objects.get(ma_sp=product_id)
        except SanPham.DoesNotExist:
            return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)

        user_id = request.GET.get('user_id')
        is_favorited = False
        is_saved = False

        if user_id and str(user_id) != '0':
            try:
                user = User.objects.get(id=user_id)
                try:
                    TuongTac.objects.create(user=user, san_pham=sp, loai_tt='Xem')
                except Exception:
                    pass

                try:
                    is_favorited = TuongTac.objects.filter(user=user, san_pham=sp, loai_tt='YeuThich').exists()
                    is_saved = TuongTac.objects.filter(user=user, san_pham=sp, loai_tt='Luu').exists()
                except Exception:
                    pass
            except Exception:
                pass

        images = []
        try:
            img_qs = HinhAnhSP.objects.filter(san_pham=sp)
            for img in img_qs:
                images.append({
                    'duong_dan': getattr(img, 'duong_dan', 'https://via.placeholder.com/600x750'),
                    'la_anh_chinh': getattr(img, 'la_anh_chinh', False)
                })
        except Exception:
            pass

        if not images:
            images = [{'duong_dan': 'https://via.placeholder.com/600x750?text=No+Image', 'la_anh_chinh': True}]

        colors = list(sp.mau_sac.values_list('ten_mau', flat=True)) if hasattr(sp, 'mau_sac') else []
        sizes = list(sp.kich_co.values_list('ten_kich_co', flat=True)) if hasattr(sp, 'kich_co') else []
        category_name = sp.danh_muc.ten_dm if (sp.danh_muc and hasattr(sp.danh_muc, 'ten_dm')) else 'Mặc định'

        related_data = []
        try:
            related_products_qs = SanPham.objects.filter(trang_thai='DangBan').exclude(ma_sp=sp.ma_sp)
            if sp.danh_muc:
                related_products_qs = related_products_qs.filter(danh_muc=sp.danh_muc)
            
            for rel_sp in related_products_qs[:4]:
                main_img = HinhAnhSP.objects.filter(san_pham=rel_sp).first()
                img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/300'
                related_data.append({
                    'id': rel_sp.ma_sp,
                    'name': rel_sp.ten_sp,
                    'price': float(rel_sp.gia_ban or 0),
                    'image': img_url
                })
        except Exception:
            pass

        return Response({
            'status': 'success',
            'data': {
                'id': sp.ma_sp,
                'name': sp.ten_sp,
                'price': float(sp.gia_ban or 0),
                'so_luong_ton': getattr(sp, 'so_luong_ton', 0),
                'category': category_name,
                'style': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do',
                'description': getattr(sp, 'mo_ta', '') or 'Đang cập nhật mô tả...',
                'images': images,
                'colors': colors,
                'sizes': sizes,
                'is_favorited': is_favorited,
                'is_saved': is_saved,
                'related_products': related_data
            }
        }, status=status.HTTP_200_OK)

    except Exception as e:
        traceback.print_exc()
        return Response({'status': 'error', 'message': f'Lỗi Server: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ==============================================================================
# 3. API TOGGLE YÊU THÍCH / LƯU SẢN PHẨM
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def toggle_interaction_api(request):
    user_id = request.data.get('user_id') or request.data.get('user')
    product_id = request.data.get('product_id') or request.data.get('id')
    action_type = request.data.get('type') or request.data.get('action')

    if action_type:
        act_str = str(action_type).lower()
        if act_str in ['luu', 'save']:
            action_type = 'Luu'
        elif act_str in ['yeuthich', 'favorite', 'like']:
            action_type = 'YeuThich'

    if not user_id or str(user_id) == '0' or str(user_id).lower() in ['null', 'undefined']:
        return Response({'status': 'error', 'message': 'Vui lòng đăng nhập để thực hiện!'}, status=status.HTTP_401_UNAUTHORIZED)

    if not product_id or action_type not in ['YeuThich', 'Luu']:
        return Response({'status': 'error', 'message': 'Dữ liệu không hợp lệ!'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        user = User.objects.get(id=user_id)
        sp = SanPham.objects.get(ma_sp=product_id)
        
        interaction = TuongTac.objects.filter(user=user, san_pham=sp, loai_tt=action_type).first()
        if interaction:
            interaction.delete()
            active = False
            message = 'Đã hủy thành công!'
        else:
            TuongTac.objects.create(user=user, san_pham=sp, loai_tt=action_type)
            active = True
            message = 'Đã lưu tương tác thành công!'

        return Response({'status': 'success', 'message': message, 'active': active}, status=status.HTTP_200_OK)

    except User.DoesNotExist:
        return Response({'status': 'error', 'message': 'Người dùng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except SanPham.DoesNotExist:
        return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)


# ==============================================================================
# 4. API GỢI Ý BỘ PHỐI ĐỒ (OUTFITS)
# ==============================================================================
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def recommend_outfits_api(request, user_id):
    try:
        profile = UserProfile.objects.filter(user_id=user_id).first() if user_id > 0 else None
        queryset = SanPham.objects.filter(trang_thai='DangBan')
        
        if profile and getattr(profile, 'ngan_sach_max', 0) and profile.ngan_sach_max > 0:
            try:
                queryset_budget = queryset.filter(gia_ban__lte=profile.ngan_sach_max)
                if queryset_budget.exists():
                    queryset = queryset_budget
            except Exception:
                pass

        all_products = list(queryset)
        if len(all_products) < 2:
            all_products = list(SanPham.objects.filter(trang_thai='DangBan'))

        if len(all_products) < 2:
            return Response({
                'status': 'success',
                'user_profile': {
                    'body_shape': getattr(profile, 'body_shape', 'Chưa khảo sát') if profile else 'Chưa khảo sát',
                    'skin_tone': getattr(profile, 'skin_tone', 'Chưa khảo sát') if profile else 'Chưa khảo sát',
                },
                'outfits': []
            }, status=status.HTTP_200_OK)

        tops, bottoms = [], []
        for p in all_products:
            try:
                cat_name = str(p.danh_muc.ten_dm).lower() if (p.danh_muc and hasattr(p.danh_muc, 'ten_dm')) else ''
            except Exception:
                cat_name = ''
            
            p_name = str(getattr(p, 'ten_sp', '')).lower()
            
            if 'áo' in cat_name or 'áo' in p_name or 'top' in cat_name:
                tops.append(p)
            elif any(k in cat_name or k in p_name for k in ['quần', 'váy', 'chân váy', 'skirt', 'pants', 'bottom', 'jean', 'short']):
                bottoms.append(p)

        if not tops or not bottoms:
            mid = max(1, len(all_products) // 2)
            tops = all_products[:mid]
            bottoms = all_products[mid:] if len(all_products) > mid else all_products

        phoi_do_rules = []
        try:
            phoi_do_rules = list(QuyTacPhoiDo.objects.all())
        except Exception:
            phoi_do_rules = []

        outfits = []
        outfit_id = 1
        used_pairs = set()

        def build_item_dict(p):
            img_url = 'https://via.placeholder.com/300'
            try:
                main_img = HinhAnhSP.objects.filter(san_pham=p, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=p).first()
                if main_img and hasattr(main_img, 'duong_dan') and main_img.duong_dan:
                    img_url = str(main_img.duong_dan)
            except Exception:
                pass

            price_val = float(getattr(p, 'gia_ban', 0) or 0)
            cat_str = str(p.danh_muc.ten_dm) if (p.danh_muc and hasattr(p.danh_muc, 'ten_dm')) else 'Thời trang'

            return {
                'id': getattr(p, 'ma_sp', 0),
                'name': getattr(p, 'ten_sp', 'Sản phẩm'),
                'price': price_val,
                'so_luong_ton': getattr(p, 'so_luong_ton', 0),
                'category': cat_str,
                'style': getattr(p, 'kieu_dang', 'Tự do') or 'Tự do',
                'image': img_url
            }

        for top in tops:
            if len(outfits) >= 6:
                break
            
            top_colors = []
            try:
                if hasattr(top, 'mau_sac') and hasattr(top.mau_sac, 'values_list'):
                    top_colors = list(top.mau_sac.values_list('ma_mau', flat=True))
            except Exception:
                top_colors = []

            for bottom in bottoms:
                top_id = getattr(top, 'ma_sp', 0)
                bottom_id = getattr(bottom, 'ma_sp', 0)

                if top_id == bottom_id:
                    continue
                
                pair_key = (top_id, bottom_id)
                if pair_key in used_pairs:
                    continue

                bottom_colors = []
                try:
                    if hasattr(bottom, 'mau_sac') and hasattr(bottom.mau_sac, 'values_list'):
                        bottom_colors = list(bottom.mau_sac.values_list('ma_mau', flat=True))
                except Exception:
                    bottom_colors = []

                match_score = 92
                if top_colors and bottom_colors and phoi_do_rules:
                    for rule in phoi_do_rules:
                        m_a = getattr(rule, 'mau_a_id', None) or getattr(rule, 'mau_1_id', None)
                        m_b = getattr(rule, 'mau_b_id', None) or getattr(rule, 'mau_2_id', None)
                        if m_a and m_b and ((m_a in top_colors and m_b in bottom_colors) or (m_b in top_colors and m_a in bottom_colors)):
                            try:
                                raw_score = float(getattr(rule, 'muc_tuong_thich', 0.95))
                                match_score = int(raw_score * 100) if raw_score <= 1.0 else int(raw_score)
                            except Exception:
                                match_score = 95
                            break

                used_pairs.add(pair_key)
                
                top_price = float(getattr(top, 'gia_ban', 0) or 0)
                bottom_price = float(getattr(bottom, 'gia_ban', 0) or 0)
                
                top_name = getattr(top, 'ten_sp', 'Áo')
                bottom_name = getattr(bottom, 'ten_sp', 'Quần/Váy')

                outfits.append({
                    'outfit_id': outfit_id,
                    'outfit_name': f"Set {top_name} + {bottom_name}",
                    'style_tag': getattr(top, 'kieu_dang', 'REFASH') or 'REFASH',
                    'match_score': f"{match_score}%",
                    'total_price': top_price + bottom_price,
                    'items': [build_item_dict(top), build_item_dict(bottom)]
                })
                outfit_id += 1
                break

        return Response({
            'status': 'success',
            'user_profile': {
                'body_shape': getattr(profile, 'body_shape', 'Chưa khảo sát') if profile else 'Chưa khảo sát',
                'skin_tone': getattr(profile, 'skin_tone', 'Chưa khảo sát') if profile else 'Chưa khảo sát',
            },
            'outfits': outfits
        }, status=status.HTTP_200_OK)

    except Exception as e:
        traceback.print_exc()
        return Response({
            'status': 'success',
            'user_profile': {'body_shape': 'Chưa khảo sát', 'skin_tone': 'Chưa khảo sát'},
            'outfits': []
        }, status=status.HTTP_200_OK)


# ==============================================================================
# 5. API ADMIN: ĐỌC DANH SÁCH SẢN PHẨM
# ==============================================================================
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def admin_get_products_api(request):
    try:
        products = SanPham.objects.all().order_by('-ngay_tao')
        serializer = SanPhamSerializer(products, many=True)
        return Response({'status': 'success', 'data': serializer.data}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ==============================================================================
# 6. API ADMIN: THÊM SẢN PHẨM MỚI
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def admin_create_product_api(request):
    try:
        data = request.data
        dm_input = data.get('ma_dm') or data.get('danh_muc')
        danh_muc_obj = get_or_create_danh_muc(dm_input)

        sp = SanPham.objects.create(
            ten_sp=data.get('ten_sp', 'Sản phẩm mới'),
            gia_ban=data.get('gia_ban', 0),
            so_luong_ton=data.get('so_luong_ton', 0),
            danh_muc=danh_muc_obj,
            kieu_dang=data.get('kieu_dang', ''),
            mo_ta=data.get('mo_ta', ''),
            trang_thai=data.get('trang_thai', 'DangBan')
        )
        
        save_uploaded_image(request, sp)

        return Response({
            'status': 'success', 
            'message': 'Thêm sản phẩm thành công!', 
            'product_id': sp.ma_sp
        }, status=status.HTTP_201_CREATED)
    except Exception as e:
        traceback.print_exc()
        return Response({'status': 'error', 'message': f'Lỗi tạo sản phẩm: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)


# ==============================================================================
# 7. API ADMIN: SỬA / CẬP NHẬT SẢN PHẨM
# ==============================================================================
@csrf_exempt
@api_view(['PUT', 'POST'])
@permission_classes([AllowAny])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def admin_update_product_api(request, product_id):
    try:
        sp = SanPham.objects.get(ma_sp=product_id)
        data = request.data

        if 'ten_sp' in data: sp.ten_sp = data.get('ten_sp')
        if 'gia_ban' in data: sp.gia_ban = data.get('gia_ban')
        if 'so_luong_ton' in data: sp.so_luong_ton = data.get('so_luong_ton')
        if 'kieu_dang' in data: sp.kieu_dang = data.get('kieu_dang', '')
        if 'mo_ta' in data: sp.mo_ta = data.get('mo_ta', '')
        if 'trang_thai' in data: sp.trang_thai = data.get('trang_thai', 'DangBan')

        dm_input = data.get('ma_dm') or data.get('danh_muc')
        if dm_input:
            sp.danh_muc = get_or_create_danh_muc(dm_input)

        sp.save()
        save_uploaded_image(request, sp)

        return Response({'status': 'success', 'message': 'Cập nhật sản phẩm thành công!'}, status=status.HTTP_200_OK)

    except SanPham.DoesNotExist:
        return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'status': 'error', 'message': f'Lỗi cập nhật: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)


# ==============================================================================
# 8. API ADMIN: XÓA SẢN PHẨM
# ==============================================================================
@csrf_exempt
@api_view(['DELETE'])
@permission_classes([AllowAny])
def admin_delete_product_api(request, product_id):
    try:
        sp = SanPham.objects.get(ma_sp=product_id)
        sp.delete()
        return Response({'status': 'success', 'message': 'Đã xóa sản phẩm thành công!'}, status=status.HTTP_200_OK)
    except SanPham.DoesNotExist:
        return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    
# ==============================================================================
# API ADMIN: XÓA SẢN PHẨM HÀNG LOẠT HOẶC XÓA TOÀN BỘ
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def bulk_delete_products_api(request):
    try:
        delete_all = request.data.get('all', False)
        product_ids = request.data.get('ids', [])

        if delete_all:
            count = SanPham.objects.count()
            SanPham.objects.all().delete()
            return Response({
                'status': 'success',
                'message': f'Đã xóa toàn bộ {count} sản phẩm khỏi hệ thống!'
            }, status=status.HTTP_200_OK)

        if not product_ids:
            return Response({
                'status': 'error',
                'message': 'Vui lòng chọn ít nhất 1 sản phẩm để xóa!'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Xóa theo ma_sp hoặc id
        deleted_count, _ = SanPham.objects.filter(ma_sp__in=product_ids).delete()
        if deleted_count == 0:
            deleted_count, _ = SanPham.objects.filter(id__in=product_ids).delete()

        return Response({
            'status': 'success',
            'message': f'Đã xóa thành công {deleted_count} sản phẩm!'
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': 'error',
            'message': f'Lỗi khi xóa sản phẩm: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


import re

# ==============================================================================
# 9. API ADMIN: NHẬP SẢN PHẨM HÀNG LOẠT TỪ EXCEL (CỘNG DỒN TỒN KHO & TỰ TẠO TAG)
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
@parser_classes([MultiPartParser, FormParser])
def admin_import_excel_api(request):
    excel_file = request.FILES.get('excel_file') or request.FILES.get('file')
    if not excel_file:
        return Response(
            {'status': 'error', 'message': 'Vui lòng chọn tệp Excel!'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        wb = openpyxl.load_workbook(excel_file, data_only=True)
        sheet = wb.active

        # Tự động nhận diện vị trí cột dựa vào dòng tiêu đề (Dòng 1)
        first_row = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
        headers = [str(cell).strip().lower() if cell is not None else '' for cell in first_row]
        used_indices = set()

        def get_col_index(keywords, default_idx):
            # Ưu tiên 1: Khớp chính xác toàn bộ tên cột (vd: "danh mục", "ảnh", "imageurl")
            for idx, h in enumerate(headers):
                if idx not in used_indices and h in keywords:
                    used_indices.add(idx)
                    return idx

            # Ưu tiên 2: Khớp theo ranh giới từ (\b) để tránh "anh" dính vào "danh mục"
            for idx, h in enumerate(headers):
                if idx in used_indices or not h:
                    continue
                for kw in keywords:
                    if re.search(rf'\b{re.escape(kw)}\b', h):
                        used_indices.add(idx)
                        return idx

            if default_idx not in used_indices:
                used_indices.add(default_idx)
            return default_idx

        idx_ten_sp = get_col_index(['tên sp', 'ten sp', 'tên sản phẩm', 'ten san pham', 'name'], 0)
        idx_gia_ban = get_col_index(['giá bán', 'gia ban', 'giá', 'gia', 'price'], 1)
        idx_ton_kho = get_col_index(['tồn kho', 'ton kho', 'tồn', 'ton', 'số lượng', 'so luong', 'stock', 'qty'], 2)
        idx_danh_muc = get_col_index(['danh mục', 'danh muc', 'category', 'loại'], 3)
        idx_kieu_dang = get_col_index(['kiểu dáng', 'kieu dang', 'kiểu', 'kieu', 'form', 'fit'], 4)
        idx_mo_ta = get_col_index(['mô tả', 'mo ta', 'description', 'desc'], 5)
        idx_image = get_col_index(['hình ảnh', 'hinh anh', 'ảnh', 'anh', 'image', 'imageurl', 'image_url', 'url', 'link'], 6)
        idx_phong_cach = get_col_index(['phong cách', 'phong cach', 'tag', 'style'], 7)
        idx_mau_sac = get_col_index(['màu sắc', 'mau sac', 'màu', 'mau', 'color'], 8)
        idx_kich_co = get_col_index(['kích cỡ', 'kich co', 'kích thước', 'kich thuoc', 'size'], 9)

        def get_cell(row_data, col_idx):
            if col_idx is not None and len(row_data) > col_idx and row_data[col_idx] is not None:
                return row_data[col_idx]
            return None

        def parse_price(raw_val):
            if raw_val is None:
                return 0.0
            if isinstance(raw_val, (int, float)):
                return float(raw_val)
            text = str(raw_val).lower().replace('vnđ', '').replace('vnd', '').replace('đ', '').replace('₫', '').strip()
            # Nếu là chuỗi số thập phân chuẩn từ Excel (vd: "450000.0")
            if re.match(r'^\d+(\.\d{1,2})?$', text):
                return float(text)
            # Nếu có dấu phân cách hàng nghìn (vd: "450.000" hoặc "450,000")
            digits_only = re.sub(r'[^\d]', '', text)
            return float(digits_only) if digits_only else 0.0

        def extract_valid_image_url(raw_val):
            if not raw_val:
                return ''
            # Trường hợp ô Excel chứa nhiều link cách nhau bởi dấu phẩy/xuống dòng -> lấy link hợp lệ đầu tiên
            candidates = [u.strip() for u in re.split(r'[\n,;]+', str(raw_val)) if u.strip()]
            for url in candidates:
                if url.startswith(('http://', 'https://', '/media/', '/static/')):
                    return url
            return ''

        created_count = 0
        updated_count = 0

        with transaction.atomic():
            for row in sheet.iter_rows(min_row=2, values_only=True):
                raw_ten = get_cell(row, idx_ten_sp)
                if not raw_ten or not str(raw_ten).strip():
                    continue

                ten_sp = str(raw_ten).strip()
                gia_ban = parse_price(get_cell(row, idx_gia_ban))

                # Số lượng tồn kho
                raw_ton = get_cell(row, idx_ton_kho)
                try:
                    so_luong_ton = int(float(raw_ton)) if raw_ton is not None else 0
                except (ValueError, TypeError):
                    so_luong_ton = 0

                dm_input = get_cell(row, idx_danh_muc) or 1
                kieu_dang = str(get_cell(row, idx_kieu_dang) or '').strip()
                mo_ta = str(get_cell(row, idx_mo_ta) or '').strip()
                image_url = extract_valid_image_url(get_cell(row, idx_image))

                phong_cach_raw = str(get_cell(row, idx_phong_cach) or '').strip()
                mau_sac_raw = str(get_cell(row, idx_mau_sac) or '').strip()

                # Xử lý riêng cột Kích cỡ (tránh lỗi Excel đọc số 38 thành '38.0')
                raw_size_cell = get_cell(row, idx_kich_co)
                if isinstance(raw_size_cell, float) and raw_size_cell.is_integer():
                    kich_co_raw = str(int(raw_size_cell))
                else:
                    kich_co_raw = str(raw_size_cell or '').strip()

                danh_muc_obj = get_or_create_danh_muc(dm_input)

                # --------------------------------------------------------------
                # 3. KIỂM TRA SẢN PHẨM ĐÃ TỒN TẠI TRONG CSDL CHƯA
                # --------------------------------------------------------------
                sp_existing = SanPham.objects.filter(ten_sp__iexact=ten_sp).first()

                if sp_existing:
                    sp_existing.so_luong_ton += so_luong_ton

                    if gia_ban > 0:
                        sp_existing.gia_ban = gia_ban
                    if danh_muc_obj:
                        sp_existing.danh_muc = danh_muc_obj
                    if kieu_dang:
                        sp_existing.kieu_dang = kieu_dang
                    if mo_ta:
                        sp_existing.mo_ta = mo_ta

                    if sp_existing.so_luong_ton > 0 and sp_existing.trang_thai in ['HetHang', 'Hết hàng']:
                        sp_existing.trang_thai = 'DangBan'

                    sp_existing.save()
                    sp_target = sp_existing

                    # Nếu Excel có link ảnh hợp lệ mới -> cập nhật hoặc tạo ảnh chính
                    if image_url:
                        anh_chinh = HinhAnhSP.objects.filter(
                            san_pham=sp_existing, la_anh_chinh=True
                        ).first()
                        if anh_chinh:
                            anh_chinh.duong_dan = image_url
                            anh_chinh.save()
                        else:
                            HinhAnhSP.objects.create(
                                san_pham=sp_existing, duong_dan=image_url, la_anh_chinh=True
                            )

                    updated_count += 1
                else:
                    trang_thai_moi = 'DangBan' if so_luong_ton > 0 else 'HetHang'

                    sp_new = SanPham.objects.create(
                        ten_sp=ten_sp,
                        gia_ban=gia_ban,
                        so_luong_ton=so_luong_ton,
                        danh_muc=danh_muc_obj,
                        kieu_dang=kieu_dang,
                        mo_ta=mo_ta,
                        trang_thai=trang_thai_moi,
                    )

                    if image_url:
                        HinhAnhSP.objects.create(
                            san_pham=sp_new, duong_dan=image_url, la_anh_chinh=True
                        )

                    sp_target = sp_new
                    created_count += 1

                # --------------------------------------------------------------
                # 4. TỰ ĐỘNG TẠO & ĐỒNG BỘ CÁC BẢNG TRUNG GIAN
                # --------------------------------------------------------------
                # A. Phong cách / Tag
                if phong_cach_raw and phong_cach_raw.lower() != 'none':
                    tag_list = [t.strip() for t in re.split(r'[,;/]+', phong_cach_raw) if t.strip()]
                    for tag_name in tag_list:
                        pc_obj = PhongCach.objects.filter(ten_phong_cach__iexact=tag_name).first()
                        if not pc_obj:
                            pc_obj = PhongCach.objects.create(ten_phong_cach=tag_name[:50])
                        SanPhamPhongCach.objects.get_or_create(
                            san_pham=sp_target, phong_cach=pc_obj
                        )

                # B. Màu sắc
                if mau_sac_raw and mau_sac_raw.lower() != 'none':
                    mau_list = [m.strip() for m in re.split(r'[,;/]+', mau_sac_raw) if m.strip()]
                    for mau_item in mau_list:
                        ten_mau = mau_item.split('(')[0].strip()
                        if not ten_mau:
                            continue
                        mau_obj = MauSac.objects.filter(ten_mau__iexact=ten_mau).first()
                        if not mau_obj:
                            mau_obj = MauSac.objects.create(ten_mau=ten_mau[:40])
                        SanPhamMauSac.objects.get_or_create(
                            san_pham=sp_target, mau_sac=mau_obj
                        )

                # C. Kích cỡ
                if kich_co_raw and kich_co_raw.lower() != 'none':
                    raw_sizes = [k.strip() for k in re.split(r'[,;/]+', kich_co_raw) if k.strip()]
                    for kc_raw in raw_sizes:
                        kc_no_dot = re.sub(r'\.0$', '', kc_raw)
                        kc_clean = 'Freesize' if kc_no_dot.lower() == 'freesize' else kc_no_dot.upper()[:20]
                        kc_obj = KichCo.objects.filter(ten_kich_co__iexact=kc_clean).first()
                        if not kc_obj:
                            kc_obj = KichCo.objects.create(ten_kich_co=kc_clean)
                        SanPhamKichCo.objects.get_or_create(
                            san_pham=sp_target, kich_co=kc_obj
                        )

        return Response(
            {
                'status': 'success',
                'message': (
                    f'Nhập Excel thành công! Thêm mới {created_count} sản phẩm,'
                    f' cộng dồn tồn kho {updated_count} sản phẩm đã có và tự động'
                    ' gắn đủ Tag Phong cách/Màu/Size.'
                ),
            },
            status=status.HTTP_200_OK,
        )

    except Exception as e:
        traceback.print_exc()
        return Response(
            {'status': 'error', 'message': f'Lỗi đọc tệp Excel: {str(e)}'},
            status=status.HTTP_400_BAD_REQUEST,
        )

# ==============================================================================
# 10. BỘ API QUẢN LÝ GIỎ HÀNG (SHOPPING CART)
# ==============================================================================

# API 10.1: Lấy danh sách sản phẩm trong giỏ hàng của User
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def get_cart_api(request, user_id):
    try:
        if not user_id or str(user_id) == '0':
            return Response({'status': 'error', 'message': 'Vui lòng đăng nhập!'}, status=status.HTTP_401_UNAUTHORIZED)

        cart_items = GioHang.objects.filter(user_id=user_id).select_related('san_pham')
        data = []
        total_amount = 0

        for item in cart_items:
            sp = item.san_pham
            main_img = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
            img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/150'
            
            subtotal = float(sp.gia_ban or 0) * item.so_luong
            total_amount += subtotal

            data.append({
                'id': item.ma_gio_hang,
                'cart_id': item.ma_gio_hang,
                'cart_item_id': item.ma_gio_hang,
                'product_id': sp.ma_sp,
                'product_name': sp.ten_sp,
                'name': sp.ten_sp,
                'price': float(sp.gia_ban or 0),
                'product_image': img_url,
                'image': img_url,
                'mau_sac': item.mau_sac or 'Mặc định',
                'kich_co': item.kich_co or 'Freesize',
                'so_luong': item.so_luong,
                'quantity': item.so_luong,
                'so_luong_ton': getattr(sp, 'so_luong_ton', 99),
                'subtotal': subtotal
            })

        return Response({
            'status': 'success',
            'total_items': sum(i.so_luong for i in cart_items),
            'item_count': len(data),
            'total_amount': total_amount,
            'total_price': total_amount,
            'cart': data,
            'cart_items': data
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# API 10.2: Thêm sản phẩm vào giỏ hàng (Đã cập nhật kiểm tra tồn kho CSDL)
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def add_to_cart_api(request):
    try:
        data = request.data
        user_id = data.get('user_id')
        product_id = data.get('product_id') or data.get('id')
        mau_sac = data.get('mau_sac') or data.get('color') or 'Mặc định'
        kich_co = data.get('kich_co') or data.get('size') or 'Freesize'
        so_luong = int(data.get('so_luong') or data.get('quantity') or 1)

        if not user_id or str(user_id) == '0':
            return Response({'status': 'error', 'message': 'Vui lòng đăng nhập để thêm vào giỏ hàng!'}, status=status.HTTP_401_UNAUTHORIZED)

        if not product_id:
            return Response({'status': 'error', 'message': 'Thiếu ID sản phẩm!'}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.get(id=user_id)
        sp = SanPham.objects.get(ma_sp=product_id)

        # ----------------------------------------------------------------------
        # 1. KIỂM TRA TỒN KHO & TRẠNG THÁI SẢN PHẨM
        # ----------------------------------------------------------------------
        if sp.so_luong_ton <= 0 or sp.trang_thai == 'HetHang':
            return Response({
                'status': 'error',
                'message': f'Sản phẩm "{sp.ten_sp}" hiện đã HẾT HÀNG, không thể thêm vào giỏ!'
            }, status=status.HTTP_400_BAD_REQUEST)

        if so_luong > sp.so_luong_ton:
            return Response({
                'status': 'error',
                'message': f'Số lượng mua vượt quá số lượng trong kho (Hiện chỉ còn {sp.so_luong_ton} sản phẩm)!'
            }, status=status.HTTP_400_BAD_REQUEST)

        # ----------------------------------------------------------------------
        # 2. KIỂM TRA GIỎ HÀNG VÀ TỔNG SỐ LƯỢNG SAU KHI CỘNG
        # ----------------------------------------------------------------------
        cart_item = GioHang.objects.filter(
            user=user,
            san_pham=sp,
            mau_sac=mau_sac,
            kich_co=kich_co
        ).first()

        if cart_item:
            tong_so_luong_moi = cart_item.so_luong + so_luong
            if tong_so_luong_moi > sp.so_luong_ton:
                return Response({
                    'status': 'error',
                    'message': f'Giỏ hàng đã có {cart_item.so_luong} sản phẩm. Không thể thêm vì tổng số lượng vượt quá tồn kho (Kho còn {sp.so_luong_ton} cái)!'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            cart_item.so_luong = tong_so_luong_moi
            cart_item.save()
        else:
            GioHang.objects.create(
                user=user,
                san_pham=sp,
                mau_sac=mau_sac,
                kich_co=kich_co,
                so_luong=so_luong
            )

        return Response({
            'status': 'success',
            'message': f'Đã thêm "{sp.ten_sp}" vào giỏ hàng thành công!'
        }, status=status.HTTP_200_OK)

    except User.DoesNotExist:
        return Response({'status': 'error', 'message': 'Người dùng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except SanPham.DoesNotExist:
        return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_400_BAD_REQUEST)


# API 10.3: Cập nhật số lượng sản phẩm trong giỏ hàng
@csrf_exempt
@api_view(['PUT', 'POST'])
@permission_classes([AllowAny])
def update_cart_quantity_api(request):
    try:
        cart_id = request.data.get('cart_id') or request.data.get('cart_item_id') or request.data.get('id')
        action = request.data.get('action')
        new_quantity = request.data.get('so_luong') or request.data.get('quantity')

        if not cart_id:
            return Response({'status': 'error', 'message': 'Thiếu ID mục giỏ hàng!'}, status=status.HTTP_400_BAD_REQUEST)

        cart_item = GioHang.objects.get(ma_gio_hang=cart_id)

        if action == 'increase':
            cart_item.so_luong += 1
            cart_item.save()
        elif action == 'decrease':
            cart_item.so_luong -= 1
            if cart_item.so_luong <= 0:
                cart_item.delete()
                return Response({'status': 'success', 'message': 'Sản phẩm đã được xóa khỏi giỏ!'}, status=status.HTTP_200_OK)
            else:
                cart_item.save()
        elif action == 'remove':
            cart_item.delete()
            return Response({'status': 'success', 'message': 'Đã xóa sản phẩm khỏi giỏ hàng!'}, status=status.HTTP_200_OK)
        elif new_quantity is not None:
            cart_item.so_luong = max(1, int(new_quantity))
            cart_item.save()

        return Response({'status': 'success', 'message': 'Đã cập nhật số lượng!'}, status=status.HTTP_200_OK)

    except GioHang.DoesNotExist:
        return Response({'status': 'error', 'message': 'Mục giỏ hàng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_400_BAD_REQUEST)


# API 10.4: Xóa sản phẩm khỏi giỏ hàng
@csrf_exempt
@api_view(['DELETE', 'POST'])
@permission_classes([AllowAny])
def remove_from_cart_api(request, cart_id=None):
    try:
        if not cart_id:
            cart_id = request.data.get('cart_id') or request.data.get('cart_item_id') or request.data.get('id')

        if not cart_id:
            return Response({'status': 'error', 'message': 'Thiếu ID mục giỏ hàng!'}, status=status.HTTP_400_BAD_REQUEST)

        cart_item = GioHang.objects.get(ma_gio_hang=cart_id)
        cart_item.delete()
        return Response({'status': 'success', 'message': 'Đã xóa sản phẩm khỏi giỏ hàng!'}, status=status.HTTP_200_OK)

    except GioHang.DoesNotExist:
        return Response({'status': 'error', 'message': 'Mục giỏ hàng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_400_BAD_REQUEST)


# ==============================================================================
# 11. BỘ API ĐẶT HÀNG & CỔNG THANH TOÁN (CHECKOUT & PAYMENT)
# ==============================================================================

# API 11.1: Tạo Đơn Hàng (COD / VNPay)
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def checkout_order_api(request):
    try:
        data = request.data
        user_id = data.get('user_id')
        ho_ten = data.get('ho_ten', '').strip()
        so_dien_thoai = data.get('so_dien_thoai', '').strip()
        dia_chi = data.get('dia_chi', '').strip()
        phuong_thuc = data.get('phuong_thuc', 'COD')

        if not user_id or str(user_id) == '0':
            return Response({'status': 'error', 'message': 'Vui lòng đăng nhập!'}, status=status.HTTP_401_UNAUTHORIZED)

        if not ho_ten or not so_dien_thoai or not dia_chi:
            return Response({'status': 'error', 'message': 'Vui lòng điền đầy đủ thông tin nhận hàng!'}, status=status.HTTP_400_BAD_REQUEST)

        cart_items = GioHang.objects.filter(user_id=user_id).select_related('san_pham')
        if not cart_items.exists():
            return Response({'status': 'error', 'message': 'Giỏ hàng của bạn đang trống!'}, status=status.HTTP_400_BAD_REQUEST)

        # Tính tổng tiền
        tong_tien = sum(float(item.san_pham.gia_ban or 0) * item.so_luong for item in cart_items)

        # Tạo Đơn Hàng
        don_hang = DonHang.objects.create(
            user_id=user_id,
            ho_ten=ho_ten,
            so_dien_thoai=so_dien_thoai,
            dia_chi=dia_chi,
            tong_tien=tong_tien,
            phuong_thuc=phuong_thuc,
            trang_thai='ChoXacNhan'
        )

        # Lưu Chi Tiết Đơn Hàng
        for item in cart_items:
            sp = item.san_pham
            ChiTietDonHang.objects.create(
                don_hang=don_hang,
                san_pham=sp,
                ten_sp=sp.ten_sp,
                gia_ban=sp.gia_ban,
                so_luong=item.so_luong,
                mau_sac=item.mau_sac,
                kich_co=item.kich_co
            )

        # Xóa Giỏ Hàng
        cart_items.delete()

        # Nếu chọn VNPay -> Tạo Link Thanh Toán
        payment_url = None
        if phuong_thuc == 'VNPAY':
            payment_url = generate_vnpay_url(don_hang, request)

        return Response({
            'status': 'success',
            'message': 'Đặt hàng thành công!',
            'order_id': don_hang.ma_dh,
            'payment_url': payment_url,
            'phuong_thuc': phuong_thuc
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({'status': 'error', 'message': f'Lỗi tạo đơn hàng: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)


# API 11.2: Phản hồi kết quả thanh toán từ VNPay
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def vnpay_return_api(request):
    try:
        vnp_response = request.GET
        order_id = vnp_response.get('vnp_TxnRef')
        response_code = vnp_response.get('vnp_ResponseCode')
        vnp_transaction_no = vnp_response.get('vnp_TransactionNo')

        don_hang = DonHang.objects.get(ma_dh=order_id)

        if response_code == '00':  # Thành công
            don_hang.trang_thai = 'DaThanhToan'
            don_hang.ma_giao_dich_vnpay = vnp_transaction_no
            don_hang.save()
            return Response({'status': 'success', 'message': 'Thanh toán VNPay thành công!'}, status=status.HTTP_200_OK)
        else:
            don_hang.trang_thai = 'DaHuy'
            don_hang.save()
            return Response({'status': 'error', 'message': 'Thanh toán không thành công hoặc bị hủy!'}, status=status.HTTP_400_BAD_REQUEST)

    except DonHang.DoesNotExist:
        return Response({'status': 'error', 'message': 'Đơn hàng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    
# ==============================================================================
# HÀM BỔ TRỢ AI: TÍNH COSINE SIMILARITY
# ==============================================================================
def calculate_cosine_similarity(vec1, vec2):
    v1 = np.array(vec1, dtype=np.float32)
    v2 = np.array(vec2, dtype=np.float32)
    dot_product = np.dot(v1, v2)
    norm_v1 = np.linalg.norm(v1)
    norm_v2 = np.linalg.norm(v2)
    if norm_v1 == 0 or norm_v2 == 0:
        return 0.0
    return float(dot_product / (norm_v1 * norm_v2))


# ==============================================================================
# 12. API GỢI Ý SẢN PHẨM TƯƠNG TỰ BẰNG HÌNH ẢNH (VISUAL SIMILARITY)
# ==============================================================================
@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def get_similar_products_api(request, product_id):
    try:
        # Lấy ảnh chính của sản phẩm gốc
        query_image = HinhAnhSP.objects.filter(san_pham_id=product_id, la_anh_chinh=True).first() \
                    or HinhAnhSP.objects.filter(san_pham_id=product_id).first()

        if not query_image or not hasattr(query_image, 'dac_trung') or not query_image.dac_trung.vector_dac_trung:
            # Fallback nếu sản phẩm chưa có vector AI: trả về sản phẩm cùng danh mục
            sp = SanPham.objects.get(ma_sp=product_id)
            fallback_qs = SanPham.objects.filter(danh_muc=sp.danh_muc, trang_thai='DangBan').exclude(ma_sp=product_id)[:6]
            return Response({'status': 'success', 'similar_products': format_product_list(fallback_qs)}, status=status.HTTP_200_OK)

        target_vector = json.loads(query_image.dac_trung.vector_dac_trung)

        # Lấy tất cả vector đặc trưng của các sản phẩm khác
        all_features = DacTrungAnh.objects.select_related('hinh_anh__san_pham') \
            .exclude(hinh_anh__san_pham_id=product_id) \
            .filter(hinh_anh__san_pham__trang_thai='DangBan')

        similarities = []
        visited_products = set()

        for feat in all_features:
            sp = feat.hinh_anh.san_pham
            if sp.ma_sp in visited_products or not feat.vector_dac_trung:
                continue

            current_vec = json.loads(feat.vector_dac_trung)
            score = calculate_cosine_similarity(target_vector, current_vec)
            
            visited_products.add(sp.ma_sp)
            similarities.append({
                'product': sp,
                'score': score
            })

        # Sắp xếp giảm dần theo điểm tương đồng Cosine
        similarities.sort(key=lambda x: x['score'], reverse=True)
        top_similar = similarities[:6]

        data = []
        for item in top_similar:
            sp = item['product']
            main_img = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
            img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/300'

            data.append({
                'id': sp.ma_sp,
                'name': sp.ten_sp,
                'price': float(sp.gia_ban or 0),
                'category': sp.danh_muc.ten_dm if sp.danh_muc else 'Thời trang',
                'image': img_url,
                'similarity_score': f"{int(item['score'] * 100)}%"
            })

        return Response({'status': 'success', 'similar_products': data}, status=status.HTTP_200_OK)

    except SanPham.DoesNotExist:
        return Response({'status': 'error', 'message': 'Sản phẩm không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
# Biến toàn cục lưu trữ Model đã nạp vào bộ nhớ RAM
GLOBAL_AI_MODEL = None

def get_or_load_ai_model():
    global GLOBAL_AI_MODEL
    if GLOBAL_AI_MODEL is None:
        model_path = os.path.join(settings.BASE_DIR, 'saved_models', 'two_tower_model.pth')
        model = TwoTowerModel(embed_dim=64)
        if os.path.exists(model_path):
            model.load_state_dict(torch.load(model_path, map_location=torch.device('cpu')))
        model.eval()
        GLOBAL_AI_MODEL = model
    return GLOBAL_AI_MODEL

_HYBRID_WEIGHTS_CACHE = {"mtime": None, "weights": None}

def load_hybrid_weights():
    """Nạp bộ trọng số đã huấn luyện từ rule_weights.json (tự động cập nhật khi file thay đổi)."""
    weights_file = os.path.join(settings.BASE_DIR, "saved_models", "rule_weights.json")
    default_w = {"w_ai": 0.40, "w_body": 0.25, "w_style": 0.15, "w_color": 0.12, "w_price": 0.08}

    if os.path.exists(weights_file):
        try:
            mtime = os.path.getmtime(weights_file)
            if _HYBRID_WEIGHTS_CACHE["mtime"] == mtime and _HYBRID_WEIGHTS_CACHE["weights"] is not None:
                return _HYBRID_WEIGHTS_CACHE["weights"]

            with open(weights_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            w = data.get("weights", default_w)
            _HYBRID_WEIGHTS_CACHE["mtime"] = mtime
            _HYBRID_WEIGHTS_CACHE["weights"] = w
            print("[REFASH AI] Đã nạp trọng số Hybrid học từ dữ liệu:", w)
            return w
        except Exception as e:
            print("[REFASH AI] Lỗi đọc rule_weights.json, dùng mặc định:", e)

    return default_w

# ==============================================================================
# 13. API GỢI Ý AI CÁ NHÂN HÓA SÂU (TWO-TOWER DEEP RECOMMENDATION API)
# ==============================================================================

def get_product_colors(sp):
    val = getattr(sp, "mau_sac", None)
    if val is None:
        return set()
    if hasattr(val, "all"):  # ManyToManyField
        colors = set()
        for m in val.all():
            name = getattr(m, "ten_mau", None) or getattr(m, "ten", None) or str(m)
            if name:
                colors.add(str(name).strip().lower())
        return colors
    text = str(val).strip().lower()
    return {text} if text else set()

@csrf_exempt
@api_view(['GET'])
@permission_classes([AllowAny])
def recommend_deep_ai_api(request, user_id):
    try:
        model = get_or_load_ai_model()
        weights = get_learned_rule_weights()
        profile = UserProfile.objects.filter(user_id=user_id).first() if user_id > 0 else None

        body_shape_val = get_user_body_shape(profile)
        skin_tone_val = get_user_skin_tone(profile)

        # 1. Chuẩn bị đặc trưng User (User Features)
        b_idx = BODY_SHAPE_MAP.get(body_shape_val.lower(), 0)
        s_idx = SKIN_TONE_MAP.get(skin_tone_val.lower(), 0)
        min_b_vnd = float(getattr(profile, 'ngan_sach_min', 0) or 0)
        max_b_vnd = float(getattr(profile, 'ngan_sach_max', 0) or 0)
        min_b = min_b_vnd / 1000000.0
        max_b = max_b_vnd / 1000000.0

        # Lấy quy tắc kiểu dáng phù hợp với vóc dáng từ bảng QuyTacGoiY
        rules = QuyTacGoiY.objects.filter(
            voc_dang__iexact=body_shape_val,
            trang_thai='HoatDong'
        ) if body_shape_val else []
        target_styles = {
            r.kieu_dang.strip().lower()
            for r in rules if getattr(r, 'kieu_dang', None)
        }

        # Tải lịch sử tương tác (vừa làm vector thị giác, vừa lấy gu danh mục & màu sắc)
        inter_qs = (
            TuongTac.objects.filter(user_id=user_id)
            .select_related('san_pham')
            .prefetch_related('san_pham__mau_sac')
            if user_id > 0 else []
        )
        hist_vectors = []
        fav_cat_ids = set()
        fav_colors = set()

        for tt in inter_qs:
            sp_hist = tt.san_pham
            if sp_hist:
                if sp_hist.danh_muc_id:
                    fav_cat_ids.add(sp_hist.danh_muc_id)
                fav_colors.update(get_product_colors(sp_hist))

            dt = DacTrungAnh.objects.filter(hinh_anh__san_pham_id=tt.san_pham_id).first()
            if dt and dt.vector_dac_trung:
                hist_vectors.append(json.loads(dt.vector_dac_trung))

        avg_v = np.mean(hist_vectors, axis=0) if hist_vectors else np.zeros(2048, dtype=np.float32)

        b_tensor = torch.tensor([b_idx], dtype=torch.long)
        s_tensor = torch.tensor([s_idx], dtype=torch.long)
        budget_tensor = torch.tensor([[min_b, max_b]], dtype=torch.float32)
        visual_hist_tensor = torch.tensor(np.array([avg_v]), dtype=torch.float32)

        # Trích xuất User Vector từ User Tower
        with torch.no_grad():
            user_embedding = model.user_tower(b_tensor, s_tensor, budget_tensor, visual_hist_tensor)

        # 2. Xếp hạng toàn bộ sản phẩm bằng Hybrid (Two-Tower AI + Trọng số quy tắc đã học)
        categories = list(DanhMuc.objects.values_list('ma_dm', flat=True))
        cat_map = {c: min(i + 1, 49) for i, c in enumerate(categories)}

        all_products = (
            SanPham.objects.filter(trang_thai='DangBan')
            .select_related('danh_muc')
            .prefetch_related('mau_sac')
        )
        scored_products = []

        with torch.no_grad():
            for sp in all_products:
                c_idx = cat_map.get(sp.danh_muc_id, 0)
                gia_vnd = float(sp.gia_ban or 0)
                p_val = gia_vnd / 1000000.0

                dt_item = DacTrungAnh.objects.filter(hinh_anh__san_pham_id=sp.ma_sp).first()
                item_vec = json.loads(dt_item.vector_dac_trung) if (dt_item and dt_item.vector_dac_trung) else np.zeros(2048, dtype=np.float32)

                cat_tensor = torch.tensor([c_idx], dtype=torch.long)
                style_tensor = torch.tensor([1], dtype=torch.long)
                price_tensor = torch.tensor([[p_val]], dtype=torch.float32)
                item_vec_tensor = torch.tensor(np.array([item_vec]), dtype=torch.float32)

                item_embedding = model.item_tower(cat_tensor, style_tensor, price_tensor, item_vec_tensor)

                # (A) Điểm tương hợp từ mạng Two-Tower chuẩn hóa về [0, 1]
                raw_ai = float(torch.sum(user_embedding * item_embedding).item())
                ai_score = max(0.0, min(1.0, (raw_ai + 1.0) / 2.0))

                # (B) Các đặc trưng quy tắc thực tế [0 hoặc 1]
                sp_kieu_dang = (getattr(sp, 'kieu_dang', '') or '').strip().lower()
                body_match = 1.0 if (target_styles and sp_kieu_dang in target_styles) else 0.0

                style_match = 1.0 if (sp.danh_muc_id in fav_cat_ids) else 0.0

                sp_colors = get_product_colors(sp)
                color_match = 1.0 if (sp_colors and (sp_colors & fav_colors)) else 0.0

                if max_b_vnd > 0:
                    price_match = 1.0 if (min_b_vnd <= gia_vnd <= max_b_vnd) else 0.0
                else:
                    price_match = 0.5  # Chưa khai báo ngân sách

                # (C) Điểm tổng hợp Hybrid theo trọng số đã học
                hybrid_score = (
                    weights.get("w_ai", 0.40) * ai_score
                    + weights.get("w_body", 0.25) * body_match
                    + weights.get("w_style", 0.15) * style_match
                    + weights.get("w_color", 0.12) * color_match
                    + weights.get("w_price", 0.08) * price_match
                )

                # Chuyển đổi sang % độ phù hợp (50% - 99%)
                match_percent = int(max(0.50, min(0.99, hybrid_score)) * 100)

                main_img = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
                img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/300'
                cat_name = sp.danh_muc.ten_dm if sp.danh_muc else 'Thời trang'

                scored_products.append({
                    'id': sp.ma_sp,
                    'ma_sp': sp.ma_sp,
                    'name': sp.ten_sp,
                    'ten_sp': sp.ten_sp,
                    'price': gia_vnd,
                    'gia_ban': gia_vnd,
                    'category': cat_name,
                    'ten_danh_muc': cat_name,
                    'style': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do',
                    'kieu_dang': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do',
                    'image': img_url,
                    'match_score': f"{match_percent}%",
                    'raw_score': hybrid_score,
                })

        # Sắp xếp toàn bộ sản phẩm theo điểm Hybrid giảm dần
        scored_products.sort(key=lambda x: x['raw_score'], reverse=True)

        # Ghép toàn bộ danh sách đã chấm điểm thành 4 bộ trang phục chuẩn
        outfit_sets = generate_outfit_sets(scored_products, num_outfits=4)

        return Response({
            'status': 'success',
            'engine': 'Hybrid: Two-Tower Deep AI + Learned Rule Weights',
            'applied_weights': weights,
            'user_profile': {
                'body_shape': body_shape_val or 'Chưa khảo sát',
                'skin_tone': skin_tone_val or 'Chưa khảo sát',
            },
            'recommendations': scored_products[:12],
            'outfits': outfit_sets
        }, status=status.HTTP_200_OK)

    except Exception as e:
        traceback.print_exc()
        return Response({'status': 'error', 'message': f'Lỗi Engine AI: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
# ==============================================================================
# 14. API TÌM KIẾM VÀ LỌC SẢN PHẨM ĐA CHIỀU (SEARCH & MULTI-FILTER API)
# ==============================================================================
@api_view(['GET'])
@permission_classes([AllowAny])
def search_filter_products_api(request):
    try:
        # Lấy các tham số lọc từ URL Request
        keyword = request.GET.get('q', '').strip()
        category_id = request.GET.get('category', '').strip()
        min_price = request.GET.get('min_price', '').strip()
        max_price = request.GET.get('max_price', '').strip()
        style = request.GET.get('style', '').strip()
        
        # Khởi tạo QuerySet sản phẩm đang bán
        products_qs = SanPham.objects.filter(trang_thai='DangBan')

        # 1. Lọc theo Từ khóa Tên hoặc Mô tả sản phẩm
        if keyword:
            products_qs = products_qs.filter(
                Q(ten_sp__icontains=keyword) | Q(mo_ta__icontains=keyword)
            )

        # 2. Lọc theo Danh mục sản phẩm
        if category_id and category_id != 'all':
            products_qs = products_qs.filter(danh_muc_id=category_id)

        # 3. Lọc theo Khoảng giá (Min - Max)
        if min_price:
            try:
                products_qs = products_qs.filter(gia_ban__gte=float(min_price))
            except ValueError:
                pass
                
        if max_price:
            try:
                products_qs = products_qs.filter(gia_ban__lte=float(max_price))
            except ValueError:
                pass

        # 4. Lọc theo Kiểu dáng / Phong cách
        if style and style != 'all':
            products_qs = products_qs.filter(kieu_dang__icontains=style)

        # Đóng gói dữ liệu trả về
        result_data = []
        for sp in products_qs:
            main_img = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
            img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/300'

            result_data.append({
                'id': sp.ma_sp,
                'name': sp.ten_sp,
                'price': float(sp.gia_ban or 0),
                'category': sp.danh_muc.ten_dm if sp.danh_muc else 'Thời trang',
                'category_id': sp.danh_muc_id,
                'style': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do',
                'image': img_url,
                'stock': sp.so_luong_ton or 0,
                'match_score': '92%' # Điểm khớp mặc định khi tìm kiếm
            })

        return Response({
            'status': 'success',
            'total_items': len(result_data),
            'products': result_data
        }, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({
            'status': 'error',
            'message': f'Lỗi hệ thống lọc: {str(e)}'
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        
# ==============================================================================
# 15. API THỐNG KÊ DASHBOARD ADMIN (KHỚP 100% CSDL MYSQL MODELS)
# ==============================================================================
@api_view(['GET'])
@permission_classes([AllowAny])
def admin_stats_api(request):
  try:
    # 1. Thống kê KPI tổng quan
    total_products = SanPham.objects.count()
    total_users = UserProfile.objects.count() if UserProfile else 0
    total_interactions = TuongTac.objects.count()

    # Lọc đơn hàng thành công dựa trên TRANG_THAI_CHOICES trong DonHang
    completed_orders = DonHang.objects.filter(
        Q(
            trang_thai__in=[
                'HoanThanh',
                'DaGiao',
                'DaThanhToan',
                'DangGiao',
            ]
        )
        | Q(trang_thai__icontains='HOAN_THANH')
        | Q(trang_thai__icontains='DA_GIAO')
    )

    if not completed_orders.exists():
      completed_orders = DonHang.objects.exclude(
          Q(trang_thai__in=['DaHuy', 'GiaoThatBai'])
          | Q(trang_thai__icontains='HUY')
      )

    revenue_sum = completed_orders.aggregate(total=Sum('tong_tien'))['total']
    total_revenue = float(revenue_sum or 0)

    # 2. TOP 5 SẢN PHẨM TƯƠNG TÁC (DÙNG ĐÚNG RELATED_NAME 'tuong_tac')
    # SQL sẽ tự động GROUP BY MaSP và ORDER BY count DESC trực tiếp dưới MySQL
    top_sp_qs = SanPham.objects.annotate(
        v_count=Count(
            'tuong_tac',
            filter=Q(tuong_tac__loai_tt__icontains='Xem')
            | Q(tuong_tac__loai_tt__icontains='View'),
        ),
        l_count=Count(
            'tuong_tac',
            filter=Q(tuong_tac__loai_tt__icontains='Thich')
            | Q(tuong_tac__loai_tt__icontains='YeuThich')
            | Q(tuong_tac__loai_tt__icontains='Like'),
        ),
        s_count=Count(
            'tuong_tac',
            filter=Q(tuong_tac__loai_tt__icontains='Luu')
            | Q(tuong_tac__loai_tt__icontains='Save'),
        ),
        total_tt=Count('tuong_tac'),
    ).order_by('-total_tt')[:5]

    top_products_list = []
    for sp in top_sp_qs:
      top_products_list.append({
          'name': sp.ten_sp,
          'views': sp.v_count,
          'likes': sp.l_count,
          'saves': sp.s_count,
      })

    # 3. Phân bố vóc dáng & sắc tố da từ UserProfile
    body_distribution = {
        'Đồng hồ cát': 0,
        'Thước kẻ': 0,
        'Quả lê': 0,
        'Tam giác ngược': 0,
        'Quả táo': 0,
    }
    skin_distribution = {'Da sáng': 0, 'Da trung tính': 0, 'Da ngăm': 0}

    body_map = {
        'hourglass': 'Đồng hồ cát',
        'rectangle': 'Thước kẻ',
        'pear': 'Quả lê',
        'inverted_triangle': 'Tam giác ngược',
        'apple': 'Quả táo',
    }
    skin_map = {'fair': 'Da sáng', 'medium': 'Da trung tính', 'dark': 'Da ngăm'}

    if UserProfile:
      for p in UserProfile.objects.all():
        b_shape = str(
            getattr(p, 'body_shape', getattr(p, 'voc_dang', '')) or ''
        ).lower().strip()
        s_tone = str(
            getattr(
                p,
                'skin_tone',
                getattr(p, 'tong_mau_da', getattr(p, 'tong_da', '')),
            )
            or ''
        ).lower().strip()

        if b_shape in body_map:
          body_distribution[body_map[b_shape]] += 1
        else:
          for k in body_distribution:
            if k.lower() in b_shape:
              body_distribution[k] += 1
              break

        if s_tone in skin_map:
          skin_distribution[skin_map[s_tone]] += 1
        else:
          for k in skin_distribution:
            if k.lower() in s_tone:
              skin_distribution[k] += 1
              break

    # 4. Gom nhóm doanh thu theo tháng bằng SQL TruncMonth trên trường 'ngay_tao'
    months_list, orders_list, revenue_list = [], [], []

    monthly_qs = (
        completed_orders.annotate(month=TruncMonth('ngay_tao'))
        .values('month')
        .annotate(order_count=Count('ma_dh'), total_rev=Sum('tong_tien'))
        .order_by('month')
    )

    for entry in monthly_qs:
      if entry['month']:
        months_list.append(entry['month'].strftime('Tháng %m/%Y'))
        orders_list.append(entry['order_count'])
        revenue_list.append(float(entry['total_rev'] or 0))

    if not months_list:
      months_list = ['Tháng 11/2026']
      orders_list = [completed_orders.count()]
      revenue_list = [total_revenue]

    return Response(
        {
            'status': 'success',
            'kpis': {
                'total_products': total_products,
                'total_users': total_users,
                'total_interactions': total_interactions,
                'total_revenue': total_revenue,
            },
            'top_products': top_products_list,
            'body_distribution': body_distribution,
            'skin_distribution': skin_distribution,
            'revenue_data': {
                'months': months_list,
                'orders': orders_list,
                'revenue': revenue_list,
            },
        },
        status=status.HTTP_200_OK,
    )

  except Exception as e:
    return Response(
        {'status': 'error', 'message': f'Lỗi hệ thống thống kê: {str(e)}'},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
        
@api_view(['POST'])
@permission_classes([AllowAny])
def checkout_api(request):
    try:
        data = request.data
        user_id = data.get('user_id', 1)
        ho_ten = data.get('ho_ten', '').strip()
        so_dien_thoai = data.get('so_dien_thoai', '').strip()
        dia_chi = data.get('dia_chi', '').strip()
        phuong_thuc_input = data.get('phuong_thuc_tt', 'COD')

        if not ho_ten or not so_dien_thoai or not dia_chi:
            return Response(
                {'status': 'error', 'message': 'Vui lòng điền đầy đủ thông tin nhận hàng!'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return Response(
                {'status': 'error', 'message': 'Tài khoản không hợp lệ, vui lòng đăng nhập lại!'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        with transaction.atomic():
            cart_items = list(GioHang.objects.select_related('san_pham').filter(user=user))
            if not cart_items:
                return Response(
                    {'status': 'error', 'message': 'Giỏ hàng của bạn đang trống!'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Khóa sản phẩm để kiểm tra & trừ tồn kho an toàn (tránh đặt vượt tồn kho)
            product_ids = [item.san_pham_id for item in cart_items if item.san_pham_id]
            locked_products = {
                sp.ma_sp: sp
                for sp in SanPham.objects.select_for_update().filter(ma_sp__in=product_ids)
            }

            tong_tien = 0
            for item in cart_items:
                sp = locked_products.get(item.san_pham_id)
                if not sp:
                    continue
                if sp.so_luong_ton < item.so_luong:
                    return Response(
                        {
                            'status': 'error',
                            'message': f'Sản phẩm "{sp.ten_sp}" chỉ còn {sp.so_luong_ton} sản phẩm trong kho!'
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )
                tong_tien += item.so_luong * sp.gia_ban

            trang_thai_dh = 'DaThanhToan' if phuong_thuc_input != 'COD' else 'ChoXacNhan'

            don_hang = DonHang.objects.create(
                user=user,
                ho_ten=ho_ten,
                so_dien_thoai=so_dien_thoai,
                dia_chi=dia_chi,
                tong_tien=tong_tien,
                phuong_thuc=phuong_thuc_input,
                trang_thai=trang_thai_dh
            )

            for item in cart_items:
                sp = locked_products.get(item.san_pham_id)
                if sp:
                    ChiTietDonHang.objects.create(
                        don_hang=don_hang,
                        san_pham=sp,
                        ten_sp=sp.ten_sp,
                        gia_ban=sp.gia_ban,
                        so_luong=item.so_luong,
                        mau_sac=item.mau_sac,
                        kich_co=item.kich_co
                    )

                    # Trừ tồn kho và cập nhật trạng thái nếu hết hàng
                    sp.so_luong_ton = max(0, sp.so_luong_ton - item.so_luong)
                    if sp.so_luong_ton == 0:
                        sp.trang_thai = 'HetHang'
                    sp.save()

            cart_items_qs = GioHang.objects.filter(user=user)
            cart_items_qs.delete()

        return Response({
            'status': 'success',
            'message': 'Đặt hàng thành công!',
            'ma_don_hang': f"RF-{don_hang.ma_dh}",
            'tong_tien': float(tong_tien)
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response(
            {'status': 'error', 'message': f'Lỗi hệ thống: {str(e)}'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
# 1. API LẤY DANH SÁCH ĐƠN HÀNG CỦA NGƯỜI DÙNG
@api_view(['GET'])
@permission_classes([AllowAny])
def user_orders_api(request, user_id):
    try:
        orders = DonHang.objects.filter(user_id=user_id).order_by('-ngay_tao')
        data = []
        for o in orders:
            items = ChiTietDonHang.objects.filter(don_hang=o)
            data.append({
                'ma_dh': f"RF-{o.ma_dh}",
                'raw_id': o.ma_dh,
                'ho_ten': o.ho_ten,
                'so_dien_thoai': o.so_dien_thoai,
                'dia_chi': o.dia_chi,
                'tong_tien': float(o.tong_tien),
                'phuong_thuc': o.phuong_thuc,
                'trang_thai': o.trang_thai,
                'ngay_tao': o.ngay_tao.strftime('%d/%m/%Y %H:%M'),
                'items': [{
                    'ten_sp': item.ten_sp,
                    'gia_ban': float(item.gia_ban),
                    'so_luong': item.so_luong,
                    'mau_sac': item.mau_sac,
                    'kich_co': item.kich_co,
                    'image': item.san_pham.images.filter(la_anh_chinh=True).first().duong_dan if item.san_pham and item.san_pham.images.filter(la_anh_chinh=True).exists() else 'https://via.placeholder.com/60'
                } for item in items]
            })
        return Response({'status': 'success', 'orders': data}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# 2. API HỦY ĐƠN HÀNG (DÀNH CHO KHÁCH HÀNG)
@api_view(['POST'])
@permission_classes([AllowAny])
def cancel_order_api(request):
    try:
        order_id = request.data.get('order_id')
        don_hang = DonHang.objects.get(pk=order_id)

        if don_hang.trang_thai not in ['ChoXacNhan', 'DaThanhToan']:
            return Response({'status': 'error', 'message': 'Đơn hàng đã được giao hoặc hoàn thành, không thể hủy!'}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            don_hang.trang_thai = 'DaHuy'
            don_hang.save()

            # Hoàn trả số lượng tồn kho cho các sản phẩm
            for item in don_hang.chi_tiet.all():
                if item.san_pham:
                    item.san_pham.so_luong_ton += item.so_luong
                    item.san_pham.save()

        return Response({'status': 'success', 'message': 'Đã hủy đơn hàng thành công!'}, status=status.HTTP_200_OK)
    except DonHang.DoesNotExist:
        return Response({'status': 'error', 'message': 'Đơn hàng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)


# 3. API DÀNH CHO ADMIN CẬP NHẬT TRẠNG THÁI (VD: Chuyển sang DangGiao, HoanThanh)
@api_view(['POST'])
@permission_classes([AllowAny])
def admin_update_order_status_api(request):
    try:
        order_id = request.data.get('order_id')
        new_status = request.data.get('trang_thai') # 'DaGiao', 'HoanThanh', 'GiaoThatBai', 'DaHuy'...
        
        don_hang = DonHang.objects.get(pk=order_id)
        old_status = don_hang.trang_thai

        with transaction.atomic():
            # TH 1: Shipper báo Đã giao thành công (DaGiao / HoanThanh) -> Đóng đơn & Tính doanh thu
            if new_status in ['DaGiao', 'HoanThanh']:
                don_hang.trang_thai = 'HoanThanh'
                
            # TH 2: Shipper báo Giao thất bại hoặc Khách hủy -> Hoàn lại số lượng tồn kho MySQL
            elif new_status in ['GiaoThatBai', 'DaHuy'] and old_status not in ['GiaoThatBai', 'DaHuy']:
                for item in don_hang.chi_tiet.all():
                    if item.san_pham:
                        item.san_pham.so_luong_ton += item.so_luong
                        item.san_pham.save()
                don_hang.trang_thai = new_status
            
            # TH 3: Các trạng thái khác (Đang giao, Chờ xác nhận)
            else:
                don_hang.trang_thai = new_status

            don_hang.save()

        msg = "🎉 Đơn hàng đã hoàn tất giao thành công & cộng vào Doanh thu!" if don_hang.trang_thai == 'HoanThanh' else f"Đã cập nhật trạng thái: {don_hang.trang_thai}"

        return Response({'status': 'success', 'message': msg}, status=status.HTTP_200_OK)

    except DonHang.DoesNotExist:
        return Response({'status': 'error', 'message': 'Không tìm thấy đơn hàng!'}, status=status.HTTP_404_NOT_FOUND)
    
# API LẤY TOÀN BỘ ĐƠN HÀNG TRONG CSDL CHO ADMIN & SHIPPER
@api_view(['GET'])
@permission_classes([AllowAny])
def admin_all_orders_api(request):
    try:
        orders = DonHang.objects.select_related('user').all().order_by('-ngay_tao')
        data = []
        for o in orders:
            items = ChiTietDonHang.objects.select_related('san_pham').filter(don_hang=o)
            items_data = []
            for item in items:
                img_url = 'https://via.placeholder.com/60'
                if item.san_pham:
                    main_img = (
                        item.san_pham.images.filter(la_anh_chinh=True).first()
                        or item.san_pham.images.first()
                    )
                    if main_img and main_img.duong_dan:
                        img_url = main_img.duong_dan

                items_data.append({
                    'ten_sp': item.ten_sp,
                    'gia_ban': float(item.gia_ban),
                    'so_luong': item.so_luong,
                    'mau_sac': item.mau_sac,
                    'kich_co': item.kich_co,
                    'image': img_url
                })

            data.append({
                'ma_dh': f"RF-{o.ma_dh}",
                'raw_id': o.ma_dh,
                'username': o.user.username if o.user else 'Khách',
                'ho_ten': o.ho_ten,
                'so_dien_thoai': o.so_dien_thoai,
                'dia_chi': o.dia_chi,
                'tong_tien': float(o.tong_tien),
                'phuong_thuc': o.phuong_thuc,
                'trang_thai': o.trang_thai,
                'ngay_tao': o.ngay_tao.strftime('%d/%m/%Y %H:%M'),
                'items': items_data
            })
        return Response({'status': 'success', 'orders': data}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    
