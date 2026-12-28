from django.urls import path
from .views import RegisterAPIView, LoginAPIView, LogoutAPIView, MeAPIView, UsersCountAPIView

urlpatterns = [
    path("register/", RegisterAPIView.as_view(), name="auth-register"),
    path("login/", LoginAPIView.as_view(), name="auth-login"),
    path("logout/", LogoutAPIView.as_view(), name="auth-logout"),
    path("me/", MeAPIView.as_view(), name="auth-me"),
    path("status/", UsersCountAPIView.as_view(), name="auth-status"),
]
