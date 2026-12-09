from django.urls import path

from . import views

urlpatterns = [
    path("healthz/", views.healthz, name="healthz"),
    path("", views.contratacao_list, name="contratacao_list"),
    path("atualizar/", views.atualizar_base, name="atualizar_base"),
    path("atualizar-tcm/", views.atualizar_tcm, name="atualizar_tcm"),
    path("pca/", views.pca_list, name="pca_list"),
    path("pca/coletar/", views.coletar_pca_view, name="coletar_pca"),
    path("municipios/", views.municipios_list, name="municipios_list"),
    path(
        "contratacao/<path:numero_controle>/itens/",
        views.buscar_itens_contratacao,
        name="buscar_itens_contratacao",
    ),
    path(
        "contratacao/<path:numero_controle>/triagem/",
        views.atualizar_triagem,
        name="atualizar_triagem",
    ),
    path(
        "contratacao/<path:numero_controle>/",
        views.contratacao_detail,
        name="contratacao_detail",
    ),
]
