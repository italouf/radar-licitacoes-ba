# Radar de Licitações — Bahia

Monitor interno de editais e licitações na Bahia, em **Django 5**, para uma startup
baiana que vende materiais de consumo recorrente ao poder público (foco: mapear,
identificar e alertar sobre oportunidades).

Escopo: **PNCP + TCM-BA (UF BA)** — os 75 municípios do anel de até 200 km de
Salvador mais os órgãos estaduais prioritários da Bahia — nas 3 famílias prioritárias do
projeto `nicho-bahia`:

| Família | Nicho | Score base |
|---|---|---|
| 89.55 | Café, chá e chocolate | 75,0 |
| 75.10 | Artigos de escritório | 72,7 |
| 85.40 | Papel para higiene | 66,7 |

O coletor segue o padrão do [`pncp-cli`](https://github.com/AnxietyLab/pncp-cli)
(MIT) — APIs públicas `/api/consulta/v1` e `/api/pncp/v1`, checkpoint, filtros
`--incluir`/`--excluir`, janelas de 365 dias, retry em 429 — além do conector
para o Portal **TCM-BA** (`portaltcm-api.tcm.ba.gov.br`, para municípios ausentes
no PNCP como Ipecaetá, Lamarão e Saubara) e DSO do `mart_pagador` (`nicho-municipal`).

## Como rodar localmente

```bash
# 1. Ambiente (uv ou pip)
uv venv && uv pip install -r requirements.txt
# ou: python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt

# 2. Configuração
cp .env.example .env
# edite o .env: SECRET_KEY, e (opcional) TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID

# 3. Banco + usuário de acesso + base inicial + DSO
python manage.py migrate
python manage.py createsuperuser                                    # login obrigatório nas rotas web e /admin/
python manage.py seed                                               # 6 polos + 45 órgãos estaduais
python manage.py load_municipios --csv data/municipios_anel.csv     # 138 candidatos (75 no anel)
python manage.py import_dso --csv data/ranking_pagadores.csv        # DSO por município (mart_pagador)

# 4. Coleta (PNCP, TCM-BA e PCA)
python manage.py poll_pncp --dias 7            # contratações PNCP (atualiza mutáveis na re-coleta)
python manage.py poll_pncp --dias 7 --itens    # também coleta itens das contratações relevantes
python manage.py poll_pncp --dias 30 --pca     # inclui PCA (/api/consulta/v1/pca/atualizacao)
python manage.py poll_tcm --sem-pncp           # coleta TCM-BA para Ipecaetá, Lamarão e Saubara
python manage.py reprocessar_base              # recalcula família, órgãos prioritários e score

# 5. Resumo matinal e lembretes D-1 / D-0 no Telegram
python manage.py enviar_resumo_diario

# 6. Ver no navegador / admin
python manage.py runserver
# http://127.0.0.1:8000/contas/login/ -> Login (usuários do Django/Admin)
# http://127.0.0.1:8000/              -> Oportunidades (filtros, score, triagem, atualização curta 1–3 dias)
# http://127.0.0.1:8000/pca/          -> Demanda Futura (PCA)
# http://127.0.0.1:8000/municipios/   -> Municípios, logística e risco DSO
# http://127.0.0.1:8000/admin/        -> Admin
```

## Preparação para produção / PaaS gratuita

- **SECRET_KEY e DEBUG obrigatórios:** `DEBUG` tem padrão `False` e, com
  `DEBUG=False`, subir sem `SECRET_KEY` própria no ambiente derruba o app
  (`ImproperlyConfigured`) — a chave de fallback do código nunca pode ir
  para produção. Para desenvolvimento local, defina `DEBUG=True` no `.env`.
- **Release automático:** o `Procfile` tem `release: python manage.py
  migrate --noinput && python manage.py collectstatic --noinput`, então
  migração e estáticos rodam antes do web dyno em cada deploy.
- **PCA best-effort:** se o PCA do PNCP falhar (ex.: 403 no
  `/api/consulta/v1/pca/atualizacao`), o `poll_pncp --pca` registra
  "PCA indisponível" no `ColetaLog` e sai com código 0, sem derrubar a
  coleta principal.
- **Municípios do anel a partir de um clone limpo:** a lista dos 75 não
  está versionada (os dados vivem no nicho-municipal). Na máquina com o
  nicho-municipal, exporte e importe:

```bash
python tools/export_municipios_anel.py \
    --parquet ../nicho-municipal/20_conformed/dim_municipio_alvo.parquet \
    --saida data/municipios_anel.csv
python manage.py load_municipios --csv data/municipios_anel.csv --limpar-anel
```

  O script exige o `dim_municipio_alvo` (138 candidatos, com `no_anel`) e
  recusa o `dim_municipio_ba` (sem a classificação do anel).

- **Autenticação obrigatória (`@login_required`):** todas as páginas e endpoints de coleta (`/`, `/atualizar/`, `/atualizar-tcm/`, `/pca/`, `/municipios/`, `/contratacao/...`) exigem usuário autenticado via `/contas/login/` (mesma base de usuários do `/admin/`). Apenas `/healthz/` permanece público para healthcheck de PaaS.
- **PostgreSQL via `DATABASE_URL`:** em PaaS com disco efêmero, defina `DATABASE_URL` (ex.: Neon, Supabase, Render Postgres) para persistir o banco via `dj-database-url` + `psycopg`. Sem `DATABASE_URL`, usa `db.sqlite3`.
- **Coleta pesada fora do worker HTTP:** o botão **Atualizar base** na web é limitado a **1–3 dias** (`RADAR_WEB_MAX_DIAS=3`) para evitar timeout/rate-limit no worker HTTP. Coletas maiores devem rodar via cron/job externo:

```bash
0 6,18 * * * cd /caminho/radar-licitacoes-ba && .venv/bin/python manage.py poll_pncp --dias 1 --itens >> logs/poll.log 2>&1
0 7 * * * cd /caminho/radar-licitacoes-ba && .venv/bin/python manage.py enviar_resumo_diario >> logs/resumo.log 2>&1
```

- **Arquivos estáticos, proxy HTTPS e Gunicorn:** `requirements.txt` inclui `gunicorn` e `whitenoise`, `Procfile` sobe `config.wsgi`, e `settings.py` lê `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS` do ambiente. No build de deploy, rode:

```bash
python manage.py collectstatic --noinput
python manage.py migrate --noinput
```

## Funcionalidades implementadas

- **Classificação automática de família SIMPAS (`89.55`, `75.10`, `85.40`)** com precedência para termos compostos (`PAPEL HIGIENICO`, `PAPEL TOALHA`) e vínculo automático entre os 45 órgãos estaduais do seed (`ug_fiplan` / `aliases` / `unidadeOrgao`) e os CNPJs do PNCP.
- **Score de prioridade (0–100)** explicável combinando família (35%), modalidade/teto (`TETO_DISPENSA = R$ 65.492,11` e ME/EPP `≤ R$ 80 mil`, 25%), DSO/risco de pagamento (25%) e logística (`distancia_km` / `ferry`, 15%).
- **Coleta de itens (`ItemContratacao`)** corrigida para o formato real `CNPJ-1-sequencial/ano` (via `/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens`), automática com `--itens` ou sob demanda na página de detalhe.
- **Re-coleta idempotente com atualização de mutáveis:** atualiza `status`, `valor_homologado`, datas e `score` sem duplicar e sem sobrescrever a triagem interna.
- **Triagem comercial interna:** `triagem_status` (`Nova`, `Em análise`, `Participar`, `Descartada`, `Concluída`), `responsavel` e `observacoes` na tela de detalhe e filtro na listagem.
- **Alertas enriquecidos e resumo diário:** Telegram formatado com score, família, polo + km, DSO, indicador de teto e contagem regressiva até a abertura, além de lembretes D-1 / D-0.
- **Demanda futura (PCA) & TCM-BA:** painel `/pca/` via `/api/consulta/v1/pca/atualizacao` por CNPJ monitorado, e coletor TCM-BA (`poll_tcm`) + painel `/municipios/` com DSO.

## Estrutura

```
manage.py
Procfile                # gunicorn config.wsgi para PaaS
requirements.txt        # Django, requests, dotenv, gunicorn, whitenoise, dj-database-url, psycopg
config/                 # settings (SQLite/PostgreSQL via DATABASE_URL, WhiteNoise, CSRF), urls, wsgi/asgi
radar/
  models.py             # Municipio (+DSO), Orgao (+prioritario/aliases/orgao_canonico),
                        # Contratacao (+score/triagem), ItemContratacao, PCAItem, Alerta, ColetaLog
  constants.py          # famílias, KEYWORD_FAMILIA, modalidades PNCP/TCM, aliases estaduais
  services/
    pncp.py             # cliente PNCP (retry, janelas, /itens, /pca/atualizacao)
    tcm.py              # cliente e coletor TCM-BA
    radar.py            # dedupe, classificação, vínculo de órgãos, score, itens, PCA
    notify.py           # Telegram (stub sem token), alertas acionáveis e resumo matinal
  management/commands/
    poll_pncp.py        # coleta PNCP (+ --itens, --pca)
    poll_tcm.py         # coleta TCM-BA (--sem-pncp / anel)
    import_dso.py       # importa ranking_pagadores.csv (DSO)
    reprocessar_base.py # recalcula família, vínculos e score na base
    enviar_resumo_diario.py # resumo matinal 07h + lembretes D-0/D-1
    notify_pending.py   # reenvio de alertas pendentes
    seed.py             # base inicial (municípios-polo + 45 órgãos-alvo)
    load_municipios.py  # importa os 138 candidatos (75 no anel) via CSV
  templates/
    registration/login.html
    radar/              # base, listagem, detalhe+triagem, PCA e municípios/DSO
  tests/                # filtros, models/score/órgãos, clientes PNCP/TCM, views/auth, commands
```

## Testes

```bash
python manage.py test
```

## Licença

MIT.
