"""Notificador Telegram (stub seguro).

Sem TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID configurados, nada é enviado:
o alerta fica registrado no banco como pendente e o envio é apenas logado.
Nenhuma credencial é inventada ou embutida no código.
"""
import logging

import requests
from django.conf import settings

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


def formatar_alerta(contratacao):
    """Texto curto do alerta, com o essencial para decidir abrir o edital."""
    valor = (
        f"R$ {contratacao.valor_estimado:,.2f}".replace(",", "X")
        .replace(".", ",")
        .replace("X", ".")
        if contratacao.valor_estimado is not None
        else "valor não informado"
    )
    abertura = (
        contratacao.data_abertura.strftime("%d/%m/%Y %H:%M")
        if contratacao.data_abertura
        else "data de abertura não informada"
    )
    municipio = contratacao.municipio.nome if contratacao.municipio else "BA"
    return (
        f"🔔 Nova licitação — {contratacao.modalidade_nome}\n"
        f"{contratacao.objeto[:300]}\n"
        f"📍 {municipio} · 💰 {valor}\n"
        f"🗓️ Abertura: {abertura}\n"
        f"🔗 {contratacao.link_pncp or contratacao.numero_controle_pncp}"
    )
