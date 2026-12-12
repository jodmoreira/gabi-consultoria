"""Categorização por palavras-chave, pensada para descrições de bancos brasileiros.

As regras são um ponto de partida. Quando a pessoa corrige uma categoria, a correção
vira uma CategoryRule e passa a valer antes destas regras.
"""

import re
from decimal import Decimal

from .parsers.common import normalize

# Categorias e cores (usadas nos gráficos). Ordem = ordem de exibição nas listas.
CATEGORIES = {
    "Moradia": "#8C5A3C",
    "Mercado": "#5E7D4F",
    "Comer fora": "#C2703D",
    "Transporte": "#3F6C80",
    "Saúde": "#A2574F",
    "Educação": "#6A5D8C",
    "Assinaturas": "#B08A3E",
    "Contas da casa": "#7A6E5A",
    "Compras": "#9B5D7A",
    "Lazer": "#4E8A82",
    "Cuidados pessoais": "#B37A8C",
    "Pets": "#857245",
    "Impostos e taxas": "#6B6B6B",
    "Tarifas e juros": "#B5462E",
    "Fatura do cartão": "#4A4A4A",
    "Investimentos": "#2F5D46",
    "Transferências": "#8A8578",
    "Salário": "#2F5D46",
    "Outras entradas": "#6E8F5E",
    "Outros": "#A39E91",
}

# Categorias que não são consumo: ficam fora do "para onde foi o dinheiro".
NOT_SPENDING = {"Investimentos", "Transferências", "Fatura do cartão"}
INCOME_CATEGORIES = {"Salário", "Outras entradas"}

