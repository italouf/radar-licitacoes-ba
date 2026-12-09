"""Coleta PNCP — o coração do radar.

Uso:
    python manage.py poll_pncp --dias 7
    python manage.py poll_pncp --de 2026-12-01 --ate 2026-12-09 --modalidade 6 --modalidade 8
    python manage.py poll_pncp --dias 30 --pca        # inclui o PCA do mês
    python manage.py poll_pncp --dias 7 --dry-run     # só conta, não salva
    python manage.py poll_pncp --dias 7 --sem-alerta  # coleta sem notificar

Padrão (mesmo do pncp-cli): coleta por modalidade × janela, com checkpoint
em JSON para retomar de onde parou, e dedupe por numeroControlePNCP na
carga (a retomada é at-least-once por página — reemissão não duplica).
"""
import json
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from radar.constants import EXCLUIR_KEYWORDS, KEYWORDS, MODALIDADES_COLETAR
from radar.models import ColetaLog, PCAItem
from radar.services.notify import TelegramNotifier
from radar.services.pncp import PNCPClient, filtrar
from radar.services.radar import processar_contratacao


class Command(BaseCommand):
    help = "Coleta contratações do PNCP (UF BA) e gera alertas para as famílias-alvo."

    def add_arguments(self, parser):
        parser.add_argument("--de", help="data inicial (AAAA-MM-DD)")
        parser.add_argument("--ate", help="data final (AAAA-MM-DD)")
        parser.add_argument("--dias", type=int, default=7,
                            help="últimos N dias (padrão: 7; ignorado se --de/--ate)")
        parser.add_argument("--modalidade", type=int, action="append",
                            dest="modalidades", default=None,
                            help="código PNCP (repetível; padrão: 6, 8, 12, 9)")
        parser.add_argument("--uf", default="BA")
        parser.add_argument("--incluir", action="append", default=None,
                            help="termo que o objeto deve conter (repetível)")
        parser.add_argument("--excluir", action="append", default=None,
                            help="termo que descarta o registro (repetível)")
        parser.add_argument("--pca", action="store_true",
                            help="também coleta o PCA do período (demanda futura)")
        parser.add_argument("--checkpoint", default="checkpoint.json",
                            help="arquivo de checkpoint para retomar a coleta")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--sem-alerta", action="store_true")

    def handle(self, *args, **options):
        hoje = date.today()
        if options["de"] and options["ate"]:
            data_inicial = date.fromisoformat(options["de"])
            data_final = date.fromisoformat(options["ate"])
        else:
            data_final = hoje
            data_inicial = hoje - timedelta(days=options["dias"])
        modalidades = options["modalidades"] or MODALIDADES_COLETAR
        incluir = options["incluir"] or KEYWORDS
        excluir = options["excluir"] or EXCLUIR_KEYWORDS

        client = PNCPClient()
        notifier = None if options["sem_alerta"] else TelegramNotifier()
        checkpoint = PNCPClient.carregar_checkpoint(options["checkpoint"])

        log = ColetaLog.objects.create(
            fonte="pncp",
            data_inicial=data_inicial,
            data_final=data_final,
            modalidades=",".join(str(m) for m in modalidades),
            checkpoint={"retomado_de": checkpoint} if checkpoint else {},
        )
        recebidos = novos = ignorados = alertas = 0
        erros = []
        try:
            for modalidade in modalidades:
                chave = f"modalidade_{modalidade}"
                if checkpoint.get(chave) == "concluida":
                    self.stdout.write(f"Modalidade {modalidade}: já concluída no checkpoint, pulando.")
                    continue
                registros = client.iter_contratacoes(
                    data_inicial, data_final, modalidade, uf=options["uf"]
                )
                for raw in filtrar(registros, incluir=None, excluir=None):
                    # Filtra depois da coleta (o checkpoint é incompatível com
                    # --incluir/--excluir, como no pncp-cli): carrega tudo e
                    # decide aqui o que vira alerta.
                    recebidos += 1
                    if options["dry_run"]:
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
                PNCPClient.salvar_checkpoint(options["checkpoint"], checkpoint)

            if options["pca"] and not options["dry_run"]:
                self._coletar_pca(client, data_inicial, data_final, options["uf"])
        except Exception as exc:  # noqa: BLE001 — registra o erro no log e re-levanta
            erros.append(str(exc))
            raise
        finally:
            log.registros_recebidos = recebidos
            log.registros_novos = novos
            log.registros_ignorados = ignorados
            log.alertas_criados = alertas
            log.erros = "\n".join(erros[:50])
            log.checkpoint = checkpoint
            log.save()

        self.stdout.write(
            self.style.SUCCESS(
                f"PNCP {data_inicial} → {data_final} (UF {options['uf']}, "
                f"modalidades {modalidades}): {recebidos} recebidos, "
                f"{novos} novos, {alertas} alertas, {ignorados} ignorados."
            )
        )

    def _coletar_pca(self, client, data_inicial, data_final, uf):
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
        self.stdout.write(f"PCA: {criados} itens coletados.")
