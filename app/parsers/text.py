"""Extratos em texto corrido: PDFs de banco e TXT sem colunas definidas.

Cada linha que começa com uma data e tem um valor em reais vira um lançamento.
Quando a linha traz dois valores (lançamento e saldo do dia), o primeiro é o lançamento.
"""

import io
import re
from collections import Counter
from datetime import date

from .common import (
    INCOME_HINTS, ParseError, ParseResult, RawTx, clean_description, normalize, parse_amount, parse_date,
    should_skip,
)

_LINE_DATE = re.compile(
    r"^\s*(\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?|\d{1,2}(?:\s+DE)?\s+[A-Z]{3}[A-Z]*(?:\s+\d{4})?)\s+(.+)$"
)
_MONEY = re.compile(
    r"(?<![\w,.])(\(?[-−]?\s?(?:R\$\s?)?[-−]?\d{1,3}(?:\.\d{3})*,\d{2}\)?(?:\s?[DC](?![A-Z])|-)?)(?![\d,])"
)
_FULL_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/(\d{4})\b")


def _reference_year(text: str) -> int:
    years = [int(y) for y in _FULL_DATE.findall(text) if 2000 <= int(y) <= 2100]
    return Counter(years).most_common(1)[0][0] if years else date.today().year


def parse_text(text: str, kind: str = "conta") -> ParseResult:
    year = _reference_year(text)
    if re.search(r"FATURA|CARTAO DE CREDITO|LIMITE DISPONIVEL", normalize(text[:4000])):
        kind = "cartao"

    txs: list[RawTx] = []
    guessed_sign = False
    for raw in text.splitlines():
        line = _upper_same_length(raw)
        m = _LINE_DATE.match(line)
        if not m:
            continue
        when = parse_date(m.group(1), default_year=year)
        rest = m.group(2)
        money = list(_MONEY.finditer(rest))
        if not when or not money:
            continue
        token = money[0]
        offset = m.start(2)
        desc = clean_description(raw[offset: offset + token.start()])
        if should_skip(desc) or len(desc) < 2:
            continue
        amount = parse_amount(token.group(1))
        if not amount:
            continue
        explicit = bool(re.search(r"[-−(DC]", token.group(1)))
        if not explicit:
            guessed_sign = True
            is_income = any(h in normalize(desc) for h in INCOME_HINTS)
            if kind == "cartao":
                is_income = is_income or "PAGAMENTO" in normalize(desc)
            amount = abs(amount) if is_income else -abs(amount)
        elif kind == "cartao" and amount < 0 and not re.search(r"D\s*$", token.group(1)):
            amount = -amount  # em fatura, valor com "-" é pagamento ou estorno
        txs.append(RawTx(when, desc, amount))

    if not txs:
        raise ParseError(
            "Não encontramos lançamentos nesse arquivo. Se for um PDF, tente exportar o extrato em "
            "CSV, Excel ou OFX pelo app do banco."
        )
    warnings = ["Alguns sinais (entrada/saída) foram deduzidos pela descrição."] if guessed_sign else None
    return ParseResult(txs, kind, warnings)


def _upper_same_length(raw: str) -> str:
    """Maiúsculas sem acento, mantendo as posições de cada caractere da linha original."""
    out = []
    for ch in raw:
        base = normalize(ch) if not ch.isspace() else " "
        out.append(base if len(base) == 1 else ch.upper())
    return "".join(out)


def parse_pdf(data: bytes, kind: str = "conta", password: str | None = None) -> ParseResult:
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect

    try:
        with pdfplumber.open(io.BytesIO(data), password=password or "") as pdf:
            text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    except Exception as exc:  # noqa: BLE001
        # O pdfplumber embrulha o erro do pdfminer; olhamos a causa original.
        causes = [exc, *getattr(exc, "args", ())]
        if any(isinstance(c, PDFPasswordIncorrect) for c in causes):
            msg = "Senha incorreta." if password else "Esse PDF é protegido por senha."
            raise ParseError(msg + " Muitos bancos usam os primeiros dígitos do CPF.", needs_password=True) from exc
        raise ParseError("Não conseguimos ler esse PDF. Ele pode estar corrompido.") from exc

    if len(text.strip()) < 30:
        raise ParseError(
            "Esse PDF parece ser uma imagem (foto ou digitalização), sem texto para ler. "
            "Baixe o extrato direto do app ou site do banco."
        )
    return parse_text(text, kind)
