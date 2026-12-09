"""Constantes de negócio do radar — espelham as decisões dos projetos-irmãos.

Fontes:
- italouf/nicho-municipal, config.yaml v1.0 (marts.radar.keywords,
  marts.radar.familias_alvo, modalidades.pncp_coletar, perimetro, tcm_para_canal).
- italouf/nicho-bahia, config.yaml v1.0 (recomendados) e orgaos_alvo.csv.
"""

UF = "BA"

# Famílias prioritárias (nicho-bahia): código SIMPAS/FIPLAN, nome e score.
FAMILIAS_ALVO = {
    "89.55": {"nome": "Café, chá e chocolate", "score": 75.0},
    "75.10": {"nome": "Artigos de escritório", "score": 72.7},
    "85.40": {"nome": "Papel para higiene", "score": 66.7},
}

# Ordem de desempate quando mais de uma família aparece no mesmo objeto.
PRIORIDADE_FAMILIAS = ["89.55", "75.10", "85.40"]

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

# Crosswalk TCM-BA -> canal canônico -> código PNCP aproximado (nicho-municipal config.yaml).
TCM_MODALIDADES = {
    1: "Concorrência para compras e serviços",
    2: "Concorrência para obras e serviços de engenharia",
    3: "Concorrência para registro de preços",
    4: "Concurso",
    5: "Convite para compras e serviços",
    6: "Convite para obras e serviços de engenharia",
    7: "Leilão",
    10: "Tomada de preço para compras e serviços",
    11: "Licitação com Recursos de Organismo Internacional",
    12: "Tomada de preço p/obras e serviços de engenharia",
    14: "Pregão presencial",
    15: "Pregão eletrônico",
    16: "Convite para registro de preço",
    17: "Tomada para registro de preço",
    18: "Pregão presencial para registro de preço",
    19: "Pregão eletrônico para registro de preço",
    20: "Credenciamento",
    21: "Regime Diferenciado de Contratação Pública - RDC",
    22: "Concorrência para Alienação de Bens Imóveis",
    23: "Concorrência para concessão de direito real de uso",
    24: "(Lei 14133/21) Pregão",
    25: "(Lei 14133/21) Concorrência",
    26: "(Lei 14133/21) Concurso",
    27: "(Lei 14133/21) Leilão",
    28: "(Lei 14133/21) Diálogo competitivo",
    29: "Registro de Preço Compartilhado",
    30: "(Lei 14133/21) Credenciamento - Leiloeiro Oficial",
    31: "(Lei 14133/21) Credenciamento",
    32: "(Lei 14133/21) Pregão Presencial",
    33: "(Lei 14133/21) Pregão Eletrônico",
    34: "(Lei 13303/16) Pregão Presencial",
    35: "(Lei 13303/16) Pregão Eletrônico",
}

TCM_PARA_CANAL = {
    1: "concorrencia",
    2: "concorrencia",
    3: "registro_precos",
    4: "concurso",
    5: "convite",
    6: "convite",
    7: "leilao",
    10: "tomada_preco",
    11: "licitacao_internacional",
    12: "tomada_preco",
    14: "pregao_presencial",
    15: "pregao_eletronico",
    16: "registro_precos",
    17: "registro_precos",
    18: "registro_precos",
    19: "registro_precos",
    20: "credenciamento",
    21: "rdc",
    22: "leilao",
    23: "concessao",
    24: "pregao_eletronico",
    25: "concorrencia",
    26: "concurso",
    27: "leilao",
    28: "dialogo_competitivo",
    29: "registro_precos",
    30: "credenciamento",
    31: "credenciamento",
    32: "pregao_presencial",
    33: "pregao_eletronico",
    34: "pregao_presencial",
    35: "pregao_eletronico",
}

