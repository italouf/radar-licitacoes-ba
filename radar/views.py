from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from .constants import FAMILIAS_ALVO, MODALIDADES
from .models import Contratacao, Municipio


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

    return render(
        request,
        "radar/contratacao_list.html",
        {
            "contratacoes": qs[:200],
            "municipios": Municipio.objects.all(),
            "modalidades": MODALIDADES,
            "familias": FAMILIAS_ALVO,
            "filtros": {
                "q": q,
                "municipio": municipio_id,
                "modalidade": modalidade,
                "familia": familia,
            },
        },
    )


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
