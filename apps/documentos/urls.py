from django.urls import path

from . import views

app_name = 'documentos'

urlpatterns = [
    path('proyecto/<int:pk>/srs/', views.srs, name='srs'),
]
