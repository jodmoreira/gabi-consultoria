import io
import re
from datetime import timedelta

from sqlalchemy import select

from app.mail import outbox
from app.models import AuditLog, AuthSession, LoginCode, Statement, Transaction, User, db, utcnow
from conftest import login, make_user

CSV = ("Data;Descrição;Valor\n"
       "02/10/2026;SALARIO EMPRESA;5.000,00\n"
       "03/10/2026;IFOOD *PIZZA;-62,90\n"
       "04/10/2026;IFOOD *PIZZA;-62,90\n"
       "05/10/2026;SUPERMERCADO BOM;-300,00\n"
       "06/10/2026;APLICACAO CDB;-1.000,00\n").encode()


def upload(client, data=CSV, name="out.csv", url="/extratos", **form):
    return client.post(url, data={"arquivos": (io.BytesIO(data), name), "tipo": "conta", **form},
                       content_type="multipart/form-data", follow_redirects=True)


# ----------------------------------------------------------------- login

def test_unknown_email_gets_same_response_but_no_email(client):
    r = client.post("/entrar", data={"email": "estranho@example.com"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/entrar/codigo")
    assert outbox == []


def test_code_login_creates_persistent_session(app, client):
    make_user()
    r = login(client, "cliente@example.com")
    assert r.status_code == 302
    cookie = client.get_cookie("gc_sessao")
    assert cookie and cookie.http_only
    assert cookie.expires is not None  # cookie persistente, não de sessão do navegador
    sess = db.session.scalar(select(AuthSession))
    assert sess.token_hash != cookie.value  # só o hash vai para o banco
    # primeira entrada pede o aceite de privacidade
    assert client.get("/painel").headers["Location"].endswith("/boas-vindas")
    client.post("/boas-vindas", data={"aceite": "1", "nome": "Ana"})
    assert client.get("/painel").status_code == 200


def test_wrong_code_is_burned_after_max_attempts(app, client):
    make_user()
    client.post("/entrar", data={"email": "cliente@example.com"})
    for _ in range(5):
        client.post("/entrar/codigo", data={"codigo": "000000"})
    row = db.session.scalar(select(LoginCode))
    assert row.used_at is not None
    assert client.get_cookie("gc_sessao") is None


def test_code_rate_limit(app, client):
    make_user()
    for _ in range(5):
        client.post("/entrar", data={"email": "cliente@example.com"})
    r = client.post("/entrar", data={"email": "cliente@example.com"})
    assert r.status_code == 429


def test_expired_and_revoked_sessions_log_out(app, logged_client):
    sess = db.session.scalar(select(AuthSession))
    sess.expires_at = utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert logged_client.get("/painel").status_code == 302


def test_logout_revokes(app, logged_client):
    logged_client.post("/sair")
    assert db.session.scalar(select(AuthSession)).revoked_at is not None
    assert logged_client.get("/painel").status_code == 302


def test_open_redirect_blocked(app, client):
    make_user(consent_at=utcnow())
    client.get("/entrar?proximo=//evil.com")
    r = login(client, "cliente@example.com")
    assert r.headers["Location"] == "/painel"


def test_consultant_bootstrap_by_config(app, client):
    r = login(client, "gabriela@example.com")
    assert db.session.scalar(select(User).filter_by(email="gabriela@example.com")).is_consultant
    assert r.status_code == 302


# ----------------------------------------------------------------- extratos e painel

def test_upload_process_and_dashboard(app, logged_client):
    r = upload(logged_client)
    assert "5 lançamentos lidos" in r.get_data(as_text=True)
    stmt = db.session.scalar(select(Statement))
    assert stmt.status == "processado"
    # arquivo gravado criptografado
    from pathlib import Path
    stored = Path(app.config["LOCAL_STORAGE_DIR"], stmt.storage_key).read_bytes()
    assert b"SALARIO" not in stored

    cats = dict(db.session.execute(select(Transaction.description, Transaction.category)).all())
    assert cats["IFOOD *PIZZA"] == "Comer fora"
    assert cats["APLICACAO CDB"] == "Investimentos"

    html = logged_client.get("/painel").get_data(as_text=True)
    # 5.000 entrou; 425,80 saiu (investimento fica fora do gasto)
    assert "R$ 5.000,00" in html and "R$ 425,80" in html and "R$ 4.574,20" in html
    assert "<svg" in html


def test_overlapping_upload_skips_duplicates(app, logged_client):
    upload(logged_client)
    upload(logged_client, name="de-novo.csv")
    assert db.session.scalar(select(db.func.count(Transaction.id))) == 5
    second = db.session.scalars(select(Statement).order_by(Statement.created_at)).all()[-1]
    assert second.duplicates_skipped == 5


def test_rejects_disguised_file(app, logged_client):
    r = upload(logged_client, data=b"MZ\x00\x00binary", name="extrato.pdf")
    assert "formato não aceito" in r.get_data(as_text=True)
    assert db.session.scalar(select(Statement)) is None


def test_password_pdf_flow(app, logged_client):
    from test_parsers import _pdf

    data = _pdf(["01/10/2026 NETFLIX 39,90 D 100,00"], password="123")
    upload(logged_client, data=data, name="itau.pdf")
    stmt = db.session.scalar(select(Statement))
    assert stmt.status == "senha"
    logged_client.post(f"/extratos/{stmt.id}/reprocessar", data={"senha": "123", "tipo": "conta"})
    db.session.refresh(stmt)
    assert stmt.status == "processado" and stmt.tx_count == 1


def test_recategorize_applies_to_similar_and_future(app, logged_client):
    upload(logged_client)
    tx = db.session.scalar(select(Transaction).filter_by(description="SUPERMERCADO BOM"))
    logged_client.post(f"/lancamentos/{tx.id}/categoria",
                       data={"categoria": "Comer fora", "todas": "1", "voltar": "/lancamentos"})
    upload(logged_client, data=b"Data;Descricao;Valor\n10/11/2026;SUPERMERCADO BOM;-10,00\n", name="nov.csv")
    cats = set(db.session.scalars(select(Transaction.category).filter_by(description="SUPERMERCADO BOM")))
    assert cats == {"Comer fora"}


def test_other_client_cannot_see_statement(app, logged_client):
    upload(logged_client)
    stmt = db.session.scalar(select(Statement))
    tx = db.session.scalar(select(Transaction))
    other = app.test_client()
    make_user("outra@example.com", consent_at=utcnow())
    login(other, "outra@example.com")
    assert other.get(f"/extratos/{stmt.id}").status_code == 404
    assert other.get(f"/extratos/{stmt.id}/arquivo").status_code == 404
    assert other.post(f"/lancamentos/{tx.id}/categoria", data={"categoria": "Outros"}).status_code == 404
    assert other.get("/consultoria").status_code == 404


def test_consultant_sees_client_and_is_audited(app, logged_client):
    upload(logged_client)
    client_user = db.session.scalar(select(User).filter_by(email="cliente@example.com"))
    gabi = app.test_client()
    login(gabi, "gabriela@example.com")
    gabi.post("/boas-vindas", data={"aceite": "1"})
    assert "Ana Souza" in gabi.get("/consultoria").get_data(as_text=True)
    page = gabi.get(f"/consultoria/clientes/{client_user.id}").get_data(as_text=True)
    assert "R$ 5.000,00" in page
    assert db.session.scalar(select(AuditLog).filter_by(action="ver_painel")) is not None


def test_consultant_invite(app, client):
    login(client, "gabriela@example.com")
    client.post("/boas-vindas", data={"aceite": "1"})
    outbox.clear()
    client.post("/consultoria/clientes", data={"email": "Nova@Example.com", "nome": "Nova", "avisar": "1"})
    assert db.session.scalar(select(User).filter_by(email="nova@example.com"))
    assert outbox and "liberou" in outbox[0]["Subject"]


def test_export_and_delete_account(app, logged_client):
    upload(logged_client)
    csv_text = logged_client.get("/conta/exportar").get_data(as_text=True)
    assert "IFOOD *PIZZA" in csv_text
    logged_client.post("/conta/apagar", data={"confirmacao": "apagar"})
    assert db.session.scalar(select(User).filter_by(email="cliente@example.com")) is None
    assert db.session.scalar(select(db.func.count(Transaction.id))) == 0
    assert db.session.scalar(select(db.func.count(AuthSession.id))) == 0


def test_security_headers(client):
    r = client.get("/")
    csp = r.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_pages_render(app, logged_client):
    upload(logged_client)
    for url in ["/painel", "/painel?mes=2026-10", "/lancamentos", "/lancamentos?categoria=Mercado",
                "/extratos", "/conta", "/privacidade"]:
        r = logged_client.get(url)
        assert r.status_code == 200, url
        assert not re.search(r"\bstyle=", r.get_data(as_text=True)), f"estilo inline em {url}"
