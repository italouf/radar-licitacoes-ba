"""Resumo matinal (07h) e lembretes D-1 / D-0 de editais com prazo iminente.

Uso:
    python manage.py enviar_resumo_diario
    python manage.py enviar_resumo_diario --horas 24 --dry-run
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from radar.models import Alerta, Contratacao
from radar.services.notify import TelegramNotifier, formatar_alerta, formatar_resumo_diario

STATUS_ENCERRADOS = ("homologad", "revogad", "anulad", "fracassad", "desert", "encerrad", "suspens")


def _esta_ativa(contratacao):
    st = (contratacao.status or "").lower()
    if any(s in st for s in STATUS_ENCERRADOS):
        return False
    return contratacao.triagem_status not in ("descartada", "concluida")


def gerar_e_enviar_resumo(*, horas=24, dry_run=False, notifier=None):
    agora = timezone.now()
    hoje = timezone.localdate()
    amanha = hoje + timedelta(days=1)
    corte = agora - timedelta(hours=int(horas))

    base_qs = (
        Contratacao.objects.select_related("municipio", "orgao")
        .filter(relevante=True)
        .filter(
            Q(fora_do_anel=False)
            | Q(orgao__prioritario=True)
            | Q(orgao__familia_codigo__gt="")
        )
        .order_by("-score", "data_abertura")
    )

    novas = [c for c in base_qs.filter(criado_em__gte=corte) if _esta_ativa(c)]

    candidatas_prazo = [
        c
        for c in base_qs.filter(
            Q(data_abertura__date__in=[hoje, amanha])
            | Q(data_encerramento__date__in=[hoje, amanha])
        )
        if _esta_ativa(c)
    ]

    lembretes_d0 = []
    lembretes_d1 = []
    for c in candidatas_prazo:
        ref = c.data_abertura or c.data_encerramento
        if not ref:
            continue
        ref_date = timezone.localtime(ref).date() if timezone.is_aware(ref) else ref.date()
        if ref_date == hoje:
            lembretes_d0.append(c)
        elif ref_date == amanha:
            lembretes_d1.append(c)

    if notifier is None:
        notifier = TelegramNotifier()

    lembretes_criados = 0
    if not dry_run:
        for tipo, lista in (("lembrete_d0", lembretes_d0), ("lembrete_d1", lembretes_d1)):
            for c in lista:
                texto_lembrete = formatar_alerta(c, tipo=tipo)
                alerta, criado = Alerta.objects.get_or_create(
                    contratacao=c,
                    canal="telegram",
                    tipo=tipo,
                    defaults={"texto": texto_lembrete},
                )
                if criado:
                    lembretes_criados += 1
                    ok, erro = notifier.enviar(texto_lembrete)
                    alerta.enviado = ok
                    alerta.erro = erro or ""
                    if ok:
                        alerta.enviado_em = timezone.now()
                    alerta.destinatario = notifier.chat_id or ""
                    alerta.save()

    resumo_texto = formatar_resumo_diario(novas, lembretes_d0, lembretes_d1)
    resumo_enviado = False
    if not dry_run and (novas or lembretes_d0 or lembretes_d1):
        resumo_enviado, _ = notifier.enviar(resumo_texto)

    return {
        "novas": len(novas),
        "d0": len(lembretes_d0),
        "d1": len(lembretes_d1),
        "lembretes_criados": lembretes_criados,
        "resumo_enviado": resumo_enviado,
        "texto": resumo_texto,
    }


class Command(BaseCommand):
    help = "Envia resumo matinal (últimas 24h) e lembretes D-0 / D-1 no Telegram."

    def add_arguments(self, parser):
        parser.add_argument("--horas", type=int, default=24)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        res = gerar_e_enviar_resumo(horas=options["horas"], dry_run=options["dry_run"])
        self.stdout.write(res["texto"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Resumo: {res['novas']} novas, {res['d0']} D-0, {res['d1']} D-1, "
                f"{res['lembretes_criados']} lembretes criados, enviado={res['resumo_enviado']}."
            )
        )
