"""Coleta PNCP — o coração do radar.

Uso:
    python manage.py poll_pncp --dias 7
    python manage.py poll_pncp --de 2026-12-01 --ate 2026-12-09 --modalidade 6 --modalidade 8
    python manage.py poll_pncp --dias 30 --pca        # inclui o PCA do mês
    python manage.py poll_pncp --dias 7 --itens       # coleta itens das relevantes
    python manage.py poll_pncp --dias 7 --dry-run     # só conta, não salva
    python manage.py poll_pncp --dias 7 --sem-alerta  # coleta sem notificar
    python manage.py poll_pncp --dias 7 --reiniciar   # ignora checkpoint anterior
"""
from datetime import date

from django.core.management.base import BaseCommand

from radar.services.radar import coletar_pncp


class Command(BaseCommand):
    help = "Coleta contratações do PNCP (UF BA) e gera alertas para as famílias-alvo."

    def add_arguments(self, parser):
        parser.add_argument("--de", help="data inicial (AAAA-MM-DD)")
        parser.add_argument("--ate", help="data final (AAAA-MM-DD)")
        parser.add_argument("--dias", type=int, default=7,
                            help="últimos N dias (padrão: 7; ignorado se --de/--ate)")
        parser.add_argument("--modalidade", type=int, action="append",
                            dest="modalidades", default=None,
                            help="código PNCP (repetível; padrão: 6, 8, 12, 9)")
        parser.add_argument("--uf", default="BA")
        parser.add_argument("--incluir", action="append", default=None,
                            help="termo que o objeto deve conter (repetível)")
        parser.add_argument("--excluir", action="append", default=None,
                            help="termo que descarta o registro (repetível)")
        parser.add_argument("--pca", action="store_true",
                            help="também coleta o PCA do período (demanda futura)")
        parser.add_argument("--itens", action="store_true",
                            help="busca itens no PNCP para contratações novas e relevantes")
        parser.add_argument("--checkpoint", default="checkpoint.json",
                            help="arquivo de checkpoint para retomar a coleta")
        parser.add_argument("--reiniciar", action="store_true",
                            help="ignora o checkpoint existente e recomeça do zero")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--sem-alerta", action="store_true")

    def handle(self, *args, **options):
        data_inicial = date.fromisoformat(options["de"]) if options["de"] else None
        data_final = date.fromisoformat(options["ate"]) if options["ate"] else None
        _, resumo = coletar_pncp(
            data_inicial=data_inicial,
            data_final=data_final,
            dias=options["dias"],
            modalidades=options["modalidades"],
            uf=options["uf"],
            incluir=options["incluir"],
            excluir=options["excluir"],
            pca=options["pca"],
            coletar_itens=options["itens"],
            checkpoint_path=options["checkpoint"],
            dry_run=options["dry_run"],
            sem_alerta=options["sem_alerta"],
            reiniciar=options["reiniciar"],
            stdout=self.stdout,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"PNCP {resumo['data_inicial']} → {resumo['data_final']} "
                f"(UF {resumo['uf']}, modalidades {resumo['modalidades']}): "
                f"{resumo['recebidos']} recebidos, {resumo['novos']} novos, "
                f"{resumo['alertas']} alertas, {resumo['ignorados']} ignorados."
            )
        )
