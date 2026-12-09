"""Teste da listagem, detalhe, atualização manual e admin (smoke tests de views + filtros)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from radar import views
from radar.models import ColetaLog, Contratacao, Municipio, Orgao


class TestListagem(TestCase):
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
        ):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
