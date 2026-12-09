"""Testes do cliente PNCP com transporte simulado (nenhum toca a rede)."""
from unittest.mock import Mock

import requests
from django.test import SimpleTestCase

from radar.services.pncp import PNCPClient


class RespostaFalsa:
    def __init__(self, status=200, payload=None, content_type="application/json"):
        self.status_code = status
        self._payload = payload or {}
        self.headers = {"Content-Type": content_type}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def sessao_com(respostas):
    sessao = Mock()
    sessao.headers = {}
    sessao.get.side_effect = respostas
    return sessao


class TestPNCPClient(SimpleTestCase):
    def test_colecao_vazia_404_vira_lista_vazia(self):
        client = PNCPClient(session=sessao_com([RespostaFalsa(status=404)]), pausa=0)
        out = list(client.iter_contratacoes("2026-12-01", "2026-12-07", 6))
        self.assertEqual(out, [])

    def test_paginacao_ate_o_fim(self):
        pag1 = {"data": [{"numeroControlePNCP": "A"}], "totalPaginas": 2}
        pag2 = {"data": [{"numeroControlePNCP": "B"}], "totalPaginas": 2}
        client = PNCPClient(
            session=sessao_com([RespostaFalsa(payload=pag1), RespostaFalsa(payload=pag2)]),
            pausa=0,
        )
        out = list(client.iter_contratacoes("2026-12-01", "2026-12-07", 6))
        self.assertEqual([r["numeroControlePNCP"] for r in out], ["A", "B"])

    def test_429_e_retentado(self):
        pag = {"data": [{"numeroControlePNCP": "A"}], "totalPaginas": 1}
        resp429 = RespostaFalsa(status=429)
        resp429.headers = {"Content-Type": "application/json", "Retry-After": "0"}
        client = PNCPClient(
            session=sessao_com([resp429, RespostaFalsa(payload=pag)]), pausa=0
        )
        out = list(client.iter_contratacoes("2026-12-01", "2026-12-07", 6))
        self.assertEqual(len(out), 1)

    def test_janela_maior_que_365_dias_e_dividida(self):
        pag = {"data": [], "totalPaginas": 1}
        client = PNCPClient(session=sessao_com([RespostaFalsa(payload=pag)] * 3), pausa=0)
        out = list(client.iter_contratacoes("2025-01-01", "2026-06-30", 6))
        self.assertEqual(out, [])
        # 546 dias -> 2 janelas (365 + 181); a 3a resposta sobra sem uso.
        self.assertEqual(client.session.get.call_count, 2)
