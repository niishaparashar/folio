from django.urls import path
from . import views, session_views

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.login, name='login'),
    path('token/refresh/', session_views.LockedTokenRefreshView.as_view(), name='token_refresh'),
    path('logout/', session_views.logout, name='logout'),
    path('profile/', views.profile, name='profile'),
    path('users/<str:username>/', views.public_profile, name='public_profile'),
    path('users/<str:username>/follow/', views.toggle_follow, name='toggle_follow'),
    path('users/<str:username>/follow-status/', views.follow_status, name='follow_status'),
    path('notifications/', views.notifications, name='notifications'),
    path('notifications/internal/', views.internal_comment_notification, name='internal_comment_notification'),
    path('notifications/read/', views.mark_notifications_read, name='mark_notifications_read'),
]
