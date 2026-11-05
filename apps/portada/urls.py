from django.urls import path

from . import views

app_name = 'portada'

urlpatterns = [
    path('imagen/<int:pk>/', views.imagen, name='imagen'),
]
