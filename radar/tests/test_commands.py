"""Testes dos management commands (seed, load_municipios, import_dso, poll_tcm, resumo)."""
import json
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from radar.constants import MUNICIPIOS_SEED
from radar.management.commands.enviar_resumo_diario import gerar_e_enviar_resumo
from radar.models import Alerta, ColetaLog, Contratacao, Municipio, Orgao, PCAItem
from radar.services.radar import coletar_itens_contratacao, coletar_pca, coletar_pncp, reprocessar_base
from radar.services.tcm import coletar_tcm


class TestSeedAndLoadMunicipiosAndDSO(TestCase):
    def test_seed_usa_codigo_ibge_correto_de_santo_antonio_de_jesus(self):
        saj = next(m for m in MUNICIPIOS_SEED if m["nome"] == "Santo Antônio de Jesus")
        self.assertEqual(saj["codigo_ibge"], "2928703")

        call_command("seed")
        self.assertTrue(Municipio.objects.filter(codigo_ibge="2928703", no_anel=True).exists())
        self.assertFalse(Municipio.objects.filter(codigo_ibge="2928604").exists())
        self.assertEqual(Orgao.objects.filter(prioritario=True).count(), 45)

    def test_load_municipios_e_import_dso(self):
        Municipio.objects.create(
            codigo_ibge="2999999", nome="Antigo No Anel", polo="Outro", no_anel=True
        )
        conteudo = (
            "codigo_ibge;nome;polo;no_anel;ferry;distancia_km\n"
            "2927408;Salvador;RMS;true;false;0.0\n"
            "2909802;Cruz das Almas;Recôncavo;true;false;146.0\n"
            "2928703;Santo Antônio de Jesus;Recôncavo;true;false;180.2\n"
            "2916104;Itaparica;Recôncavo;false;true;37.3\n"
        )
        dso_csv = (
            "codigo_ibge,municipio,n_empenhos_pareados,dso_mediana,dso_p90,status_publicacao\n"
            "2909802,Cruz das Almas,120,50.0,95.0,publicado\n"
            "2927408,Salvador,12,2.0,5.0,dados insuficientes\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            caminho = Path(tmpdir) / "municipios.csv"
            caminho.write_text(conteudo, encoding="utf-8-sig")
            call_command("load_municipios", csv=str(caminho), limpar_anel=True)

            caminho_dso = Path(tmpdir) / "ranking_pagadores.csv"
            caminho_dso.write_text(dso_csv, encoding="utf-8-sig")
            call_command("import_dso", csv=str(caminho_dso))

        cruz = Municipio.objects.get(codigo_ibge="2909802")
        self.assertEqual(cruz.dso_mediana, Decimal("50.0"))
        self.assertEqual(cruz.dso_risco, "alto")

        ssa = Municipio.objects.get(codigo_ibge="2927408")
        # n < 30 ("dados insuficientes"): não publica mediana
        self.assertIsNone(ssa.dso_mediana)
        self.assertEqual(ssa.dso_status, "dados insuficientes")


class TestColetarPNCPCheckpointEItensEPCA(TestCase):
    def test_coleta_limpa_checkpoint_ao_concluir_e_roda_novamente(self):
        client = Mock()
        client.iter_contratacoes.return_value = iter([
            {
                "numeroControlePNCP": "12345678000199-1-000001/2026",
                "objetoCompra": "Aquisição de café torrado",
                "codigoModalidadeContratacao": 6,
            }
        ])
        with tempfile.TemporaryDirectory() as tmpdir:
            ckpt = Path(tmpdir) / "checkpoint.json"
            ckpt.write_text(
                json.dumps({"modalidade_6": "concluida"}), encoding="utf-8"
            )
            _, resumo1 = coletar_pncp(
                dias=1,
                modalidades=[6],
                checkpoint_path=str(ckpt),
                sem_alerta=True,
                client=client,
            )
            self.assertEqual(resumo1["recebidos"], 1)
            self.assertEqual(resumo1["novos"], 1)
            self.assertEqual(json.loads(ckpt.read_text(encoding="utf-8")), {})

            client.iter_contratacoes.return_value = iter([])
            _, resumo2 = coletar_pncp(
                dias=1,
                modalidades=[6],
                checkpoint_path=str(ckpt),
                sem_alerta=True,
                client=client,
            )
            self.assertEqual(resumo2["recebidos"], 0)
            self.assertEqual(Contratacao.objects.count(), 1)

    def test_coletar_itens_contratacao_salva_itens_e_atualiza_classificacao(self):
        from radar.services.pncp import PNCPClient

        c = Contratacao.objects.create(
            numero_controle_pncp="10764307000112-1-000341/2026",
            modalidade_codigo=6,
            objeto="Aquisição de suprimentos diversos",
        )
        fake_client = Mock(spec=PNCPClient)
        fake_client.detalhe_contratacao.return_value = (
            {"situacaoCompraNome": "Divulgada no PNCP"},
            [
                {
                    "numeroItem": 1,
                    "descricao": "Água mineral 20L sem gás",
                    "unidadeMedida": "UND",
                    "quantidade": 100,
                    "valorUnitarioEstimado": 15.5,
                    "valorTotal": 1550.0,
                    "catalogoCodigoItem": "445485",
                }
            ],
        )
        qtd = coletar_itens_contratacao(c, client=fake_client)
        c.refresh_from_db()
        self.assertEqual(qtd, 1)
        self.assertTrue(c.relevante)
        self.assertEqual(c.familia_codigo, "89.55")
        self.assertEqual(c.itens.first().codigo_catmat, "445485")

    def test_coletar_pca_desmembra_itens_idempotente(self):
        client = Mock()
        client.iter_pca.side_effect = lambda *a, **kw: iter([
            {
                "idPcaPncp": "PCA-001",
                "orgaoEntidadeCnpj": "13937065000100",
                "orgaoEntidadeRazaoSocial": "SECRETARIA DA EDUCACAO-SEC",
                "anoPca": 2026,
                "itens": [
                    {
                        "numeroItem": 1,
                        "descricaoItem": "Aquisição de papel A4 para escritórios",
                        "unidadeFornecimento": "RESMA",
                        "quantidadeEstimada": 500,
                        "valorTotal": 12500.0,
                        "dataDesejada": "2026-08-01",
                    }
                ],
            }
        ])
        coletar_pca(client=client, cnpjs=["13937065000100"])
        coletar_pca(client=client, cnpjs=["13937065000100"])
        self.assertEqual(PCAItem.objects.count(), 1)
        item = PCAItem.objects.first()
        self.assertTrue(item.relevante)
        self.assertEqual(item.familia_codigo, "75.10")

    def test_pca_falha_nao_derruba_coleta_principal(self):
        from requests.exceptions import HTTPError

        client = Mock()
        client.iter_contratacoes.return_value = iter([
            {
                "numeroControlePNCP": "12345678000199-1-000002/2026",
                "objetoCompra": "Aquisição de café torrado",
                "codigoModalidadeContratacao": 6,
            }
        ])
        client.iter_pca.side_effect = HTTPError(
            "403 Client Error: Forbidden for url: /api/consulta/v1/pca/atualizacao"
        )
        _, resumo = coletar_pncp(
            dias=1,
            modalidades=[6],
            pca=True,
            sem_alerta=True,
            client=client,
            checkpoint_path=None,
        )
        self.assertEqual(resumo["novos"], 1)
        self.assertEqual(resumo["pca_criados"], 0)
        log = ColetaLog.objects.first()
        self.assertIn("PCA indisponível", log.erros)


class TestPollTCMeResumoDiario(TestCase):
    def test_poll_tcm_salva_contratacao_e_log(self):
        Municipio.objects.create(
            codigo_ibge="2929750", nome="Saubara", polo="Recôncavo", no_anel=True
        )
        fake_tcm = Mock()
        fake_tcm.pausa = 0
        fake_tcm.entidades.return_value = [{"cd_Unidade": 364, "nm_Unidade": "Prefeitura de Saubara"}]
        fake_tcm.licitacoes.return_value = [
            {
                "nuProcessoAquisicao": "55",
                "nuEdital": "002/2026",
                "cdModalidade": 33,
                "dsObjeto": "Aquisição de café e açúcar para secretarias",
                "dtAberturaProposta": "2026-12-20",
                "dtPublicacao": "2026-12-08",
                "vlProcessoAquisicao": 22000.0,
            }
        ]
        log, resumo = coletar_tcm(
            apenas_sem_pncp=True,
            anos=[2026],
            meses=[12],
            sem_alerta=True,
            client=fake_tcm,
        )
        self.assertEqual(resumo["novos"], 1)
        self.assertEqual(log.fonte, "tcm")
        c = Contratacao.objects.get(fonte="tcm")
        self.assertEqual(c.familia_codigo, "89.55")
        self.assertTrue(c.relevante)

    def test_poll_tcm_comando_nao_derruba_no_resumo(self):
        resumo = {
            "municipios": 1,
            "recebidos": 5,
            "novos": 2,
            "alertas": 1,
            "ignorados": 0,
        }
        with patch("radar.management.commands.poll_tcm.coletar_tcm") as mock_coletar:
            mock_coletar.return_value = (Mock(), resumo)
            call_command("poll_tcm")
        mock_coletar.assert_called_once()

    def test_resumo_diario_envia_lembrete_d0_e_d1_sem_duplicar(self):
        agora = timezone.now()
        Contratacao.objects.create(
            numero_controle_pncp="A-HOJE",
            modalidade_codigo=8,
            objeto="Aquisição de café",
            familia_codigo="89.55",
            relevante=True,
            score=Decimal("88.0"),
            data_abertura=agora,
        )
        Contratacao.objects.create(
            numero_controle_pncp="B-AMANHA",
            modalidade_codigo=6,
            objeto="Aquisição de papel A4",
            familia_codigo="75.10",
            relevante=True,
            score=Decimal("76.0"),
            data_abertura=agora + timedelta(days=1),
        )
        fake_notif = Mock()
        fake_notif.chat_id = "999"
        fake_notif.enviar.return_value = (True, None)

        res1 = gerar_e_enviar_resumo(horas=24, notifier=fake_notif)
        self.assertEqual(res1["d0"], 1)
        self.assertEqual(res1["d1"], 1)
        self.assertEqual(res1["lembretes_criados"], 2)
        self.assertEqual(Alerta.objects.filter(tipo="lembrete_d0").count(), 1)
        self.assertEqual(Alerta.objects.filter(tipo="lembrete_d1").count(), 1)

        res2 = gerar_e_enviar_resumo(horas=24, notifier=fake_notif)
        self.assertEqual(res2["lembretes_criados"], 0)

    def test_reprocessar_base_atualiza_contratacao_existente(self):
        c = Contratacao.objects.create(
            numero_controle_pncp="OLD-1",
            modalidade_codigo=8,
            objeto="Fornecimento de detergente e sabão",
            valor_estimado=Decimal("12000.00"),
        )
        res = reprocessar_base()
        c.refresh_from_db()
        self.assertEqual(res["contratacoes_atualizadas"], 1)
        self.assertTrue(c.relevante)
        self.assertEqual(c.familia_codigo, "85.40")
        self.assertGreater(c.score, Decimal("0"))
