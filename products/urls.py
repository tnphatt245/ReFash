from django.urls import path
from . import views

# Định danh namespace cho app products
app_name = 'products'

urlpatterns = [
    # ==========================================================================
    # 1. API KHÁCH HÀNG & BỘ LỌC
    # ==========================================================================
    path('recommendations/<int:user_id>/', views.recommend_products_api, name='recommend_products'),
    path('detail/<int:product_id>/', views.product_detail_api, name='product_detail'),
    path('toggle-interaction/', views.toggle_interaction_api, name='toggle_interaction'),
    path('outfits/<int:user_id>/', views.recommend_outfits_api, name='recommend_outfits'),
    path('filter/', views.search_filter_products_api, name='api_search_filter_products'),

    # ==========================================================================
    # 2. API ADMIN DASHBOARD & QUẢN LÝ SẢN PHẨM
    # ==========================================================================
    # Bổ sung route rỗng để hỗ trợ trực tiếp /api/products/
    path('', views.admin_get_products_api, name='admin_get_products_root'),
    path('admin/list/', views.admin_get_products_api, name='admin_get_products'),
    path('admin/stats/', views.admin_stats_api, name='api_admin_stats'),
    
    # Thêm sản phẩm (Hỗ trợ cả /admin/add/ và /admin/create/)
    path('admin/add/', views.admin_create_product_api, name='admin_add_product'),
    path('admin/create/', views.admin_create_product_api, name='admin_create_product'),
    
    # Chỉnh sửa sản phẩm (Hỗ trợ cả /admin/edit/ và /admin/update/)
    path('admin/edit/<int:product_id>/', views.admin_update_product_api, name='admin_edit_product'),
    path('admin/update/<int:product_id>/', views.admin_update_product_api, name='admin_update_product'),
    
    # Xóa sản phẩm (Hỗ trợ xóa đơn lẻ & xóa hàng loạt)
    path('admin/delete/<int:product_id>/', views.admin_delete_product_api, name='admin_delete_product'),
    path('admin/bulk-delete/', views.bulk_delete_products_api, name='admin_bulk_delete'),
    
    # Nhập Excel (Hỗ trợ cả /admin/import-excel/ và /admin/excel-import/)
    path('admin/import-excel/', views.admin_import_excel_api, name='admin_import_excel'),
    path('admin/excel-import/', views.admin_import_excel_api, name='admin_excel_import'),

    # ==========================================================================
    # 3. GIỎ HÀNG & ĐƠN HÀNG
    # ==========================================================================
    path('cart/<int:user_id>/', views.get_cart_api, name='get_cart_api'),
    path('cart/add/', views.add_to_cart_api, name='add_to_cart_api'),
    path('cart/update/', views.update_cart_quantity_api, name='update_cart_quantity_api'),
    path('cart/delete/<int:cart_id>/', views.remove_from_cart_api, name='remove_from_cart_api'),
    path('checkout/', views.checkout_api, name='checkout_api'),
    path('orders/user/<int:user_id>/', views.user_orders_api, name='user_orders_api'),
    path('orders/cancel/', views.cancel_order_api, name='cancel_order_api'),
    path('orders/admin-update-status/', views.admin_update_order_status_api, name='admin_update_order_status_api'),
    path('orders/all/', views.admin_all_orders_api, name='admin_all_orders_api'),

    # ==========================================================================
    # 4. AI & TÌM KIẾM TƯƠNG TỰ
    # ==========================================================================
    path('similar/<int:product_id>/', views.get_similar_products_api, name='api_similar_products'),
    path('recommend/deep-ai/<int:user_id>/', views.recommend_deep_ai_api, name='api_recommend_deep_ai'),
]