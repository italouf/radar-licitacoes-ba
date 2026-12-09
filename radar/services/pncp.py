"""Cliente PNCP — implementação própria, seguindo o padrão do pncp-cli
(AnxietyLab/pncp-cli, MIT), sem copiar o código dele.

Endpoints: APIs públicas GET do PNCP, /api/consulta/v1 e /api/pncp/v1.
Particularidades tratadas (documentadas no README do pncp-cli):
- o WAF recusa conexões sem User-Agent de navegador; /consulta exige
  Accept: application/json;
- rate limit aparece como HTTP 429 ou como página HTML em resposta 200 —
  ambos são retentados respeitando Retry-After;
- a API /consulta rejeita períodos maiores que 365 dias (HTTP 422) — o
  cliente divide o intervalo em janelas válidas automaticamente;
- coleção vazia é sinalizada como 404 com mensagem descritiva ou 204 No Content —
  vira lista vazia; 404 de detalhe continua sendo tratado como None;
- /itens devolve array JSON direto (não objeto paginado com `data`);
- paginação é seguida até o fim (tamanhoPagina padrão 10 trunca sem aviso).
"""
import json
import logging
import re
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

CONSULTA_BASE = "https://pncp.gov.br/api/consulta/v1"
PNCP_BASE = "https://pncp.gov.br/api/pncp/v1"
MAX_JANELA_DIAS = 365
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 radar-licitacoes-ba/0.1"
)


def normalizar(texto):
    """Minúsculas, sem acentos, espaços colapsados — para casar termos."""
    if not texto:
        return ""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto.lower()).strip()


def _casa_termo(texto_norm, termo_norm):
    """Um termo de uma palavra casa token inteiro; com espaços, casa frase."""
    if " " in termo_norm:
        return termo_norm in texto_norm
    return termo_norm in texto_norm.split()


def filtrar(registros, incluir=None, excluir=None, match="any", campo="objeto"):
    """Filtro local --incluir/--excluir, mesma semântica do pncp-cli.

    `incluir` mantém registros que casam (any = qualquer termo, all = todos);
    `excluir` descarta registros que casam. Comparação ignora caixa e acentos.
    """
    incluir = [normalizar(t) for t in (incluir or []) if t]
    excluir = [normalizar(t) for t in (excluir or []) if t]
    for reg in registros:
        # O PNCP devolve o objeto como `objetoCompra`; aceita `objeto` também.
        texto = normalizar(reg.get("objetoCompra") or reg.get(campo) or "")
        # Também casa contra a descrição dos itens, quando presente.
        itens = reg.get("itens") or []
        if itens:
            texto += " " + " ".join(
                normalizar(i.get("descricao") or "") for i in itens
            )
        if incluir:
            casou = (
                all(_casa_termo(texto, t) for t in incluir)
                if match == "all"
                else any(_casa_termo(texto, t) for t in incluir)
            )
            if not casou:
                continue
        if excluir and any(_casa_termo(texto, t) for t in excluir):
            continue
        yield reg