_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Fatura do cartão", ("PAGAMENTO FATURA", "PAG FATURA", "PGTO FATURA", "PAGTO CARTAO", "FATURA CARTAO",
                          "PAGAMENTO DE FATURA", "PAGAMENTO CARTAO")),
    ("Investimentos", ("APLICACAO", "APLIC ", "CDB", "LCI", "LCA", "TESOURO", "RESGATE", "POUPANCA",
                       "CORRETORA", "XP INVEST", "RICO INVEST", "BTG PACTUAL", "NUINVEST", "INTER DTVM",
                       "RENDIMENTO", "RENDE FACIL", "CAIXINHA", "PREVIDENCIA", "BRASILPREV")),
    ("Salário", ("SALARIO", "PROVENTOS", "FOLHA PAG", "PAGTO SALARIO", "CRED SALARIO", "VENCIMENTOS",
                 "PRO LABORE", "PROLABORE")),
    ("Comer fora", ("IFOOD", "RAPPI", "UBER EATS", "ZE DELIVERY", "AIQFOME", "RESTAURANTE", "LANCHONETE",
                    "PADARIA", "PANIFICADORA", "BAR ", "BOTECO", "PIZZARIA", "PIZZA", "BURGER", "MCDONALD",
                    "MC DONALD", "BK ", "SUBWAY", "OUTBACK", "STARBUCKS", "CAFE", "CAFETERIA", "SORVETERIA",
                    "CHURRASCARIA", "SUSHI", "HABIBS", "GIRAFFAS", "SPOLETO", "COCO BAMBU", "MADERO")),
    # Marketplaces antes de "Mercado", senão "MERCADO LIVRE" viraria supermercado.
    ("Compras", ("MERCADOLIVRE", "MERCADO LIVRE", "MERCADOPAGO", "MERCADO PAGO")),
    ("Mercado", ("SUPERMERC", "MERCADO ", "MERCADINHO", "ATACADAO", "ASSAI", "CARREFOUR", "PAO DE ACUCAR",
                 "EXTRA ", "SONDA", "ZAFFARI", "GUANABARA", "PREZUNIC", "MUNDIAL", "BIG BOMPRECO", "BOMPRECO",
                 "SAVEGNAGO", "ANGELONI", "CONDOR", "HORTIFRUTI", "SACOLAO", "OXXO", "DIA BRASIL", "MAKRO",
                 "SAMS CLUB", "VERDEMAR", "SUPERNOSSO", "EPA ", "ACOUGUE", "OBA HORTIFRUTI", "ST MARCHE")),
    ("Transporte", ("UBER", "99APP", "99 TECNOLOGIA", "99 POP", "99TAXI", "CABIFY", "POSTO", "AUTO POSTO",
                    "SHELL", "IPIRANGA", "PETROBRAS", "BR MANIA", "COMBUSTIV", "ESTACIONAMENTO", "ESTAPAR",
                    "SEM PARAR", "CONECTCAR", "VELOE", "PEDAGIO", "METRO", "BILHETE UNICO", "RIOCARD",
                    "CPTM", "TOP SPTRANS", "LATAM", "GOL LINHAS", "AZUL LINHAS", "BUSER", "CLICKBUS",
                    "LOCALIZA", "MOVIDA", "UNIDAS", "OFICINA", "AUTO PECAS", "DETRAN", "IPVA", "LICENCIAMENTO")),
    ("Saúde", ("DROGASIL", "DROGA RAIA", "RAIA ", "PAGUE MENOS", "PACHECO", "DROGARIA", "FARMACIA",
               "PANVEL", "ULTRAFARMA", "UNIMED", "AMIL", "HAPVIDA", "SULAMERICA SAUDE", "BRADESCO SAUDE",
               "NOTREDAME", "PORTO SAUDE", "ODONTO", "CLINICA", "HOSPITAL", "LABORATORIO", "FLEURY",
                "DASA", "LAVOISIER", "PSICOLOG", "FISIOTERAPIA", "CONSULTA")),
    ("Educação", ("ESCOLA", "COLEGIO", "FACULDADE", "UNIVERSIDADE", "CURSO", "MENSALIDADE ESCOLAR", "UDEMY",
                  "ALURA", "COURSERA", "DUOLINGO", "LIVRARIA", "SARAIVA", "ESTANTE VIRTUAL", "KUMON",
                  "WIZARD", "CCAA", "FISK", "CULTURA INGLESA")),
    ("Assinaturas", ("NETFLIX", "SPOTIFY", "AMAZON PRIME", "PRIME VIDEO", "DISNEY", "HBO", "MAX.COM",
                     "GLOBOPLAY", "PARAMOUNT", "YOUTUBE", "DEEZER", "APPLE.COM", "APPLE COM BILL", "ICLOUD",
                     "GOOGLE ONE", "GOOGLE STORAGE", "MICROSOFT", "CHATGPT", "OPENAI", "CANVA", "DROPBOX",
                     "CRUNCHYROLL", "TELECINE", "STAR+", "KINDLE UNLTD", "AUDIBLE", "TINDER", "MELIMAIS")),
    ("Contas da casa", ("ENEL", "LIGHT S A", "LIGHT SA", "CEMIG", "COPEL", "CELESC", "COELBA", "CELPE",
                        "COSERN", "EQUATORIAL", "ENERGISA", "CPFL", "ELEKTRO", "SABESP", "CEDAE", "COPASA",
                        "SANEPAR", "EMBASA", "COMPESA", "CORSAN", "CAESB", "AGUAS DE", "COMGAS", "NATURGY",
                        "ULTRAGAZ", "LIQUIGAS", "SUPERGASBRAS", "VIVO", "CLARO", "TIM ", "OI FIBRA",
                        "NET SERVICOS", "SKY ", "INTERNET", "TELEFONICA", "ALGAR")),
    ("Moradia", ("ALUGUEL", "CONDOMINIO", "IPTU", "QUINTOANDAR", "QUINTO ANDAR", "IMOBILIARIA", "FINANCIAMENTO HAB",
                 "PRESTACAO HAB", "HABITACIONAL", "LEROY MERLIN", "TELHANORTE", "TOK STOK", "ETNA")),
    ("Cuidados pessoais", ("SALAO", "CABELEIREIRO", "BARBEARIA", "MANICURE", "ESTETICA", "O BOTICARIO",
                           "BOTICARIO", "NATURA", "SEPHORA", "AVON", "SMART FIT", "SMARTFIT", "BLUEFIT",
                           "ACADEMIA", "BODYTECH", "GYMPASS", "WELLHUB", "TOTALPASS")),
    ("Pets", ("PETZ", "COBASI", "PET SHOP", "PETSHOP", "VETERINAR", "AGROPET")),
    ("Lazer", ("CINEMA", "CINEMARK", "INGRESSO", "SYMPLA", "EVENTIM", "TICKETMASTER", "TEATRO", "SHOW",
               "STEAM", "PLAYSTATION", "XBOX", "NINTENDO", "HOTEL", "POUSADA", "AIRBNB", "BOOKING",
               "DECOLAR", "HURB", "MAXMILHAS", "PARQUE", "MUSEU", "CLUBE")),
    ("Compras", ("MERCADOLIVRE", "MERCADO LIVRE", "MERCADOPAGO", "SHOPEE", "SHEIN", "AMAZON", "MAGALU",
                 "MAGAZINE LUIZA", "AMERICANAS", "CASAS BAHIA", "PONTO FRIO", "ALIEXPRESS", "RENNER",
                 "RIACHUELO", "C&A", "C A MODAS", "HERING", "ZARA", "CENTAURO", "NETSHOES", "DECATHLON",
                 "KABUM", "FAST SHOP", "SAMSUNG", "APPLE STORE", "ELO7", "TEMU", "LOJAS")),
    ("Impostos e taxas", ("DARF", "DAS ", "GPS ", "INSS", "IRPF", "RECEITA FED", "TAXA ",
                          "CARTORIO", "DAE ", "GARE", "SIMPLES NACIONAL", "MULTA DE TRANSITO")),
    ("Tarifas e juros", ("TARIFA", "TAR ", "CESTA DE SERV", "PACOTE SERV", "PACOTE DE SERV", "ANUIDADE",
                         "JUROS", "IOF", "MORA", "ENCARGOS", "CHEQUE ESPECIAL", "LIMITE DA CONTA",
                         "MULTA ATRASO", "ROTATIVO", "SEGURO PRESTAMISTA")),
]

# Cada palavra-chave precisa começar no início de uma palavra ("UBER" casa com "UBER *TRIP",
# mas não com "SUBERBANA"). Espaço no fim da chave exige fim de palavra ("BAR ").
_COMPILED = [
    (cat, re.compile(r"(?<![A-Z0-9])(?:" + "|".join(re.escape(k) for k in keys) + ")"))
    for cat, keys in _RULES
]

_TRANSFER = re.compile(r"\b(PIX|TED|DOC|TRANSF|TRANSFERENCIA|TEV)\b")


def categorize(description: str, amount: Decimal, user_rules: dict[str, str] | None = None,
               key: str | None = None) -> str:
    if user_rules and key and key in user_rules:
        return user_rules[key]
    text = normalize(description) + " "
    for category, pattern in _COMPILED:
        if pattern.search(text):
            if category in INCOME_CATEGORIES and amount < 0:
                continue
            return category
    if amount > 0:
        return "Outras entradas"
    if _TRANSFER.search(text):
        return "Transferências"
    return "Outros"
