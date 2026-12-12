import hashlib
import uuid
from collections import Counter

from flask import current_app
from sqlalchemy import select

from . import storage
from .categorize import categorize
from .models import CategoryRule, Statement, Transaction, User, db, utcnow
from .parsers import ParseError, detect_type, parse_file
from .parsers.common import description_key, normalize


class UploadError(Exception):
    pass


def store_upload(owner: User, uploader: User, filename: str, data: bytes, kind: str) -> Statement:
    filename = (filename or "extrato").replace("/", "_").replace("\\", "_")[:255]
    file_type = detect_type(filename, data)
    if not data:
        raise UploadError(f"{filename}: o arquivo está vazio.")
    if not file_type:
        raise UploadError(f"{filename}: formato não aceito. Envie PDF, CSV, TXT, OFX ou Excel.")
    stmt_id = uuid.uuid4()
    key = f"{storage.FILES_PREFIX}{owner.id}/{stmt_id}"
    storage.save(key, data)
    stmt = Statement(
        id=stmt_id, user_id=owner.id, uploaded_by_id=uploader.id, original_filename=filename,
        file_type=file_type, size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
        storage_key=key, kind=kind if kind in {"conta", "cartao"} else "conta",
    )
    db.session.add(stmt)
    db.session.flush()
    return stmt


def process_statement(stmt: Statement, data: bytes | None = None, password: str | None = None) -> None:
    """Lê o arquivo e grava os lançamentos. Pode ser chamado de novo (ex.: com a senha do PDF)."""
    if data is None:
        data = storage.load(stmt.storage_key)
    try:
        result = parse_file(data, stmt.file_type, stmt.kind, password)
    except ParseError as exc:
        stmt.status = "senha" if exc.needs_password else "erro"
        stmt.error = str(exc)
        stmt.processed_at = utcnow()
        return
    except Exception:  # noqa: BLE001
        current_app.logger.exception("Falha inesperada ao processar extrato %s", stmt.id)
        stmt.status = "erro"
        stmt.error = "Não conseguimos ler esse arquivo. A Ana Gabriela vai dar uma olhada."
        stmt.processed_at = utcnow()
        return

    # Reprocessamento: remove o que esse extrato já tinha gravado.
    for old in list(stmt.transactions):
        db.session.delete(old)
    db.session.flush()

    txs = result.transactions
    first, last = min(t.date for t in txs), max(t.date for t in txs)
    existing = set(db.session.scalars(
        select(Transaction.fingerprint).where(
            Transaction.user_id == stmt.user_id, Transaction.date >= first, Transaction.date <= last)
    ))
    rules = dict(db.session.execute(
        select(CategoryRule.description_key, CategoryRule.category).where(CategoryRule.user_id == stmt.user_id)
    ).all())

    seen: Counter = Counter()
    added = skipped = 0
    for tx in txs:
        key = description_key(tx.description)
        base = f"{tx.date.isoformat()}|{tx.amount}|{key}"
        seen[base] += 1
        fingerprint = hashlib.sha256(f"{base}|{seen[base]}".encode()).hexdigest()
        if fingerprint in existing:
            skipped += 1  # mesmo lançamento já veio em outro extrato (períodos sobrepostos)
            continue
        existing.add(fingerprint)
        category = categorize(tx.description, tx.amount, rules, key)
        if result.kind == "cartao" and tx.amount > 0 and "PAGAMENTO" in normalize(tx.description):
            category = "Fatura do cartão"
        db.session.add(Transaction(
            user_id=stmt.user_id, statement_id=stmt.id, date=tx.date, description=tx.description,
            description_key=key, amount=tx.amount, category=category, fingerprint=fingerprint,
        ))
        added += 1

    stmt.kind = result.kind
    stmt.status = "processado"
    stmt.tx_count = added
    stmt.duplicates_skipped = skipped
    stmt.period_start, stmt.period_end = first, last
    stmt.error = " ".join(result.warnings) if result.warnings else None
    stmt.processed_at = utcnow()


def delete_statement(stmt: Statement) -> None:
    try:
        storage.delete(stmt.storage_key)
    except Exception:  # noqa: BLE001
        current_app.logger.exception("Não foi possível apagar o arquivo %s", stmt.storage_key)
    db.session.delete(stmt)


def delete_user_data(user: User) -> None:
    """Apaga a conta e tudo o que ela enviou (direito de eliminação, LGPD art. 18)."""
    from sqlalchemy import delete

    from .models import AuthSession, Identity, LoginCode, Reminder

    for stmt in user.statements:
        try:
            storage.delete(stmt.storage_key)
        except Exception:  # noqa: BLE001
            current_app.logger.exception("Não foi possível apagar o arquivo %s", stmt.storage_key)
    # extratos e lançamentos saem pela cascata do relacionamento User.statements
    for model in (CategoryRule, Identity, AuthSession, Reminder):
        db.session.execute(delete(model).where(model.user_id == user.id))
    db.session.execute(delete(LoginCode).where(LoginCode.email == user.email))
    db.session.delete(user)
