"""Importa DSO e histórico de pagamento por município (ranking_pagadores.csv).

Uso:
    python manage.py import_dso
    python manage.py import_dso --csv data/ranking_pagadores.csv --recalcular

Sem --csv, procura o arquivo nos locais de CANDIDATOS_PADRAO, nesta ordem:
data/ranking_pagadores.csv, radar/fixtures/ranking_pagadores.csv e o caminho
da variável de ambiente DSO_CSV (ex.: DSO_CSV=../nicho-municipal/exports/ranking_pagadores.csv).
"""
import csv
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from radar.models import Municipio
from radar.services.radar import reprocessar_base

CANDIDATOS_PADRAO = [
    Path(settings.BASE_DIR) / "data" / "ranking_pagadores.csv",
    Path(settings.BASE_DIR) / "radar" / "fixtures" / "ranking_pagadores.csv",
]
if os.environ.get("DSO_CSV", "").strip():
    CANDIDATOS_PADRAO.append(Path(os.environ["DSO_CSV"].strip()))


def _dec(val):
    if val is None or str(val).strip() == "":
        return None
    try:
        return Decimal(str(val).strip())
    except InvalidOperation:
        return None


class Command(BaseCommand):
    help = "Importa DSO (mart_pagador / ranking_pagadores.csv) para os municípios."

    def add_arguments(self, parser):
        parser.add_argument("--csv", default=None, help="caminho para ranking_pagadores.csv")
        parser.add_argument(
            "--recalcular",
            action="store_true",
            help="recalcula o score das contratações após importar o DSO",
        )

    def handle(self, *args, **options):
        caminho = Path(options["csv"]) if options["csv"] else None
        if caminho is None:
            caminho = next((p for p in CANDIDATOS_PADRAO if p.exists()), None)
        if caminho is None or not caminho.exists():
            raise CommandError(
                "CSV de DSO não encontrado. Informe --csv caminho/ranking_pagadores.csv."
            )

        atualizados = publicados = sem_municipio = 0
        with open(caminho, encoding="utf-8-sig", newline="") as f:
            sample = f.read(1024)
            f.seek(0)
            delim = ";" if sample.count(";") > sample.count(",") else ","
            for row in csv.DictReader(f, delimiter=delim):
                ibge = (row.get("codigo_ibge") or "").strip()
                if not ibge:
                    continue
                mun = Municipio.objects.filter(codigo_ibge=ibge).first()
                if mun is None:
                    sem_municipio += 1
                    continue
                status = (row.get("status_publicacao") or "").strip()
                mun.dso_status = status
                empenhos = (row.get("n_empenhos_pareados") or "").strip()
                mun.dso_empenhos = int(empenhos) if empenhos.isdigit() else None
                if status == "publicado":
                    mun.dso_mediana = _dec(row.get("dso_mediana"))
                    mun.dso_p90 = _dec(row.get("dso_p90"))
                    publicados += 1
                else:
                    mun.dso_mediana = None
                    mun.dso_p90 = None
                mun.save(update_fields=["dso_mediana", "dso_p90", "dso_empenhos", "dso_status"])
                atualizados += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"DSO importado ({caminho.name}): {atualizados} município(s) atualizados "
                f"({publicados} publicados com n>=30; {sem_municipio} fora da tabela Municipio)."
            )
        )
        if options["recalcular"]:
            res = reprocessar_base()
            self.stdout.write(
                f"Score recalculado em {res['contratacoes_atualizadas']} contratações."
            )
