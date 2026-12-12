import smtplib
from email.message import EmailMessage
from email.utils import make_msgid

from flask import current_app, render_template

# Usado nos testes para inspecionar o que seria enviado.
outbox: list[EmailMessage] = []


def send_login_code(email: str, code: str) -> None:
    minutes = current_app.config["LOGIN_CODE_MINUTES"]
    msg = EmailMessage()
    msg["Subject"] = f"{code} é o seu código de acesso"
    msg["From"] = current_app.config["MAIL_FROM"]
    msg["To"] = email
    msg["Message-ID"] = make_msgid(domain="gabriela.consultoria")
    msg.set_content(render_template("email/codigo.txt", code=code, minutes=minutes))
    msg.add_alternative(render_template("email/codigo.html", code=code, minutes=minutes), subtype="html")
    _deliver(msg)


def _deliver(msg: EmailMessage) -> None:
    backend = current_app.config["MAIL_BACKEND"]
    if backend == "memory":
        outbox.append(msg)
        return
    if backend == "console":
        # Só para desenvolvimento local: nunca usar em produção.
        body = msg.get_body(preferencelist=("plain",)).get_content()
        current_app.logger.warning("E-mail (modo console) para %s\n%s\n%s", msg["To"], msg["Subject"], body)
        return
    cfg = current_app.config
    with smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=15) as smtp:
        smtp.starttls()
        if cfg.get("SMTP_USER"):
            smtp.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
        smtp.send_message(msg)


def send_invite(email: str, name: str | None) -> None:
    base = current_app.config["BASE_URL"].rstrip("/")
    msg = EmailMessage()
    msg["Subject"] = "A Ana Gabriela liberou o seu acesso"
    msg["From"] = current_app.config["MAIL_FROM"]
    msg["To"] = email
    msg["Message-ID"] = make_msgid(domain="gabriela.consultoria")
    msg.set_content(render_template("email/convite.txt", name=name, link=f"{base}/entrar"))
    _deliver(msg)
