import re
from datetime import timedelta

from sqlalchemy import select

from app.mail import outbox
from app.models import Reminder, Statement, User, db, utcnow
from app.reminders import run_reminders
from conftest import login, make_user
from test_app import upload

DAY = timedelta(days=1)


def make_client(email="cliente@example.com", created_days_ago=0, **kw):
    return make_user(email, created_at=utcnow() - created_days_ago * DAY, consent_at=utcnow(), **kw)


def test_reminds_after_default_days_and_repeats_every_interval(app):
    make_client(created_days_ago=31)
    now = utcnow()
    assert run_reminders(now) == {"enviados": 1, "falhas": 0}
    msg = outbox[-1]
    assert msg["To"] == "cliente@example.com"
    assert "primeiro extrato" in msg["Subject"]
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"

    # rodar de novo no mesmo dia não manda em dobro
    assert run_reminders(now)["enviados"] == 0
    assert run_reminders(now + 29 * DAY)["enviados"] == 0
    assert run_reminders(now + 30 * DAY)["enviados"] == 1
    assert db.session.scalar(select(db.func.count(Reminder.id))) == 2


def test_recent_upload_resets_the_clock(app):
    user = make_client(created_days_ago=90)
    db.session.add(Statement(user_id=user.id, original_filename="x.csv", file_type="csv", size_bytes=1,
                             sha256="-", storage_key="-", created_at=utcnow() - 10 * DAY))
    db.session.commit()
    assert run_reminders()["enviados"] == 0
    assert run_reminders(utcnow() + 20 * DAY)["enviados"] == 1
    assert "10 dias" not in outbox[-1].get_body(("plain",)).get_content()  # já são 30


def test_per_client_override_opt_out_and_consultant_skipped(app):
    make_client("semanal@example.com", created_days_ago=8, reminder_days=7)
    make_client("desligado@example.com", created_days_ago=400, reminder_days=0)
    make_client("saiu@example.com", created_days_ago=400, reminders_opt_out=True)
    make_user("gabriela@example.com", role="consultora", created_at=utcnow() - 400 * DAY)
    assert run_reminders()["enviados"] == 1
    assert [m["To"] for m in outbox] == ["semanal@example.com"]


def test_failed_send_is_logged_and_retried(app, monkeypatch):
    make_client(created_days_ago=31)

    def boom(_msg):
        raise OSError("SMTP fora do ar")

    monkeypatch.setattr("app.reminders._deliver", boom)
    assert run_reminders() == {"enviados": 0, "falhas": 1}
    assert db.session.scalar(select(Reminder)).error == "SMTP fora do ar"
    assert db.session.scalar(select(User)).last_reminder_at is None
    monkeypatch.undo()
    assert run_reminders()["enviados"] == 1


def test_cron_endpoint_requires_secret(app, client):
    make_client(created_days_ago=31)
    assert client.post("/tarefas/lembretes").status_code == 403
    assert client.post("/tarefas/lembretes", headers={"Authorization": "Bearer errado"}).status_code == 403
    r = client.post("/tarefas/lembretes", headers={"Authorization": "Bearer segredo-do-agendador"})
    assert r.json == {"enviados": 1, "falhas": 0}


def test_unsubscribe_link_needs_post(app, client):
    make_client(created_days_ago=31)
    run_reminders()
    link = re.search(r"(http\S+/lembretes/parar/\S+)", outbox[-1].get_body(("plain",)).get_content()).group(1)
    path = link.replace(app.config["BASE_URL"], "")
    assert client.get(path).status_code == 200
    assert db.session.scalar(select(User)).reminders_opt_out is False  # GET não desliga
    client.post(path)
    assert db.session.scalar(select(User)).reminders_opt_out is True
    assert client.get("/lembretes/parar/token-falso").status_code == 404


def test_client_toggle_in_account(app, logged_client):
    assert "Parar lembretes" in logged_client.get("/conta").get_data(as_text=True)
    logged_client.post("/conta/lembretes")
    assert db.session.scalar(select(User)).reminders_opt_out is True
    logged_client.post("/conta/lembretes", data={"receber": "1"})
    assert db.session.scalar(select(User)).reminders_opt_out is False


def test_dashboard_nudge_when_late(app, logged_client):
    upload(logged_client)
    assert "Seu último extrato" not in logged_client.get("/painel").get_data(as_text=True)
    stmt = db.session.scalar(select(Statement))
    stmt.created_at = utcnow() - 40 * DAY
    db.session.commit()
    assert "há 40 dias" in logged_client.get("/painel").get_data(as_text=True)


def test_consultant_sets_default_and_per_client(app, client):
    target = make_client(created_days_ago=20)
    login(client, "gabriela@example.com")
    client.post("/boas-vindas", data={"aceite": "1"})
    client.post("/consultoria/lembretes", data={"dias": "15"})
    assert run_reminders()["enviados"] == 1  # 20 dias > novo padrão de 15
    client.post(f"/consultoria/clientes/{target.id}/lembretes", data={"dias": "0"})
    assert db.session.get(User, target.id).reminder_days == 0
    page = client.get(f"/consultoria/clientes/{target.id}").get_data(as_text=True)
    assert "Lembretes desligados para essa pessoa" in page
    client.post(f"/consultoria/clientes/{target.id}/lembretes", data={"dias": "padrao"})
    assert db.session.get(User, target.id).reminder_days is None
    assert client.post("/consultoria/lembretes", data={"dias": "-3"}).status_code == 302


def test_cli_command_sends_outside_request(app):
    make_client(created_days_ago=31)
    result = app.test_cli_runner().invoke(args=["enviar-lembretes"])
    assert "1 lembretes enviados, 0 falhas" in result.output
    assert outbox and "/lembretes/parar/" in outbox[-1]["List-Unsubscribe"]
