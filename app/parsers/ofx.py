"""OFX (Money/Quicken), formato oferecido pela maioria dos bancos brasileiros.

Muitos bancos ainda geram OFX 1.x em SGML, sem tags de fechamento, então lemos com
expressões regulares em vez de um parser XML.
"""

import re

from .common import ParseError, ParseResult, RawTx, clean_description, parse_amount, parse_date
from .tabular import decode_text

_TRN = re.compile(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>)", re.S | re.I)
_TAG = re.compile(r"<(\w+)>([^<\r\n]*)")


def parse_ofx(data: bytes, kind: str = "conta") -> ParseResult:
    text = decode_text(data)
    if "<OFX>" not in text.upper():
        raise ParseError("Esse arquivo não parece ser um OFX válido.")
    if "<CCSTMTRS>" in text.upper():
        kind = "cartao"

    txs = []
    for block in _TRN.findall(text):
        tags = {k.upper(): v.strip() for k, v in _TAG.findall(block)}
        when = parse_date(tags.get("DTPOSTED", "")[:8])
        amount = parse_amount(tags.get("TRNAMT"))
        desc = tags.get("MEMO") or tags.get("NAME") or tags.get("TRNTYPE")
        if not when or not amount:
            continue
        # No OFX o sinal já vem do ponto de vista da conta: compra no cartão é negativa.
        txs.append(RawTx(when, clean_description(desc), amount))
    if not txs:
        raise ParseError("O OFX foi lido, mas não tem lançamentos no período.")
    return ParseResult(txs, kind)
