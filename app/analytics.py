"""Números do painel, calculados a partir dos lançamentos."""

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from .categorize import CATEGORIES, INCOME_CATEGORIES, NOT_SPENDING
from .models import Transaction, db

ZERO = Decimal("0")


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_bounds(key: str) -> tuple[date, date]:
    year, month = map(int, key.split("-"))
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def shift_month(key: str, delta: int) -> str:
    year, month = map(int, key.split("-"))
    idx = year * 12 + (month - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def available_months(user_id) -> list[str]:
    rows = db.session.execute(
        select(func.min(Transaction.date), func.max(Transaction.date)).where(Transaction.user_id == user_id)
    ).one()
    if not rows[0]:
        return []
    months, cur, last = [], month_key(rows[0]), month_key(rows[1])
    while cur <= last:
        months.append(cur)
        cur = shift_month(cur, 1)
    return list(reversed(months))


def _fetch(user_id, start: date, end: date) -> list[Transaction]:
    return list(db.session.scalars(
        select(Transaction)
        .where(Transaction.user_id == user_id, Transaction.date >= start, Transaction.date <= end)
        .order_by(Transaction.date.desc(), Transaction.amount)
    ))


def is_spending(t: Transaction) -> bool:
    return t.amount < 0 and t.category not in NOT_SPENDING


def is_income(t: Transaction) -> bool:
    return t.amount > 0 and t.category not in NOT_SPENDING


@dataclass
class Summary:
    start: date
    end: date
    income: Decimal = ZERO
    spending: Decimal = ZERO
    invested: Decimal = ZERO
    count: int = 0
    categories: list[dict] = field(default_factory=list)
    biggest: list[Transaction] = field(default_factory=list)
    places: list[dict] = field(default_factory=list)

    @property
    def balance(self) -> Decimal:
        return self.income - self.spending

    @property
    def savings_rate(self) -> int | None:
        if self.income <= 0:
            return None
        return round(float(self.balance / self.income) * 100)


def summarize(user_id, start: date, end: date) -> Summary:
    txs = _fetch(user_id, start, end)
    s = Summary(start, end, count=len(txs))
    by_cat: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_place: dict[str, dict] = {}
    for t in txs:
        if is_income(t):
            s.income += t.amount
        elif is_spending(t):
            value = -t.amount
            s.spending += value
            by_cat[t.category] += value
            place = by_place.setdefault(t.description_key, {"name": t.description, "total": ZERO, "count": 0})
            place["total"] += value
            place["count"] += 1
        elif t.category == "Investimentos":
            s.invested -= t.amount  # aplicação (saída) soma, resgate (entrada) subtrai
    total = s.spending or Decimal(1)
    s.categories = [
        {"name": name, "total": value, "pct": float(value / total * 100), "color": CATEGORIES.get(name, "#999")}
        for name, value in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)
    ]
    s.biggest = sorted((t for t in txs if is_spending(t)), key=lambda t: t.amount)[:5]
    s.places = sorted(
        (p for p in by_place.values() if p["count"] > 1), key=lambda p: p["total"], reverse=True
    )[:6]
    return s


def monthly_series(user_id, last_month: str, months: int = 12) -> list[dict]:
    first_month = shift_month(last_month, -(months - 1))
    start, _ = month_bounds(first_month)
    _, end = month_bounds(last_month)
    buckets = {shift_month(first_month, i): {"income": ZERO, "spending": ZERO} for i in range(months)}
    for t in _fetch(user_id, start, end):
        b = buckets[month_key(t.date)]
        if is_income(t):
            b["income"] += t.amount
        elif is_spending(t):
            b["spending"] -= t.amount
    return [{"month": m, **v} for m, v in buckets.items()]


def daily_pace(user_id, month: str) -> dict:
    """Gasto acumulado dia a dia no mês escolhido e no mês anterior."""
    def cumulative(key: str) -> list[Decimal]:
        start, end = month_bounds(key)
        per_day = [ZERO] * end.day
        for t in _fetch(user_id, start, end):
            if is_spending(t):
                per_day[t.date.day - 1] -= t.amount
        out, acc = [], ZERO
        for v in per_day:
            acc += v
            out.append(acc)
        return out

    current = cumulative(month)
    today = date.today()
    if month == month_key(today):
        current = current[: today.day]
    return {"current": current, "previous": cumulative(shift_month(month, -1)), "month": month,
            "days": month_bounds(month)[1].day}


def category_names() -> list[str]:
    return list(CATEGORIES.keys())


def income_categories() -> set[str]:
    return INCOME_CATEGORIES
