"""Cliente e coletor do Portal TCM-BA (portaltcm-api.tcm.ba.gov.br).

Usado para cobrir os municípios do anel que não publicam no PNCP (como
Ipecaetá, Lamarão e Saubara — decisão G4/D3 do nicho-municipal) e enriquecer
o monitoramento municipal com o mesmo modelo Contratacao / ColetaLog.
"""
import logging
import time
from datetime import date, datetime, timedelta

import requests
from django.utils import timezone
from django.utils.timezone import make_aware

from ..constants import CANAL_PARA_PNCP_MODALIDADE, TCM_MODALIDADES, TCM_PARA_CANAL
from ..models import ColetaLog, Municipio
from .pncp import USER_AGENT

logger = logging.getLogger(__name__)

TCM_BASE = "https://portaltcm-api.tcm.ba.gov.br"
MUNICIPIOS_SEM_PNCP = ["2913804", "2919108", "2929750"]  # Ipecaetá, Lamarão, Saubara


class TCMClient:
    """Cliente público da API JSON do TCM-BA (sem credencial)."""

    def __init__(self, pausa=0.5, timeout=60, retries=3, session=None):
        self.pausa = pausa
        self.timeout = timeout
        self.retries = retries
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept": "application/json"}
        )

    def _get(self, url, params=None):
        ultimo_erro = None
        for tentativa in range(self.retries + 1):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                ultimo_erro = exc
                time.sleep(min(2**tentativa, 20))
                continue
            if resp.status_code in (204, 404):
                return []
            if resp.status_code == 429 or resp.status_code >= 500:
                ultimo_erro = RuntimeError(f"HTTP {resp.status_code} em {url}")
                time.sleep(min(2**tentativa, 20))
                continue
            resp.raise_for_status()
            if not getattr(resp, "content", b"dummy"):
                return []
            return resp.json()
        raise RuntimeError(f"TCM-BA falhou após {self.retries} tentativas: {ultimo_erro}")

    def entidades(self, codigo_ibge):
        dados = self._get(f"{TCM_BASE}/api/despesa/entidades", params={"muni": codigo_ibge})
        return dados if isinstance(dados, list) else []

    def licitacoes(self, entidade, ano, mes=None):
        params = {"entidades": entidade, "ano": int(ano)}
        if mes is not None:
            params["mes"] = int(mes)
        dados = self._get(f"{TCM_BASE}/api/licitacao", params=params)
        return dados if isinstance(dados, list) else []

    def itens_licitacao(self, nu_processo, cd_unidade):
        dados = self._get(
            f"{TCM_BASE}/api/licitacao/itens",
            params={"nuProcessoAquisicao": nu_processo, "cdUnidade": cd_unidade},
        )
        return dados if isinstance(dados, list) else []


def _data_tcm_segura(valor, hora=None):
    """Converte data da API do TCM descartando anos absurdos (ex.: 2055, 3026, 7202)."""
    if not valor:
        return None
    texto = str(valor).strip()
    dt = None
    for parser in (
        lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")),
        lambda s: datetime.strptime(s[:10], "%Y-%m-%d"),
        lambda s: datetime.strptime(s[:10], "%d/%m/%Y"),
    ):
        try:
            dt = parser(texto)
            break
        except ValueError:
            continue
    if dt is None:
        return None
    ano_max = date.today().year + 2
    if dt.year < 2020 or dt.year > ano_max:
        return None
    if hora and isinstance(hora, str) and ":" in hora:
        try:
            parts = hora.strip().split(":")
            dt = dt.replace(hour=int(parts[0]), minute=int(parts[1]))
        except (TypeError, ValueError):
            pass
    if timezone.is_naive(dt):
        return make_aware(dt)
    return dt


def traduzir_modalidade_tcm(cd_modalidade):
    try:
        cd = int(cd_modalidade)
    except (TypeError, ValueError):
        return 0, "outros"
    canal = TCM_PARA_CANAL.get(cd, "outros")
    pncp_cod = CANAL_PARA_PNCP_MODALIDADE.get(canal, 0)
    return pncp_cod, canal