CANAL_PARA_PNCP_MODALIDADE = {
    "pregao_eletronico": 6,
    "registro_precos": 6,
    "pregao_presencial": 7,
    "dispensa": 8,
    "inexigibilidade": 9,
    "credenciamento": 12,
    "concorrencia": 4,
    "concurso": 3,
    "leilao": 1,
    "dialogo_competitivo": 2,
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

# Mapeamento de cada keyword para a família SIMPAS/FIPLAN correspondente.
# Termos compostos ("PAPEL HIGIENICO", "PAPEL TOALHA") têm precedência sobre "PAPEL".
KEYWORD_FAMILIA = {
    "CAFE": "89.55",
    "AGUA": "89.55",
    "PAPEL HIGIENICO": "85.40",
    "PAPEL TOALHA": "85.40",
    "COPO DESCARTAVEL": "85.40",
    "COPO": "85.40",
    "HIGIENE": "85.40",
    "MATERIAL DE LIMPEZA": "85.40",
    "LUVA": "85.40",
    "ALCOOL": "85.40",
    "DETERGENTE": "85.40",
    "SABAO": "85.40",
    "MATERIAL DE ESCRITORIO": "75.10",
    "PAPEL": "75.10",
    "TONER": "75.10",
    "CARTUCHO": "75.10",
    "PILHA": "75.10",
    "LAMPADA": "75.10",
    "CANETA": "75.10",
    "PASTA": "75.10",
    "ENVELOPE": "75.10",
    "ETIQUETA": "75.10",
}

# Palavras que quase sempre indicam que NÃO é material de consumo recorrente.
EXCLUIR_KEYWORDS = [
    "OBRA",
    "ENGENHARIA",
    "MEDICAMENTO",
    "VACINA",
    "COMBUSTIVEL",
    "MUNICAO",
]

# Tetos legais (Lei 14.133/2021 art. 75, II / Decreto 12.807/2025 e LC 123/2006).
TETO_DISPENSA = 65492.11
TETO_PREGAO_ME_EPP = 80000.00

# Aliases conhecidos para ligar UGs estaduais do seed (FIPLAN) aos nomes/CNPJs do PNCP.
ORGAO_SEED_ALIASES = {
    "DIRETORIA GERAL DO FESBA": [
        "FUNDO ESTADUAL DE SAUDE DO ESTADO DA BAHIA",
        "FESBA",
    ],
    "HOSPITAL CENTRAL ROBERTO SANTOS": [
        "HOSPITAL GERAL ROBERTO SANTOS",
        "FUNDO ESTADUAL DE SAUDE DO ESTADO DA BAHIA",
    ],
    "HOSPITAL GERAL DO ESTADO": [
        "FUNDO ESTADUAL DE SAUDE - HOSPITAL GERAL DO ESTADO",
        "HOSPITAL GERAL DO ESTADO",
    ],
    "HOSPITAL REGIONAL CLERISTON ANDRADE": [
        "HOSPITAL REGIONAL CLERISTON ANDRADE",
    ],
    "HOSPITAL REGIONAL DE VITORIA DA CONQUISTA": [
        "HOSPITAL REGIONAL DE VITORIA DA CONQUISTA",
        "HOSPITAL GERAL DE VITORIA DA CONQUISTA",
    ],
    "HOSPITAL ANA NERY": ["HOSPITAL ANA NERY"],
    "HOSPITAL REGIONAL PRADO VALADARES": ["HOSPITAL REGIONAL PRADO VALADARES"],
    "HOSPITAL ERNESTO SIMOES FILHO": ["HOSPITAL ERNESTO SIMOES FILHO"],
    "HOSPITAL COUTO MAIA": ["HOSPITAL COUTO MAIA"],
    "INSTITUTO DE PERINATOLOGIA DA BAHIA - IPERBA": ["IPERBA", "INSTITUTO DE PERINATOLOGIA DA BAHIA"],
    "MATERNIDADE DE CAJAZEIRAS": ["MATERNIDADE DE CAJAZEIRAS"],
    "FUNDACAO DE HEMATOLOGIA E HEMOTERAPIA DA BAHIA - HEMOBA": [
        "FUNDACAO DE HEMATOLOGIA E HEMOTERAPIA DA BAHIA",
        "HEMOBA",
    ],
    "DIRETORIA GERAL DA SECRETARIA DA EDUCACAO": [
        "SECRETARIA DA EDUCACAO-SEC",
        "SECRETARIA DA EDUCACAO DO ESTADO DA BAHIA",
    ],
    "UNIVERSIDADE DO ESTADO DA BAHIA - UNEB": [
        "UNIVERSIDADE DO ESTADO DA BAHIA",
        "UNEB",
    ],
    "UNIVERSIDADE ESTADUAL DE FEIRA DE SANTANA - UEFS": [
        "UNIVERSIDADE ESTADUAL DE FEIRA DE SANTANA",
        "UEFS",
    ],
    "UNIVERSIDADE ESTADUAL DE SANTA CRUZ - UESC": [
        "UNIVERSIDADE ESTADUAL DE SANTA CRUZ",
        "UESC",
    ],
    "DEPARTAMENTO DE POLICIA TECNICA - DPT": [
        "DEPARTAMENTO DE POLICIA TECNICA",
        "BAHIA SECRETARIA DA SEGURANCA PUBLICA",
    ],
    "DEPARTAMENTO DE PLANEJAMENTO ADMINISTRATIVO E FINANCAS - DPAF": [
        "BAHIA SECRETARIA DA SEGURANCA PUBLICA",
    ],
    "DIRETORIA GERAL DA SEAP": [
        "SECRETARIA DE ADMINISTRACAO PENITENCIARIA E RESSOCIALIZACAO - SEAP",
        "SECRETARIA DE ADMINISTRACAO PENITENCIARIA E RESSOCIALIZACAO",
    ],
    "DEPARTAMENTO ESTADUAL DE TRANSITO - DETRAN/SAEB": [
        "DEPARTAMENTO ESTADUAL DE TRANSITO",
        "DETRAN",
    ],
    "DIRETORIA GERAL DA SECRETARIA DA ADMINISTRACAO DO ESTADO DA BAHIA": [
        "BAHIA SECRETARIA DA ADMINISTRACAO",
        "SECRETARIA DA ADMINISTRACAO",
    ],
    "DIRETORIA ADMINISTRATIVA DA SAEB": [
        "BAHIA SECRETARIA DA ADMINISTRACAO",
        "SAEB",
    ],
    "DIRETORIA ADMINISTRATIVA DO MINISTERIO PUBLICO": [
        "MINISTERIO PUBLICO DO ESTADO DA BAHIA",
    ],
    "DIRETORIA ADMINISTRATIVA DA SEFAZ": [
        "BAHIA SECRETARIA DA FAZENDA",
        "SECRETARIA DA FAZENDA",
    ],
    "DIRETORIA DE SUPRIMENTO E PATRIMONIO - DSP": [
        "BAHIA TRIBUNAL DE JUSTICA",
        "TRIBUNAL DE JUSTICA DO ESTADO DA BAHIA",
    ],
    "DIRETORIA GERAL DA SECRETARIA DA CULTURA": [
        "SECRETARIA DE CULTURA - SECULT",
        "SECRETARIA DE CULTURA",
    ],
    "INSTITUTO DO PATRIMONIO ARTISTICO E CULTURAL DA BAHIA - IPAC": [
        "INSTITUTO DO PATRIMONIO ARTISTICO E CULTURAL DA BAHIA",
        "IPAC",
    ],
    "DIRETORIA GERAL DA SETUR": [
        "SECRETARIA DE TURISMO SETUR",
        "SECRETARIA DE TURISMO",
    ],
    "GABINETE DO GOVERNADOR - GABGOV": [
        "GABINETE DO GOVERNADOR DO ESTADO DA BAHIA",
        "GABINETE DO GOVERNADOR",
    ],
    "INSTITUTO DO MEIO AMBIENTE E REC HIDRICOS": [
        "INSTITUTO DO MEIO AMBIENTE E RECURSOS HIDRICOS",
        "INEMA",
        "SECRETARIA DO MEIO AMBIENTE",
    ],
    "SUPERINTENDENCIA DE INFRAESTRUTURA DE TRANSPORTES DA BAHIA - SIT": [
        "SUPERINTENDENCIA DE INFRAESTRUTURA DE TRANSPORTES DA BAHIA",
        "SECRETARIA DE INFRA-ESTRUTURA",
    ],
}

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
