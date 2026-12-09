"""Testes do filtro local --incluir/--excluir (semântica do pncp-cli)."""
from django.test import SimpleTestCase

from radar.services.pncp import filtrar, normalizar


class TestNormalizar(SimpleTestCase):
    def test_ignora_caixa_e_acento(self):
        self.assertEqual(normalizar("Café Torrado"), "cafe torrado")
        self.assertEqual(normalizar("PAPEL  HIGIÊNICO"), "papel higienico")


class TestFiltrar(SimpleTestCase):
    REGISTROS = [
        {"objetoCompra": "Aquisição de café torrado e moído"},
        {"objetoCompra": "Papel higiênico folha dupla"},
        {"objetoCompra": "Contratação de obra de engenharia"},
        {"objetoCompra": "Material de escritório: caneta e pasta"},
    ]

    def test_incluir_qualquer_termo(self):
        out = list(filtrar(self.REGISTROS, incluir=["cafe", "papel higienico"]))
        self.assertEqual(len(out), 2)

    def test_incluir_todos_os_termos(self):
        out = list(filtrar(self.REGISTROS, incluir=["papel", "higienico"], match="all"))
        self.assertEqual(len(out), 1)

    def test_termo_uma_palavra_casa_token_inteiro(self):
        # "rede" não casa "credenciamento" — aqui: "papel" não casa "papelaria".
        out = list(filtrar([{"objetoCompra": "Papelaria completa"}], incluir=["papel"]))
        self.assertEqual(out, [])

    def test_frase_casa_como_frase(self):
        out = list(filtrar(self.REGISTROS, incluir=["material de escritorio"]))
        self.assertEqual(len(out), 1)

    def test_excluir_descarta(self):
        out = list(filtrar(self.REGISTROS, incluir=["papel"], excluir=["higienico"]))
        self.assertEqual(out, [])
