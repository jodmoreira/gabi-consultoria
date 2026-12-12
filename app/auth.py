"""Login sem senha: código de uso único por e-mail ou provedor externo (Google, Facebook).

O sistema não guarda senha nenhuma. A sessão fica num cookie HttpOnly com um token
aleatório; no banco guardamos só o hash desse token, então um vazamento do banco
não permite entrar na conta de ninguém.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta
from functools import wraps
from urllib.parse import urlsplit

import requests
from authlib.integrations.flask_client import OAuth
from flask import (
    Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for,
)
from sqlalchemy import func, select

from .mail import send_login_code
from .models import AuthSession, Identity, LoginCode, User, db, utcnow

bp = Blueprint("auth", __name__)
oauth = OAuth()

PROVIDERS = {"google": "Google", "facebook": "Facebook"}


# --------------------------------------------------------------------------- utilidades

def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _code_hash(email: str, code: str) -> str:
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def client_ip() -> str | None:
    return request.remote_addr


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def safe_next(target: str | None) -> str | None:
    """Só aceita caminhos internos, para evitar redirecionamento aberto."""
    if not target:
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def available_providers() -> list[tuple[str, str]]:
    return [(key, label) for key, label in PROVIDERS.items() if oauth._registry.get(key)]


def may_sign_in(email: str) -> bool:
    cfg = current_app.config
    if cfg["ALLOW_OPEN_SIGNUP"] or email in cfg["CONSULTANT_EMAILS"]:
        return True
    return db.session.scalar(select(User.id).filter_by(email=email)) is not None


def get_or_create_user(email: str, name: str | None = None) -> User:
    user = db.session.scalar(select(User).filter_by(email=email))
    if not user:
        user = User(email=email, name=name)
        db.session.add(user)
    if name and not user.name:
        user.name = name
    if email in current_app.config["CONSULTANT_EMAILS"]:
        user.role = "consultora"
    return user


# --------------------------------------------------------------------------- sessão

def load_current_user():
    g.user = None
    g.auth_session = None
    token = request.cookies.get(current_app.config["AUTH_COOKIE_NAME"])
    if not token:
        return
    cfg = current_app.config
    sess = db.session.scalar(select(AuthSession).filter_by(token_hash=_sha256(token)))
    now = utcnow()
    hard_limit = sess.created_at + timedelta(days=cfg["SESSION_MAX_DAYS"]) if sess else now
    if not sess or sess.revoked_at or sess.expires_at < now or hard_limit < now:
        g.clear_auth_cookie = True
        return
    # Sessão deslizante: quem usa o app continua logado; quem some, sai sozinho.
    if now - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now
        sess.expires_at = min(now + timedelta(days=cfg["SESSION_DAYS"]), hard_limit)
        db.session.commit()
        g.refresh_auth_cookie = token
    g.user = sess.user
    g.auth_session = sess


def _set_auth_cookie(resp, token: str):
    cfg = current_app.config
    resp.set_cookie(
        cfg["AUTH_COOKIE_NAME"], token,
        max_age=cfg["SESSION_DAYS"] * 86400,
        secure=cfg["COOKIE_SECURE"], httponly=True, samesite="Lax", path="/",
    )


def auth_cookie_after_request(resp):
    if getattr(g, "new_auth_token", None):
        _set_auth_cookie(resp, g.new_auth_token)
    elif getattr(g, "refresh_auth_cookie", None):
        _set_auth_cookie(resp, g.refresh_auth_cookie)
    elif getattr(g, "clear_auth_cookie", False):
        resp.delete_cookie(current_app.config["AUTH_COOKIE_NAME"], path="/")
    return resp


def finish_login(user: User, method: str):
    """Cria a sessão persistente e redireciona para onde a pessoa queria ir."""
    next_url = safe_next(session.get("next"))
    session.clear()  # evita fixação de sessão
    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.session.add(AuthSession(
        user=user, token_hash=_sha256(token), method=method,
        expires_at=now + timedelta(days=current_app.config["SESSION_DAYS"]),
        user_agent=(request.user_agent.string or "")[:300], ip=client_ip(),
    ))
    user.last_login_at = now
    db.session.commit()
    g.new_auth_token = token
    if user.is_consultant and not next_url:
        return redirect(url_for("consultant.clients"))
    return redirect(next_url or url_for("main.dashboard"))


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.user is None:
            session["next"] = request.full_path.rstrip("?")
            return redirect(url_for("auth.login"))
        if g.user.consent_at is None and request.endpoint != "main.welcome":
            return redirect(url_for("main.welcome"))
        return view(*args, **kwargs)
    return wrapper


def consultant_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not g.user.is_consultant:
            abort(404)
        return view(*args, **kwargs)
    return wrapper


# --------------------------------------------------------------------------- OAuth

def init_oauth(app):
    oauth.init_app(app)
    if app.config.get("GOOGLE_CLIENT_ID"):
        oauth.register(
            "google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
            client_kwargs={"scope": "openid email profile"},
        )
    if app.config.get("FACEBOOK_CLIENT_ID"):
        oauth.register(
            "facebook",
            client_id=app.config["FACEBOOK_CLIENT_ID"],
            client_secret=app.config["FACEBOOK_CLIENT_SECRET"],
            api_base_url="https://graph.facebook.com/v19.0/",
            access_token_url="https://graph.facebook.com/v19.0/oauth/access_token",
            authorize_url="https://www.facebook.com/v19.0/dialog/oauth",
            client_kwargs={"scope": "email public_profile"},
        )
    app.after_request(auth_cookie_after_request)


@bp.get("/entrar/<provider>")
def oauth_start(provider):
    client = oauth.create_client(provider) if provider in PROVIDERS else None
    if client is None:
        abort(404)
    redirect_uri = current_app.config["BASE_URL"].rstrip("/") + url_for("auth.oauth_callback", provider=provider)
    return client.authorize_redirect(redirect_uri)


@bp.get("/entrar/<provider>/retorno")
def oauth_callback(provider):
    client = oauth.create_client(provider) if provider in PROVIDERS else None
    if client is None:
        abort(404)
    try:
        token = client.authorize_access_token()
        if provider == "google":
            info = token.get("userinfo") or {}
            if not info.get("email_verified"):
                raise ValueError("e-mail não verificado")
            subject, email, name = info["sub"], info.get("email"), info.get("name")
        else:
            info = client.get("me", params={"fields": "id,name,email"}).json()
            subject, email, name = info["id"], info.get("email"), info.get("name")
    except Exception:  # noqa: BLE001 - qualquer falha do provedor vira mensagem amigável
        current_app.logger.exception("Falha no login via %s", provider)
        flash(f"Não deu certo entrar com {PROVIDERS[provider]}. Tente de novo ou use o código por e-mail.")
        return redirect(url_for("auth.login"))

    identity = db.session.scalar(select(Identity).filter_by(provider=provider, subject=str(subject)))
    if identity:
        user = db.session.get(User, identity.user_id)
    else:
        email = normalize_email(email)
        if not email:
            flash(f"O {PROVIDERS[provider]} não compartilhou seu e-mail. Use o código por e-mail.")
            return redirect(url_for("auth.login"))
        if not may_sign_in(email):
            flash("Esse e-mail ainda não tem acesso. Peça para a Ana Gabriela liberar o seu cadastro.")
            return redirect(url_for("auth.login"))
        user = get_or_create_user(email, name)
        db.session.flush()
        db.session.add(Identity(user_id=user.id, provider=provider, subject=str(subject)))
    return finish_login(user, provider)


# --------------------------------------------------------------------------- código por e-mail

def _turnstile_ok() -> bool:
    secret = current_app.config.get("TURNSTILE_SECRET_KEY")
    if not secret:
        return True
    try:
        r = requests.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": secret, "response": request.form.get("cf-turnstile-response", ""),
                  "remoteip": client_ip()},
            timeout=5,
        )
        return bool(r.json().get("success"))
    except requests.RequestException:
        current_app.logger.exception("Turnstile indisponível")
        return False


@bp.route("/entrar", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.dashboard"))
    if request.args.get("proximo"):
        session["next"] = safe_next(request.args["proximo"])

    if request.method == "POST":
        email = normalize_email(request.form.get("email"))
        if "@" not in email or len(email) > 320:
            flash("Confira o e-mail digitado.")
            return render_template("auth/entrar.html", email=email, providers=available_providers()), 400
        if not _turnstile_ok():
            flash("Não conseguimos confirmar que você não é um robô. Tente de novo.")
            return render_template("auth/entrar.html", email=email, providers=available_providers()), 400

        cfg = current_app.config
        hour_ago = utcnow() - timedelta(hours=1)
        by_email = db.session.scalar(
            select(func.count(LoginCode.id)).where(LoginCode.email == email, LoginCode.created_at > hour_ago))
        by_ip = db.session.scalar(
            select(func.count(LoginCode.id)).where(LoginCode.ip == client_ip(), LoginCode.created_at > hour_ago))
        if by_email >= cfg["LOGIN_CODES_PER_HOUR"] or by_ip >= cfg["LOGIN_CODES_PER_HOUR"] * 4:
            flash("Muitos códigos pedidos em pouco tempo. Espere alguns minutos e tente de novo.")
            return render_template("auth/entrar.html", email=email, providers=available_providers()), 429

        code = f"{secrets.randbelow(1_000_000):06d}"
        db.session.add(LoginCode(
            email=email, code_hash=_code_hash(email, code), ip=client_ip(),
            expires_at=utcnow() + timedelta(minutes=cfg["LOGIN_CODE_MINUTES"]),
        ))
        db.session.commit()
        # A resposta é igual para e-mails cadastrados ou não: não revelamos quem é cliente.
        if may_sign_in(email):
            send_login_code(email, code)
        session["login_email"] = email
        return redirect(url_for("auth.verify"))

    return render_template("auth/entrar.html", email="", providers=available_providers())


@bp.route("/entrar/codigo", methods=["GET", "POST"])
def verify():
    email = session.get("login_email")
    if not email:
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        typed = "".join(ch for ch in request.form.get("codigo", "") if ch.isdigit())
        now = utcnow()
        cfg = current_app.config
        row = db.session.scalar(
            select(LoginCode)
            .where(LoginCode.email == email, LoginCode.used_at.is_(None), LoginCode.expires_at > now)
            .order_by(LoginCode.created_at.desc())
        )
        if row is None:
            flash("Esse código expirou. Peça um novo.")
            return redirect(url_for("auth.login"))
        row.attempts += 1
        ok = hmac.compare_digest(row.code_hash, _code_hash(email, typed)) and may_sign_in(email)
        if not ok:
            if row.attempts >= cfg["LOGIN_CODE_MAX_ATTEMPTS"]:
                row.used_at = now  # queima o código
                db.session.commit()
                flash("Código errado várias vezes. Por segurança, peça um novo.")
                return redirect(url_for("auth.login"))
            db.session.commit()
            flash("Código incorreto. Confira o e-mail mais recente.")
            return render_template("auth/codigo.html", email=email), 400
        row.used_at = now
        user = get_or_create_user(email)
        return finish_login(user, "email")

    return render_template("auth/codigo.html", email=email)


@bp.post("/sair")
def logout():
    if g.auth_session:
        g.auth_session.revoked_at = utcnow()
        db.session.commit()
    session.clear()
    g.clear_auth_cookie = True
    g.refresh_auth_cookie = None
    return redirect(url_for("main.home"))
