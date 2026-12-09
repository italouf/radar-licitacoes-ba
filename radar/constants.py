"""Constantes de negócio do radar — espelham as decisões dos projetos-irmãos.

Fontes:
- italouf/nicho-municipal, config.yaml v1.0 (marts.radar.keywords,
  marts.radar.familias_alvo, modalidades.pncp_coletar, perimetro).
- italouf/nicho-bahia, config.yaml v1.0 (recomendados) e orgaos_alvo.csv.
"""

UF = "BA"

# Famílias prioritárias (nicho-bahia): código SIMPAS/FIPLAN, nome e score.
FAMILIAS_ALVO = {
    "89.55": {"nome": "Café, chá e chocolate", "score": 75.0},
    "75.10": {"nome": "Artigos de escritório", "score": 72.7},
    "85.40": {"nome": "Papel para higiene", "score": 66.7},
}

# Modalidades PNCP a coletar (nicho-municipal config.yaml: pncp_coletar).
# 6 = Pregão - Eletrônico, 8 = Dispensa, 12 = Credenciamento, 9 = Inexigibilidade.
MODALIDADES_COLETAR = [6, 8, 12, 9]
MODALIDADES = {
    1: "Leilão - Eletrônico",
    2: "Diálogo Competitivo",
    3: "Concurso",
    4: "Concorrência - Eletrônica",
    5: "Concorrência - Presencial",
    6: "Pregão - Eletrônico",
    7: "Pregão - Presencial",
    8: "Dispensa",
    9: "Inexigibilidade",
    10: "Manifestação de Interesse",
    11: "Pré-qualificação",
    12: "Credenciamento",
}

# Palavras-chave do mart_radar (nicho-municipal config.yaml). O filtro local
# casa frase inteira quando o termo tem espaços, e token inteiro quando é uma
# só palavra — mesma semântica do --incluir/--excluir do pncp-cli.
KEYWORDS = [
    "PAPEL",
    "COPO",
    "CAFE",
    "AGUA",
    "MATERIAL DE ESCRITORIO",
    "MATERIAL DE LIMPEZA",
    "HIGIENE",
    "TONER",
    "CARTUCHO",
    "PILHA",
    "LAMPADA",
    "CANETA",
    "PASTA",
    "ENVELOPE",
    "ETIQUETA",
    "LUVA",
    "ALCOOL",
    "DETERGENTE",
    "SABAO",
    "PAPEL TOALHA",
    "PAPEL HIGIENICO",
    "COPO DESCARTAVEL",
]

# Palavras que quase sempre indicam que NÃO é material de consumo recorrente.
EXCLUIR_KEYWORDS = [
    "OBRA",
    "ENGENHARIA",
    "MEDICAMENTO",
    "VACINA",
    "COMBUSTIVEL",
    "MUNICAO",
]

# Teto de dispensa (Lei 14.133/2021, art. 75, II; Decreto 12.807/2025).
TETO_DISPENSA = 65492.11

# Municípios-polo e ilhas de referência (código IBGE oficial).
# A lista completa dos 75 municípios do anel (e dos 63 candidatos >200 km /
# ferry) é derivada via IBGE + OSRM em dim_municipio_alvo.parquet /
# exports/dim_municipio_alvo.csv do nicho-municipal. Use `load_municipios --csv`
# para importar a lista completa (ver radar/fixtures/README.md).
MUNICIPIOS_SEED = [
    {"codigo_ibge": "2927408", "nome": "Salvador", "polo": "RMS", "no_anel": True},
    {"codigo_ibge": "2910800", "nome": "Feira de Santana", "polo": "Hub Feira", "no_anel": True},
    {"codigo_ibge": "2928703", "nome": "Santo Antônio de Jesus", "polo": "Recôncavo", "no_anel": True},
    {"codigo_ibge": "2900702", "nome": "Alagoinhas", "polo": "Litoral Norte / Agreste", "no_anel": True},
    # Ilhas: decisão de ferry pendente (sócio 3) — fora do anel estrito por ora.
    {"codigo_ibge": "2916104", "nome": "Itaparica", "polo": "Recôncavo", "no_anel": False, "ferry": True},
    {"codigo_ibge": "2933208", "nome": "Vera Cruz", "polo": "Recôncavo", "no_anel": False, "ferry": True},
]