def normalizar_licitacao_tcm(reg, municipio, entidade_nome=""):
    """Converte um registro de `/api/licitacao` do TCM para o payload interno."""
    nu_proc = str(reg.get("nuProcessoAquisicao") or reg.get("idEdital") or "").strip()
    nu_edital = str(reg.get("nuEdital") or reg.get("idEdital") or "").strip()
    chave_raw = f"tcm:{municipio.codigo_ibge}:{nu_proc}:{nu_edital}".replace(" ", "")
    numero_controle = chave_raw[:60]

    pncp_mod, canal = traduzir_modalidade_tcm(reg.get("cdModalidade"))
    dt_abertura = _data_tcm_segura(reg.get("dtAberturaProposta"), reg.get("dtHorarioAbertura"))
    dt_publicacao = _data_tcm_segura(reg.get("dtPublicacao")) or _data_tcm_segura(reg.get("dtInclusao"))
    dt_homologacao = _data_tcm_segura(reg.get("dtHomologacao"))

    situacao = (
        reg.get("dsUltimaSituacao")
        or reg.get("dsTipoSituacaoEdital")
        or ("Homologada" if reg.get("Homologado") else "")
    )
    if reg.get("Homologado") and "homolog" not in str(situacao).lower():
        situacao = f"{situacao} (Homologada)".strip()

    valor = reg.get("vlProcessoAquisicao")
    try:
        valor_num = float(valor) if valor is not None and float(valor) > 0 else None
    except (TypeError, ValueError):
        valor_num = None

    cd_mod = reg.get("cdModalidade")
    try:
        mod_nome_tcm = TCM_MODALIDADES.get(int(cd_mod), reg.get("dsModalidade") or "")
    except (TypeError, ValueError):
        mod_nome_tcm = reg.get("dsModalidade") or ""

    raw_enriquecido = dict(reg)
    raw_enriquecido["_tcm_canal"] = canal
    raw_enriquecido["_tcm_modalidade_nome"] = mod_nome_tcm

    return {
        "fonte": "tcm",
        "numeroControlePNCP": numero_controle,
        "codigoIbgeMunicipio": municipio.codigo_ibge,
        "municipio": municipio.nome,
        "orgaoEntidade": {
            "razaoSocial": entidade_nome or f"Município de {municipio.nome}",
            "cnpj": None,
            "esfera": "municipal",
        },
        "codigoModalidadeContratacao": pncp_mod,
        "objetoCompra": (reg.get("dsObjeto") or "").strip(),
        "valorTotalEstimado": valor_num,
        "dataPublicacaoPncp": dt_publicacao.isoformat() if dt_publicacao else None,
        "dataAberturaProposta": dt_abertura.isoformat() if dt_abertura else None,
        "dataEncerramentoProposta": dt_homologacao.isoformat() if dt_homologacao else None,
        "situacaoCompraNome": situacao,
        "link": "",
        "_raw_original": raw_enriquecido,
    }


def coletar_tcm(
    *,
    municipios=None,
    apenas_sem_pncp=False,
    anos=None,
    meses=None,
    so_prefeitura=False,
    incluir=None,
    excluir=None,
    dry_run=False,
    sem_alerta=False,
    client=None,
    notifier=None,
    stdout=None,
):
    """Coleta licitações municipais no TCM-BA e registra ColetaLog(fonte='tcm')."""
    from .notify import TelegramNotifier
    from .radar import processar_contratacao

    hoje = date.today()
    if anos is None or meses is None:
        mes_ant = (hoje.replace(day=1) - timedelta(days=1))
        pares_ano_mes = sorted({(mes_ant.year, mes_ant.month), (hoje.year, hoje.month)})
    else:
        pares_ano_mes = [(int(a), int(m)) for a in anos for m in meses]

    if municipios:
        qs_mun = Municipio.objects.filter(codigo_ibge__in=[str(c) for c in municipios])
    elif apenas_sem_pncp:
        qs_mun = Municipio.objects.filter(codigo_ibge__in=MUNICIPIOS_SEM_PNCP)
    else:
        qs_mun = Municipio.objects.filter(no_anel=True)
    lista_mun = list(qs_mun.order_by("nome"))

    if client is None:
        client = TCMClient()
    if notifier is None and not sem_alerta:
        notifier = TelegramNotifier()

    log = ColetaLog.objects.create(
        fonte="tcm",
        data_inicial=date(pares_ano_mes[0][0], pares_ano_mes[0][1], 1),
        data_final=hoje,
        modalidades=",".join(f"{a}-{m:02d}" for a, m in pares_ano_mes),
    )

    recebidos = novos = ignorados = alertas = 0
    erros = []
    try:
        for mun in lista_mun:
            try:
                ents = client.entidades(mun.codigo_ibge)
            except Exception as exc:  # noqa: BLE001
                erros.append(f"{mun.codigo_ibge} entidades: {exc}")
                continue
            if so_prefeitura and ents:
                prefs = [e for e in ents if "prefeitura" in str(e.get("nm_Unidade", "")).lower()]
                ents = prefs[:1] if prefs else ents[:1]

            for ent in ents:
                cd_unidade = ent.get("cd_Unidade")
                nm_unidade = (ent.get("nm_Unidade") or "").strip()
                if not cd_unidade:
                    continue
                for ano, mes in pares_ano_mes:
                    try:
                        registros = client.licitacoes(cd_unidade, ano=ano, mes=mes)
                    except Exception as exc:  # noqa: BLE001
                        erros.append(f"{mun.codigo_ibge}/{cd_unidade}/{ano}-{mes:02d}: {exc}")
                        continue
                    for reg in registros:
                        recebidos += 1
                        if dry_run:
                            continue
                        try:
                            payload = normalizar_licitacao_tcm(reg, mun, nm_unidade)
                            if not payload["objetoCompra"]:
                                ignorados += 1
                                continue
                            _, criado, alerta = processar_contratacao(
                                payload,
                                notifier=notifier,
                                incluir=incluir,
                                excluir=excluir,
                                fonte="tcm",
                            )
                            novos += int(criado)
                            alertas += int(alerta)
                        except Exception as exc:  # noqa: BLE001
                            ignorados += 1
                            erros.append(f"tcm:{mun.codigo_ibge}/{cd_unidade}: {exc}")
                if client.pausa:
                    time.sleep(min(client.pausa, 0.25))
            if stdout is not None:
                stdout.write(f"TCM {mun.nome}: {recebidos} recebidos até aqui ({novos} novos).")
    finally:
        log.registros_recebidos = recebidos
        log.registros_novos = novos
        log.registros_ignorados = ignorados
        log.alertas_criados = alertas
        log.erros = "\n".join(erros[:50])
        log.save()

    return log, {
        "municipios": len(lista_mun),
        "recebidos": recebidos,
        "novos": novos,
        "alertas": alertas,
        "ignorados": ignorados,
    }
