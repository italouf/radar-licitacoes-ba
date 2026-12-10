"""Processamento de contratações: dedupe, classificação, score, itens, PCA e alertas.

Regras (herdadas do nicho-municipal):
- Dedupe por numeroControlePNCP (ou tcm:<ibge>:<proc>:<edital>): re-coleta
  atualiza campos mutáveis sem duplicar e sem sobrescrever a triagem interna.
- Valor estimado implausível (> R$ 1 bi, ou > 50x o homologado) é
  sinalizado em valor_suspeito, nunca apagado.
- Alerta só para contratação NOVA que casa com as palavras-chave e está
  no escopo: município do anel, órgão estadual acompanhado, ou município
  ainda não classificado (não se descarta o que não se conhece).
"""
import hashlib
import logging
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.timezone import make_aware

from ..constants import (
    EXCLUIR_KEYWORDS,
    FAMILIAS_ALVO,
    KEYWORD_FAMILIA,
    KEYWORDS,
    MODALIDADES_COLETAR,
    ORGAO_SEED_ALIASES,
    PRIORIDADE_FAMILIAS,
    TETO_DISPENSA,
    TETO_PREGAO_ME_EPP,
)
from ..models import (
    Alerta,
    ColetaLog,
    Contratacao,
    ItemContratacao,
    Municipio,
    Orgao,
    PCAItem,
)
from .notify import TelegramNotifier, formatar_alerta
from .pncp import PNCPClient, _casa_termo, filtrar, normalizar

logger = logging.getLogger(__name__)

VALOR_MAXIMO_PLAUSIVEL = Decimal("1000000000")
RAZAO_MAXIMA_ESTIMADO_HOMOLOGADO = Decimal("50")


def _decimal(valor):
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        return None


