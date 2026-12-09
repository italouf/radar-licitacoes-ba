# Radar de Licitações — Bahia

Monitor de editais e licitações na Bahia, em **Django 5**, para uma startup
baiana que vende materiais de consumo recorrente ao poder público.

Escopo inicial: **PNCP, UF BA** — os 75 municípios do anel de até 200 km de
Salvador mais os órgãos estaduais da Bahia — nas 3 famílias prioritárias do
projeto `nicho-bahia`:

| Família | Nicho | Score |
|---|---|---|
| 89.55 | Café, chá e chocolate | 75,0 |
| 75.10 | Artigos de escritório | 72,7 |
| 85.40 | Papel para higiene | 66,7 |

O coletor segue o padrão do [`pncp-cli`](https://github.com/AnxietyLab/pncp-cli)
(MIT) — APIs públicas `/api/consulta/v1` e `/api/pncp/v1` (a v1 foi
verificada ao vivo em 09/12/2026; a v3 devolveu 403 neste ambiente), checkpoint,
filtros `--incluir`/`--excluir`, janelas de 365 dias, retry em 429 — com
implementação própria neste repositório (nenhum código copiado). A arquitetura
de dados (dedupe por `numeroControlePNCP`, valor suspeito sinalizado e não
apagado, palavras-chave do `mart_radar`) vem do projeto-irmão
`nicho-municipal`.

## Como rodar

```bash
# 1. Ambiente (uv ou pip)
uv venv && uv pip install -r requirements.txt
# ou: python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# 2. Configuração
cp .env.example .env
# edite o .env: SECRET_KEY, e (opcional) TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID

# 3. Banco + base inicial
python manage.py migrate
python manage.py seed          # 6 municípios-polo + 45 órgãos-alvo
python manage.py load_municipios --csv data/municipios_anel.csv  # 138 candidatos (75 no anel)

# 4. Coleta (últimos 7 dias, pregão eletrônico + dispensa + credenciamento + inexigibilidade)
python manage.py poll_pncp --dias 7
python manage.py poll_pncp --dias 30 --pca   # inclui o PCA do mês

# 5. Ver no navegador / admin
python manage.py runserver
# http://127.0.0.1:8000/  (lista com filtros + botão "Atualizar base")  |  http://127.0.0.1:8000/admin/
```

Para rodar todo dia (ex.: cron às 06h e 18h, janela da dispensa):

```bash
0 6,18 * * * cd /caminho/radar-licitacoes-ba && .venv/bin/python manage.py poll_pncp --dias 1 >> logs/poll.log 2>&1
```

## O que o `poll_pncp` faz

1. Coleta contratações publicadas no PNCP por modalidade × janela
   (6 pregão eletrônico, 8 dispensa, 12 credenciamento, 9 inexigibilidade),
   com checkpoint em `checkpoint.json` para retomar de onde parou caso seja
   interrompido (ao concluir todas as modalidades, o checkpoint é limpo; use
   `--reiniciar` para ignorar um checkpoint anterior). Também pode ser disparado
   manualmente pelo botão **Atualizar base** na página inicial.
2. Salva cada contratação com dedupe por `numeroControlePNCP` — re-coleta
   nunca duplica (a retomada é *at-least-once* por página).
3. Casa o objeto com as palavras-chave das 3 famílias (22 termos do
   `mart_radar` do nicho-municipal) e descarta o que casa com a lista de
   exclusão (obra, engenharia, medicamento, vacina, combustível, munição).
4. Para contratação nova e relevante, cria um `Alerta` e tenta enviar ao
   Telegram. **Sem token configurado, nada é enviado**: o alerta fica
   registrado como pendente (modo stub).
5. Com `--pca`, coleta também o PCA do período (demanda futura declarada),
   guardando o payload bruto por órgão/ano.

## Regras de dados

- **Valor suspeito:** estimado > R$ 1 bi, ou > 50x o homologado, é
  sinalizado em `valor_suspeito` — nunca apagado (regra do nicho-municipal).
- **Municípios fora do anel** são guardados com `fora_do_anel=True` e não
  geram alerta; municípios ainda não classificados geram alerta (não se
  descarta o que não se conhece).
- **LGPD:** não coletamos CPF nem dados de pessoa física.

## Estrutura

```
manage.py
config/                 # settings (SQLite por padrão, .env), urls, wsgi/asgi
radar/
  models.py             # Municipio, Orgao, Contratacao, ItemContratacao, PCAItem, Alerta, ColetaLog
  constants.py          # famílias, modalidades, 22 palavras-chave, municípios-polo
  services/
    pncp.py             # cliente PNCP (retry, janelas, paginação, checkpoint, filtro)
    radar.py            # coleta, dedupe, filtro de escopo, criação de alertas
    notify.py           # Telegram (stub sem token)
  management/commands/
    poll_pncp.py        # coleta + PCA + alertas
    seed.py             # base inicial (municípios-polo + órgãos-alvo)
    load_municipios.py  # importa os 138 candidatos (75 no anel) via CSV
  fixtures/
    orgaos_alvo_prioritarios.csv   # 45 órgãos (nicho-bahia)
  templates/radar/      # lista com filtros + atualização manual + detalhe da contratação
  tests/                # filtros, dedupe/alertas, cliente PNCP (mock), views, commands
```

## Testes

```bash
python manage.py test
```

## Pendências (não inventadas — ver `radar/fixtures/README.md`)

- **Lista exata dos 75 municípios do anel (atendida localmente):** extraída de
  `dim_municipio_alvo.parquet` / `exports/dim_municipio_alvo.csv` do
  `nicho-municipal` (138 candidatos: 75 com `no_anel=True` e 63 com
  `no_anel=False`, incluindo as 2 ilhas de ferry) para `data/municipios_anel.csv`
  e importada via `load_municipios --csv`.
- **Token do Telegram:** criar o bot no @BotFather e preencher
  `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` no `.env`.
- **CNPJs dos órgãos estaduais:** o CSV de origem não traz CNPJ; o
  `poll_pncp` preenche quando o órgão aparece no PNCP.
- **TCM-BA:** fora deste MVP — o radar usa TCM-licitações como segunda
  fonte de sinal no nicho-municipal (Ipecaetá, Lamarão e Saubara não
  publicam no PNCP); integrar depois, no mesmo padrão de `ColetaLog`.
- **Validar o campo de município no payload do PNCP** — verificado em
  09/12/2026 com uma resposta real: o município vem em
  `unidadeOrgao.codigoIbge` / `unidadeOrgao.municipioNome`, a modalidade em
  `modalidadeId` e o status em `situacaoCompraNome` (o código já lê esses
  campos). O endpoint de PCA (`/api/consulta/v1/pca`) ainda precisa de
  validação contra uma resposta real.

## Licença

MIT.
