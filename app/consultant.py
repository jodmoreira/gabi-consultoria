"""Área da consultora: lista de clientes, convites e acesso aos painéis."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func, select

from .auth import consultant_required, normalize_email
from .mail import send_invite
from .models import Reminder, Statement, Transaction, User, db, utcnow
from .reminders import default_days, effective_days, next_reminder_at, set_default_days
from .statements import handle_upload
from .views import audit, change_category, render_dashboard, render_transactions

bp = Blueprint("consultant", __name__, url_prefix="/consultoria")


def _client(user_id) -> User:
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    return user


@bp.get("")
@consultant_required
def clients():
    q = (request.args.get("q") or "").strip()
    last_upload = (select(Statement.user_id, func.max(Statement.created_at).label("ultimo"),
                          func.count(Statement.id).label("extratos"))
                   .group_by(Statement.user_id).subquery())
    stmt = (select(User, last_upload.c.ultimo, last_upload.c.extratos)
            .outerjoin(last_upload, last_upload.c.user_id == User.id)
            .where(User.role == "cliente"))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(User.email).like(like) | func.lower(func.coalesce(User.name, "")).like(like))
    rows = db.session.execute(stmt.order_by(last_upload.c.ultimo.desc().nullslast(), User.created_at.desc())).all()
    return render_template("consultoria/clientes.html", rows=rows, q=q, default_days=default_days(),
                           now=utcnow())


def _parse_days(raw: str | None) -> int | None:
    try:
        days = int(raw or "")
    except ValueError:
        return None
    return days if 0 <= days <= 365 else None


@bp.post("/lembretes")
@consultant_required
def reminder_default():
    days = _parse_days(request.form.get("dias"))
    if days is None:
        flash("Use um número de dias entre 0 e 365.")
    else:
        set_default_days(days)
        db.session.commit()
        flash("Lembretes desligados para quem usa o padrão." if days == 0 else
              f"Clientes passam a ser lembrados depois de {days} dias sem extrato.")
    return redirect(url_for("consultant.clients"))


@bp.post("/clientes/<uuid:user_id>/lembretes")
@consultant_required
def reminder_client(user_id):
    owner = _client(user_id)
    raw = request.form.get("dias")
    if raw == "padrao":
        owner.reminder_days = None
    else:
        days = _parse_days(raw)
        if days is None:
            abort(400)
        owner.reminder_days = days
    db.session.commit()
    flash("Lembretes atualizados.")
    return redirect(url_for("consultant.client", user_id=owner.id) + "#lembretes")


@bp.post("/clientes")
@consultant_required
def invite():
    email = normalize_email(request.form.get("email"))
    name = (request.form.get("nome") or "").strip()[:200] or None
    if "@" not in email:
        flash("Confira o e-mail.")
        return redirect(url_for("consultant.clients"))
    user = db.session.scalar(select(User).filter_by(email=email))
    if user:
        flash(f"{email} já tem acesso.")
        return redirect(url_for("consultant.client", user_id=user.id))
    user = User(email=email, name=name)
    db.session.add(user)
    db.session.commit()
    if request.form.get("avisar") == "1":
        send_invite(email, name)
        flash(f"Convite enviado para {email}.")
    else:
        flash(f"{email} liberado. A pessoa já pode entrar com esse e-mail.")
    return redirect(url_for("consultant.client", user_id=user.id))


@bp.get("/clientes/<uuid:user_id>")
@consultant_required
def client(user_id):
    owner = _client(user_id)
    audit(owner, "ver_painel", request.args.get("mes"))
    return render_dashboard(
        owner, lambda m: url_for("consultant.client", user_id=owner.id, mes=m),
        template="consultoria/cliente.html",
        statements=owner.statements,
        upload_url=url_for("consultant.upload", user_id=owner.id),
        txs_url=lambda **kw: url_for("consultant.client_transactions", user_id=owner.id, **kw),
        tx_count=db.session.scalar(select(func.count(Transaction.id)).where(Transaction.user_id == owner.id)),
        now=utcnow(),
        reminder={
            "default": default_days(),
            "days": effective_days(owner),
            "next": next_reminder_at(owner),
            "history": db.session.scalars(select(Reminder).where(Reminder.user_id == owner.id)
                                          .order_by(Reminder.sent_at.desc()).limit(5)).all(),
        },
    )


@bp.get("/clientes/<uuid:user_id>/lancamentos")
@consultant_required
def client_transactions(user_id):
    owner = _client(user_id)
    audit(owner, "ver_lancamentos", request.args.get("mes"))
    return render_transactions(
        owner,
        lambda **kw: url_for("consultant.client_transactions", user_id=owner.id,
                             **{k: v for k, v in kw.items() if v}),
    )


@bp.post("/clientes/<uuid:user_id>/extratos")
@consultant_required
def upload(user_id):
    owner = _client(user_id)
    handle_upload(owner)
    audit(owner, "enviar_extrato")
    return redirect(url_for("consultant.client", user_id=owner.id))


@bp.post("/lancamentos/<uuid:tx_id>/categoria")
@consultant_required
def transaction_category(tx_id):
    return change_category(tx_id)
