# Fixtures

## `orgaos_alvo_prioritarios.csv`
45 órgãos estaduais das 3 famílias prioritárias (15 por família), extraídos
de `italouf/nicho-bahia:orgaos_alvo.csv` (top 15 por família, por valor real).
Colunas: `familia_key;familia_catalogo;ug_key;ug_fiplan;secretaria;afms;valor_real;share_dispensa;share_no_raio;ticket_mediano;regiao`.

O CSV original **não traz CNPJ** — o campo fica vazio no `seed` e o cruzamento
automático (`resolver_orgao` / `reprocessar_base` + `ORGAO_SEED_ALIASES`) vincula
os CNPJs descobertos no PNCP (via `orgao_canonico`, `prioritario` e `familias_alvo`),
inclusive quando múltiplas UGs/hospitais compartilham o mesmo CNPJ (ex.: FESBA/SESAB).

## Lista dos 75 municípios do anel — EXPORTADA DE `dim_municipio_alvo`
A lista exata dos 75 municípios **não está** no `config.yaml` do
`nicho-municipal`: ela é derivada via IBGE + OSRM (`src/intel_municipios/stages/dims.py`)
e vive em `20_conformed/dim_municipio_alvo.parquet` / `exports/dim_municipio_alvo.csv`
(138 candidatos no pré-filtro geodésico: **75** com `no_anel=True` até 200 km
rodoviários, **2** ilhas com `ferry_flag=True` e `no_anel=False` — Itaparica e
Vera Cruz — e **61** candidatos com `no_anel=False` fora do raio/na borda).

Para carregar os 138 candidatos em `data/municipios_anel.csv` (ignorado no Git):

```bash
python tools/export_municipios_anel.py \
    --parquet ../nicho-municipal/20_conformed/dim_municipio_alvo.parquet \
    --saida data/municipios_anel.csv
python manage.py load_municipios --csv data/municipios_anel.csv --limpar-anel
```

O script `tools/export_municipios_anel.py` (versionado neste repo) exige o
`dim_municipio_alvo` com a coluna `no_anel` e valida 138 linhas (75 no anel,
IBGE de 7 dígitos, sem duplicatas, Itaparica e Vera Cruz como ferry). Ele
recusa o `dim_municipio_ba.parquet`, que não tem a classificação do anel.

## DSO / Risco de Pagamento — EXPORTADO DE `mart_pagador`
O histórico de dias entre liquidação e pagamento (`ranking_pagadores.csv` no
`nicho-municipal`) traz 38 municípios publicados (`status_publicacao == "publicado"`,
`n >= 30` empenhos pareados). Copie para `data/ranking_pagadores.csv` e importe com:

```bash
python manage.py import_dso --csv data/ranking_pagadores.csv --recalcular
```
