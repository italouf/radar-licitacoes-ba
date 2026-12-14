"""Exporta a lista dos municípios do anel a partir do nicho-municipal.

Uso (na máquina onde vive o nicho-municipal, com o parquet disponível):

    python tools/export_municipios_anel.py \
        --parquet ../nicho-municipal/20_conformed/dim_municipio_alvo.parquet \
        --saida data/municipios_anel.csv
    python manage.py load_municipios --csv data/municipios_anel.csv

A fonte é o `dim_municipio_alvo` (138 candidatos no pré-filtro geodésico:
75 com `no_anel=True` até 200 km rodoviários, 61 fora do raio/na borda e
2 ilhas de ferry com `no_anel=False` — Itaparica e Vera Cruz). O parquet
`dim_municipio_ba.parquet` NÃO serve: ele traz o universo de 417 municípios
sem a classificação do anel, então este script recusa essa fonte (exit 2)
em vez de inventar a classificação.

O parquet NÃO está versionado no GitHub e não existe neste ambiente — por
isso este script só roda onde o projeto nicho-municipal está com os dados.
Ele imprime as colunas encontradas e falha (exit 2) se não achar código
IBGE, nome ou `no_anel`, em vez de inventar dados.

Saída: CSV com `;` e colunas `codigo_ibge;nome;polo;no_anel;ferry;distancia_km`,
o formato exato que `load_municipios --csv` espera. Valida: 138 linhas
(75 no anel), código IBGE com 7 dígitos e sem duplicatas. Itaparica
(2916104) e Vera Cruz (2933208) saem com `ferry=true` e `no_anel=false`,
coerente com o `seed` (decisão de ferry pendente, sócio 3) — salvo se o
parquet disser o contrário.
"""
import argparse
import csv
import sys
from pathlib import Path

TOTAL_ESPERADO = 138
NO_ANEL_ESPERADO = 75
FERRY = {"2916104": "Itaparica", "2933208": "Vera Cruz"}

CANDIDATOS = {
    "codigo_ibge": ["codigo_ibge", "cd_ibge", "codigo_municipio", "cod_ibge", "ibge", "codigo"],
    "nome": ["nome", "municipio", "nome_municipio", "nm_municipio", "municipio_nome"],
    "polo": ["polo", "polo_logistico", "regiao", "regiao_planejamento"],
    "distancia_km": ["distancia_km", "distancia_salvador_km", "dist_km", "distancia", "distancia_rodoviaria_km"],
    "no_anel": ["no_anel", "em_anel", "anel", "no_anel_200km"],
    "ferry": ["ferry", "acesso_ferry", "ilha", "ferry_flag"],
}


def _achar(colunas, campo):
    for cand in CANDIDATOS[campo]:
        if cand in colunas:
            return cand
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parquet", required=True, help="caminho do dim_municipio_alvo.parquet")
    ap.add_argument("--saida", default="data/municipios_anel.csv")
    args = ap.parse_args()

    try:
        import pandas as pd
    except ImportError:
        print("ERRO: pandas não instalado (pip install pandas pyarrow).", file=sys.stderr)
        return 1

    caminho = Path(args.parquet)
    if not caminho.exists():
        print(f"ERRO: parquet não encontrado: {caminho}", file=sys.stderr)
        return 1

    df = pd.read_parquet(caminho)
    colunas = [str(c).strip().lower() for c in df.columns]
    df.columns = colunas
    print(f"Colunas no parquet ({len(colunas)}): {', '.join(colunas)}")

    mapa = {campo: _achar(colunas, campo) for campo in CANDIDATOS}
    if not mapa["codigo_ibge"] or not mapa["nome"]:
        print("ERRO: não achei colunas de código IBGE e/ou nome no parquet.", file=sys.stderr)
        print(f"Esperava algo como {CANDIDATOS['codigo_ibge']} / {CANDIDATOS['nome']}.", file=sys.stderr)
        return 2
    if not mapa["no_anel"]:
        print(
            "ERRO: não achei a coluna de classificação do anel (no_anel) no parquet.",
            file=sys.stderr,
        )
        print(
            "Este script precisa do dim_municipio_alvo (138 candidatos, com no_anel). "
            "O dim_municipio_ba.parquet traz o universo de 417 municípios sem a "
            "classificação do anel e não pode ser usado aqui.",
            file=sys.stderr,
        )
        return 2

    linhas = []
    for _, r in df.iterrows():
        codigo = str(r[mapa["codigo_ibge"]]).strip().split(".")[0].zfill(7)
        nome = str(r[mapa["nome"]]).strip()
        polo = str(r[mapa["polo"]]).strip() if mapa["polo"] and str(r[mapa["polo"]]) != "nan" else ""
        v = str(r[mapa["no_anel"]]).strip().lower()
        no_anel = v in ("true", "1", "sim", "s", "t", "y")
        if mapa["ferry"] and str(r[mapa["ferry"]]) != "nan":
            fv = str(r[mapa["ferry"]]).strip().lower()
            ferry = fv in ("true", "1", "sim", "s", "t", "y")
        else:
            ferry = codigo in FERRY
        dist = ""
        if mapa["distancia_km"] and str(r[mapa["distancia_km"]]) != "nan":
            dist = f"{float(r[mapa['distancia_km']]):.1f}"
        linhas.append({
            "codigo_ibge": codigo, "nome": nome, "polo": polo,
            "no_anel": "true" if no_anel else "false",
            "ferry": "true" if ferry else "false", "distancia_km": dist,
        })

    codigos = [l["codigo_ibge"] for l in linhas]
    n_anel = sum(1 for l in linhas if l["no_anel"] == "true")
    erros = []
    if len(linhas) != TOTAL_ESPERADO:
        erros.append(f"esperava {TOTAL_ESPERADO} candidatos, achei {len(linhas)}")
    if n_anel != NO_ANEL_ESPERADO:
        erros.append(f"esperava {NO_ANEL_ESPERADO} municípios no anel, achei {n_anel}")
    if len(set(codigos)) != len(codigos):
        erros.append("há códigos IBGE duplicados")
    if any(len(c) != 7 or not c.isdigit() for c in codigos):
        erros.append("há código IBGE fora do formato de 7 dígitos")
    for cod in FERRY:
        linha = next((l for l in linhas if l["codigo_ibge"] == cod), None)
        if linha is None:
            erros.append(f"falta {FERRY[cod]} ({cod}) na lista")
        elif linha["ferry"] != "true" or linha["no_anel"] != "false":
            erros.append(f"{FERRY[cod]} ({cod}) deveria sair ferry=true/no_anel=false")
    if erros:
        print("ERRO DE VALIDAÇÃO: " + "; ".join(erros), file=sys.stderr)
        return 2

    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    linhas.sort(key=lambda l: l["nome"])
    with open(saida, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["codigo_ibge", "nome", "polo", "no_anel", "ferry", "distancia_km"], delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    print(f"OK: {len(linhas)} candidatos em {saida} "
          f"({n_anel} no anel, "
          f"{sum(1 for l in linhas if l['ferry'] == 'true')} por ferry).")
    print("Próximo passo: python manage.py load_municipios --csv data/municipios_anel.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
