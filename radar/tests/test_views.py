"""Testes das views, filtros avançados, itens sob demanda, triagem, PCA, DSO e admin."""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from radar import views
from radar.models import Contratacao, ItemContratacao, Municipio, Orgao, PCAItem


class TestListagemEFiltros(TestCase):
    def test_lista_vazia_responde_200_e_mostra_botao_atualizar(self):
        resp = self.client.get(reverse("contratacao_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse("atualizar_base"))
        self.assertContains(resp, "Atualizar base")

    def test_filtro_por_texto(self):
        Contratacao.objects.create(
            numero_controle_pncp="A-1", modalidade_codigo=6, objeto="café torrado"
        )
        Contratacao.objects.create(
            numero_controle_pncp="B-1", modalidade_codigo=6, objeto="obra de engenharia"
        )
        resp = self.client.get(reverse("contratacao_list"), {"q": "café"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "A-1")
        self.assertNotContains(resp, "B-1")

    def test_filtros_relevante_anel_prioritario_teto_e_triagem(self):
        mun_anel = Municipio.objects.create(
            codigo_ibge="2927408", nome="Salvador", polo="RMS", no_anel=True
        )
        org_prio = Orgao.objects.create(
            nome="UNEB", cnpj="14485841000140", prioritario=True, familia_codigo="75.10"
        )
        Contratacao.objects.create(
            numero_controle_pncp="ALVO-1",
            modalidade_codigo=8,
            objeto="Aquisição de café",
            municipio=mun_anel,
            orgao=org_prio,
            valor_estimado=Decimal("30000.00"),
            relevante=True,
            familia_codigo="89.55",
            score=Decimal("88.5"),
            data_abertura=timezone.now() + timezone.timedelta(days=2),
            status="Divulgada no PNCP",
        )
        Contratacao.objects.create(
            numero_controle_pncp="DESC-2",
            modalidade_codigo=6,
            objeto="Pavimentação asfáltica",
            valor_estimado=Decimal("500000.00"),
            relevante=False,
            triagem_status="descartada",
            status="Homologada",
        )
        resp = self.client.get(
            reverse("contratacao_list"),
            {
                "relevante": "1",
                "no_anel": "1",
                "prioritario": "1",
                "ate_teto": "1",
                "abertas": "1",
                "triagem": "pendentes",
                "polo": "RMS",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ALVO-1")
        self.assertNotContains(resp, "DESC-2")

    def test_detalhe_com_barra_no_numero_controle(self):
        c = Contratacao.objects.create(
            numero_controle_pncp="13646740000141-1-000069/2026",
            modalidade_codigo=6,
            objeto="aquisição de café",
        )
        list_resp = self.client.get(reverse("contratacao_list"))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, c.numero_controle_pncp)

        detail_resp = self.client.get(
            reverse("contratacao_detail", args=[c.numero_controle_pncp])
        )
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, c.objeto)


class TestAcoesDetalheEPages(TestCase):
    def test_buscar_itens_sob_demanda(self):
        c = Contratacao.objects.create(
            numero_controle_pncp="13646740000141-1-000069/2026",
            modalidade_codigo=6,
            objeto="aquisição de água",
        )

        def fake_coletar(obj):
            ItemContratacao.objects.create(
                contratacao=obj, numero_item=1, descricao="Água mineral 20L"
            )
            return 1

        with patch("radar.views.coletar_itens_contratacao", side_effect=fake_coletar):
            resp = self.client.post(
                reverse("buscar_itens_contratacao", args=[c.numero_controle_pncp]),
                follow=True,
            )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "1 item(ns) carregado(s)")
        self.assertContains(resp, "Água mineral 20L")

    def test_atualizar_triagem(self):
        User = get_user_model()
        socio = User.objects.create_user("socio", password="x")
        c = Contratacao.objects.create(
            numero_controle_pncp="13646740000141-1-000070/2026",
            modalidade_codigo=8,
            objeto="aquisição de papel A4",
        )
        resp = self.client.post(
            reverse("atualizar_triagem", args=[c.numero_controle_pncp]),
            {
                "triagem_status": "participar",
                "responsavel": str(socio.id),
                "observacoes": "Margem estimada 18%",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        c.refresh_from_db()
        self.assertEqual(c.triagem_status, "participar")
        self.assertEqual(c.responsavel_id, socio.id)
        self.assertEqual(c.observacoes, "Margem estimada 18%")

    def test_pca_list_e_municipios_list_respondem_200(self):
        Municipio.objects.create(
            codigo_ibge="2927408",
            nome="Salvador",
            polo="RMS",
            no_anel=True,
            dso_mediana=Decimal("5.0"),
        )
        PCAItem.objects.create(
            chave_item="PCA-1:1",
            ano=2026,
            orgao_nome="SEC-BA",
            descricao="Café torrado",
            relevante=True,
            familia_codigo="89.55",
        )
        resp_pca = self.client.get(reverse("pca_list"), {"relevante": "1"})
        self.assertEqual(resp_pca.status_code, 200)
        self.assertContains(resp_pca, "Café torrado")

        resp_mun = self.client.get(reverse("municipios_list"), {"risco": "baixo"})
        self.assertEqual(resp_mun.status_code, 200)
        self.assertContains(resp_mun, "Salvador")


class TestAtualizarBase(TestCase):
    def test_get_nao_permitido(self):
        resp = self.client.get(reverse("atualizar_base"))
        self.assertEqual(resp.status_code, 405)

    def test_post_dispara_coleta_em_background_e_redireciona(self):
        def fake_iniciar(dias):
            views._COLETA_LOCK.release()
            return dias

        with patch("radar.views._iniciar_coleta_async", side_effect=fake_iniciar) as mock_bg:
            resp = self.client.post(reverse("atualizar_base"), {"dias": "15"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        mock_bg.assert_called_once_with(15)
        self.assertContains(resp, "Atualização da base iniciada em segundo plano")

    def test_post_bloqueia_quando_ja_ha_coleta_em_andamento(self):
        self.assertTrue(views._COLETA_LOCK.acquire(blocking=False))
        try:
            resp = self.client.post(reverse("atualizar_base"), {"dias": "7"}, follow=True)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "Já existe uma atualização em andamento")
            self.assertContains(resp, "Atualizando PNCP...")
        finally:
            views._COLETA_LOCK.release()


class TestAdmin(TestCase):
    def setUp(self):
        User = get_user_model()
        user = User.objects.create_superuser("admin", "admin@example.com", "secret")
        self.client.force_login(user)

    def test_admin_changelists_respondem_200(self):
        Municipio.objects.create(codigo_ibge="2927408", nome="Salvador", polo="RMS")
        Orgao.objects.create(nome="Secretaria Teste", esfera="estadual")
        Contratacao.objects.create(
            numero_controle_pncp="13646740000141-1-000069/2026",
            modalidade_codigo=6,
            objeto="café torrado",
        )
        for url in (
            "/admin/radar/municipio/",
            "/admin/radar/orgao/",
            "/admin/radar/contratacao/",
            "/admin/radar/pcaitem/",
            "/admin/radar/alerta/",
        ):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
