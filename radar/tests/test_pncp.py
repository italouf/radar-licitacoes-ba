"""Testes dos clientes PNCP e TCM-BA com transporte simulado."""
from unittest.mock import Mock

import requests
from django.test import SimpleTestCase

from radar.models import Municipio
from radar.services.pncp import PNCPClient, _decompor_controle
from radar.services.tcm import TCMClient, normalizar_licitacao_tcm


class RespostaFalsa:
    def __init__(self, status=200, payload=None, content_type="application/json"):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = {"Content-Type": content_type}
        self.content = b"" if status == 204 else b"ok"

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
    def test_colecao_vazia_404_e_204_viram_lista_vazia(self):
        client = PNCPClient(
            session=sessao_com([RespostaFalsa(status=404), RespostaFalsa(status=204)]),
            pausa=0,
        )
        self.assertEqual(list(client.iter_contratacoes("2026-12-01", "2026-12-07", 6)), [])
        self.assertEqual(list(client.iter_pca("2026-12-01", "2026-12-07", cnpjs=["123"])), [])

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
        self.assertEqual(client.session.get.call_count, 2)

    def test_decompor_controle_real_e_legado(self):
        self.assertEqual(
            _decompor_controle("10764307000112-1-000341/2026"),
            ("10764307000112", "2026", "341"),
        )
        self.assertEqual(
            _decompor_controle("12345678000199-2026-5"),
            ("12345678000199", "2026", "5"),
        )

    def test_detalhe_contratacao_trata_itens_como_lista_direta(self):
        detalhe_payload = {"numeroControlePNCP": "10764307000112-1-000341/2026"}
        itens_payload = [
            {"numeroItem": 1, "descricao": "Café torrado 500g", "quantidade": 100}
        ]
        client = PNCPClient(
            session=sessao_com([
                RespostaFalsa(payload=detalhe_payload),
                RespostaFalsa(payload=itens_payload),
            ]),
            pausa=0,
        )
        detalhe, itens = client.detalhe_contratacao("10764307000112-1-000341/2026")
        self.assertEqual(detalhe["numeroControlePNCP"], "10764307000112-1-000341/2026")
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["descricao"], "Café torrado 500g")
        urls = [c.args[0] for c in client.session.get.call_args_list]
        self.assertIn("/orgaos/10764307000112/compras/2026/341", urls[0])
        self.assertTrue(urls[1].endswith("/orgaos/10764307000112/compras/2026/341/itens"))


class TestTCMClientENormalizacao(SimpleTestCase):
    def test_tcm_rejeita_data_absurda_e_traduz_modalidade(self):
        mun = Municipio(codigo_ibge="2929750", nome="Saubara", polo="Recôncavo", no_anel=True)
        payload = normalizar_licitacao_tcm(
            {
                "nuProcessoAquisicao": "123",
                "nuEdital": "010/2026",
                "cdModalidade": 33,
                "dsObjeto": "Aquisição de material de escritório",
                "dtAberturaProposta": "7202-05-01",
                "dtPublicacao": "2026-12-01",
                "vlProcessoAquisicao": 45000.0,
            },
            mun,
            "Prefeitura Municipal de Saubara",
        )
        self.assertEqual(payload["numeroControlePNCP"], "tcm:2929750:123:010/2026")
        self.assertEqual(payload["codigoModalidadeContratacao"], 6)
        self.assertIsNone(payload["dataAberturaProposta"])
        self.assertIsNotNone(payload["dataPublicacaoPncp"])

    def test_tcm_client_entidades_e_licitacoes(self):
        client = TCMClient(
            session=sessao_com([
                RespostaFalsa(payload=[{"cd_Unidade": 364, "nm_Unidade": "Prefeitura"}]),
                RespostaFalsa(payload=[{"nuProcessoAquisicao": "1"}]),
            ]),
            pausa=0,
        )
        self.assertEqual(client.entidades("2929750")[0]["cd_Unidade"], 364)
        self.assertEqual(client.licitacoes(364, ano=2026, mes=12)[0]["nuProcessoAquisicao"], "1")
