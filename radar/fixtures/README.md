# Fixtures

## `orgaos_alvo_prioritarios.csv`
45 órgãos estaduais das 3 famílias prioritárias (15 por família), extraídos
de `italouf/nicho-bahia:orgaos_alvo.csv` (top 15 por família, por valor real).
Colunas: `familia_key;familia_catalogo;ug_key;ug_fiplan;secretaria;afms;valor_real;share_dispensa;share_no_raio;ticket_mediano;regiao`.

O CSV original **não traz CNPJ** — o campo fica vazio no `seed` e é
preenchido pelo `poll_pncp` quando o órgão aparece numa contratação do PNCP.

## Lista dos 75 municípios do anel — PENDENTE
A lista exata dos 75 municípios **não está** no `config.yaml` do
nicho-municipal: ela é derivada via IBGE + OSRM e vive no parquet
`20_conformed/dim_municipio_ba.parquet`, que não está versionado no GitHub.
O `seed` carrega só os 6 códigos IBGE verificados no config.yaml
(Salvador, Feira de Santana, Santo Antônio de Jesus, Alagoinhas,
Itaparica e Vera Cruz — as duas últimas com ferry pendente, fora do anel).

Para importar a lista completa, exporte o parquet para CSV com as colunas
`codigo_ibge;nome;polo;no_anel;ferry;distancia_km` e rode:

```bash
python manage.py load_municipios --csv data/municipios_anel.csv
```
