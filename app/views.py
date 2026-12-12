"""Telas compartilhadas entre a pessoa cliente e a consultora vendo a conta dela."""

import re

from flask import abort, flash, g, redirect, render_template, request
from sqlalchemy import select

from . import charts
from .analytics import available_months, daily_pace, month_bounds, monthly_series, summarize
from .categorize import CATEGORIES
from .models import AuditLog, CategoryRule, Transaction, User, db
from .auth import client_ip, safe_next


def audit(subject: User, action: str, detail: str | None = None) -> None:
    if g.user and g.user.id != subject.id:
        db.session.add(AuditLog(actor_id=g.user.id, subject_id=subject.id, action=action,
                                detail=detail, ip=client_ip()))
        db.session.commit()


def can_access(owner_id) -> bool:
    return g.user is not None and (g.user.id == owner_id or g.user.is_consultant)


def _selected_month(owner: User, months: list[str]) -> str | None:
    wanted = request.args.get("mes", "")
    if re.fullmatch(r"\d{4}-\d{2}", wanted) and wanted in months:
        return wanted
    return months[0] if months else None


def render_dashboard(owner: User, url_for_month, template: str = "painel.html", **extra):
    months = available_months(owner.id)
    month = _selected_month(owner, months)
    ctx = {"owner": owner, "months": months, "month": month, "url_for_month": url_for_month,
           "charts": charts, **extra}
    if month:
        start, end = month_bounds(month)
        summary = summarize(owner.id, start, end)
        series = monthly_series(owner.id, month, min(12, max(len(months), 3)))
        ctx.update(summary=summary, bars=charts.monthly_bars(series),
                   pace=daily_pace(owner.id, month))
        ctx["pace_chart"] = charts.pace_line(ctx["pace"])
    return render_template(template, **ctx)


def render_transactions(owner: User, url_for_filter, **extra):
    months = available_months(owner.id)
    month = _selected_month(owner, months)
    category = request.args.get("categoria") or None
    if category not in CATEGORIES:
        category = None
    txs, groups = [], []
    if month:
        start, end = month_bounds(month)
        q = select(Transaction).where(Transaction.user_id == owner.id,
                                      Transaction.date >= start, Transaction.date <= end)
        if category:
            q = q.where(Transaction.category == category)
        txs = list(db.session.scalars(q.order_by(Transaction.date.desc(), Transaction.amount)))
        for t in txs:
            if not groups or groups[-1]["date"] != t.date:
                groups.append({"date": t.date, "itens": []})
            groups[-1]["itens"].append(t)
    return render_template("lancamentos.html", owner=owner, months=months, month=month, category=category,
                           groups=groups, total=len(txs), categories=CATEGORIES,
                           url_for_filter=url_for_filter, charts=charts, **extra)


def change_category(tx_id):
    tx = db.session.get(Transaction, tx_id)
    if not tx or not can_access(tx.user_id):
        abort(404)
    new = request.form.get("categoria")
    if new not in CATEGORIES:
        abort(400)
    same = request.form.get("todas") == "1"
    tx.category, tx.category_source = new, "pessoa"
    if same:
        rule = db.session.scalar(select(CategoryRule).filter_by(user_id=tx.user_id,
                                                                description_key=tx.description_key))
        if rule:
            rule.category = new
        else:
            db.session.add(CategoryRule(user_id=tx.user_id, description_key=tx.description_key, category=new))
        others = db.session.scalars(select(Transaction).where(
            Transaction.user_id == tx.user_id, Transaction.description_key == tx.description_key))
        count = 0
        for other in others:
            other.category, other.category_source = new, "pessoa"
            count += 1
        flash(f"{count} lançamento{'s' if count != 1 else ''} agora em {new}. Os próximos extratos seguem essa regra.")
    else:
        flash(f"Categoria alterada para {new}.")
    db.session.commit()
    return redirect(safe_next(request.form.get("voltar")) or "/")
