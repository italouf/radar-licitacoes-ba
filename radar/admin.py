from django.contrib import admin

from .models import Alerta, ColetaLog, Contratacao, ItemContratacao, Municipio, Orgao, PCAItem


@admin.register(Municipio)
class MunicipioAdmin(admin.ModelAdmin):
    list_display = ("nome", "codigo_ibge", "polo", "no_anel", "ferry")
    list_filter = ("polo", "no_anel", "ferry")
    search_fields = ("nome", "codigo_ibge")


@admin.register(Orgao)
class OrgaoAdmin(admin.ModelAdmin):
    list_display = ("nome", "secretaria", "esfera", "familia_codigo", "municipio")
    list_filter = ("esfera", "familia_codigo")
    search_fields = ("nome", "cnpj", "ug_fiplan", "secretaria")


@admin.register(Contratacao)
class ContratacaoAdmin(admin.ModelAdmin):
    list_display = (
        "numero_controle_pncp",
        "municipio",
        "modalidade_codigo",
        "valor_estimado",
        "data_publicacao",
        "data_abertura",
        "status",
    )
    list_filter = ("modalidade_codigo", "fonte", "familia_codigo", "fora_do_anel", "valor_suspeito")
    search_fields = ("numero_controle_pncp", "objeto")
    date_hierarchy = "data_publicacao"


@admin.register(ItemContratacao)
class ItemContratacaoAdmin(admin.ModelAdmin):
    list_display = ("contratacao", "numero_item", "descricao", "quantidade", "valor_total")
    search_fields = ("descricao", "contratacao__numero_controle_pncp")


@admin.register(PCAItem)
class PCAItemAdmin(admin.ModelAdmin):
    list_display = ("ano", "orgao_cnpj", "descricao", "valor_estimado")
    list_filter = ("ano",)
    search_fields = ("descricao", "orgao_cnpj")


@admin.register(Alerta)
class AlertaAdmin(admin.ModelAdmin):
    list_display = ("contratacao", "canal", "enviado", "enviado_em", "criado_em")
    list_filter = ("canal", "enviado")
    search_fields = ("contratacao__numero_controle_pncp", "texto")


@admin.register(ColetaLog)
class ColetaLogAdmin(admin.ModelAdmin):
    list_display = (
        "inicio",
        "fonte",
        "registros_recebidos",
        "registros_novos",
        "alertas_criados",
    )
    list_filter = ("fonte",)
