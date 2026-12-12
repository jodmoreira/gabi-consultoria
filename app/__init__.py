import logging
import os
from datetime import date
from decimal import Decimal

import click
from flask import Flask, g, render_template, request
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import Config
from .models import User, db

csrf = CSRFProtect()
migrate = Migrate()

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MESES_LONGOS = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def brl(value, sign: bool = False, cents: bool = True) -> str:
    """Formata no padrão brasileiro: R$ 1.234,56."""
    if value is None:
        return "–"
    value = Decimal(value)
    neg = value < 0
    q = abs(value).quantize(Decimal("0.01") if cents else Decimal("1"))
    inteiro, _, frac = f"{q:,.2f}".partition(".") if cents else (f"{q:,.0f}", "", "")
    inteiro = inteiro.replace(",", ".")
    txt = f"R$ {inteiro}" + (f",{frac}" if cents else "")
    if neg:
        return f"−{txt}"
    if sign and value > 0:
        return f"+{txt}"
    return txt


def create_app(config_object=None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object or Config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("Defina SECRET_KEY no ambiente (veja .env.example).")

    if app.config.get("TRUST_PROXY_HOPS"):
        hops = app.config["TRUST_PROXY_HOPS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    logging.basicConfig(level=logging.INFO)
    os.makedirs(app.instance_path, exist_ok=True)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)

    from .auth import bp as auth_bp, init_oauth, load_current_user
    from .consultant import bp as consultant_bp
    from .main import bp as main_bp
    from .statements import bp as statements_bp

    init_oauth(app)
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(statements_bp)
    app.register_blueprint(consultant_bp)

    from .reminders import init_app as init_reminders

    init_reminders(app)

    from .backup import init_app as init_backup

    init_backup(app)

    app.before_request(load_current_user)

    @app.after_request
    def security_headers(resp):
        turnstile = "https://challenges.cloudflare.com" if app.config.get("TURNSTILE_SITE_KEY") else ""
        frame_src = turnstile or "'none'"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"script-src 'self' {turnstile}; "
            f"frame-src {frame_src}; "
            "style-src 'self'; img-src 'self' data:; font-src 'self'; "
            f"connect-src 'self' {turnstile}; "
            "form-action 'self' https://accounts.google.com https://www.facebook.com; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if app.config.get("COOKIE_SECURE"):
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        # Páginas com dados pessoais nunca devem ficar em cache (nem na Cloudflare).
        if getattr(g, "user", None) is not None and not request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "private, no-store"
        return resp

    @app.context_processor
    def inject():
        return {"current_user": getattr(g, "user", None)}

    app.jinja_env.filters["brl"] = brl

    @app.template_filter("data")
    def fmt_date(value: date | None, longo: bool = False) -> str:
        if not value:
            return "–"
        if longo:
            return f"{value.day} de {MESES_LONGOS[value.month - 1]} de {value.year}"
        return value.strftime("%d/%m/%Y")

    @app.template_filter("device")
    def fmt_device(ua: str | None) -> str:
        ua = ua or ""
        os_name = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                                       ("Mac OS", "Mac"), ("Windows", "Windows"), ("Linux", "Linux"))
                        if k in ua), "Aparelho")
        browser = next((n for k, n in (("Edg/", "Edge"), ("Firefox", "Firefox"), ("SamsungBrowser", "Samsung"),
                                       ("Chrome", "Chrome"), ("Safari", "Safari")) if k in ua), "navegador")
        return f"{os_name} · {browser}"

    @app.template_filter("mes")
    def fmt_month(value: str, curto: bool = False) -> str:
        ano, mes = value.split("-")
        nomes = MESES if curto else MESES_LONGOS
        return f"{nomes[int(mes) - 1]} {ano if not curto else ano[2:]}"

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("erro.html", titulo="Página não encontrada",
                               texto="O endereço pode ter mudado ou o item foi apagado."), 404

    @app.errorhandler(413)
    def too_large(_e):
        mb = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        return render_template("erro.html", titulo="Arquivo grande demais",
                               texto=f"O limite é {mb} MB por envio. Tente mandar um período menor."), 413

    @app.errorhandler(500)
    def server_error(_e):
        return render_template("erro.html", titulo="Algo deu errado do nosso lado",
                               texto="Tente de novo em alguns minutos."), 500

    @app.cli.command("init-db")
    def init_db():
        """Cria as tabelas que ainda não existem."""
        db.create_all()
        click.echo("Tabelas criadas.")

    @app.cli.command("convidar")
    @click.argument("email")
    @click.option("--nome", default=None)
    @click.option("--consultora", is_flag=True, help="Cria com acesso de consultora.")
    def invite(email, nome, consultora):
        """Cadastra um e-mail para que ele consiga entrar."""
        email = email.strip().lower()
        user = db.session.scalar(db.select(User).filter_by(email=email))
        if not user:
            user = User(email=email, name=nome)
            db.session.add(user)
        if consultora:
            user.role = "consultora"
        db.session.commit()
        click.echo(f"{email} liberado ({user.role}).")

    return app
