from .common import ParseError, ParseResult, RawTx
from .ofx import parse_ofx
from .tabular import parse_csv, parse_xls, parse_xlsx
from .text import parse_pdf, parse_text

ALLOWED_TYPES = {"pdf", "csv", "tsv", "txt", "xlsx", "xls", "ofx"}

__all__ = ["ALLOWED_TYPES", "ParseError", "ParseResult", "RawTx", "detect_type", "parse_file"]


def detect_type(filename: str, data: bytes) -> str | None:
    """Confere a extensão contra o conteúdo real do arquivo."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    head = data[:8]
    if ext == "pdf":
        return "pdf" if head.startswith(b"%PDF") else None
    if ext == "xlsx":
        return "xlsx" if head.startswith(b"PK\x03\x04") else None
    if ext == "xls":
        if head.startswith(b"\xd0\xcf\x11\xe0"):
            return "xls"
        # Alguns bancos exportam um HTML/CSV com extensão .xls.
        return "csv" if b"\x00" not in data[:4096] and not data.lstrip()[:1] == b"<" else None
    if ext in {"csv", "tsv", "txt", "ofx", "qfx"}:
        if b"\x00" in data[:4096]:
            return None
        if ext == "qfx" or b"<OFX>" in data[:4096].upper():
            return "ofx"
        return "txt" if ext == "tsv" else ext
    return None


def parse_file(data: bytes, file_type: str, kind: str = "conta", password: str | None = None) -> ParseResult:
    if file_type == "pdf":
        return parse_pdf(data, kind, password)
    if file_type == "xlsx":
        return parse_xlsx(data, kind)
    if file_type == "xls":
        return parse_xls(data, kind)
    if file_type == "ofx":
        return parse_ofx(data, kind)
    if file_type in {"csv", "txt"}:
        try:
            return parse_csv(data, kind)
        except ParseError:
            # TXT sem colunas: tenta ler linha a linha como um extrato impresso.
            from .tabular import decode_text

            return parse_text(decode_text(data), kind)
    raise ParseError("Formato de arquivo não suportado.")
