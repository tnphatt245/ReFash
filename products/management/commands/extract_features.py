import os
import json
import requests
import numpy as np
from io import BytesIO
from PIL import Image

import torch
import torchvision.models as models
import torchvision.transforms as transforms
from django.core.management.base import BaseCommand
from django.conf import settings

from products.models import HinhAnhSP, DacTrungAnh


class Command(BaseCommand):
    help = 'Trích xuất Vector đặc trưng ảnh sản phẩm bằng mô hình ResNet-50'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS("=== BẮT ĐẦU TRÍCH XUẤT VECTOR ĐẶC TRƯNG AI ==="))

        resnet = models.resnet50(weights=models.ResNet50_Weights.DEFAULT)
        modules = list(resnet.children())[:-1]
        model = torch.nn.Sequential(*modules)
        model.eval()

        transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406], 
                std=[0.229, 0.224, 0.225]
            )
        ])

        images = HinhAnhSP.objects.select_related('san_pham').all()
        success_count = 0

        for img_obj in images:
            try:
                path_or_url = img_obj.duong_dan or ''
                img = None

                # 1. Bóc tách đường dẫn để lấy file cục bộ trong media/
                if '/media/' in path_or_url:
                    clean_path = path_or_url.split('/media/')[-1].lstrip('/')
                    local_full_path = os.path.join(settings.BASE_DIR, 'media', clean_path)
                    if os.path.exists(local_full_path):
                        img = Image.open(local_full_path).convert('RGB')

                # 2. Nếu là URL ngoài internet (ví dụ https://via.placeholder.com/...)
                if img is None and path_or_url.startswith('http') and '127.0.0.1' not in path_or_url and 'localhost' not in path_or_url:
                    try:
                        resp = requests.get(path_or_url, timeout=10)
                        if resp.status_code == 200:
                            img = Image.open(BytesIO(resp.content)).convert('RGB')
                    except Exception:
                        pass

                if img is None:
                    self.stdout.write(self.style.WARNING(f"Bỏ qua Ảnh #{img_obj.ma_ha}: Không tìm thấy tệp ảnh tại local."))
                    continue

                input_tensor = transform(img).unsqueeze(0)
                with torch.no_grad():
                    feature_tensor = model(input_tensor)
                    feature_vector = feature_tensor.squeeze().numpy()

                norm = np.linalg.norm(feature_vector)
                if norm > 0:
                    feature_vector = feature_vector / norm

                vector_json = json.dumps(feature_vector.tolist())

                DacTrungAnh.objects.update_or_create(
                    hinh_anh=img_obj,
                    defaults={
                        'kieu_dang': getattr(img_obj.san_pham, 'kieu_dang', ''),
                        'vector_dac_trung': vector_json
                    }
                )
                success_count += 1
                self.stdout.write(self.style.SUCCESS(f"-> Đã trích xuất xong Vector cho Ảnh #{img_obj.ma_ha} (SP: {img_obj.san_pham.ten_sp})"))

            except Exception as e:
                self.stdout.write(self.style.ERROR(f"Lỗi khi xử lý Ảnh #{img_obj.ma_ha}: {str(e)}"))

        self.stdout.write(self.style.SUCCESS(f"=== HOÀN THÀNH: Đã tạo thành công vector AI cho {success_count} hình ảnh ==="))