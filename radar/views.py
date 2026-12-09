import logging
import threading

from django.contrib import messages
from django.db import connections
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .constants import FAMILIAS_ALVO, MODALIDADES
from .models import ColetaLog, Contratacao, Municipio
from .services.radar import coletar_pncp

logger = logging.getLogger(__name__)
_COLETA_LOCK = threading.Lock()


def contratacao_list(request):
    qs = Contratacao.objects.select_related("municipio", "orgao").all()
    q = request.GET.get("q", "").strip()
    municipio_id = request.GET.get("municipio", "")
    modalidade = request.GET.get("modalidade", "")
    familia = request.GET.get("familia", "")

    if q:
        qs = qs.filter(Q(objeto__icontains=q) | Q(numero_controle_pncp__icontains=q))
    if municipio_id:
        qs = qs.filter(municipio_id=municipio_id)
    if modalidade:
        qs = qs.filter(modalidade_codigo=modalidade)
    if familia:
        qs = qs.filter(familia_codigo=familia)

    atualizacao_em_andamento = _COLETA_LOCK.locked()
    ultima_coleta = (
        ColetaLog.objects.all()[1:2].first()
        if atualizacao_em_andamento
        else ColetaLog.objects.first()
    )

    return render(
        request,
        "radar/contratacao_list.html",
        {
            "contratacoes": qs[:200],
            "total_contratacoes": qs.count(),
            "municipios": Municipio.objects.all(),
            "modalidades": MODALIDADES,
            "familias": FAMILIAS_ALVO,
            "ultima_coleta": ultima_coleta,
            "atualizacao_em_andamento": atualizacao_em_andamento,
            "filtros": {
                "q": q,
                "municipio": municipio_id,
                "modalidade": modalidade,
                "familia": familia,
            },
        },
    )


def _executar_coleta_em_background(dias):
    try:
        coletar_pncp(dias=dias, checkpoint_path=None)
    except Exception:  # noqa: BLE001 — erro fica gravado em ColetaLog.erros
        logger.exception("Falha na atualização manual da base (dias=%s)", dias)
    finally:
        connections.close_all()
        _COLETA_LOCK.release()


def _iniciar_coleta_async(dias):
    thread = threading.Thread(
        target=_executar_coleta_em_background,
        args=(dias,),
        daemon=True,
        name="radar-atualizar-base",
    )
    thread.start()
    return thread


@require_POST
def atualizar_base(request):
    try:
        dias = int(request.POST.get("dias", "7"))
    except (TypeError, ValueError):
        dias = 7
    dias = max(1, min(dias, 90))

    if not _COLETA_LOCK.acquire(blocking=False):
        messages.warning(
            request,
            "Já existe uma atualização em andamento. Aguarde alguns instantes e recarregue.",
        )
        return redirect("contratacao_list")

    try:
        _iniciar_coleta_async(dias)
    except Exception:
        _COLETA_LOCK.release()
        raise

    messages.info(
        request,
        f"Atualização da base iniciada em segundo plano (últimos {dias} dia(s)). "
        "A página será atualizada automaticamente até a conclusão.",
    )
    return redirect("contratacao_list")


def contratacao_detail(request, numero_controle):
    contratacao = get_object_or_404(
        Contratacao.objects.select_related("municipio", "orgao").prefetch_related("itens", "alertas"),
        numero_controle_pncp=numero_controle,
    )
    return render(
        request,
        "radar/contratacao_detail.html",
        {"contratacao": contratacao},
    )
