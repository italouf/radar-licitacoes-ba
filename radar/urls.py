from django.urls import path

from . import views

urlpatterns = [
    path("", views.contratacao_list, name="contratacao_list"),
    path("atualizar/", views.atualizar_base, name="atualizar_base"),
    path(
        "contratacao/<path:numero_controle>/",
        views.contratacao_detail,
        name="contratacao_detail",
    ),
]
