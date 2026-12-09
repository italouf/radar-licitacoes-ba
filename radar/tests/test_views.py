"""Teste da listagem, detalhe e admin (smoke tests de views + filtros)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from radar.models import Contratacao, Municipio, Orgao


class TestListagem(TestCase):
    def test_lista_vazia_responde_200(self):
        resp = self.client.get(reverse("contratacao_list"))
        self.assertEqual(resp.status_code, 200)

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
