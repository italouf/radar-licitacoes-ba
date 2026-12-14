"""Coleta licitações municipais no TCM-BA (cobre municípios ausentes no PNCP).

Uso:
    python manage.py poll_tcm --sem-pncp
    python manage.py poll_tcm --ibge 2929750 --ano 2026 --mes 12
    python manage.py poll_tcm --so-prefeitura
"""
from django.core.management.base import BaseCommand

from radar.services.tcm import coletar_tcm


class Command(BaseCommand):
    help = "Coleta licitações municipais do Portal TCM-BA para os municípios do anel."

    def add_arguments(self, parser):
        parser.add_argument(
            "--ibge",
            action="append",
            dest="municipios",
            default=None,
            help="código IBGE específico (repetível; padrão: todos no anel)",
        )
        parser.add_argument(
            "--sem-pncp",
            action="store_true",
            help="coleta apenas Ipecaetá (2913804), Lamarão (2919108) e Saubara (2929750)",
        )
        parser.add_argument("--ano", type=int, action="append", dest="anos", default=None)
        parser.add_argument("--mes", type=int, action="append", dest="meses", default=None)
        parser.add_argument(
            "--so-prefeitura",
            action="store_true",
            help="coleta somente a prefeitura de cada município (mais rápido)",
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--sem-alerta", action="store_true")

    def handle(self, *args, **options):
        _, resumo = coletar_tcm(
            municipios=options["municipios"],
            apenas_sem_pncp=options["sem_pncp"],
            anos=options["anos"],
            meses=options["meses"],
            so_prefeitura=options["so_prefeitura"],
            dry_run=options["dry_run"],
            sem_alerta=options["sem_alerta"],
            stdout=self.stdout,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"TCM-BA ({resumo['municipios']} municípios): {resumo['recebidos']} recebidos, "
                f"{resumo['novos']} novos, {resumo['alertas']} alertas, {resumo['ignorados']} ignorados."
            )
        )
