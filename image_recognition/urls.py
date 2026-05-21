from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from classifier import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.index, name='index'),
    path('feedback/', views.feedback, name='feedback'),
    path('rename-session/', views.rename_session, name='rename_session'),
    path('delete-session/', views.delete_session, name='delete_session'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