def _data(valor):
    if not valor:
        return None
    texto = str(valor).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        try:
            dt = datetime.strptime(texto[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if timezone.is_naive(dt):
        return make_aware(dt)
    return dt


def _data_date(valor):
    dt = _data(valor)
    return dt.date() if dt else None


def extrair_municipio(raw):
    """Devolve (codigo_ibge, nome) se o payload trouxer o município."""
    for chave in ("codigoIbgeMunicipio", "codigoIbge", "codigoMunicipioIbge"):
        if raw.get(chave):
            return str(raw[chave]), raw.get("municipio") or raw.get("nomeMunicipio")
    unidade = raw.get("unidadeOrgao") or {}
    if isinstance(unidade, dict):
        for chave in ("codigoIbgeMunicipio", "codigoIbge"):
            if unidade.get(chave):
                return (
                    str(unidade[chave]),
                    unidade.get("municipioNome") or unidade.get("municipio"),
                )
        if unidade.get("municipioNome") or unidade.get("municipio"):
            return None, unidade.get("municipioNome") or unidade.get("municipio")
    if raw.get("municipio"):
        return None, raw["municipio"]
    return None, None


def extrair_orgao(raw):
    """Devolve (razao_social, cnpj, unidade_nome, esfera) do órgão."""
    orgao = raw.get("orgaoEntidade") or {}
    unidade = raw.get("unidadeOrgao") or {}
    unidade_nome = unidade.get("nomeUnidade") if isinstance(unidade, dict) else None
    if isinstance(orgao, dict):
        return (
            orgao.get("razaoSocial"),
            orgao.get("cnpj"),
            unidade_nome,
            orgao.get("esfera"),
        )
    return None, None, unidade_nome, None


def classificar_texto(texto, incluir=None, excluir=None):
    """Classifica um texto contra KEYWORDS / EXCLUIR_KEYWORDS e devolve
    (relevante, familia_codigo, keywords_casadas).

    Termos compostos ('PAPEL HIGIENICO', 'PAPEL TOALHA') são casados primeiro e
    consumidos para evitar falso match de 'PAPEL' como material de escritório.
    """
    norm = normalizar(texto)
    if not norm:
        return False, "", []
    termos_excluir = [normalizar(t) for t in (excluir if excluir is not None else EXCLUIR_KEYWORDS) if t]
    if any(_casa_termo(norm, t) for t in termos_excluir):
        return False, "", []

    termos_incluir = [
        (t, normalizar(t))
        for t in (incluir if incluir is not None else KEYWORDS)
        if t
    ]
    # Frases mais longas primeiro para dar precedência a compostos
    termos_ordenados = sorted(termos_incluir, key=lambda x: (-len(x[1]), x[1]))
    scratch = norm
    casadas = []
    familias = set()
    for orig, termo_norm in termos_ordenados:
        if _casa_termo(scratch, termo_norm):
            casadas.append(orig.upper())
            fam = KEYWORD_FAMILIA.get(termo_norm.upper()) or KEYWORD_FAMILIA.get(orig.upper())
            if fam:
                familias.add(fam)
            if " " in termo_norm:
                scratch = scratch.replace(termo_norm, " ")

    if not casadas:
        return False, "", []

    familia = ""
    for f in PRIORIDADE_FAMILIAS:
        if f in familias:
            familia = f
            break
    return True, familia, casadas


def casa_com_escopo(raw, incluir=None, excluir=None):
    """True se o objeto (ou itens) casa com as palavras-chave e não é excluído."""
    termos_incluir = incluir if incluir is not None else KEYWORDS
    termos_excluir = excluir if excluir is not None else EXCLUIR_KEYWORDS
    return any(filtrar([raw], incluir=termos_incluir, excluir=termos_excluir))


def _limpar_nome_ug(nome):
    norm = normalizar(nome)
    norm = re.sub(r"^\d+\s*-\s*", "", norm)
    norm = re.sub(r"\s*-\s*executora$", "", norm)
    return norm.strip()


def _chaves_seed_orgao(orgao_seed):
    """Chaves normalizadas que identificam uma UG estadual do fixture."""
    chaves = set()
    limpo = _limpar_nome_ug(orgao_seed.nome)
    if limpo:
        chaves.add(limpo)
        # Se tiver " - SIGLA", adiciona parte principal sem sigla
        sem_sigla = re.sub(r"\s*-\s*[a-z0-9/]+$", "", limpo).strip()
        if len(sem_sigla) >= 8:
            chaves.add(sem_sigla)
    for alias_key, alias_list in ORGAO_SEED_ALIASES.items():
        if normalizar(alias_key) in limpo or limpo in normalizar(alias_key):
            for a in alias_list:
                chaves.add(normalizar(a))
    if orgao_seed.aliases:
        for line in orgao_seed.aliases.splitlines():
            n = normalizar(line)
            if n:
                chaves.add(n)
    return {c for c in chaves if len(c) >= 4}


def _casar_seeds_prioritarios(razao_social, unidade_nome=None):
    """Retorna lista de Orgao seedados que casam com razaoSocial/unidadeOrgao."""
    rs_norm = normalizar(razao_social)
    un_norm = normalizar(unidade_nome)
    if not rs_norm and not un_norm:
        return []
    # Evita casar secretarias municipais como órgãos estaduais
    eh_municipal = "municipal" in rs_norm or rs_norm.startswith("pm ") or "prefeitura" in rs_norm
    if eh_municipal and not un_norm:
        return []

    seeds = list(
        Orgao.objects.filter(Q(ug_fiplan__gt="") | Q(prioritario=True, cnpj__isnull=True))
    )
    casados = []
    for s in seeds:
        chaves = _chaves_seed_orgao(s)
        deu_match = False
        for c in chaves:
            if un_norm and (c == un_norm or (len(c) >= 8 and c in un_norm)):
                deu_match = True
                break
            if not eh_municipal and rs_norm:
                if c == rs_norm or (len(c) >= 10 and (c in rs_norm or rs_norm in c)):
                    deu_match = True
                    break
        if deu_match:
            casados.append(s)
    return casados


def _mesclar_familias_orgao(orgao, novos_codigos):
    atuais = orgao.familias_list
    for cod in novos_codigos:
        if cod and cod not in atuais:
            atuais.append(cod)
    # Ordena pela prioridade oficial
    ordenados = [f for f in PRIORIDADE_FAMILIAS if f in atuais]
    for f in atuais:
        if f not in ordenados:
            ordenados.append(f)
    orgao.familias_alvo = ",".join(ordenados)
    if not orgao.familia_codigo and ordenados:
        orgao.familia_codigo = ordenados[0]


def resolver_orgao(razao_social, cnpj=None, unidade_nome=None, municipio=None, esfera=None):
    """Resolve/cria Orgao e vincula UGs estaduais prioritárias do seed pelo nome/CNPJ."""
    if not razao_social and not cnpj:
        return None

    orgao = Orgao.objects.filter(cnpj=cnpj).first() if cnpj else None
    seeds_casados = _casar_seeds_prioritarios(razao_social, unidade_nome=unidade_nome)

    if orgao is None and razao_social:
        orgao = Orgao.objects.filter(nome__iexact=razao_social).first()

    if orgao is None and cnpj and seeds_casados:
        # Se existe exatamente uma UG sem CNPJ (ou várias da mesma instituição sem CNPJ),
        # podemos reaproveitar a principal ou criar o registro canônico com CNPJ.
        sem_cnpj = [s for s in seeds_casados if not s.cnpj]
        if len(seeds_casados) == 1 and sem_cnpj:
            orgao = sem_cnpj[0]
            orgao.cnpj = cnpj
            aliases = [a.strip() for a in orgao.aliases.splitlines() if a.strip()]
            if razao_social and razao_social not in aliases:
                aliases.append(razao_social)
            orgao.aliases = "\n".join(aliases)

    if orgao is None and razao_social:
        defaults = {"cnpj": cnpj or None}
        if municipio is not None:
            defaults["municipio"] = municipio
        if esfera in ("estadual", "municipal", "federal", "outra"):
            defaults["esfera"] = esfera
        orgao, _ = Orgao.objects.get_or_create(nome=razao_social, defaults=defaults)
        if cnpj and not orgao.cnpj:
            orgao.cnpj = cnpj

    if orgao is None:
        return None

    alterado = False
    if seeds_casados:
        fams = [s.familia_codigo for s in seeds_casados if s.familia_codigo]
        antes = (orgao.prioritario, orgao.familias_alvo, orgao.familia_codigo)
        orgao.prioritario = True
        _mesclar_familias_orgao(orgao, fams)
        if (orgao.prioritario, orgao.familias_alvo, orgao.familia_codigo) != antes:
            alterado = True
        for s in seeds_casados:
            if s.pk != orgao.pk and s.orgao_canonico_id != orgao.pk:
                s.orgao_canonico = orgao
                s.save(update_fields=["orgao_canonico"])
    if municipio is not None and orgao.municipio_id is None and orgao.esfera == "municipal":
        orgao.municipio = municipio
        alterado = True
    if alterado or (cnpj and orgao.cnpj == cnpj):
        orgao.save()
    return orgao


def calcular_score(contratacao):
    """Score explicável de 0 a 100 combinando família, teto/modalidade, DSO e logística."""
    orgao_prio = bool(contratacao.orgao and contratacao.orgao.eh_prioritario)
    if not contratacao.relevante and not orgao_prio:
        return Decimal("0.0"), {
            "material": 0.0,
            "ticket": 0.0,
            "dso": 0.0,
            "logistica": 0.0,
            "motivo": "fora das palavras-chave",
        }

    # 1. Material & Família prioritária (35%)
    fam_pesos = {"89.55": 0.90, "75.10": 0.85, "85.40": 0.78}
    if contratacao.relevante:
        base_mat = fam_pesos.get(contratacao.familia_codigo, 0.72)
        n_kw = len([k for k in contratacao.keywords_casadas.split(",") if k.strip()])
        fit_material = min(1.0, base_mat + max(0, n_kw - 1) * 0.04)
    else:
        fit_material = 0.20  # órgão prioritário sem match direto no objeto

    # 2. Modalidade & Teto (25%)
    valor = float(contratacao.valor_estimado) if contratacao.valor_estimado is not None else None
    mod = contratacao.modalidade_codigo
    if contratacao.valor_suspeito:
        fit_ticket = 0.30
    elif mod == 8:  # Dispensa
        if valor is None:
            fit_ticket = 0.65
        elif 0 < valor <= TETO_DISPENSA:
            fit_ticket = 1.00
        else:
            fit_ticket = 0.25
    elif mod in (6, 7):  # Pregão
        if valor is None:
            fit_ticket = 0.55
        elif 0 < valor <= TETO_PREGAO_ME_EPP:
            fit_ticket = 0.90
        elif valor <= 250000:
            fit_ticket = 0.60
        else:
            fit_ticket = 0.30
    elif mod == 12:
        fit_ticket = 0.50
    else:
        fit_ticket = 0.20

    # 3. DSO / Risco de Pagamento (25%)
    mun = contratacao.municipio
    if mun and mun.dso_mediana is not None:
        fit_dso = max(0.0, min(1.0, 1.0 - float(mun.dso_mediana) / 60.0))
    elif orgao_prio and contratacao.orgao and contratacao.orgao.esfera == "estadual":
        fit_dso = 0.65
    else:
        fit_dso = 0.50

    # 4. Logística (15%)
    if mun and mun.distancia_km is not None:
        fit_log = max(0.0, min(1.0, 1.0 - float(mun.distancia_km) / 220.0))
        if mun.ferry:
            fit_log *= 0.6
        elif not mun.no_anel:
            fit_log *= 0.4
    elif mun and mun.no_anel:
        fit_log = 0.60
    elif mun is not None and not mun.no_anel:
        fit_log = 0.20
    else:
        fit_log = 0.45

    score_num = round(
        (0.35 * fit_material + 0.25 * fit_ticket + 0.25 * fit_dso + 0.15 * fit_log) * 100.0,
        1,
    )
    detalhes = {
        "material": round(fit_material * 100, 1),
        "ticket": round(fit_ticket * 100, 1),
        "dso": round(fit_dso * 100, 1),
        "logistica": round(fit_log * 100, 1),
        "peso_familia": contratacao.familia_codigo or "-",
        "orgao_prioritario": orgao_prio,
    }
    return Decimal(str(score_num)), detalhes


def _resolver_municipio(raw):
    codigo_ibge, nome_municipio = extrair_municipio(raw)
    municipio = None
    fora_do_anel = False
    if codigo_ibge:
        municipio = Municipio.objects.filter(codigo_ibge=codigo_ibge).first()
        if municipio is None and nome_municipio:
            municipio = Municipio.objects.filter(nome__iexact=nome_municipio).first()
    elif nome_municipio:
        municipio = Municipio.objects.filter(nome__iexact=nome_municipio).first()
    if municipio is not None and not municipio.no_anel:
        fora_do_anel = True
    return municipio, fora_do_anel


def processar_contratacao(
    raw,
    notifier=None,
    incluir=None,
    excluir=None,
    fonte=None,
    coletar_itens=False,
    client=None,
):
    """Salva ou atualiza uma contratação e, se for nova e relevante, cria o Alerta.

    Na re-coleta, atualiza campos mutáveis (status, valor_homologado, datas, score,
    família, órgão) preservando os campos de triagem interna.
    Devolve (contratacao, criado, alerta_criado).
    """
    numero = raw.get("numeroControlePNCP") or raw.get("numero_controle_pncp")
    if not numero:
        logger.warning("Registro sem numeroControlePNCP ignorado: %r", raw)
        return None, False, False

    fonte_efetiva = fonte or raw.get("fonte") or "pncp"
    municipio, fora_do_anel = _resolver_municipio(raw)
    razao_social, cnpj, unidade_nome, esfera = extrair_orgao(raw)
    orgao = resolver_orgao(
        razao_social,
        cnpj=cnpj,
        unidade_nome=unidade_nome,
        municipio=municipio,
        esfera=esfera or ("municipal" if fonte_efetiva == "tcm" else "estadual"),
    )

    valor_estimado = _decimal(raw.get("valorTotalEstimado"))
    valor_homologado = _decimal(raw.get("valorTotalHomologado"))
    valor_suspeito = False
    if valor_estimado is not None and valor_estimado > VALOR_MAXIMO_PLAUSIVEL:
        valor_suspeito = True
    if (
        valor_estimado is not None
        and valor_homologado
        and valor_homologado > 0
        and valor_estimado / valor_homologado > RAZAO_MAXIMA_ESTIMADO_HOMOLOGADO
    ):
        valor_suspeito = True

    modalidade = (
        raw.get("codigoModalidadeContratacao")
        or raw.get("modalidadeId")
        or raw.get("modalidade")
    )
    objeto = raw.get("objetoCompra") or raw.get("objeto") or ""
    itens_texto = " ".join(str(i.get("descricao") or "") for i in (raw.get("itens") or []))
    relevante, familia_codigo, keywords_casadas = classificar_texto(
        f"{objeto} {itens_texto}".strip(), incluir=incluir, excluir=excluir
    )

    data_pub = _data_date(raw.get("dataPublicacaoPncp") or raw.get("dataPublicacao"))
    link_padrao = (
        f"https://pncp.gov.br/app/editais?q={numero}" if fonte_efetiva == "pncp" else ""
    )
    raw_armazenado = raw.get("_raw_original") if "_raw_original" in raw else raw

    defaults = {
        "orgao": orgao,
        "municipio": municipio,
        "modalidade_codigo": int(modalidade) if modalidade else 0,
        "objeto": objeto,
        "valor_estimado": valor_estimado,
        "valor_homologado": valor_homologado,
        "data_publicacao": data_pub,
        "data_abertura": _data(raw.get("dataAberturaProposta")),
        "data_encerramento": _data(raw.get("dataEncerramentoProposta")),
        "status": raw.get("situacaoCompraNome") or raw.get("situacaoCompra") or raw.get("status") or "",
        "fonte": fonte_efetiva,
        "familia_codigo": familia_codigo,
        "relevante": relevante,
        "keywords_casadas": ", ".join(keywords_casadas)[:255],
        "link_pncp": raw.get("link") if raw.get("link") is not None else link_padrao,
        "fora_do_anel": fora_do_anel,
        "valor_suspeito": valor_suspeito,
        "raw": raw_armazenado,
    }

    contratacao, criado = Contratacao.objects.get_or_create(
        numero_controle_pncp=numero, defaults=defaults
    )

    if not criado:
        campos_mutaveis = [
            "orgao",
            "municipio",
            "modalidade_codigo",
            "objeto",
            "valor_estimado",
            "valor_homologado",
            "data_publicacao",
            "data_abertura",
            "data_encerramento",
            "status",
            "familia_codigo",
            "relevante",
            "keywords_casadas",
            "fora_do_anel",
            "valor_suspeito",
            "raw",
        ]
        # Preserva família se já veio enriquecida por itens coletados anteriormente
        if not defaults["familia_codigo"] and contratacao.familia_codigo:
            defaults["familia_codigo"] = contratacao.familia_codigo
        if not defaults["relevante"] and contratacao.relevante and contratacao.itens.exists():
            defaults["relevante"] = True
            defaults["keywords_casadas"] = contratacao.keywords_casadas
        for campo in campos_mutaveis:
            setattr(contratacao, campo, defaults[campo])

    score_val, score_det = calcular_score(contratacao)
    contratacao.score = score_val
    contratacao.score_detalhes = score_det
    contratacao.save()

    em_escopo = (
        municipio is None
        or municipio.no_anel
        or (orgao is not None and orgao.eh_prioritario)
    )

    if coletar_itens and relevante and em_escopo and not contratacao.itens.exists():
        try:
            coletar_itens_contratacao(contratacao, client=client)
        except Exception as exc:  # noqa: BLE001 — falha ao buscar itens não aborta coleta
            logger.warning("Falha ao buscar itens de %s: %s", numero, exc)

    alerta_criado = False
    if criado and contratacao.relevante and em_escopo:
        texto = formatar_alerta(contratacao, tipo="nova")
        alerta, alerta_criado_agora = Alerta.objects.get_or_create(
            contratacao=contratacao,
            canal="telegram",
            tipo="nova",
            defaults={"texto": texto},
        )
        alerta_criado = alerta_criado_agora
        if notifier is None:
            notifier = TelegramNotifier()
        ok, erro = notifier.enviar(texto)
        alerta.enviado = ok
        alerta.erro = erro or ""
        if ok:
            alerta.enviado_em = timezone.now()
        alerta.destinatario = notifier.chat_id or ""
        alerta.save()

    return contratacao, criado, alerta_criado


def coletar_itens_contratacao(contratacao, client=None):
    """Busca itens da contratação no PNCP (ou TCM-BA) e atualiza ItemContratacao + score."""
    itens_salvos = 0
    if contratacao.fonte == "tcm":
        from .tcm import TCMClient

        tcm_client = client if isinstance(client, TCMClient) else TCMClient()
        raw = contratacao.raw or {}
        nu_proc = raw.get("nuProcessoAquisicao")
        cd_uni = raw.get("cdUnidade")
        if not (nu_proc and cd_uni):
            return 0
        itens_brutos = tcm_client.itens_licitacao(nu_proc, cd_uni)
        for idx, it in enumerate(itens_brutos, start=1):
            num = int(it.get("nuItem") or it.get("numeroItem") or idx)
            desc = (it.get("dsItem") or it.get("descricao") or "").strip()
            if not desc:
                continue
            ItemContratacao.objects.update_or_create(
                contratacao=contratacao,
                numero_item=num,
                defaults={
                    "descricao": desc,
                    "unidade": (it.get("sgUnidade") or it.get("unidadeMedida") or "")[:30],
                    "quantidade": _decimal(it.get("qtItem") or it.get("quantidade")),
                    "valor_unitario": _decimal(it.get("vlUnitario") or it.get("valorUnitarioEstimado")),
                    "valor_total": _decimal(it.get("vlTotal") or it.get("valorTotal")),
                    "codigo_catmat": str(it.get("cdItem") or "")[:20],
                },
            )
            itens_salvos += 1
    else:
        pncp_client = client if isinstance(client, PNCPClient) else PNCPClient(
            pausa=getattr(settings, "PNCP_PAUSA_SEG", 0.5),
            timeout=getattr(settings, "PNCP_TIMEOUT_SEG", 60),
            retries=getattr(settings, "PNCP_RETRIES", 3),
        )
        detalhe, itens_brutos = pncp_client.detalhe_contratacao(contratacao.numero_controle_pncp)
        if isinstance(detalhe, dict):
            vh = _decimal(detalhe.get("valorTotalHomologado"))
            if vh is not None:
                contratacao.valor_homologado = vh
            st = detalhe.get("situacaoCompraNome") or detalhe.get("situacaoCompra")
            if st:
                contratacao.status = st[:80]
        for idx, it in enumerate(itens_brutos or [], start=1):
            num = int(it.get("numeroItem") or idx)
            desc = (it.get("descricao") or "").strip()
            if not desc:
                continue
            catmat = str(it.get("catalogoCodigoItem") or it.get("ncmNbsCodigo") or "")[:20]
            ItemContratacao.objects.update_or_create(
                contratacao=contratacao,
                numero_item=num,
                defaults={
                    "descricao": desc,
                    "unidade": (it.get("unidadeMedida") or "").strip()[:30],
                    "quantidade": _decimal(it.get("quantidade")),
                    "valor_unitario": _decimal(it.get("valorUnitarioEstimado")),
                    "valor_total": _decimal(it.get("valorTotal")),
                    "codigo_catmat": catmat,
                },
            )
            itens_salvos += 1

    if itens_salvos:
        itens_desc = " ".join(contratacao.itens.values_list("descricao", flat=True))
        relevante, familia, kws = classificar_texto(f"{contratacao.objeto} {itens_desc}")
        if relevante:
            contratacao.relevante = True
            if not contratacao.familia_codigo and familia:
                contratacao.familia_codigo = familia
            if kws:
                contratacao.keywords_casadas = ", ".join(kws)[:255]
        score_val, score_det = calcular_score(contratacao)
        contratacao.score = score_val
        contratacao.score_detalhes = score_det
        contratacao.save()
    return itens_salvos


def coletar_pncp(
    *,
    data_inicial=None,
    data_final=None,
    dias=7,
    modalidades=None,
    uf=None,
    incluir=None,
    excluir=None,
    pca=False,
    coletar_itens=False,
    checkpoint_path="checkpoint.json",
    dry_run=False,
    sem_alerta=False,
    reiniciar=False,
    client=None,
    notifier=None,
    stdout=None,
):
    """Executa a coleta PNCP no período e registra o ColetaLog."""
    hoje = date.today()
    if data_inicial is None or data_final is None:
        data_final = hoje
        data_inicial = hoje - timedelta(days=int(dias))
    uf = uf or getattr(settings, "PNCP_UF", "BA")
    modalidades = list(modalidades or MODALIDADES_COLETAR)
    incluir = incluir if incluir is not None else KEYWORDS
    excluir = excluir if excluir is not None else EXCLUIR_KEYWORDS

    if client is None:
        client = PNCPClient(
            pausa=getattr(settings, "PNCP_PAUSA_SEG", 0.5),
            timeout=getattr(settings, "PNCP_TIMEOUT_SEG", 60),
            retries=getattr(settings, "PNCP_RETRIES", 5),
        )
    if notifier is None and not sem_alerta:
        notifier = TelegramNotifier()

    periodo_chave = f"{data_inicial.isoformat()}:{data_final.isoformat()}:{uf}"
    checkpoint = (
        PNCPClient.carregar_checkpoint(checkpoint_path)
        if checkpoint_path and not reiniciar
        else {}
    )
    if checkpoint.get("_periodo") != periodo_chave:
        checkpoint = {"_periodo": periodo_chave}

    log = ColetaLog.objects.create(
        fonte="pncp",
        data_inicial=data_inicial,
        data_final=data_final,
        modalidades=",".join(str(m) for m in modalidades),
        checkpoint={"retomado_de": dict(checkpoint)} if len(checkpoint) > 1 else {},
    )

    recebidos = novos = ignorados = alertas = pca_criados = 0
    erros = []
    concluiu_tudo = False
    try:
        for modalidade in modalidades:
            chave = f"modalidade_{modalidade}"
            if checkpoint.get(chave) == "concluida":
                if stdout is not None:
                    stdout.write(f"Modalidade {modalidade}: já concluída no checkpoint, pulando.")
                continue
            registros = client.iter_contratacoes(
                data_inicial, data_final, modalidade, uf=uf
            )
            for raw in filtrar(registros, incluir=None, excluir=None):
                recebidos += 1
                if dry_run:
                    continue
                try:
                    _, criado, alerta = processar_contratacao(
                        raw,
                        notifier=notifier,
                        incluir=incluir,
                        excluir=excluir,
                        coletar_itens=coletar_itens,
                        client=client,
                    )
                except Exception as exc:  # noqa: BLE001 — coleta não pode morrer por 1 registro
                    ignorados += 1
                    erros.append(f"{raw.get('numeroControlePNCP')}: {exc}")
                    continue
                novos += int(criado)
                alertas += int(alerta)
            checkpoint[chave] = "concluida"
            if checkpoint_path and not dry_run:
                PNCPClient.salvar_checkpoint(checkpoint_path, checkpoint)

        if pca and not dry_run:
            try:
                pca_criados = coletar_pca(client=client, data_inicial=data_inicial, data_final=data_final, uf=uf)
            except Exception as exc:  # noqa: BLE001 — PCA é best-effort: não derruba a coleta principal
                erros.append(f"PCA indisponível: {exc}")
                if stdout is not None:
                    stdout.write(
                        f"PCA indisponível ({exc}); coleta principal preservada."
                    )
            else:
                if stdout is not None:
                    stdout.write(f"PCA: {pca_criados} itens coletados.")

        concluiu_tudo = True
    except Exception as exc:  # noqa: BLE001 — registra o erro no log e re-levanta
        erros.append(str(exc))
        raise
    finally:
        log.registros_recebidos = recebidos
        log.registros_novos = novos
        log.registros_ignorados = ignorados
        log.alertas_criados = alertas
        log.erros = "\n".join(erros[:50])
        log.checkpoint = dict(checkpoint)
        log.save()
        if concluiu_tudo and checkpoint_path and not dry_run:
            PNCPClient.salvar_checkpoint(checkpoint_path, {})

    return log, {
        "data_inicial": data_inicial,
        "data_final": data_final,
        "uf": uf,
        "modalidades": modalidades,
        "recebidos": recebidos,
        "novos": novos,
        "alertas": alertas,
        "ignorados": ignorados,
        "pca_criados": pca_criados,
    }


def _salvar_item_pca(raw_plano, raw_item, ano_padrao):
    cnpj = raw_plano.get("orgaoEntidadeCnpj") or raw_plano.get("cnpjOrgao") or raw_plano.get("cnpj") or ""
    nome_orgao = raw_plano.get("orgaoEntidadeRazaoSocial") or raw_plano.get("nomeOrgao") or ""
    ano = int(raw_plano.get("anoPca") or raw_plano.get("ano") or ano_padrao)
    id_pca = raw_plano.get("idPcaPncp") or f"{cnpj}:{ano}"
    num_item = raw_item.get("numeroItem")
    desc = (raw_item.get("descricaoItem") or raw_item.get("descricao") or "").strip()
    chave_seed = f"{id_pca}:{num_item or ''}:{hashlib.md5(desc.encode('utf-8')).hexdigest()[:12]}"
    chave_item = chave_seed[:120]

    relevante, familia, kws = classificar_texto(desc)
    orgao = Orgao.objects.filter(cnpj=cnpj).first() if cnpj else None
    municipio = orgao.municipio if orgao and orgao.municipio else None
    valor = _decimal(
        raw_item.get("valorTotal")
        or raw_item.get("valorOrcamentoExercicio")
        or raw_item.get("valorEstimado")
    )
    _, criado = PCAItem.objects.update_or_create(
        chave_item=chave_item,
        defaults={
            "orgao_cnpj": cnpj[:18],
            "orgao_nome": nome_orgao[:255],
            "orgao": orgao,
            "municipio": municipio,
            "ano": ano,
            "numero_item": int(num_item) if str(num_item or "").isdigit() else None,
            "descricao": desc[:1000],
            "unidade": (raw_item.get("unidadeFornecimento") or "")[:40],
            "quantidade": _decimal(raw_item.get("quantidadeEstimada")),
            "valor_estimado": valor,
            "data_desejada": _data_date(raw_item.get("dataDesejada")),
            "classificacao_codigo": str(
                raw_item.get("classificacaoSuperiorCodigo") or raw_item.get("codigoItem") or ""
            )[:30],
            "classificacao_nome": str(
                raw_item.get("classificacaoSuperiorNome") or raw_item.get("pdmDescricao") or ""
            )[:150],
            "relevante": relevante,
            "familia_codigo": familia,
            "keywords_casadas": ", ".join(kws)[:255],
            "raw": raw_item,
        },
    )
    return criado


def coletar_pca(*, client=None, data_inicial=None, data_final=None, uf="BA", cnpjs=None):
    """Coleta itens do PCA (/v1/pca/atualizacao) filtrando por CNPJs de interesse."""
    hoje = date.today()
    if data_inicial is None or data_final is None:
        data_final = hoje
        data_inicial = hoje - timedelta(days=30)
    if client is None:
        client = PNCPClient(
            pausa=getattr(settings, "PNCP_PAUSA_SEG", 0.5),
            timeout=getattr(settings, "PNCP_TIMEOUT_SEG", 60),
            retries=2,
        )
    if cnpjs is None:
        cnpjs = list(
            Orgao.objects.filter(Q(prioritario=True) | Q(municipio__no_anel=True))
            .exclude(cnpj__isnull=True)
            .exclude(cnpj="")
            .values_list("cnpj", flat=True)
            .distinct()[:60]
        )

    processados = 0
    for reg in client.iter_pca(data_inicial, data_final, uf=uf, cnpjs=cnpjs or None):
        itens = reg.get("itens")
        if isinstance(itens, list) and itens:
            for item in itens:
                _salvar_item_pca(reg, item, data_final.year)
                processados += 1
        else:
            _salvar_item_pca(reg, reg, data_final.year)
            processados += 1
    return processados


def _coletar_pca(client, data_inicial, data_final, uf):
    """Alias interno mantido para compatibilidade."""
    return coletar_pca(client=client, data_inicial=data_inicial, data_final=data_final, uf=uf)


def reprocessar_base():
    """Reavalia órgãos prioritários, família, relevância e score em toda a base."""
    with transaction.atomic():
        Orgao.objects.filter(ug_fiplan__gt="", prioritario=False).update(prioritario=True)
        seeds_cache = [
            (s, _chaves_seed_orgao(s))
            for s in Orgao.objects.filter(
                Q(ug_fiplan__gt="") | Q(prioritario=True, cnpj__isnull=True)
            )
        ]

        def _match_cached(razao_social, unidade_nome=None):
            rs_norm = normalizar(razao_social)
            un_norm = normalizar(unidade_nome)
            if not rs_norm and not un_norm:
                return []
            eh_municipal = "municipal" in rs_norm or rs_norm.startswith("pm ") or "prefeitura" in rs_norm
            if eh_municipal and not un_norm:
                return []
            res = []
            for s, chaves in seeds_cache:
                for c in chaves:
                    if un_norm and (c == un_norm or (len(c) >= 8 and c in un_norm)):
                        res.append(s)
                        break
                    if not eh_municipal and rs_norm:
                        if c == rs_norm or (len(c) >= 10 and (c in rs_norm or rs_norm in c)):
                            res.append(s)
                            break
            return res

        orgaos_vinculados = 0
        for org in Orgao.objects.filter(cnpj__isnull=False).exclude(cnpj=""):
            seeds = _match_cached(org.nome)
            if seeds:
                fams = [s.familia_codigo for s in seeds if s.familia_codigo]
                antes = (org.prioritario, org.familias_alvo, org.familia_codigo)
                org.prioritario = True
                _mesclar_familias_orgao(org, fams)
                if (org.prioritario, org.familias_alvo, org.familia_codigo) != antes:
                    org.save()
                    orgaos_vinculados += 1
                for s in seeds:
                    if s.pk != org.pk and s.orgao_canonico_id != org.pk:
                        s.orgao_canonico = org
                        s.save(update_fields=["orgao_canonico"])

        atualizar = []
        for c in Contratacao.objects.select_related("municipio", "orgao").prefetch_related("itens"):
            raw = c.raw or {}
            unidade = raw.get("unidadeOrgao") or {}
            unidade_nome = unidade.get("nomeUnidade") if isinstance(unidade, dict) else None
            if c.orgao and unidade_nome:
                seeds_u = _match_cached(c.orgao.nome, unidade_nome=unidade_nome)
                if seeds_u:
                    fams = [s.familia_codigo for s in seeds_u if s.familia_codigo]
                    antes_u = (c.orgao.prioritario, c.orgao.familias_alvo, c.orgao.familia_codigo)
                    c.orgao.prioritario = True
                    _mesclar_familias_orgao(c.orgao, fams)
                    if (c.orgao.prioritario, c.orgao.familias_alvo, c.orgao.familia_codigo) != antes_u:
                        c.orgao.save()
                        orgaos_vinculados += 1
                    for s in seeds_u:
                        if s.pk != c.orgao.pk and s.orgao_canonico_id != c.orgao.pk:
                            s.orgao_canonico = c.orgao
                            s.save(update_fields=["orgao_canonico"])

            itens_desc = " ".join(it.descricao for it in c.itens.all())
            relevante, familia, kws = classificar_texto(f"{c.objeto} {itens_desc}".strip())
            c.relevante = relevante
            c.familia_codigo = familia
            c.keywords_casadas = ", ".join(kws)[:255]
            if c.municipio_id:
                c.fora_do_anel = not c.municipio.no_anel
            score_val, score_det = calcular_score(c)
            c.score = score_val
            c.score_detalhes = score_det
            atualizar.append(c)

        if atualizar:
            Contratacao.objects.bulk_update(
                atualizar,
                [
                    "relevante",
                    "familia_codigo",
                    "keywords_casadas",
                    "fora_do_anel",
                    "score",
                    "score_detalhes",
                ],
                batch_size=500,
            )
    return {"orgaos_vinculados": orgaos_vinculados, "contratacoes_atualizadas": len(atualizar)}


def texto_busca_contratacao(contratacao):
    """Texto normalizado usado pela busca da listagem."""
    return normalizar(f"{contratacao.objeto} {contratacao.numero_controle_pncp}")
