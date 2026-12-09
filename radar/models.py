"""Modelos do radar.

Dedupe: a identidade de uma contratação é o numeroControlePNCP
(`numeroControlePNCP`, único). Itens e resultados usam a chave composta
(numeroControlePNCP, numeroItem / sequencialDocumento) — mesma regra do
pncp-cli (at-least-once por página: re-coleta não pode duplicar).
"""
from django.db import models

from .constants import FAMILIAS_ALVO, MODALIDADES


class Municipio(models.Model):
    codigo_ibge = models.CharField("código IBGE", max_length=7, unique=True)
    nome = models.CharField(max_length=120)
    polo = models.CharField(max_length=60, blank=True)
    no_anel = models.BooleanField("no anel de 200 km", default=True)
    ferry = models.BooleanField("acesso por ferry", default=False)
    distancia_km = models.DecimalField(
        "distância rodoviária de Salvador (km)",
        max_digits=7, decimal_places=1, null=True, blank=True,
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name_plural = "municípios"

    def __str__(self):
        return f"{self.nome} ({self.codigo_ibge})"


class Orgao(models.Model):
    ESFERA_CHOICES = [
        ("estadual", "Estadual"),
        ("municipal", "Municipal"),
        ("federal", "Federal"),
        ("outra", "Outra"),
    ]

    nome = models.CharField(max_length=255)
    cnpj = models.CharField(max_length=18, blank=True, null=True, unique=True)
    ug_fiplan = models.CharField(
        "UG FIPLAN (órgãos estaduais)", max_length=20, blank=True
    )
    secretaria = models.CharField(max_length=255, blank=True)
    esfera = models.CharField(max_length=20, choices=ESFERA_CHOICES, default="estadual")
    familia_codigo = models.CharField(
        "família SIMPAS de interesse", max_length=10, blank=True,
        choices=[(k, f"{k} — {v['nome']}") for k, v in FAMILIAS_ALVO.items()],
    )
    municipio = models.ForeignKey(
        Municipio, on_delete=models.SET_NULL, null=True, blank=True
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name_plural = "órgãos"
        constraints = [
            models.UniqueConstraint(
                fields=["ug_fiplan", "familia_codigo"],
                name="uniq_orgao_ug_familia",
                condition=models.Q(ug_fiplan__gt=""),
            )
        ]

    def __str__(self):
        return self.nome


class Contratacao(models.Model):
    FONTE_CHOICES = [("pncp", "PNCP"), ("tcm", "TCM-BA")]

    numero_controle_pncp = models.CharField(
        "número de controle PNCP", max_length=60, unique=True,
        help_text="Formato CNPJ-ano-sequencial. É a chave de dedupe.",
    )
    orgao = models.ForeignKey(
        Orgao, on_delete=models.SET_NULL, null=True, blank=True
    )
    municipio = models.ForeignKey(
        Municipio, on_delete=models.SET_NULL, null=True, blank=True
    )
    modalidade_codigo = models.PositiveSmallIntegerField("modalidade (código PNCP)")
    objeto = models.TextField()
    valor_estimado = models.DecimalField(
        max_digits=16, decimal_places=2, null=True, blank=True
    )
    valor_homologado = models.DecimalField(
        max_digits=16, decimal_places=2, null=True, blank=True
    )
    data_publicacao = models.DateField(null=True, blank=True)
    data_abertura = models.DateTimeField(
        "abertura das propostas", null=True, blank=True
    )
    data_encerramento = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=80, blank=True)
    fonte = models.CharField(max_length=10, choices=FONTE_CHOICES, default="pncp")
    familia_codigo = models.CharField(max_length=10, blank=True)
    link_pncp = models.URLField(blank=True)
    fora_do_anel = models.BooleanField(
        default=False,
        help_text="True quando o município não está na lista do anel.",
    )
    valor_suspeito = models.BooleanField(
        default=False,
        help_text="Valor estimado implausível (> R$ 1 bi ou > 50x o homologado). "
        "Sinaliza, não apaga — regra do nicho-municipal.",
    )
    raw = models.JSONField("payload bruto do PNCP", default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_publicacao", "-criado_em"]
        verbose_name_plural = "contratações"

    def __str__(self):
        return f"{self.numero_controle_pncp} — {self.objeto[:60]}"

    @property
    def modalidade_nome(self):
        return MODALIDADES.get(self.modalidade_codigo, f"Modalidade {self.modalidade_codigo}")


class ItemContratacao(models.Model):
    contratacao = models.ForeignKey(
        Contratacao, on_delete=models.CASCADE, related_name="itens"
    )
    numero_item = models.PositiveIntegerField()
    descricao = models.TextField()
    unidade = models.CharField(max_length=30, blank=True)
    quantidade = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    valor_unitario = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    valor_total = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    codigo_catmat = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["numero_item"]
        verbose_name_plural = "itens de contratação"
        constraints = [
            models.UniqueConstraint(
                fields=["contratacao", "numero_item"],
                name="uniq_item_contratacao_numero",
            )
        ]

    def __str__(self):
        return f"Item {self.numero_item} de {self.contratacao.numero_controle_pncp}"


class PCAItem(models.Model):
    """Item do Plano de Contratações Anual (demanda futura declarada).

    O payload bruto é guardado inteiro: o schema do PCA muda entre versões
    da API e a leitura não pode quebrar por causa de um campo novo.
    """

    orgao_cnpj = models.CharField(max_length=18, blank=True)
    ano = models.PositiveSmallIntegerField()
    descricao = models.TextField(blank=True)
    valor_estimado = models.DecimalField(
        max_digits=16, decimal_places=2, null=True, blank=True
    )
    raw = models.JSONField("payload bruto do PCA", default=dict)
    coletado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ano", "orgao_cnpj"]
        verbose_name_plural = "itens do PCA"

    def __str__(self):
        return f"PCA {self.ano} — {self.orgao_cnpj or 'órgão não identificado'}"


class Alerta(models.Model):
    """Notificação gerada para uma contratação nova que casou com o filtro.

    Um Alerta é criado no máximo uma vez por contratação + canal; o envio
    em si é registrado aqui (enviado / erro), separado da decisão de alertar.
    """

    CANAL_CHOICES = [("telegram", "Telegram")]

    contratacao = models.ForeignKey(
        Contratacao, on_delete=models.CASCADE, related_name="alertas"
    )
    canal = models.CharField(max_length=20, choices=CANAL_CHOICES, default="telegram")
    destinatario = models.CharField(
        "chat_id / destinatário", max_length=80, blank=True
    )
    texto = models.TextField()
    enviado = models.BooleanField(default=False)
    enviado_em = models.DateTimeField(null=True, blank=True)
    erro = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["contratacao", "canal"],
                name="uniq_alerta_contratacao_canal",
            )
        ]

    def __str__(self):
        status = "enviado" if self.enviado else "pendente"
        return f"Alerta {status} — {self.contratacao.numero_controle_pncp}"


class ColetaLog(models.Model):
    """Registro de cada execução do poll_pncp (checkpoint + auditoria)."""

    fonte = models.CharField(max_length=20, default="pncp")
    inicio = models.DateTimeField(auto_now_add=True)
    data_inicial = models.DateField(null=True, blank=True)
    data_final = models.DateField(null=True, blank=True)
    modalidades = models.CharField(max_length=60, blank=True)
    registros_recebidos = models.PositiveIntegerField(default=0)
    registros_novos = models.PositiveIntegerField(default=0)
    registros_ignorados = models.PositiveIntegerField(default=0)
    alertas_criados = models.PositiveIntegerField(default=0)
    erros = models.TextField(blank=True)
    checkpoint = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-inicio"]
        verbose_name_plural = "logs de coleta"

    def __str__(self):
        return f"Coleta {self.fonte} {self.inicio:%d/%m/%Y %H:%M} — {self.registros_novos} novos"
