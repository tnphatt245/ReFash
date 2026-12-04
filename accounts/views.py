from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.views.decorators.csrf import csrf_exempt
from .models import UserProfile
from products.models import TuongTac, HinhAnhSP


# ==============================================================================
# 0. API KIỂM TRA USERNAME KHẢ DỤNG (DÙNG CHO BƯỚC 1 TRANG ĐĂNG KÝ)
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def check_username_api(request):
    username = str(request.data.get('username', '')).strip()
    if not username:
        return Response({'status': 'error', 'message': 'Vui lòng nhập tên đăng nhập!'}, status=status.HTTP_400_BAD_REQUEST)

    if User.objects.filter(username__iexact=username).exists():
        return Response({'status': 'error', 'message': f'Tên đăng nhập "{username}" đã được sử dụng!'}, status=status.HTTP_400_BAD_REQUEST)

    return Response({'status': 'success', 'message': 'Tên đăng nhập hợp lệ!'}, status=status.HTTP_200_OK)


# ==============================================================================
# 1. API ĐĂNG KÝ TÀI KHOẢN (TỰ ĐỘNG TẠO & LƯU PROFILE + KHẢO SÁT)
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def register_api(request):
    try:
        data = request.data
        username = str(data.get('username', '')).strip()
        email = str(data.get('email', '')).strip()
        password = str(data.get('password', ''))

        if not username or not password:
            return Response({'status': 'error', 'message': 'Vui lòng nhập tên đăng nhập và mật khẩu!'}, status=status.HTTP_400_BAD_REQUEST)

        if User.objects.filter(username__iexact=username).exists():
            return Response({'status': 'error', 'message': 'Tên đăng nhập đã tồn tại!'}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Tạo tài khoản User hệ thống
        user = User.objects.create_user(username=username, email=email, password=password)

        # 2. Tạo bản ghi UserProfile và lưu toàn bộ thông tin cá nhân + khảo sát
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.ho_ten = data.get('ho_ten', '')
        profile.so_dien_thoai = data.get('so_dien_thoai', '')
        profile.dia_chi = data.get('dia_chi', '')

        profile.body_shape = data.get('body_shape', 'hourglass')
        profile.skin_tone = data.get('skin_tone', 'medium')
        profile.chieu_cao = float(data.get('chieu_cao') or 160.0)
        profile.can_nang = float(data.get('can_nang') or 50.0)
        profile.phong_cach_yeu_thich = data.get('phong_cach_yeu_thich', 'Minimalist')

        profile.save()

        return Response({
            'status': 'success',
            'message': 'Đăng ký tài khoản và cập nhật hồ sơ thành công!',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email
            }
        }, status=status.HTTP_201_CREATED)

    except Exception as e:
        return Response({'status': 'error', 'message': f'Lỗi đăng ký: {str(e)}'}, status=status.HTTP_400_BAD_REQUEST)


# ==============================================================================
# 2. API ĐĂNG NHẬP
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def login_api(request):
    username = str(request.data.get('username', '')).strip()
    password = str(request.data.get('password', ''))

    if not username or not password:
        return Response({'status': 'error', 'message': 'Vui lòng nhập tên đăng nhập và mật khẩu!'}, status=status.HTTP_400_BAD_REQUEST)

    user = authenticate(username=username, password=password)
    if user is not None:
        profile, _ = UserProfile.objects.get_or_create(user=user)
        has_survey = bool(profile.body_shape and profile.skin_tone)
        return Response({
            'status': 'success',
            'message': 'Đăng nhập thành công!',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'is_staff': user.is_staff,          # Cờ Ban quản trị
                'is_superuser': user.is_superuser,  # Cờ Super Admin
                'has_survey': has_survey
            }
        }, status=status.HTTP_200_OK)
    else:
        return Response({'status': 'error', 'message': 'Tên đăng nhập hoặc mật khẩu không chính xác!'}, status=status.HTTP_401_UNAUTHORIZED)


