"""Teste da listagem (smoke test da view + filtros)."""
from django.test import TestCase
from django.urls import reverse

from radar.models import Contratacao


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
