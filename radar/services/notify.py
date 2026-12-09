"""Notificador Telegram (stub seguro) e formatadores acionáveis.

Sem TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID configurados, nada é enviado:
o alerta fica registrado no banco como pendente e o envio é apenas logado.
Nenhuma credencial é inventada ou embutida no código.
"""
import logging

import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


class TelegramNotifier:
    def __init__(self, token=None, chat_id=None):
        self.token = token if token is not None else settings.TELEGRAM_BOT_TOKEN
        self.chat_id = chat_id if chat_id is not None else settings.TELEGRAM_CHAT_ID

    @property
    def configurado(self):
        return bool(self.token and self.chat_id)

    def enviar(self, texto):
        """Envia `texto` ao chat. Retorna (ok, erro_ou_None)."""
        if not self.configurado:
            logger.info(
                "Telegram não configurado — alerta registrado, não enviado. "
                "Defina TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env."
            )
            return False, "telegram não configurado (modo stub)"
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": texto},
                timeout=30,
            )
            resp.raise_for_status()
            return True, None
        except requests.RequestException as exc:
            logger.warning("Telegram: falha ao enviar: %s", exc)
            return False, str(exc)


def _formatar_brl(valor):
    if valor is None:
        return "valor não informado"
    return (
        f"R$ {valor:,.2f}".replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
    )


def _descrever_prazo(contratacao, agora=None):
    ref = contratacao.data_abertura or contratacao.data_encerramento
    if not ref:
        return "data de abertura não informada"
    agora = agora or timezone.now()
    ref_local = timezone.localtime(ref) if timezone.is_aware(ref) else ref
    agora_local = timezone.localtime(agora) if timezone.is_aware(agora) else agora
    data_str = ref_local.strftime("%d/%m/%Y %H:%M")
    delta_dias = (ref_local.date() - agora_local.date()).days
    if delta_dias < 0:
        return f"{data_str} (encerrada há {-delta_dias} d)"
    if delta_dias == 0:
        return f"{data_str} (HOJE)"
    if delta_dias == 1:
        return f"{data_str} (AMANHÃ)"
    return f"{data_str} (em {delta_dias} d)"


def formatar_alerta(contratacao, tipo="nova"):
    """Texto acionável do alerta: score, família, logística, DSO, teto e prazo."""
    titulos = {
        "nova": "🔔 Nova oportunidade",
        "lembrete_d1": "⏰ Lembrete AMANHÃ (D-1)",
        "lembrete_d0": "🚨 Lembrete HOJE (D-0)",
    }
    titulo = titulos.get(tipo, "🔔 Oportunidade")
    score_txt = f"Score {float(contratacao.score or 0):.0f}/100"

    badges_teto = []
    if contratacao.dentro_teto_dispensa:
        badges_teto.append("✅ Teto Dispensa (≤ R$ 65.492,11)")
    elif contratacao.dentro_teto_me_epp:
        badges_teto.append("✅ Exclusivo ME/EPP (≤ R$ 80 mil)")

    familia_txt = ""
    if contratacao.familia_codigo:
        nome_fam = contratacao.familia_nome
        familia_txt = (
            f"🏷️ Família {contratacao.familia_codigo}"
            + (f" — {nome_fam}" if nome_fam else "")
        )

    mun = contratacao.municipio
    if mun:
        partes_loc = [mun.nome]
        detalhes_loc = []
        if mun.polo:
            detalhes_loc.append(mun.polo)
        if mun.distancia_km is not None:
            detalhes_loc.append(f"{float(mun.distancia_km):.0f} km")
        if mun.ferry:
            detalhes_loc.append("ferry")
        loc_txt = f"{mun.nome}" + (f" ({' · '.join(detalhes_loc)})" if detalhes_loc else "")
        if mun.dso_mediana is not None:
            if mun.dso_risco == "alto":
                dso_txt = f"⚠️ DSO {float(mun.dso_mediana):.0f}d (risco alto)"
            elif mun.dso_risco == "medio":
                dso_txt = f"🟡 DSO {float(mun.dso_mediana):.0f}d"
            else:
                dso_txt = f"🟢 DSO {float(mun.dso_mediana):.0f}d"
        else:
            dso_txt = "DSO s/ dados"
    else:
        loc_txt = "BA (município não identificado)"
        dso_txt = ""

    orgao = contratacao.orgao
    orgao_txt = ""
    if orgao:
        estrela = "⭐ " if orgao.eh_prioritario else ""
        orgao_txt = f"🏛️ {estrela}{orgao.nome[:120]}"

    linhas = [
        f"{titulo} [{score_txt}] — {contratacao.modalidade_nome} ({contratacao.get_fonte_display()})",
        contratacao.objeto[:280],
    ]
    if familia_txt:
        linhas.append(familia_txt)
    if orgao_txt:
        linhas.append(orgao_txt)
    if badges_teto:
        linhas.append(" · ".join(badges_teto))

    info_loc = f"📍 {loc_txt}" + (f" · {dso_txt}" if dso_txt else "")
    linhas.append(f"{info_loc} · 💰 {_formatar_brl(contratacao.valor_estimado)}")
    linhas.append(f"🗓️ Abertura: {_descrever_prazo(contratacao)}")
    linhas.append(f"🔗 {contratacao.link_pncp or contratacao.numero_controle_pncp}")
    return "\n".join(linhas)


def formatar_resumo_diario(novas, lembretes_d0, lembretes_d1):
    """Formata o resumo matinal (07h) com novas 24h e lembretes D-0 / D-1."""
    linhas = [f"☀️ Resumo Matinal do Radar — {timezone.localdate():%d/%m/%Y}"]
    if lembretes_d0:
        linhas.append(f"\n🚨 ABREM HOJE ({len(lembretes_d0)}):")
        for c in lembretes_d0[:10]:
            mun = c.municipio.nome if c.municipio else "BA"
            linhas.append(
                f"• [{float(c.score or 0):.0f}] {mun} — {c.objeto[:90]} ({_formatar_brl(c.valor_estimado)})"
            )
    if lembretes_d1:
        linhas.append(f"\n⏰ ABREM AMANHÃ ({len(lembretes_d1)}):")
        for c in lembretes_d1[:10]:
            mun = c.municipio.nome if c.municipio else "BA"
            linhas.append(
                f"• [{float(c.score or 0):.0f}] {mun} — {c.objeto[:90]} ({_formatar_brl(c.valor_estimado)})"
            )
    if novas:
        linhas.append(f"\n🆕 NOVAS NAS ÚLTIMAS 24h ({len(novas)}):")
        for c in novas[:12]:
            mun = c.municipio.nome if c.municipio else "BA"
            fam = f"[{c.familia_codigo}] " if c.familia_codigo else ""
            linhas.append(
                f"• [{float(c.score or 0):.0f}] {fam}{mun} — {c.objeto[:90]}"
            )
    if not (lembretes_d0 or lembretes_d1 or novas):
        linhas.append("\nNenhuma oportunidade relevante nova ou vencendo hoje/amanhã.")
    return "\n".join(linhas)
