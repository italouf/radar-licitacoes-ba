from django.contrib import admin

from .models import Alerta, ColetaLog, Contratacao, ItemContratacao, Municipio, Orgao, PCAItem


@admin.register(Municipio)
class MunicipioAdmin(admin.ModelAdmin):
    list_display = (
        "nome",
        "codigo_ibge",
        "polo",
        "no_anel",
        "ferry",
        "distancia_km",
        "dso_mediana",
        "dso_p90",
        "dso_status",
    )
    list_filter = ("polo", "no_anel", "ferry", "dso_status")
    search_fields = ("nome", "codigo_ibge")


@admin.action(description="Marcar selecionados como órgãos prioritários")
def marcar_prioritario(modeladmin, request, queryset):
    queryset.update(prioritario=True)


@admin.register(Orgao)
class OrgaoAdmin(admin.ModelAdmin):
    list_display = (
        "nome",
        "cnpj",
        "prioritario",
        "familia_codigo",
        "familias_alvo",
        "secretaria",
        "esfera",
        "orgao_canonico",
    )
    list_filter = ("prioritario", "esfera", "familia_codigo")
    search_fields = ("nome", "cnpj", "ug_fiplan", "secretaria", "aliases")
    raw_id_fields = ("orgao_canonico", "municipio")
    actions = [marcar_prioritario]


@admin.register(Contratacao)
class ContratacaoAdmin(admin.ModelAdmin):
    list_display = (
        "numero_controle_pncp",
        "score",
        "relevante",
        "familia_codigo",
        "triagem_status",
        "responsavel",
        "municipio",
        "modalidade_codigo",
        "valor_estimado",
        "valor_homologado",
        "data_abertura",
        "status",
    )
    list_filter = (
        "relevante",
        "triagem_status",
        "familia_codigo",
        "modalidade_codigo",
        "fonte",
        "fora_do_anel",
        "valor_suspeito",
    )
    list_editable = ("triagem_status",)
    search_fields = ("numero_controle_pncp", "objeto", "keywords_casadas")
    date_hierarchy = "data_publicacao"
    raw_id_fields = ("orgao", "municipio", "responsavel")


@admin.register(ItemContratacao)
class ItemContratacaoAdmin(admin.ModelAdmin):
    list_display = (
        "contratacao",
        "numero_item",
        "codigo_catmat",
        "descricao",
        "unidade",
        "quantidade",
        "valor_unitario",
        "valor_total",
    )
    search_fields = ("descricao", "codigo_catmat", "contratacao__numero_controle_pncp")


@admin.register(PCAItem)
class PCAItemAdmin(admin.ModelAdmin):
    list_display = (
        "ano",
        "orgao_nome",
        "orgao_cnpj",
        "familia_codigo",
        "relevante",
        "descricao",
        "valor_estimado",
        "data_desejada",
    )
    list_filter = ("ano", "relevante", "familia_codigo")
    search_fields = ("descricao", "orgao_cnpj", "orgao_nome", "classificacao_nome")


@admin.register(Alerta)
class AlertaAdmin(admin.ModelAdmin):
    list_display = ("contratacao", "tipo", "canal", "enviado", "enviado_em", "criado_em")
    list_filter = ("tipo", "canal", "enviado")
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