class PNCPClient:
    """Cliente mínimo do PNCP, com retry, janelas e checkpoint."""

    def __init__(self, pausa=0.5, timeout=60, retries=5, session=None):
        self.pausa = pausa
        self.timeout = timeout
        self.retries = retries
        self.session = session or requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept": "application/json"}
        )

    # -- transporte ---------------------------------------------------------
    def _get(self, url, params=None):
        ultimo_erro = None
        for tentativa in range(self.retries + 1):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                ultimo_erro = exc
                espera = min(2**tentativa, 30)
                logger.warning("PNCP: erro de rede (%s), tentando em %ss", exc, espera)
                time.sleep(espera)
                continue
            if resp.status_code in (204, 404):
                # 204/404 em coleção vazia -> None (chamador trata como lista vazia).
                return None
            if resp.status_code == 429 or _parece_html(resp):
                espera = _retry_after(resp) or min(2**tentativa, 60)
                logger.warning("PNCP: rate limit em %s, esperando %ss", url, espera)
                time.sleep(espera)
                continue
            if resp.status_code >= 500:
                ultimo_erro = RuntimeError(f"HTTP {resp.status_code} em {url}")
                time.sleep(min(2**tentativa, 30))
                continue
            resp.raise_for_status()
            if not getattr(resp, "content", b"dummy"):
                return None
            return resp.json()
        raise RuntimeError(f"PNCP: falhou após {self.retries} tentativas: {ultimo_erro}")

    def _paginar(self, url, params, chave="data"):
        """Segue a paginação até o fim; aceita lista direta ou objeto paginado."""
        params = dict(params or {})
        params.setdefault("tamanhoPagina", 50)
        pagina = 1
        while True:
            params["pagina"] = pagina
            payload = self._get(url, params)
            if payload is None:
                return
            if isinstance(payload, list):
                if not payload:
                    return
                yield from payload
                return
            registros = payload.get(chave) or payload.get("data") or []
            if not registros:
                return
            yield from registros
            total_paginas = payload.get("totalPaginas") or payload.get("totalPages")
            if total_paginas is None or pagina >= int(total_paginas):
                return
            pagina += 1
            time.sleep(self.pausa)

    # -- contratações -------------------------------------------------------
    def iter_contratacoes(self, data_inicial, data_final, modalidade, uf="BA"):
        """Contratações publicadas no período, por modalidade.

        Divide intervalos > 365 dias em janelas válidas (a API devolve 422).
        """
        inicio = _como_data(data_inicial)
        fim = _como_data(data_final)
        while inicio <= fim:
            janela_fim = min(inicio + timedelta(days=MAX_JANELA_DIAS - 1), fim)
            yield from self._paginar(
                f"{CONSULTA_BASE}/contratacoes/publicacao",
                {
                    "dataInicial": inicio.strftime("%Y%m%d"),
                    "dataFinal": janela_fim.strftime("%Y%m%d"),
                    "codigoModalidadeContratacao": modalidade,
                    "uf": uf,
                },
            )
            inicio = janela_fim + timedelta(days=1)

    def detalhe_contratacao(self, numero_controle):
        """Detalhe (/api/consulta/v1) e itens (/api/pncp/v1) de uma contratação."""
        cnpj, ano, sequencial = _decompor_controle(numero_controle)
        detalhe = None
        try:
            detalhe = self._get(f"{CONSULTA_BASE}/orgaos/{cnpj}/compras/{ano}/{sequencial}")
        except Exception as exc:  # noqa: BLE001 — busca itens mesmo se detalhe falhar
            logger.warning("PNCP detalhe falhou para %s: %s", numero_controle, exc)
        itens_url = f"{PNCP_BASE}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
        itens = list(self._paginar(itens_url, {}))
        return detalhe, itens

    def iter_pca(self, data_inicial, data_final, uf="BA", cnpjs=None):
        """PCA via /api/consulta/v1/pca/atualizacao (filtrado por CNPJ para evitar timeout).

        Sem CNPJ o endpoint global do PNCP frequentemente dá timeout; quando `cnpjs` é
        informado, consulta cada CNPJ separadamente com tolerância a 204/404/403/timeout.
        """
        inicio = _como_data(data_inicial)
        fim = _como_data(data_final)
        # /pca/atualizacao trabalha bem em janelas menores
        while inicio <= fim:
            janela_fim = min(inicio + timedelta(days=30), fim)
            alvos = list(cnpjs) if cnpjs else [None]
            for cnpj in alvos:
                params = {
                    "dataInicio": inicio.strftime("%Y%m%d"),
                    "dataFim": janela_fim.strftime("%Y%m%d"),
                }
                if cnpj:
                    params["cnpj"] = cnpj
                try:
                    yield from self._paginar(f"{CONSULTA_BASE}/pca/atualizacao", params)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("PNCP PCA falhou (cnpj=%s): %s", cnpj or "*", exc)
                if cnpj and self.pausa:
                    time.sleep(min(self.pausa, 0.3))
            inicio = janela_fim + timedelta(days=1)

    # -- checkpoint ---------------------------------------------------------
    @staticmethod
    def carregar_checkpoint(caminho):
        caminho = Path(caminho)
        if caminho.exists():
            return json.loads(caminho.read_text(encoding="utf-8"))
        return {}

    @staticmethod
    def salvar_checkpoint(caminho, dados):
        caminho = Path(caminho)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def _parece_html(resp):
    ctype = resp.headers.get("Content-Type", "")
    return "text/html" in ctype


def _retry_after(resp):
    try:
        return int(resp.headers.get("Retry-After") or 0) or None
    except (TypeError, ValueError):
        return None


def _como_data(valor):
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor))


def _decompor_controle(numero_controle):
    """Decompõe numeroControlePNCP em (cnpj, ano, sequencial).

    Aceita tanto o formato real do PNCP ('CNPJ-1-000341/2026' -> ('CNPJ', '2026', '341'))
    quanto o formato simplificado ('CNPJ-2026-341').
    """
    texto = str(numero_controle).strip()
    if "/" in texto and "-" in texto:
        parte_esq, ano = texto.rsplit("/", 1)
        partes = parte_esq.split("-")
        if len(partes) == 3 and partes[0] and ano.isdigit():
            seq = str(int(partes[2])) if partes[2].isdigit() else partes[2]
            return partes[0], ano, seq
    partes = texto.split("-")
    if len(partes) != 3:
        raise ValueError(f"Número de controle inválido: {numero_controle!r}")
    return partes[0], partes[1], partes[2]
