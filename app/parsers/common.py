import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


class ParseError(Exception):
    """Erro com mensagem que pode ser mostrada direto para a pessoa."""

    def __init__(self, message: str, needs_password: bool = False):
        super().__init__(message)
        self.needs_password = needs_password


@dataclass
class RawTx:
    date: date
    description: str
    amount: Decimal  # negativo = saída


@dataclass
class ParseResult:
    transactions: list[RawTx]
    kind: str = "conta"  # conta | cartao
    warnings: list[str] | None = None


MESES_ABREV = {
    "JAN": 1, "FEV": 2, "MAR": 3, "ABR": 4, "MAI": 5, "JUN": 6,
    "JUL": 7, "AGO": 8, "SET": 9, "OUT": 10, "NOV": 11, "DEZ": 12,
    # algumas exportações vêm em inglês
    "FEB": 2, "APR": 4, "MAY": 5, "AUG": 8, "SEP": 9, "OCT": 10, "DEC": 12,
}


def normalize(text: str) -> str:
    """Maiúsculas, sem acento e com espaços simples: base para comparar textos."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().upper()


def description_key(description: str) -> str:
    """Chave para agrupar lançamentos parecidos (sem números, datas e pontuação)."""
    key = normalize(description)
    key = re.sub(r"[\d*#/\\.,:;_-]+", " ", key)
    return re.sub(r"\s+", " ", key).strip()[:120] or "SEM DESCRICAO"


def clean_description(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip(" -–|;")
    return text[:300] or "Sem descrição"


def parse_amount(value) -> Decimal | None:
    """Aceita '1.234,56', '-1.234,56', '1234.56', 'R$ 12,00', '(12,00)', '12,00 D', '12,00-'."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value)).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

    s = str(value).strip().upper()
    s = s.replace("−", "-").replace("R$", "").replace("\xa0", "").replace(" ", "")
    if not s:
        return None
    neg = False
    if s.endswith("D") or s.endswith("-"):
        neg, s = True, s[:-1]
    elif s.endswith("C") or s.endswith("+"):
        s = s[:-1]
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if s.startswith("-"):
        neg, s = True, s[1:]
    elif s.startswith("+"):
        s = s[1:]

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        whole, _, frac = s.rpartition(",")
        s = f"{whole.replace(',', '')}.{frac}" if len(frac) in (1, 2) else s.replace(",", "")
    elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s):
        s = s.replace(".", "")  # ponto como separador de milhar

    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    amount = Decimal(s).quantize(Decimal("0.01"))
    return -amount if neg else amount


_DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})"), ("y", "m", "d")),
    (re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})"), ("d", "m", "y")),
    (re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})(?!\d)"), ("d", "m", "yy")),
    (re.compile(r"^(\d{4})(\d{2})(\d{2})"), ("y", "m", "d")),
]
_DATE_TEXT = re.compile(r"^(\d{1,2})(?:\s+DE)?[\s/.-]+([A-Z]{3})[A-Z]*(?:(?:\s+DE)?[\s/.-]+(\d{2,4}))?")
_DATE_SHORT = re.compile(r"^(\d{1,2})[/.-](\d{1,2})(?![/.\-\d])")


def parse_date(value, default_year: int | None = None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = normalize(value)
    try:
        for pattern, order in _DATE_PATTERNS:
            m = pattern.match(s)
            if m:
                parts = dict(zip(order, m.groups()))
                year = int(parts["y"]) if "y" in parts else 2000 + int(parts["yy"])
                return date(year, int(parts["m"]), int(parts["d"]))
        m = _DATE_TEXT.match(s)
        if m and m.group(2) in MESES_ABREV:
            year = m.group(3)
            year = (int(year) + (2000 if len(year) == 2 else 0)) if year else default_year
            if year:
                return date(year, MESES_ABREV[m.group(2)], int(m.group(1)))
        m = _DATE_SHORT.match(s)
        if m and default_year:
            return date(default_year, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


INCOME_HINTS = (
    "RECEBID", "CREDITO", "SALARIO", "DEPOSITO", "RENDIMENTO", "ESTORNO", "RESGATE",
    "PROVENTO", "REEMBOLSO", "DEVOLUC", "TED REC", "DOC REC", "PIX REC", "TRANSF REC",
)
SKIP_HINTS = ("SALDO", "S A L D O", "TOTAL DA FATURA", "SUBTOTAL", "TOTAL DE ")


def should_skip(description: str) -> bool:
    d = normalize(description)
    return any(d.startswith(h) for h in SKIP_HINTS) or d in {"TOTAL", "SALDO"}
