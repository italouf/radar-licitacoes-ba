"""Testes de dedupe, alerta e valor suspeito (com notificador falso)."""
from django.test import TestCase

from radar.models import Alerta, Contratacao, Municipio
from radar.services.radar import processar_contratacao


class NotificadorFalso:
    def __init__(self):
        self.enviados = []
        self.chat_id = "123"

    def enviar(self, texto):
        self.enviados.append(texto)
        return True, None


BASE = {
    "numeroControlePNCP": "12345678000199-1-000001/2026",
    "objetoCompra": "Aquisição de café torrado para a secretaria",
    "codigoModalidadeContratacao": 6,
    "valorTotalEstimado": 10000,
    "dataPublicacaoPncp": "2026-12-01",
    "dataAberturaProposta": "2026-12-10T10:00:00",
    "situacaoCompra": "Divulgada no PNCP",
}


class TestDedupe(TestCase):
    def test_segunda_coleta_nao_duplica(self):
        notif = NotificadorFalso()
        _, criado1, _ = processar_contratacao(dict(BASE), notifier=notif)
        _, criado2, _ = processar_contratacao(dict(BASE), notifier=notif)
        self.assertTrue(criado1)
        self.assertFalse(criado2)
        self.assertEqual(Contratacao.objects.count(), 1)

    def test_numero_controle_unico_no_banco(self):
        Contratacao.objects.create(
            numero_controle_pncp="X-1", modalidade_codigo=6, objeto="x"
        )
        with self.assertRaises(Exception):
            Contratacao.objects.create(
                numero_controle_pncp="X-1", modalidade_codigo=6, objeto="y"
            )

    def test_alerta_criado_uma_vez_para_nova_contratacao_relevante(self):
        notif = NotificadorFalso()
        _, _, alerta = processar_contratacao(dict(BASE), notifier=notif)
        self.assertTrue(alerta)
        self.assertEqual(Alerta.objects.count(), 1)
        self.assertEqual(len(notif.enviados), 1)
        self.assertTrue(Alerta.objects.first().enviado)

    def test_sem_alerta_fora_do_filtro(self):
        notif = NotificadorFalso()
        raw = dict(BASE, objetoCompra="Contratação de obra de engenharia")
        _, _, alerta = processar_contratacao(raw, notifier=notif)
        self.assertFalse(alerta)
        self.assertEqual(Alerta.objects.count(), 0)

    def test_valor_suspeito_sinalizado_nao_apagado(self):
        notif = NotificadorFalso()
        raw = dict(BASE, valorTotalEstimado=2_000_000_000)
        obj, _, _ = processar_contratacao(raw, notifier=notif)
        self.assertTrue(obj.valor_suspeito)
        self.assertEqual(Contratacao.objects.count(), 1)

    def test_municipio_fora_do_anel_nao_alerta(self):
        Municipio.objects.create(
            codigo_ibge="2900000", nome="Fora do Anel", no_anel=False
        )
        notif = NotificadorFalso()
        raw = dict(BASE, codigoIbgeMunicipio="2900000", municipio="Fora do Anel")
        obj, _, alerta = processar_contratacao(raw, notifier=notif)
        self.assertTrue(obj.fora_do_anel)
        self.assertFalse(alerta)
