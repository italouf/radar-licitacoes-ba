# Fixtures

## `orgaos_alvo_prioritarios.csv`
45 órgãos estaduais das 3 famílias prioritárias (15 por família), extraídos
de `italouf/nicho-bahia:orgaos_alvo.csv` (top 15 por família, por valor real).
Colunas: `familia_key;familia_catalogo;ug_key;ug_fiplan;secretaria;afms;valor_real;share_dispensa;share_no_raio;ticket_mediano;regiao`.

O CSV original **não traz CNPJ** — o campo fica vazio no `seed` e é
preenchido pelo `poll_pncp` quando o órgão aparece numa contratação do PNCP.

## Lista dos 75 municípios do anel — EXPORTADA DE `dim_municipio_alvo`
A lista exata dos 75 municípios **não está** no `config.yaml` do
`nicho-municipal`: ela é derivada via IBGE + OSRM (`src/intel_municipios/stages/dims.py`)
e vive em `20_conformed/dim_municipio_alvo.parquet` / `exports/dim_municipio_alvo.csv`
(138 candidatos no pré-filtro geodésico: **75** com `no_anel=True` até 200 km
rodoviários, **2** ilhas com `ferry_flag=True` e `no_anel=False` — Itaparica e
Vera Cruz — e **61** candidatos com `no_anel=False` fora do raio/na borda).
Já `dim_municipio.parquet` / `dim_municipio_ba.parquet` trazem o universo de
417 municípios da BA sem a classificação do anel.

O `seed` carrega apenas os 4 municípios-polo mais as 2 ilhas de ferry
(ver `radar/constants.py`). Para carregar os 138 candidatos completos a partir
do `nicho-municipal`, exporte para `data/municipios_anel.csv` (ignorado no Git)
com as colunas `codigo_ibge;nome;polo;no_anel;ferry;distancia_km` e rode:

```bash
python manage.py load_municipios --csv data/municipios_anel.csv --limpar-anel
```
