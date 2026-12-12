"""CSV, TXT tabulado e planilhas Excel.

Bancos brasileiros exportam em formatos muito diferentes. Em vez de um parser por
banco, procuramos a linha de cabeçalho e identificamos as colunas pelo nome.
"""

import csv
import io
from datetime import datetime, timedelta

from .common import (
    ParseError, ParseResult, RawTx, clean_description, normalize, parse_amount, parse_date, should_skip,
)

DATE_KEYS = ("DATA", "DATE", "DT ", "DT.", "DIA")
DESC_KEYS = (
    "DESCRICAO", "HISTORICO", "TITLE", "LANCAMENTO", "ESTABELECIMENTO", "DETALHE",
    "MEMO", "DESCRIPTION", "COMPLEMENTO",
)
AMOUNT_KEYS = ("VALOR", "AMOUNT", "QUANTIA", "VALUE", "MONTANTE")
CREDIT_KEYS = ("CREDITO", "ENTRADA")
DEBIT_KEYS = ("DEBITO", "SAIDA")


def _find(cells: list[str], keys, exclude=("SALDO",)) -> int | None:
    for key in keys:  # ordem de preferência
        for i, cell in enumerate(cells):
            if any(x in cell for x in exclude):
                continue
            if cell == key.strip() or cell.startswith(key):
                return i
    return None


def _header(rows: list[list]) -> tuple[int, dict] | None:
    for idx, row in enumerate(rows[:60]):
        cells = [normalize(c) if isinstance(c, str) else "" for c in row]
        if sum(1 for c in cells if c) < 2:
            continue
        date_col = cells.index("DATA") if "DATA" in cells else _find(cells, DATE_KEYS, ("SALDO", "VALOR"))
        cols = {
            "date": date_col,
            "desc": _find(cells, DESC_KEYS),
            "amount": _find(cells, AMOUNT_KEYS, ("SALDO", "US$", "USD", "DOLAR")),
            "credit": _find(cells, CREDIT_KEYS),
            "debit": _find(cells, DEBIT_KEYS),
        }
        if cols["desc"] is not None and cols["desc"] == cols["date"]:
            cols["desc"] = None
        has_value = cols["amount"] is not None or (cols["credit"] is not None and cols["debit"] is not None)
        if cols["date"] is not None and cols["desc"] is not None and has_value:
            cols["_names"] = cells
            return idx, cols
    return None


def _cell(row, i):
    return row[i] if i is not None and i < len(row) else None


def parse_rows(rows: list[list], kind: str = "conta") -> ParseResult:
    found = _header(rows)
    if not found:
        raise ParseError("Não encontramos as colunas de data, descrição e valor nesse arquivo.")
    start, cols = found
    names = cols["_names"]
    # Faturas de cartão em CSV (Nubank, C6, etc.) trazem compras com valor positivo.
    if ("TITLE" in names and "AMOUNT" in names) or any("CARTAO" in n for n in names):
        kind = "cartao"

    txs: list[RawTx] = []
    for row in rows[start + 1:]:
        when = parse_date(_excel_date(_cell(row, cols["date"])))
        desc = _cell(row, cols["desc"])
        if not when or desc in (None, ""):
            continue
        desc = clean_description(desc)
        if should_skip(desc):
            continue
        if cols["amount"] is not None:
            amount = parse_amount(_cell(row, cols["amount"]))
            if amount is not None and kind == "cartao":
                amount = -amount
        else:
            credit = parse_amount(_cell(row, cols["credit"])) or 0
            debit = parse_amount(_cell(row, cols["debit"])) or 0
            amount = abs(credit) - abs(debit)
        if not amount:
            continue
        txs.append(RawTx(when, desc, amount))
    if not txs:
        raise ParseError("O arquivo foi lido, mas nenhum lançamento com data e valor foi encontrado.")
    return ParseResult(txs, kind)


def decode_text(data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise ParseError("Esse arquivo não parece ser texto. Confira o formato.")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def text_to_rows(text: str) -> list[list[str]]:
    sample = "\n".join(text.splitlines()[:50])
    best, best_score = ",", -1
    for delim in (";", "\t", ",", "|"):
        counts = [line.count(delim) for line in sample.splitlines() if line.strip()]
        if not counts:
            continue
        common = max(set(counts), key=counts.count)
        score = common * counts.count(common) if common else 0
        if score > best_score:
            best, best_score = delim, score
    return [row for row in csv.reader(io.StringIO(text), delimiter=best)]


def parse_csv(data: bytes, kind: str = "conta") -> ParseResult:
    return parse_rows(text_to_rows(decode_text(data)), kind)


def parse_xlsx(data: bytes, kind: str = "conta") -> ParseResult:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ParseError("Não conseguimos abrir essa planilha. Ela pode estar corrompida ou protegida.") from exc
    return _best_sheet((list(ws.iter_rows(values_only=True)) for ws in wb.worksheets), kind)


def parse_xls(data: bytes, kind: str = "conta") -> ParseResult:
    import xlrd

    try:
        book = xlrd.open_workbook(file_contents=data)
    except Exception as exc:  # noqa: BLE001
        raise ParseError("Não conseguimos abrir essa planilha .xls. Tente salvar como .xlsx ou CSV.") from exc

    def sheet_rows(sheet):
        rows = []
        for r in range(sheet.nrows):
            row = []
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    row.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                else:
                    row.append(cell.value)
            rows.append(row)
        return rows

    return _best_sheet((sheet_rows(s) for s in book.sheets()), kind)


def _best_sheet(sheets, kind: str = "conta") -> ParseResult:
    best, last_error = None, None
    for rows in sheets:
        rows = [list(row) for row in rows]
        try:
            result = parse_rows(rows, kind)
        except ParseError as exc:
            last_error = exc
            continue
        if best is None or len(result.transactions) > len(best.transactions):
            best = result
    if best is None:
        raise last_error or ParseError("A planilha está vazia.")
    return best


def _excel_date(v):
    # Planilhas às vezes guardam datas como número serial sem formatação.
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 60000:
        return datetime(1899, 12, 30) + timedelta(days=int(v))
    return v
