from django.urls import path, include
from . import views, session_views, avatar_views, email_otp_views

urlpatterns = [
    path('oauth/', include('auth_app.oauth_urls')),
    path('email-otp/config/', email_otp_views.email_otp_config, name='email_otp_config'),
    path('email-otp/signup/request/', email_otp_views.request_signup_otp, name='request_signup_otp'),
    path('email-otp/reset/request/', email_otp_views.request_reset_otp, name='request_reset_otp'),
    path('email-otp/reset/complete/', email_otp_views.complete_password_reset, name='complete_password_reset'),
    path('register/', views.register, name='register'),
    path('login/', views.login, name='login'),
    path('token/refresh/', session_views.LockedTokenRefreshView.as_view(), name='token_refresh'),
    path('logout/', session_views.logout, name='logout'),
    path('profile/', views.profile, name='profile'),
    path('profile/avatar/', avatar_views.profile_avatar, name='profile_avatar'),
    path('users/<str:username>/avatar/', avatar_views.user_avatar, name='user_avatar'),
    path('users/<str:username>/', views.public_profile, name='public_profile'),
    path('users/<str:username>/follow/', views.toggle_follow, name='toggle_follow'),
    path('users/<str:username>/follow-status/', views.follow_status, name='follow_status'),
    path('notifications/', views.notifications, name='notifications'),
    path('notifications/internal/', views.internal_comment_notification, name='internal_comment_notification'),
    path('notifications/read/', views.mark_notifications_read, name='mark_notifications_read'),
]
