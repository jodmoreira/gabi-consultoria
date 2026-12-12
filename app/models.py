import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import ForeignKey, Index, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


def utcnow() -> datetime:
    """Datas sempre em UTC, sem fuso, para comparar de forma consistente."""
    return datetime.now(UTC).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "usuarios"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="cliente")  # cliente | consultora
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_login_at: Mapped[datetime | None]
    consent_at: Mapped[datetime | None]  # aceite do aviso de privacidade (LGPD)

    # Lembretes para enviar extrato. None = usa o padrão da consultora; 0 = não lembrar.
    reminder_days: Mapped[int | None]
    reminders_opt_out: Mapped[bool] = mapped_column(default=False)  # a própria pessoa pediu para parar
    last_reminder_at: Mapped[datetime | None]

    statements: Mapped[list["Statement"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", order_by="Statement.created_at.desc()",
        foreign_keys="Statement.user_id",
    )

    @property
    def is_consultant(self) -> bool:
        return self.role == "consultora"

    @property
    def first_name(self) -> str:
        if self.name:
            return self.name.split()[0]
        return self.email.split("@")[0]


class Identity(db.Model):
    """Vínculo com um provedor externo (Google, Facebook...)."""

    __tablename__ = "identidades"
    __table_args__ = (UniqueConstraint("provider", "subject"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LoginCode(db.Model):
    __tablename__ = "codigos_login"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    expires_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)
    used_at: Mapped[datetime | None]
    ip: Mapped[str | None] = mapped_column(String(64))


class AuthSession(db.Model):
    """Sessão persistente: o cookie guarda um token aleatório; o banco, só o hash."""

    __tablename__ = "sessoes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    method: Mapped[str] = mapped_column(String(30))  # email | google | facebook
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))

    user: Mapped[User] = relationship()


class Statement(db.Model):
    """Um arquivo de extrato enviado pelo cliente."""

    __tablename__ = "extratos"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    original_filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))  # pdf | csv | xlsx | xls | ofx | txt
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(20), default="conta")  # conta | cartao
    status: Mapped[str] = mapped_column(String(20), default="pendente")  # pendente | processado | erro
    error: Mapped[str | None] = mapped_column(Text)
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    tx_count: Mapped[int] = mapped_column(default=0)
    duplicates_skipped: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    processed_at: Mapped[datetime | None]

    user: Mapped[User] = relationship(back_populates="statements", foreign_keys=[user_id])
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="statement", cascade="all, delete-orphan"
    )


class Transaction(db.Model):
    __tablename__ = "lancamentos"
    __table_args__ = (
        UniqueConstraint("user_id", "fingerprint"),
        Index("ix_lancamentos_user_date", "user_id", "date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    statement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extratos.id", ondelete="CASCADE"), index=True)
    date: Mapped[date]
    description: Mapped[str] = mapped_column(String(300))
    description_key: Mapped[str] = mapped_column(String(300), index=True)  # normalizada, p/ recategorizar
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))  # negativo = saída
    category: Mapped[str] = mapped_column(String(40))
    category_source: Mapped[str] = mapped_column(String(10), default="regra")  # regra | pessoa
    fingerprint: Mapped[str] = mapped_column(String(64))

    statement: Mapped[Statement] = relationship(back_populates="transactions")


class CategoryRule(db.Model):
    """Correção feita pela pessoa: 'esta descrição é sempre desta categoria'."""

    __tablename__ = "regras_categoria"
    __table_args__ = (UniqueConstraint("user_id", "description_key"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    description_key: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditLog(db.Model):
    """Registro de acessos a dados de terceiros (consultora vendo dados de cliente)."""

    __tablename__ = "auditoria"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Reminder(db.Model):
    """Histórico de lembretes enviados (ou que falharam)."""

    __tablename__ = "lembretes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    sent_at: Mapped[datetime] = mapped_column(default=utcnow)
    days_without_upload: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(String(300))


class Setting(db.Model):
    """Configurações que a consultora muda pela tela (chave/valor)."""

    __tablename__ = "configuracoes"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(300))
