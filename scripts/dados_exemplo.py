"""Cria uma cliente de exemplo com 6 meses de lançamentos fictícios (só para desenvolvimento).

Uso: python scripts/dados_exemplo.py
Depois entre com exemplo@cliente.dev (o código aparece no terminal do servidor).
"""

import random
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from app import create_app  # noqa: E402
from app.categorize import categorize  # noqa: E402
from app.models import Statement, Transaction, User, db, utcnow  # noqa: E402
from app.parsers.common import description_key  # noqa: E402

GASTOS = [
    ("PAO DE ACUCAR", 90, 380, 4), ("ASSAI ATACADISTA", 200, 650, 2), ("IFOOD *RESTAURANTE", 35, 95, 7),
    ("UBER *TRIP", 12, 48, 9), ("POSTO IPIRANGA", 120, 260, 2), ("DROGASIL", 25, 140, 2),
    ("NETFLIX.COM", 55.9, 55.9, 1), ("SPOTIFY", 21.9, 21.9, 1), ("SMART FIT", 129.9, 129.9, 1),
    ("PADARIA PAO QUENTE", 9, 32, 6), ("MERCADO LIVRE*LOJA", 60, 420, 1), ("CINEMARK", 40, 90, 1),
    ("ENEL DISTRIBUICAO", 180, 260, 1), ("VIVO FIBRA", 119.9, 119.9, 1), ("CONDOMINIO RESIDENCIAL", 780, 780, 1),
    ("TARIFA PACOTE SERVICOS", 34.5, 34.5, 1), ("PETZ", 80, 210, 1),
]


def main():
    app = create_app()
    rnd = random.Random(7)
    with app.app_context():
        db.create_all()
        email = "exemplo@cliente.dev"
        old = db.session.scalar(db.select(User).filter_by(email=email))
        if old:
            db.session.delete(old)
            db.session.commit()
        user = User(email=email, name="Marina Duarte", consent_at=utcnow())
        db.session.add(user)
        db.session.flush()
        stmt = Statement(id=uuid.uuid4(), user_id=user.id, original_filename="extrato-exemplo.csv",
                         file_type="csv", size_bytes=0, sha256="-", storage_key="-", status="processado")
        db.session.add(stmt)
        today = date.today()
        n = 0
        for back in range(5, -1, -1):
            y, m = today.year, today.month - back
            while m < 1:
                y, m = y - 1, m + 12
            last_day = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
            if back == 0:
                last_day = today.day
            rows = [(date(y, m, min(5, last_day)), "SALARIO EMPRESA ACME LTDA", Decimal("7450.00"))]
            if back % 2 == 0:
                rows.append((date(y, m, min(15, last_day)), "PIX RECEBIDO CLIENTE FREELA", Decimal("1200.00")))
            rows.append((date(y, m, min(6, last_day)), "APLICACAO CDB", Decimal("-800.00")))
            for desc, lo, hi, times in GASTOS:
                for _ in range(times + rnd.randint(-1, 1) if times > 1 else times):
                    d = date(y, m, rnd.randint(1, last_day))
                    rows.append((d, desc, -Decimal(str(round(rnd.uniform(lo, hi), 2)))))
            for i, (d, desc, amount) in enumerate(rows):
                key = description_key(desc)
                db.session.add(Transaction(
                    user_id=user.id, statement_id=stmt.id, date=d, description=desc, description_key=key,
                    amount=amount, category=categorize(desc, amount), fingerprint=f"{y}{m}{i}{uuid.uuid4().hex}"))
                n += 1
        stmt.tx_count = n
        db.session.commit()
        print(f"{email} criada com {n} lançamentos.")


if __name__ == "__main__":
    main()
