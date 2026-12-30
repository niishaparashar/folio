from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_posts, name='get_posts'),
    path('create/', views.create_post, name='create_post'),
    path('drafts/', views.drafts, name='drafts'),
    path('drafts/<int:pk>/', views.draft_detail, name='draft_detail'),
    path('drafts/<int:pk>/publish/', views.publish_draft, name='publish_draft'),
    path('notifications/', views.notifications, name='notifications'),
    path('notifications/read/', views.mark_notifications_read, name='mark_notifications_read'),
    path('<int:pk>/', views.post_detail, name='post_detail'),
    path('<int:pk>/like/', views.toggle_like, name='toggle_like'),
]
