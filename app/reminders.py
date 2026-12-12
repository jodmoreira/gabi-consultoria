"""Lembretes por e-mail para o cliente enviar o extrato.

Regra: se a pessoa passou X dias sem enviar extrato, recebe um lembrete. Se continuar
sem enviar, recebe outro a cada X dias. X vem do cadastro da pessoa ou, se não houver,
do padrão definido pela consultora.

O envio roda uma vez por dia, disparado por:
  - um Cron Trigger da Cloudflare chamando POST /tarefas/lembretes (ver deploy/), ou
  - cron comum: `flask --app wsgi enviar-lembretes`.
"""

import hmac
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import make_msgid

import click
from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import func, select

from .auth import login_required
from .mail import _deliver
from .models import Reminder, Setting, Statement, User, db, utcnow

bp = Blueprint("reminders", __name__)

DEFAULT_KEY = "lembrete_dias_padrao"
MAX_PER_RUN = 500


# --------------------------------------------------------------------------- regras

def default_days() -> int:
    row = db.session.get(Setting, DEFAULT_KEY)
    if row is not None:
        return int(row.value)
    return current_app.config["REMINDER_DEFAULT_DAYS"]


def set_default_days(days: int) -> None:
    row = db.session.get(Setting, DEFAULT_KEY)
    if row is None:
        db.session.add(Setting(key=DEFAULT_KEY, value=str(days)))
    else:
        row.value = str(days)


def effective_days(user: User, default: int | None = None) -> int:
    """Quantos dias sem extrato até lembrar. 0 = não lembrar."""
    if user.reminders_opt_out:
        return 0
    if user.reminder_days is not None:
        return user.reminder_days
    return default if default is not None else default_days()


def last_upload_at(user_id) -> datetime | None:
    return db.session.scalar(select(func.max(Statement.created_at)).where(Statement.user_id == user_id))


def days_without_upload(user: User, now: datetime | None = None) -> int:
    now = now or utcnow()
    since = last_upload_at(user.id) or user.created_at
    return (now - since).days


def next_reminder_at(user: User, default: int | None = None) -> datetime | None:
    days = effective_days(user, default)
    if not days:
        return None
    anchors = [last_upload_at(user.id) or user.created_at]
    if user.last_reminder_at:
        anchors.append(user.last_reminder_at)
    return max(anchors) + timedelta(days=days)


def due_users(now: datetime | None = None) -> list[User]:
    now = now or utcnow()
    default = default_days()
    users = db.session.scalars(
        select(User).where(User.role == "cliente", User.reminders_opt_out.is_(False))
    ).all()
    due = []
    for user in users:
        when = next_reminder_at(user, default)
        if when is not None and when <= now:
            due.append(user)
    return due[:MAX_PER_RUN]


# --------------------------------------------------------------------------- envio

def _serializer() -> URLSafeSerializer:
    return URLSafeSerializer(current_app.config["SECRET_KEY"], salt="parar-lembretes")


def unsubscribe_url(user: User) -> str:
    token = _serializer().dumps(str(user.id))
    # Sem url_for: o envio também roda fora de requisição (comando `flask enviar-lembretes`).
    return f"{current_app.config['BASE_URL'].rstrip('/')}/lembretes/parar/{token}"


def send_reminder(user: User, days: int) -> None:
    base = current_app.config["BASE_URL"].rstrip("/")
    stop = unsubscribe_url(user)
    never = last_upload_at(user.id) is None
    msg = EmailMessage()
    msg["Subject"] = "Hora de enviar seu extrato" if not never else "Falta só o seu primeiro extrato"
    msg["From"] = current_app.config["MAIL_FROM"]
    msg["To"] = user.email
    msg["Message-ID"] = make_msgid(domain="gabriela.consultoria")
    # Botão "cancelar inscrição" nativo do Gmail/Apple Mail (RFC 8058).
    msg["List-Unsubscribe"] = f"<{stop}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    ctx = {"user": user, "days": days, "never": never, "link": f"{base}/extratos", "stop": stop}
    msg.set_content(render_template("email/lembrete.txt", **ctx))
    msg.add_alternative(render_template("email/lembrete.html", **ctx), subtype="html")
    _deliver(msg)


def run_reminders(now: datetime | None = None) -> dict:
    """Envia os lembretes devidos. Seguro para rodar mais de uma vez no mesmo dia."""
    now = now or utcnow()
    sent = failed = 0
    for user in due_users(now):
        # Trava a linha (no Postgres) para duas execuções simultâneas não mandarem em dobro.
        locked = db.session.scalar(
            select(User).where(User.id == user.id).with_for_update(skip_locked=True))
        if locked is None:
            continue
        when = next_reminder_at(locked)
        if when is None or when > now:
            db.session.rollback()
            continue
        days = days_without_upload(locked, now)
        previous = locked.last_reminder_at
        locked.last_reminder_at = now
        db.session.commit()
        try:
            send_reminder(locked, days)
        except Exception as exc:  # noqa: BLE001
            current_app.logger.exception("Falha ao enviar lembrete para %s", locked.id)
            locked.last_reminder_at = previous  # tenta de novo na próxima execução
            db.session.add(Reminder(user_id=locked.id, sent_at=now, days_without_upload=days,
                                    error=str(exc)[:300]))
            db.session.commit()
            failed += 1
            continue
        db.session.add(Reminder(user_id=locked.id, sent_at=now, days_without_upload=days))
        db.session.commit()
        sent += 1
    return {"enviados": sent, "falhas": failed}


# --------------------------------------------------------------------------- rotas

@bp.post("/tarefas/lembretes")
def cron():
    """Chamado uma vez por dia pelo agendador, com Authorization: Bearer <CRON_SECRET>."""
    secret = current_app.config.get("CRON_SECRET")
    if not secret:
        abort(404)
    sent = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(sent.encode(), secret.encode()):
        abort(403)
    return jsonify(run_reminders())


@bp.route("/lembretes/parar/<token>", methods=["GET", "POST"])
def unsubscribe(token):
    try:
        user_id = uuid.UUID(_serializer().loads(token))
    except (BadSignature, ValueError):
        abort(404)
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    # GET só mostra a confirmação: leitores de e-mail abrem links sozinhos para checar segurança.
    if request.method == "POST":
        user.reminders_opt_out = True
        db.session.commit()
        return render_template("lembretes_parados.html", done=True, token=token)
    return render_template("lembretes_parados.html", done=False, token=token)


@bp.post("/conta/lembretes")
@login_required
def toggle():
    g.user.reminders_opt_out = request.form.get("receber") != "1"
    db.session.commit()
    flash("Lembretes desligados." if g.user.reminders_opt_out else "Lembretes ligados de novo.")
    return redirect(url_for("main.account"))


def init_app(app):
    from . import csrf

    csrf.exempt(cron)
    csrf.exempt(unsubscribe)  # o token assinado no link já autentica o pedido
    app.register_blueprint(bp)

    @app.cli.command("enviar-lembretes")
    def send_command():
        """Envia os lembretes de extrato devidos hoje (rodar 1x por dia)."""
        result = run_reminders()
        click.echo(f"{result['enviados']} lembretes enviados, {result['falhas']} falhas.")
