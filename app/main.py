import csv
import io

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from .auth import login_required
from .models import AuthSession, Transaction, db, utcnow
from .processing import delete_user_data
from .reminders import days_without_upload, effective_days, next_reminder_at
from .views import change_category, render_dashboard, render_transactions

bp = Blueprint("main", __name__)


@bp.get("/")
def home():
    if g.user:
        return redirect(url_for("consultant.clients" if g.user.is_consultant else "main.dashboard"))
    return render_template("inicio.html")


@bp.get("/privacidade")
def privacy():
    return render_template("privacidade.html")


@bp.route("/boas-vindas", methods=["GET", "POST"])
@login_required
def welcome():
    if request.method == "POST":
        if request.form.get("aceite") != "1":
            flash("Para continuar, é preciso concordar com o aviso de privacidade.")
            return render_template("boas_vindas.html"), 400
        name = (request.form.get("nome") or "").strip()[:200]
        if name:
            g.user.name = name
        g.user.consent_at = utcnow()
        db.session.commit()
        return redirect(url_for("statements.index" if not g.user.is_consultant else "consultant.clients"))
    if g.user.consent_at:
        return redirect(url_for("main.dashboard"))
    return render_template("boas_vindas.html")


@bp.get("/painel")
@login_required
def dashboard():
    # Aviso no próprio painel quando o extrato está atrasado (o mesmo critério do e-mail).
    days = effective_days(g.user)
    late = days_without_upload(g.user)
    return render_dashboard(
        g.user, lambda m: url_for("main.dashboard", mes=m),
        txs_url=lambda **kw: url_for("main.transactions", **kw),
        late_days=late if days and late >= days else None)


@bp.get("/lancamentos")
@login_required
def transactions():
    return render_transactions(
        g.user, lambda **kw: url_for("main.transactions", **{k: v for k, v in kw.items() if v}))


@bp.post("/lancamentos/<uuid:tx_id>/categoria")
@login_required
def transaction_category(tx_id):
    return change_category(tx_id)


@bp.get("/conta")
@login_required
def account():
    sessions = db.session.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == g.user.id, AuthSession.revoked_at.is_(None),
               AuthSession.expires_at > utcnow())
        .order_by(AuthSession.last_seen_at.desc())
    ).all()
    return render_template("conta.html", sessions=sessions, reminder_days=effective_days(g.user),
                           next_reminder=next_reminder_at(g.user), now=utcnow())


@bp.post("/conta/sessoes/<uuid:session_id>/encerrar")
@login_required
def end_session(session_id):
    sess = db.session.get(AuthSession, session_id)
    if sess and sess.user_id == g.user.id:
        sess.revoked_at = utcnow()
        db.session.commit()
        flash("Sessão encerrada nesse aparelho.")
    return redirect(url_for("main.account"))


@bp.get("/conta/exportar")
@login_required
def export():
    """Portabilidade (LGPD): todos os lançamentos em CSV."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["data", "descricao", "valor", "categoria"])
    for t in db.session.scalars(select(Transaction).where(Transaction.user_id == g.user.id)
                                .order_by(Transaction.date)):
        writer.writerow([t.date.strftime("%d/%m/%Y"), t.description, f"{t.amount}".replace(".", ","), t.category])
    return Response(
        "﻿" + out.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=meus-lancamentos.csv"},
    )


@bp.post("/conta/apagar")
@login_required
def delete_account():
    if (request.form.get("confirmacao") or "").strip().upper() != "APAGAR":
        flash('Para apagar, digite APAGAR no campo de confirmação.')
        return redirect(url_for("main.account"))
    delete_user_data(g.user)
    db.session.commit()
    g.clear_auth_cookie = True
    g.refresh_auth_cookie = None
    flash("Sua conta e todos os seus extratos foram apagados.")
    return redirect(url_for("main.home"))
