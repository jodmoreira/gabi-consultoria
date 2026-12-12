import io
from datetime import date
from decimal import Decimal as D

import pytest

from app.parsers import ParseError, detect_type, parse_file
from app.parsers.common import parse_amount, parse_date
from app.parsers.text import parse_text


@pytest.mark.parametrize("raw,expected", [
    ("1.234,56", D("1234.56")), ("-1.234,56", D("-1234.56")), ("R$ 12,00", D("12.00")),
    ("(45,10)", D("-45.10")), ("99,90 D", D("-99.90")), ("99,90 C", D("99.90")), ("150,00-", D("-150.00")),
    ("1234.56", D("1234.56")), ("-35.5", D("-35.50")), ("1.234", D("1234")), ("1,234.50", D("1234.50")),
    ("−20,00", D("-20.00")), (12.5, D("12.50")), ("", None), ("abc", None),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("05/10/2026", date(2026, 10, 5)), ("05/10/26", date(2026, 10, 5)), ("2026-10-05", date(2026, 10, 5)),
    ("20261005120000[-3:BRT]", date(2026, 10, 5)), ("5 out 2026", date(2026, 10, 5)),
    ("05 OUT", date(2026, 10, 5)), ("05/10", date(2026, 10, 5)), ("31/02/2026", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw, default_year=2026) == expected


def test_csv_semicolon_bank_export():
    data = (
        "Extrato de conta corrente\n"
        "Agência;1234;Conta;56789-0\n\n"
        "Data;Lançamento;Valor (R$);Saldo (R$)\n"
        "01/10/2026;SALDO ANTERIOR;;1.000,00\n"
        "02/10/2026;PIX RECEBIDO MARIA;1.500,00;2.500,00\n"
        "03/10/2026;SUPERMERCADO BOM PRECO;-234,90;2.265,10\n"
        "05/10/2026;TARIFA PACOTE SERVICOS;-32,50;2.232,60\n"
    ).encode("cp1252")
    result = parse_file(data, "csv")
    assert [(t.description, t.amount) for t in result.transactions] == [
        ("PIX RECEBIDO MARIA", D("1500.00")),
        ("SUPERMERCADO BOM PRECO", D("-234.90")),
        ("TARIFA PACOTE SERVICOS", D("-32.50")),
    ]


def test_csv_separate_credit_debit_columns():
    data = "Data,Histórico,Crédito,Débito\n10/10/2026,Salário,5000,\n11/10/2026,Aluguel,,1800\n".encode()
    amounts = [t.amount for t in parse_file(data, "csv").transactions]
    assert amounts == [D("5000.00"), D("-1800.00")]


def test_nubank_card_csv_is_card_with_purchases_negative():
    data = b"date,title,amount\n2026-10-03,Ifood *Restaurante,45.90\n2026-10-10,Pagamento recebido,-1200.00\n"
    result = parse_file(data, "csv")
    assert result.kind == "cartao"
    assert [t.amount for t in result.transactions] == [D("-45.90"), D("1200.00")]


def test_nubank_account_csv():
    data = ("Data,Valor,Identificador,Descrição\n"
            "01/10/2026,-50.00,abc-123,Transferência enviada pelo Pix - JOAO\n"
            "02/10/2026,3200.00,def-456,Transferência recebida - EMPRESA LTDA\n").encode()
    txs = parse_file(data, "csv").transactions
    assert txs[0].description.startswith("Transferência enviada")
    assert [t.amount for t in txs] == [D("-50.00"), D("3200.00")]


def test_ofx_sgml():
    data = b"""OFXHEADER:100
DATA:OFXSGML

<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261003120000[-3:BRT]<TRNAMT>-89.90<FITID>1<MEMO>NETFLIX.COM
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261005<TRNAMT>4500,00<FITID>2<MEMO>SALARIO
</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"""
    assert detect_type("extrato.ofx", data) == "ofx"
    txs = parse_file(data, "ofx").transactions
    assert [(t.date, t.description, t.amount) for t in txs] == [
        (date(2026, 10, 3), "NETFLIX.COM", D("-89.90")),
        (date(2026, 10, 5), "SALARIO", D("4500.00")),
    ]


def test_xlsx():
    from datetime import datetime

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Banco Exemplo"])
    ws.append([])
    ws.append(["Data", "Descrição", "Valor"])
    ws.append([datetime(2026, 10, 1), "UBER *TRIP", -23.4])
    ws.append([datetime(2026, 10, 2), "DROGASIL", -58])
    buf = io.BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    assert detect_type("extrato.xlsx", data) == "xlsx"
    txs = parse_file(data, "xlsx").transactions
    assert [(t.date, t.amount) for t in txs] == [(date(2026, 10, 1), D("-23.40")), (date(2026, 10, 2), D("-58.00"))]


def test_text_statement_with_balance_column_and_accents():
    text = """BANCO EXEMPLO S.A.    Extrato de 01/10/2026 a 31/10/2026
DATA   HISTÓRICO                         VALOR        SALDO
01/10  SALDO ANTERIOR                                 1.000,00
02/10  PIX RECEBIDO JOÃO                1.500,00 C   2.500,00
03/10  PADARIA PÃO QUENTE                  12,50 D   2.487,50
04/10  COMPRA CARTÃO DÉBITO MERCADO      -230,00     2.257,50
"""
    txs = parse_text(text).transactions
    assert [(t.date, t.description, t.amount) for t in txs] == [
        (date(2026, 10, 2), "PIX RECEBIDO JOÃO", D("1500.00")),
        (date(2026, 10, 3), "PADARIA PÃO QUENTE", D("-12.50")),
        (date(2026, 10, 4), "COMPRA CARTÃO DÉBITO MERCADO", D("-230.00")),
    ]


def test_card_text_statement_unsigned_are_purchases():
    text = """FATURA DO CARTÃO DE CRÉDITO   Vencimento 10/11/2026
05 OUT  IFOOD *PIZZARIA           62,90
07 OUT  PAGAMENTO EFETUADO     -1.200,00
"""
    result = parse_text(text)
    assert result.kind == "cartao"
    assert [t.amount for t in result.transactions] == [D("-62.90"), D("1200.00")]


def _pdf(lines, password=None):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for line in lines:
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    if password:
        pdf.set_encryption(owner_password="dono", user_password=password)
    return bytes(pdf.output())


def test_pdf_and_password():
    lines = ["Extrato 01/10/2026 a 31/10/2026", "02/10/2026 SALARIO EMPRESA 5.000,00 C 6.000,00",
             "03/10/2026 NETFLIX 39,90 D 5.960,10"]
    data = _pdf(lines)
    assert detect_type("e.pdf", data) == "pdf"
    assert [t.amount for t in parse_file(data, "pdf").transactions] == [D("5000.00"), D("-39.90")]

    locked = _pdf(lines, password="123")
    with pytest.raises(ParseError) as err:
        parse_file(locked, "pdf")
    assert err.value.needs_password
    assert len(parse_file(locked, "pdf", password="123").transactions) == 2


def test_detect_type_rejects_mismatched_content():
    assert detect_type("extrato.pdf", b"not a pdf") is None
    assert detect_type("extrato.exe", b"MZ") is None
    assert detect_type("extrato.csv", b"\x00\x01\x02") is None


def test_c6_card_csv_uses_brl_column_and_marks_as_card():
    data = (
        "Data de Compra;Nome no Cartão;Final do Cartão;Categoria;Descrição;Parcela;"
        "Valor (em US$);Cotação (em R$);Valor (em R$)\n"
        "05/10/2026;ANA SILVA;1234;Supermercado;ASSAI ATACADISTA;Única;0.00;0.00;245.90\n"
        "08/10/2026;ANA SILVA;1234;Pagamento;Inclusão de Pagamento;Única;0.00;0.00;-500.00\n"
    ).encode("utf-8")
    result = parse_file(data, "csv")
    assert result.kind == "cartao"
    assert [(t.date, t.description, t.amount) for t in result.transactions] == [
        (date(2026, 10, 5), "ASSAI ATACADISTA", D("-245.90")),
        (date(2026, 10, 8), "Inclusão de Pagamento", D("500.00")),
    ]


def test_inter_account_csv_with_metadata_header():
    data = (
        "Extrato Conta Corrente\n"
        "Conta ;12345678\n"
        "Período ;01/10/2026 a 31/10/2026\n"
        "Saldo:;1.500,00\n"
        "\n"
        "Data Lançamento;Histórico;Descrição;Valor;Saldo\n"
        "02/10/2026;Pix recebido;EMPRESA LTDA;3.200,00;4.700,00\n"
        "04/10/2026;Compra no débito;DROGASIL;-89,90;4.610,10\n"
    ).encode("utf-8-sig")
    result = parse_file(data, "csv")
    assert result.kind == "conta"
    assert [(t.date, t.description, t.amount) for t in result.transactions] == [
        (date(2026, 10, 2), "EMPRESA LTDA", D("3200.00")),
        (date(2026, 10, 4), "DROGASIL", D("-89.90")),
    ]
