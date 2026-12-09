"""Carrega a base inicial: municípios-polo verificados + órgãos-alvo.

Uso:
    python manage.py seed

- Municípios: os 6 códigos IBGE verificados no config.yaml do
  nicho-municipal (ver radar/constants.py). A lista completa dos 75 vem
  depois, com `load_municipios --csv`.
- Órgãos: os 45 órgãos estaduais das 3 famílias prioritárias, extraídos
  de italouf/nicho-bahia:orgaos_alvo.csv (top 15 por família, por valor).
  O CSV original não traz CNPJ — o campo fica vazio até o cruzamento com
  o PNCP (o poll_pncp / reprocessar_base vincula o CNPJ quando o órgão aparece lá).
"""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand

from radar.constants import MUNICIPIOS_SEED
from radar.models import Municipio, Orgao


class Command(BaseCommand):
    help = "Carrega municípios-polo e órgãos-alvo das 3 famílias prioritárias."

    def handle(self, *args, **options):
        for m in MUNICIPIOS_SEED:
            Municipio.objects.update_or_create(
                codigo_ibge=m["codigo_ibge"],
                defaults={
                    "nome": m["nome"],
                    "polo": m["polo"],
                    "no_anel": m["no_anel"],
                    "ferry": m.get("ferry", False),
                },
            )
        self.stdout.write(f"Municípios-polo: {len(MUNICIPIOS_SEED)} carregados.")

        caminho = (
            Path(__file__).resolve().parent.parent.parent
            / "fixtures"
            / "orgaos_alvo_prioritarios.csv"
        )
        criados = 0
        with open(caminho, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f, delimiter=";"):
                familia = row["familia_key"].split(" - ")[0].strip()
                _, criado = Orgao.objects.update_or_create(
                    ug_fiplan=row["ug_key"].strip(),
                    familia_codigo=familia,
                    defaults={
                        "nome": row["ug_fiplan"].strip(),
                        "secretaria": row["secretaria"].strip(),
                        "esfera": "estadual",
                        "prioritario": True,
                        "familias_alvo": familia,
                    },
                )
                criados += int(criado)
        self.stdout.write(self.style.SUCCESS(f"Órgãos-alvo: {criados} novos (45 no fixture)."))
