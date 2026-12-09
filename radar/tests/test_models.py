"""Testes de dedupe, classificação de família, órgãos, score, atualização e alertas."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from radar.models import Alerta, Contratacao, Municipio, Orgao
from radar.services.notify import formatar_alerta
from radar.services.radar import classificar_texto, processar_contratacao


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


class TestClassificacaoEScore(TestCase):
    def test_classifica_familia_composta_sem_falso_positivo_de_papel(self):
        rel, fam, kws = classificar_texto("Aquisição de papel higiênico folha dupla")
        self.assertTrue(rel)
        self.assertEqual(fam, "85.40")
        self.assertIn("PAPEL HIGIENICO", kws)
        self.assertNotIn("PAPEL", kws)

    def test_classifica_prioridade_entre_familias(self):
        rel, fam, _ = classificar_texto("Aquisição de papel A4 e café torrado")
        self.assertTrue(rel)
        self.assertEqual(fam, "89.55")

    def test_dso_e_teto_dispensa_influenciam_score(self):
        bom_pagador = Municipio.objects.create(
            codigo_ibge="2927408",
            nome="Salvador",
            polo="RMS",
            no_anel=True,
            distancia_km=Decimal("0.0"),
            dso_mediana=Decimal("1.0"),
            dso_status="publicado",
        )
        mau_pagador = Municipio.objects.create(
            codigo_ibge="2909802",
            nome="Cruz das Almas",
            polo="Recôncavo",
            no_anel=True,
            distancia_km=Decimal("146.0"),
            dso_mediana=Decimal("50.0"),
            dso_status="publicado",
        )
        notif = NotificadorFalso()
        c_bom, _, _ = processar_contratacao(
            dict(
                BASE,
                numeroControlePNCP="12345678000199-1-000010/2026",
                codigoModalidadeContratacao=8,
                valorTotalEstimado=25000,
                codigoIbgeMunicipio=bom_pagador.codigo_ibge,
            ),
            notifier=notif,
        )
        c_alto_dso, _, _ = processar_contratacao(
            dict(
                BASE,
                numeroControlePNCP="12345678000199-1-000011/2026",
                codigoModalidadeContratacao=6,
                valorTotalEstimado=250000,
                codigoIbgeMunicipio=mau_pagador.codigo_ibge,
            ),
            notifier=notif,
        )
        self.assertEqual(c_bom.familia_codigo, "89.55")
        self.assertTrue(c_bom.relevante)
        self.assertGreater(c_bom.score, c_alto_dso.score)
        alerta_txt = formatar_alerta(c_alto_dso)
        self.assertIn("DSO 50d", alerta_txt)
        self.assertIn("89.55", alerta_txt)
        self.assertIn("Cruz das Almas", alerta_txt)


class TestDedupeEAtualizacao(TestCase):
    def test_segunda_coleta_nao_duplica_e_atualiza_mutaveis_preservando_triagem(self):
        User = get_user_model()
        socio = User.objects.create_user("socio1", password="x")
        notif = NotificadorFalso()

        c1, criado1, _ = processar_contratacao(dict(BASE), notifier=notif)
        self.assertTrue(criado1)
        self.assertEqual(c1.familia_codigo, "89.55")

        c1.triagem_status = "participar"
        c1.responsavel = socio
        c1.observacoes = "Cotar com fornecedor local"
        c1.save()

        raw_atualizado = dict(
            BASE,
            situacaoCompra="Homologada",
            valorTotalHomologado=9200,
        )
        c2, criado2, _ = processar_contratacao(raw_atualizado, notifier=notif)
        self.assertFalse(criado2)
        self.assertEqual(Contratacao.objects.count(), 1)
        self.assertEqual(c2.status, "Homologada")
        self.assertEqual(c2.valor_homologado, Decimal("9200.00"))
        # Triagem preservada
        self.assertEqual(c2.triagem_status, "participar")
        self.assertEqual(c2.responsavel_id, socio.id)
        self.assertEqual(c2.observacoes, "Cotar com fornecedor local")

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
        obj, _, alerta = processar_contratacao(raw, notifier=notif)
        self.assertFalse(alerta)
        self.assertFalse(obj.relevante)
        self.assertEqual(obj.familia_codigo, "")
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

    def test_casa_multiplos_orgaos_seedados_com_mesmo_cnpj_sem_integrity_error(self):
        s1 = Orgao.objects.create(
            ug_fiplan="0003 - DIRETORIA GERAL DO FESBA",
            nome="0003 - Diretoria Geral do FESBA",
            familia_codigo="75.10",
            prioritario=True,
            familias_alvo="75.10",
        )
        s2 = Orgao.objects.create(
            ug_fiplan="0003 - DIRETORIA GERAL DO FESBA",
            nome="0003 - Diretoria Geral do FESBA",
            familia_codigo="89.55",
            prioritario=True,
            familias_alvo="89.55",
        )
        Orgao.objects.create(
            nome="FUNDO ESTADUAL DE SAUDE DO ESTADO DA BAHIA",
            cnpj="05816630000152",
            esfera="estadual",
        )
        notif = NotificadorFalso()
        raw = dict(
            BASE,
            orgaoEntidade={
                "razaoSocial": "FUNDO ESTADUAL DE SAUDE DO ESTADO DA BAHIA",
                "cnpj": "05816630000152",
            },
            unidadeOrgao={"nomeUnidade": "FUNDO ESTADUAL DE SAUDE - HOSPITAL COUTO MAIA"},
        )
        obj, _, alerta = processar_contratacao(raw, notifier=notif)
        self.assertTrue(alerta)
        self.assertTrue(obj.orgao.prioritario)
        self.assertIn("89.55", obj.orgao.familias_alvo)
        self.assertIn("75.10", obj.orgao.familias_alvo)
        s1.refresh_from_db()
        s2.refresh_from_db()
        self.assertEqual(s1.orgao_canonico_id, obj.orgao_id)
        self.assertEqual(s2.orgao_canonico_id, obj.orgao_id)
