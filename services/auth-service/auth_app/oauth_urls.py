from django.urls import path
from . import oauth_views

urlpatterns = [
    path('config/', oauth_views.config, name='oauth_config'),
    path('exchange/', oauth_views.exchange, name='oauth_exchange'),
    path('<str:provider>/start/', oauth_views.start, name='oauth_start'),
    path('<str:provider>/callback/', oauth_views.callback, name='oauth_callback'),
]
