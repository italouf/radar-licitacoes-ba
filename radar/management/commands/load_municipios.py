"""Importa municípios de um CSV (codigo_ibge;nome;polo;no_anel;ferry;distancia_km).

Uso:
    python manage.py load_municipios --csv data/municipios_anel.csv

A lista completa dos 75 municípios do anel (e dos demais candidatos do
perímetro) NÃO está no config.yaml do nicho-municipal: ela é derivada via
IBGE + OSRM e vive em `20_conformed/dim_municipio_alvo.parquet` /
`exports/dim_municipio_alvo.csv` (138 candidatos: 75 no anel + 63 fora do
anel, incluindo os 2 de ferry). Exporte para um CSV com essas colunas e
importe aqui. O comando é idempotente (update_or_create por codigo_ibge).
"""
import csv

from django.core.management.base import BaseCommand

from radar.models import Municipio


class Command(BaseCommand):
    help = "Importa municípios do anel a partir de um CSV."

    def add_arguments(self, parser):
        parser.add_argument("--csv", required=True, help="caminho do CSV")
        parser.add_argument("--limpar-anel", action="store_true",
                            help="marca no_anel=False em todos antes de importar")

    def handle(self, *args, **options):
        if options["limpar_anel"]:
            Municipio.objects.update(no_anel=False)
        criados = atualizados = 0
        with open(options["csv"], encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f, delimiter=";"):
                _, criado = Municipio.objects.update_or_create(
                    codigo_ibge=row["codigo_ibge"].strip(),
                    defaults={
                        "nome": row["nome"].strip(),
                        "polo": (row.get("polo") or "").strip(),
                        "no_anel": (row.get("no_anel") or "true").strip().lower()
                        in ("true", "1", "sim", "s"),
                        "ferry": (row.get("ferry") or "false").strip().lower()
                        in ("true", "1", "sim", "s"),
                        "distancia_km": row.get("distancia_km") or None,
                    },
                )
                criados += int(criado)
                atualizados += int(not criado)
        self.stdout.write(
            self.style.SUCCESS(f"Municípios: {criados} criados, {atualizados} atualizados.")
        )
