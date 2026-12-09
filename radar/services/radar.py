"""Processamento de contratações: dedupe, filtro de escopo e alertas.

Regras (herdadas do nicho-municipal):
- Dedupe por numeroControlePNCP: re-coleta nunca duplica (at-least-once).
- Valor estimado implausível (> R$ 1 bi, ou > 50x o homologado) é
  sinalizado em valor_suspeito, nunca apagado.
- Alerta só para contratação NOVA que casa com as palavras-chave e está
  no escopo: município do anel, órgão estadual acompanhado, ou município
  ainda não classificado (não se descarta o que não se conhece).
"""
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.utils import timezone
from django.utils.timezone import make_aware

from ..constants import EXCLUIR_KEYWORDS, KEYWORDS, MODALIDADES_COLETAR
from ..models import Alerta, ColetaLog, Contratacao, Municipio, Orgao, PCAItem
from .notify import TelegramNotifier, formatar_alerta
from .pncp import PNCPClient, filtrar, normalizar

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
        return None
    if timezone.is_naive(dt):
        return make_aware(dt)
    return dt


def extrair_municipio(raw):
    """Devolve (codigo_ibge, nome) se o payload trouxer o município.

    O campo exato varia entre os endpoints do PNCP; por isso tentamos
    várias chaves conhecidas. Se nenhuma existir, devolve (None, None) e
    a contratação fica sem município até a classificação manual.
    """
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
    """Devolve (razao_social, cnpj) do órgão, quando presentes."""
    orgao = raw.get("orgaoEntidade") or {}
    if isinstance(orgao, dict):
        return orgao.get("razaoSocial"), orgao.get("cnpj")
    return None, None


def casa_com_escopo(raw, incluir=None, excluir=None):
    """True se o objeto casa com as palavras-chave e não é excluído."""
    termos_incluir = incluir if incluir is not None else KEYWORDS
    termos_excluir = excluir if excluir is not None else EXCLUIR_KEYWORDS
    return any(filtrar([raw], incluir=termos_incluir, excluir=termos_excluir))


def processar_contratacao(raw, notifier=None, incluir=None, excluir=None):
    """Salva (ou reencontra) uma contratação e, se for nova e relevante,
    cria o Alerta. Devolve (contratacao, criado, alerta_criado)."""
    numero = raw.get("numeroControlePNCP") or raw.get("numero_controle_pncp")
    if not numero:
        logger.warning("Registro sem numeroControlePNCP ignorado: %r", raw)
        return None, False, False

    codigo_ibge, nome_municipio = extrair_municipio(raw)
    municipio = None
    fora_do_anel = False
    if codigo_ibge:
        municipio = Municipio.objects.filter(codigo_ibge=codigo_ibge).first()
        if municipio is None:
            municipio = Municipio.objects.filter(nome__iexact=nome_municipio).first()
        if municipio is not None and not municipio.no_anel:
            fora_do_anel = True
    elif nome_municipio:
        municipio = Municipio.objects.filter(nome__iexact=nome_municipio).first()

    razao_social, cnpj = extrair_orgao(raw)
    orgao = None
    if cnpj:
        orgao = Orgao.objects.filter(cnpj=cnpj).first()
    if orgao is None and razao_social:
        orgao = Orgao.objects.filter(nome__iexact=razao_social).first()
    if orgao is None and razao_social:
        orgao, _ = Orgao.objects.get_or_create(
            nome=razao_social, defaults={"cnpj": cnpj or None}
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
    defaults = {
        "orgao": orgao,
        "municipio": municipio,
        "modalidade_codigo": int(modalidade) if modalidade else 0,
        "objeto": raw.get("objetoCompra") or raw.get("objeto") or "",
        "valor_estimado": valor_estimado,
        "valor_homologado": valor_homologado,
        "data_publicacao": _data(raw.get("dataPublicacaoPncp") or raw.get("dataPublicacao")),
        "data_abertura": _data(raw.get("dataAberturaProposta")),
        "data_encerramento": _data(raw.get("dataEncerramentoProposta")),
        "status": raw.get("situacaoCompraNome") or raw.get("situacaoCompra") or raw.get("status") or "",
        "familia_codigo": "",
        # O payload v1 não traz link; o portal busca pelo nº de controle.
        "link_pncp": raw.get("link") or f"https://pncp.gov.br/app/editais?q={numero}",
        "fora_do_anel": fora_do_anel,
        "valor_suspeito": valor_suspeito,
        "raw": raw,
    }
    # data_publicacao é DateField: normaliza datetime -> date.
    if defaults["data_publicacao"] is not None:
        defaults["data_publicacao"] = defaults["data_publicacao"].date()

    contratacao, criado = Contratacao.objects.get_or_create(
        numero_controle_pncp=numero, defaults=defaults
    )

    alerta_criado = False
    if criado and casa_com_escopo(raw, incluir=incluir, excluir=excluir):
        em_escopo = (
            municipio is None
            or municipio.no_anel
            or (orgao is not None and orgao.familia_codigo)
        )
        if em_escopo:
            texto = formatar_alerta(contratacao)
            alerta, _ = Alerta.objects.get_or_create(
                contratacao=contratacao,
                canal="telegram",
                defaults={"texto": texto},
            )
            alerta_criado = True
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
    checkpoint_path="checkpoint.json",
    dry_run=False,
    sem_alerta=False,
    reiniciar=False,
    client=None,
    notifier=None,
    stdout=None,
):
    """Executa a coleta PNCP no período e registra o ColetaLog.

    O checkpoint serve apenas para retomar uma execução interrompida dentro do
    mesmo período/UF; ao concluir todas as modalidades, o arquivo de checkpoint
    é limpo para que a próxima coleta volte a consultar o PNCP.
    """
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
                # Filtra depois da coleta (o checkpoint é incompatível com
                # --incluir/--excluir, como no pncp-cli): carrega tudo e
                # decide aqui o que vira alerta.
                recebidos += 1
                if dry_run:
                    continue
                try:
                    _, criado, alerta = processar_contratacao(
                        raw, notifier=notifier, incluir=incluir, excluir=excluir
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
            pca_criados = _coletar_pca(client, data_inicial, data_final, uf)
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


def _coletar_pca(client, data_inicial, data_final, uf):
    """PCA mensal: guarda o payload bruto por órgão/ano."""
    criados = 0
    for raw in client.iter_pca(data_inicial, data_final, uf=uf):
        ano = raw.get("ano") or raw.get("anoPca") or data_final.year
        PCAItem.objects.get_or_create(
            orgao_cnpj=raw.get("cnpjOrgao") or raw.get("cnpj") or "",
            ano=int(ano),
            descricao=(raw.get("descricao") or "")[:500],
            defaults={"raw": raw},
        )
        criados += 1
    return criados


def texto_busca_contratacao(contratacao):
    """Texto normalizado usado pela busca da listagem."""
    return normalizar(f"{contratacao.objeto} {contratacao.numero_controle_pncp}")
