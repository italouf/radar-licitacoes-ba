from django.urls import path

from . import views

urlpatterns = [
    path("", views.contratacao_list, name="contratacao_list"),
    path(
        "contratacao/<str:numero_controle>/",
        views.contratacao_detail,
        name="contratacao_detail",
    ),
]
