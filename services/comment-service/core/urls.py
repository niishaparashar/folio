
from django.contrib import admin
from django.urls import path, include
from .health import readiness

urlpatterns = [
    path("healthz/", readiness, name="healthz"),
    path('admin/', admin.site.urls),
    path('api/comments/', include('comments.urls')),
]
