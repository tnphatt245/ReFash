from django.urls import path
from . import views

urlpatterns = [
    path('check-username/', views.check_username_api, name='api_check_username'),
    path('register/', views.register_api, name='api_register'),
    path('login/', views.login_api, name='api_login'),
    path('onboarding/', views.onboarding_api, name='api_onboarding'),
    path('profile/<int:user_id>/', views.user_profile_api, name='api_user_profile'),
]