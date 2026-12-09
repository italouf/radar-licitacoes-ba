"""Testes dos management commands `seed` e `load_municipios`."""
import tempfile
from decimal import Decimal
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase

from radar.constants import MUNICIPIOS_SEED
from radar.models import Municipio


class TestSeedAndLoadMunicipios(TestCase):
    def test_seed_usa_codigo_ibge_correto_de_santo_antonio_de_jesus(self):
        saj = next(m for m in MUNICIPIOS_SEED if m["nome"] == "Santo Antônio de Jesus")
        self.assertEqual(saj["codigo_ibge"], "2928703")

        call_command("seed")
        self.assertTrue(Municipio.objects.filter(codigo_ibge="2928703", no_anel=True).exists())
        self.assertFalse(Municipio.objects.filter(codigo_ibge="2928604").exists())

    def test_load_municipios_importa_anel_ferry_e_distancia(self):
        Municipio.objects.create(
            codigo_ibge="2999999", nome="Antigo No Anel", polo="Outro", no_anel=True
        )
        conteudo = (
            "codigo_ibge;nome;polo;no_anel;ferry;distancia_km\n"
            "2927408;Salvador;RMS;true;false;0.0\n"
            "2928604;Santo Amaro;RMS;true;false;77.1\n"
            "2928703;Santo Antônio de Jesus;Recôncavo;true;false;180.2\n"
            "2916104;Itaparica;Recôncavo;false;true;37.3\n"
            "2929404;São Miguel das Matas;Recôncavo;false;false;200.5\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            caminho = Path(tmpdir) / "municipios.csv"
            caminho.write_text(conteudo, encoding="utf-8-sig")
            call_command("load_municipios", csv=str(caminho), limpar_anel=True)

        self.assertFalse(Municipio.objects.get(codigo_ibge="2999999").no_anel)
        saj = Municipio.objects.get(codigo_ibge="2928703")
        self.assertEqual(saj.nome, "Santo Antônio de Jesus")
        self.assertEqual(saj.polo, "Recôncavo")
        self.assertTrue(saj.no_anel)
        self.assertFalse(saj.ferry)
        self.assertEqual(saj.distancia_km, Decimal("180.2"))

        itaparica = Municipio.objects.get(codigo_ibge="2916104")
        self.assertFalse(itaparica.no_anel)
        self.assertTrue(itaparica.ferry)

        smm = Municipio.objects.get(codigo_ibge="2929404")
        self.assertFalse(smm.no_anel)
        self.assertEqual(smm.distancia_km, Decimal("200.5"))