# ==============================================================================
# 3. API ONBOARDING (LƯU/CẬP NHẬT KHẢO SÁT VÓC DÁNG & PHONG CÁCH)
# ==============================================================================
@csrf_exempt
@api_view(['POST'])
def onboarding_api(request):
    user_id = request.data.get('user_id')
    if not user_id:
        return Response({'status': 'error', 'message': 'Thiếu ID người dùng!'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        user = User.objects.get(id=user_id)
        profile, _ = UserProfile.objects.get_or_create(user=user)

        profile.body_shape = request.data.get('body_shape', profile.body_shape)
        profile.skin_tone = request.data.get('skin_tone', profile.skin_tone)
        profile.phong_cach_yeu_thich = request.data.get('phong_cach_yeu_thich') or request.data.get('preferred_style', profile.phong_cach_yeu_thich)
        
        if 'chieu_cao' in request.data: profile.chieu_cao = float(request.data.get('chieu_cao') or 160.0)
        if 'can_nang' in request.data: profile.can_nang = float(request.data.get('can_nang') or 50.0)

        budget_range = request.data.get('budget_range')
        if budget_range == 'Tiết kiệm':
            profile.ngan_sach_min, profile.ngan_sach_max = 0, 500000
        elif budget_range == 'Trung cấp':
            profile.ngan_sach_min, profile.ngan_sach_max = 500000, 1500000
        elif budget_range == 'Cao cấp':
            profile.ngan_sach_min, profile.ngan_sach_max = 1500000, 10000000

        profile.save()
        return Response({'status': 'success', 'message': 'Lưu khảo sát thành công!'}, status=status.HTTP_200_OK)
    except User.DoesNotExist:
        return Response({'status': 'error', 'message': 'Người dùng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)


# ==============================================================================
# 4. API HỒ SƠ CÁ NHÂN (GET/POST PROFILE & YÊU THÍCH/ĐÃ LƯU)
# ==============================================================================
@csrf_exempt
@api_view(['GET', 'POST'])
def user_profile_api(request, user_id):
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return Response({'status': 'error', 'message': 'Người dùng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)

    profile, _ = UserProfile.objects.get_or_create(user=user)

    # Nếu gửi phương thức POST -> Cập nhật thông tin hồ sơ
    if request.method == 'POST':
        data = request.data
        if 'ho_ten' in data: profile.ho_ten = data.get('ho_ten')
        if 'so_dien_thoai' in data: profile.so_dien_thoai = data.get('so_dien_thoai')
        if 'dia_chi' in data: profile.dia_chi = data.get('dia_chi')
        if 'body_shape' in data: profile.body_shape = data.get('body_shape')
        if 'skin_tone' in data: profile.skin_tone = data.get('skin_tone')
        if 'chieu_cao' in data: profile.chieu_cao = float(data.get('chieu_cao') or 160.0)
        if 'can_nang' in data: profile.can_nang = float(data.get('can_nang') or 50.0)
        if 'phong_cach_yeu_thich' in data: profile.phong_cach_yeu_thich = data.get('phong_cach_yeu_thich')

        budget = data.get('budget_range')
        if budget == 'Tiết kiệm':
            profile.ngan_sach_min, profile.ngan_sach_max = 0, 500000
        elif budget == 'Trung cấp':
            profile.ngan_sach_min, profile.ngan_sach_max = 500000, 1500000
        elif budget == 'Cao cấp':
            profile.ngan_sach_min, profile.ngan_sach_max = 1500000, 10000000

        profile.save()
        return Response({'status': 'success', 'message': 'Cập nhật hồ sơ thành công!'}, status=status.HTTP_200_OK)

    # Đọc danh sách tương tác (Yêu thích / Lưu)
    favorited_items = TuongTac.objects.filter(user=user, loai_tt='YeuThich').select_related('san_pham')
    saved_items = TuongTac.objects.filter(user=user, loai_tt='Luu').select_related('san_pham')

    def build_item_list(interactions):
        items = []
        for item in interactions:
            sp = item.san_pham
            if sp and getattr(sp, 'trang_thai', 'DangBan') == 'DangBan':
                main_img = HinhAnhSP.objects.filter(san_pham=sp, la_anh_chinh=True).first() or HinhAnhSP.objects.filter(san_pham=sp).first()
                img_url = main_img.duong_dan if (main_img and hasattr(main_img, 'duong_dan')) else 'https://via.placeholder.com/300'
                items.append({
                    'id': sp.ma_sp,
                    'name': sp.ten_sp,
                    'price': float(sp.gia_ban or 0),
                    'image': img_url,
                    'style': getattr(sp, 'kieu_dang', 'Tự do') or 'Tự do'
                })
        return items

    return Response({
        'status': 'success',
        'data': {
            'user_info': {
                'id': user.id,
                'username': user.username,
                'email': user.email or 'Chưa cập nhật',
                'is_staff': user.is_staff,
                'is_superuser': user.is_superuser
            },
            'profile': {
                'ho_ten': profile.ho_ten or '',
                'so_dien_thoai': profile.so_dien_thoai or '',
                'dia_chi': profile.dia_chi or '',
                'body_shape': profile.body_shape or 'hourglass',
                'skin_tone': profile.skin_tone or 'medium',
                'chieu_cao': profile.chieu_cao or 160.0,
                'can_nang': profile.can_nang or 50.0,
                'phong_cach_yeu_thich': profile.phong_cach_yeu_thich or 'Minimalist',
                'min_budget': float(profile.ngan_sach_min or 0),
                'max_budget': float(profile.ngan_sach_max or 0)
            },
            'favorited_products': build_item_list(favorited_items),
            'saved_products': build_item_list(saved_items)
        }
    }, status=status.HTTP_200_OK)


# ==============================================================================
# 5. API LẤY CHI TIẾT PROFILE RIÊNG VÙNG CHỨA CÁC ROUTE PHỤ
# ==============================================================================
@csrf_exempt
@api_view(['GET'])
def get_profile_api(request, user_id):
    try:
        user = User.objects.get(id=user_id)
        profile, _ = UserProfile.objects.get_or_create(user=user)

        return Response({
            'status': 'success',
            'profile': {
                'user_id': user.id,
                'username': user.username,
                'email': user.email,
                'ho_ten': profile.ho_ten or '',
                'so_dien_thoai': profile.so_dien_thoai or '',
                'dia_chi': profile.dia_chi or '',
                'body_shape': profile.body_shape or 'hourglass',
                'skin_tone': profile.skin_tone or 'medium',
                'chieu_cao': profile.chieu_cao or 160.0,
                'can_nang': profile.can_nang or 50.0,
                'phong_cach_yeu_thich': profile.phong_cach_yeu_thich or 'Minimalist',
                'ngan_sach_min': float(profile.ngan_sach_min or 0),
                'ngan_sach_max': float(profile.ngan_sach_max or 0)
            }
        }, status=status.HTTP_200_OK)

    except User.DoesNotExist:
        return Response({'status': 'error', 'message': 'Người dùng không tồn tại!'}, status=status.HTTP_404_NOT_FOUND)