"""Reprocessa órgãos prioritários, família SIMPAS, relevância e score na base."""
from django.core.management.base import BaseCommand

from radar.services.radar import reprocessar_base


class Command(BaseCommand):
    help = "Reavalia família, relevância, vínculos de órgãos e score em todas as contratações."

    def handle(self, *args, **options):
        res = reprocessar_base()
        self.stdout.write(
            self.style.SUCCESS(
                f"Base reprocessada: {res['orgaos_vinculados']} órgão(s) prioritário(s) vinculado(s), "
                f"{res['contratacoes_atualizadas']} contratação(ões) atualizada(s)."
            )
        )
