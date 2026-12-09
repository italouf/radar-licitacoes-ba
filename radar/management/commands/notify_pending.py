"""Reenvia alertas pendentes no Telegram (útil após configurar TELEGRAM_BOT_TOKEN)."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from radar.models import Alerta
from radar.services.notify import TelegramNotifier


class Command(BaseCommand):
    help = "Tenta enviar alertas pendentes (enviado=False)."

    def handle(self, *args, **options):
        notifier = TelegramNotifier()
        pendentes = Alerta.objects.filter(enviado=False).select_related("contratacao")
        enviados = 0
        for alerta in pendentes:
            ok, erro = notifier.enviar(alerta.texto)
            alerta.enviado = ok
            alerta.erro = erro or ""
            if ok:
                alerta.enviado_em = timezone.now()
                enviados += 1
            alerta.destinatario = notifier.chat_id or ""
            alerta.save()
        self.stdout.write(
            self.style.SUCCESS(f"Alertas pendentes: {pendentes.count()} verificados, {enviados} enviados.")
        )
