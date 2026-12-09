import logging
import threading
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import connection, connections
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .constants import FAMILIAS_ALVO, MODALIDADES, TETO_DISPENSA
from .models import ColetaLog, Contratacao, Municipio, PCAItem
from .services.radar import coletar_itens_contratacao, coletar_pca, coletar_pncp
from .services.tcm import coletar_tcm

logger = logging.getLogger(__name__)
_COLETA_LOCK = threading.Lock()
STATUS_ENCERRADOS = ("homologad", "revogad", "anulad", "fracassad", "desert", "encerrad", "suspens")


def healthz(request):
    """Healthcheck leve para PaaS (sem autenticação e sem expor dados)."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})


@login_required
def contratacao_list(request):
    qs = Contratacao.objects.select_related("municipio", "orgao", "responsavel").all()

    q = request.GET.get("q", "").strip()
    municipio_id = request.GET.get("municipio", "").strip()
    modalidade = request.GET.get("modalidade", "").strip()
    familia = request.GET.get("familia", "").strip()
    polo = request.GET.get("polo", "").strip()
    fonte = request.GET.get("fonte", "").strip()
    triagem = request.GET.get("triagem", "").strip()
    ordem = request.GET.get("ordem", "score").strip() or "score"

    somente_relevantes = request.GET.get("relevante") == "1"
    no_anel = request.GET.get("no_anel") == "1"
    prioritario = request.GET.get("prioritario") == "1"
    ate_teto = request.GET.get("ate_teto") == "1"
    abertas = request.GET.get("abertas") == "1"

    if q:
        qs = qs.filter(
            Q(objeto__icontains=q)
            | Q(numero_controle_pncp__icontains=q)
            | Q(orgao__nome__icontains=q)
            | Q(municipio__nome__icontains=q)
            | Q(keywords_casadas__icontains=q)
        )
    if municipio_id:
        qs = qs.filter(municipio_id=municipio_id)
    if modalidade:
        qs = qs.filter(modalidade_codigo=modalidade)
    if familia:
        qs = qs.filter(familia_codigo=familia)
    if polo:
        qs = qs.filter(municipio__polo=polo)
    if fonte:
        qs = qs.filter(fonte=fonte)
    if somente_relevantes:
        qs = qs.filter(relevante=True)
    if no_anel:
        qs = qs.filter(municipio__no_anel=True)
    if prioritario:
        qs = qs.filter(Q(orgao__prioritario=True) | ~Q(orgao__familia_codigo=""))
    if ate_teto:
        qs = qs.filter(
            valor_estimado__gt=Decimal("0"),
            valor_estimado__lte=Decimal(str(TETO_DISPENSA)),
        )
    if abertas:
        agora = timezone.now()
        qs = qs.filter(
            Q(data_abertura__gte=agora)
            | Q(data_encerramento__gte=agora)
            | (Q(data_abertura__isnull=True) & Q(data_encerramento__isnull=True))
        )
        for termo_st in STATUS_ENCERRADOS:
            qs = qs.exclude(status__icontains=termo_st)
    if triagem == "pendentes":
        qs = qs.filter(triagem_status__in=["nova", "em_analise"])
    elif triagem:
        qs = qs.filter(triagem_status=triagem)

    if ordem == "abertura":
        qs = qs.order_by("data_abertura", "-score", "-data_publicacao")
    elif ordem == "recentes":
        qs = qs.order_by("-data_publicacao", "-criado_em")
    else:
        qs = qs.order_by("-score", "-data_publicacao", "-criado_em")

    atualizacao_em_andamento = _COLETA_LOCK.locked()
    ultima_coleta = (
        ColetaLog.objects.all()[1:2].first()
        if atualizacao_em_andamento
        else ColetaLog.objects.first()
    )
    polos = list(
        Municipio.objects.exclude(polo="")
        .values_list("polo", flat=True)
        .distinct()
        .order_by("polo")
    )
    web_max_dias = getattr(settings, "RADAR_WEB_MAX_DIAS", 3)

    return render(
        request,
        "radar/contratacao_list.html",
        {
            "contratacoes": qs[:200],
            "total_contratacoes": qs.count(),
            "total_relevantes": Contratacao.objects.filter(relevante=True).count(),
            "municipios": Municipio.objects.all(),
            "polos": polos,
            "modalidades": MODALIDADES,
            "familias": FAMILIAS_ALVO,
            "triagem_choices": Contratacao.TRIAGEM_CHOICES,
            "teto_dispensa": TETO_DISPENSA,
            "web_max_dias": web_max_dias,
            "web_dias_opcoes": list(range(1, web_max_dias + 1)),
            "ultima_coleta": ultima_coleta,
            "atualizacao_em_andamento": atualizacao_em_andamento,
            "filtros": {
                "q": q,
                "municipio": municipio_id,
                "modalidade": modalidade,
                "familia": familia,
                "polo": polo,
                "fonte": fonte,
                "triagem": triagem,
                "ordem": ordem,
                "relevante": somente_relevantes,
                "no_anel": no_anel,
                "prioritario": prioritario,
                "ate_teto": ate_teto,
                "abertas": abertas,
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


@login_required
@require_POST
def atualizar_base(request):
    max_dias = getattr(settings, "RADAR_WEB_MAX_DIAS", 3)
    try:
        dias_req = int(request.POST.get("dias", "1"))
    except (TypeError, ValueError):
        dias_req = 1
    dias = max(1, min(dias_req, max_dias))
    limitado = dias_req > max_dias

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

    if limitado:
        messages.warning(
            request,
            f"Janela web limitada a {max_dias} dia(s) para evitar timeout no servidor. "
            f"Coleta iniciada para os últimos {dias} dia(s); para períodos maiores, use `poll_pncp` via cron.",
        )
    else:
        messages.info(
            request,
            f"Atualização da base iniciada em segundo plano (últimos {dias} dia(s)). "
            "A página será atualizada automaticamente até a conclusão.",
        )
    return redirect("contratacao_list")


def _executar_tcm_em_background(apenas_sem_pncp):
    try:
        coletar_tcm(apenas_sem_pncp=apenas_sem_pncp, so_prefeitura=True)
    except Exception:  # noqa: BLE001
        logger.exception("Falha na coleta TCM-BA")
    finally:
        connections.close_all()
        _COLETA_LOCK.release()


def _iniciar_tcm_async(apenas_sem_pncp):
    thread = threading.Thread(
        target=_executar_tcm_em_background,
        args=(apenas_sem_pncp,),
        daemon=True,
        name="radar-atualizar-tcm",
    )
    thread.start()
    return thread


@login_required
@require_POST
def atualizar_tcm(request):
    apenas_sem_pncp = request.POST.get("escopo", "sem_pncp") != "anel"
    if not _COLETA_LOCK.acquire(blocking=False):
        messages.warning(
            request,
            "Já existe uma atualização em andamento. Aguarde alguns instantes e recarregue.",
        )
        return redirect("contratacao_list")
    try:
        _iniciar_tcm_async(apenas_sem_pncp)
    except Exception:
        _COLETA_LOCK.release()
        raise
    messages.info(
        request,
        "Coleta no TCM-BA iniciada em segundo plano. A página recarregará automaticamente.",
    )
    return redirect("contratacao_list")


@login_required
def contratacao_detail(request, numero_controle):
    contratacao = get_object_or_404(
        Contratacao.objects.select_related("municipio", "orgao", "responsavel").prefetch_related(
            "itens", "alertas"
        ),
        numero_controle_pncp=numero_controle,
    )
    User = get_user_model()
    return render(
        request,
        "radar/contratacao_detail.html",
        {
            "contratacao": contratacao,
            "triagem_choices": Contratacao.TRIAGEM_CHOICES,
            "usuarios": User.objects.filter(is_active=True).order_by("username"),
        },
    )


@login_required
@require_POST
def buscar_itens_contratacao(request, numero_controle):
    contratacao = get_object_or_404(Contratacao, numero_controle_pncp=numero_controle)
    try:
        qtd = coletar_itens_contratacao(contratacao)
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"Não foi possível buscar itens no {contratacao.get_fonte_display()}: {exc}")
    else:
        if qtd:
            messages.success(request, f"{qtd} item(ns) carregado(s) para esta contratação.")
        else:
            messages.warning(request, "Nenhum item retornado pela API para esta contratação.")
    return redirect("contratacao_detail", numero_controle=contratacao.numero_controle_pncp)


@login_required
@require_POST
def atualizar_triagem(request, numero_controle):
    contratacao = get_object_or_404(Contratacao, numero_controle_pncp=numero_controle)
    novo_status = request.POST.get("triagem_status", contratacao.triagem_status)
    validos = {k for k, _ in Contratacao.TRIAGEM_CHOICES}
    if novo_status in validos:
        contratacao.triagem_status = novo_status

    resp_id = request.POST.get("responsavel", "").strip()
    if resp_id:
        User = get_user_model()
        contratacao.responsavel = User.objects.filter(pk=resp_id, is_active=True).first()
    else:
        contratacao.responsavel = None

    contratacao.observacoes = request.POST.get("observacoes", contratacao.observacoes)
    contratacao.save(update_fields=["triagem_status", "responsavel", "observacoes", "atualizado_em"])
    messages.success(request, "Triagem atualizada.")
    return redirect("contratacao_detail", numero_controle=contratacao.numero_controle_pncp)


@login_required
def pca_list(request):
    qs = PCAItem.objects.select_related("orgao", "municipio").all()
    q = request.GET.get("q", "").strip()
    familia = request.GET.get("familia", "").strip()
    ano = request.GET.get("ano", "").strip()
    relevante = request.GET.get("relevante") == "1"

    if q:
        qs = qs.filter(
            Q(descricao__icontains=q)
            | Q(orgao_nome__icontains=q)
            | Q(orgao_cnpj__icontains=q)
            | Q(classificacao_nome__icontains=q)
        )
    if familia:
        qs = qs.filter(familia_codigo=familia)
    if ano and ano.isdigit():
        qs = qs.filter(ano=int(ano))
    if relevante:
        qs = qs.filter(relevante=True)

    anos = list(PCAItem.objects.values_list("ano", flat=True).distinct().order_by("-ano"))
    return render(
        request,
        "radar/pca_list.html",
        {
            "itens": qs[:200],
            "total_itens": qs.count(),
            "familias": FAMILIAS_ALVO,
            "anos": anos,
            "filtros": {
                "q": q,
                "familia": familia,
                "ano": ano,
                "relevante": relevante,
            },
        },
    )


@login_required
@require_POST
def coletar_pca_view(request):
    try:
        qtd = coletar_pca()
        messages.success(request, f"Coleta de PCA concluída: {qtd} item(ns) processado(s).")
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"Falha ao coletar PCA no PNCP: {exc}")
    return redirect("pca_list")


@login_required
def municipios_list(request):
    qs = Municipio.objects.annotate(
        qtd_pncp=Count("contratacao", filter=Q(contratacao__fonte="pncp")),
        qtd_tcm=Count("contratacao", filter=Q(contratacao__fonte="tcm")),
        qtd_relevantes=Count("contratacao", filter=Q(contratacao__relevante=True)),
    )
    polo = request.GET.get("polo", "").strip()
    no_anel = request.GET.get("no_anel", "").strip()
    risco = request.GET.get("risco", "").strip()

    if polo:
        qs = qs.filter(polo=polo)
    if no_anel == "1":
        qs = qs.filter(no_anel=True)
    elif no_anel == "0":
        qs = qs.filter(no_anel=False)

    lista = list(qs.order_by("-no_anel", "distancia_km", "nome"))
    if risco:
        lista = [m for m in lista if m.dso_risco == risco]

    polos = list(
        Municipio.objects.exclude(polo="")
        .values_list("polo", flat=True)
        .distinct()
        .order_by("polo")
    )
    return render(
        request,
        "radar/municipios_list.html",
        {
            "municipios": lista,
            "polos": polos,
            "filtros": {"polo": polo, "no_anel": no_anel, "risco": risco},
        },
    )
