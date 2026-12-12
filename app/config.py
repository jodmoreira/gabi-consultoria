import os


def _bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "sim", "yes", "on"}


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "postgresql+psycopg://localhost/gabi")
    # Provedores costumam entregar "postgres://"; o SQLAlchemy precisa do driver explícito.
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # URL pública, usada em links de e-mail e callbacks OAuth.
    BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000")

    # Sessão de login: deslizante, renovada a cada uso, com teto absoluto.
    SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "30"))
    SESSION_MAX_DAYS = int(os.environ.get("SESSION_MAX_DAYS", "180"))
    SESSION_COOKIE_NAME = "gc_flask"
    AUTH_COOKIE_NAME = "gc_sessao"
    COOKIE_SECURE = _bool("COOKIE_SECURE", True)
    SESSION_COOKIE_SECURE = COOKIE_SECURE
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Código de uso único por e-mail.
    LOGIN_CODE_MINUTES = 10
    LOGIN_CODE_MAX_ATTEMPTS = 5
    LOGIN_CODES_PER_HOUR = 5

    # Quem pode entrar: por padrão só e-mails convidados pela consultora.
    ALLOW_OPEN_SIGNUP = _bool("ALLOW_OPEN_SIGNUP", False)
    CONSULTANT_EMAILS = [
        e.strip().lower()
        for e in os.environ.get("CONSULTANT_EMAILS", "").split(",")
        if e.strip()
    ]

    # Arquivos de extrato: criptografados antes de sair do processo.
    FILE_ENCRYPTION_KEYS = [
        k.strip() for k in os.environ.get("FILE_ENCRYPTION_KEYS", "").split(",") if k.strip()
    ]
    STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local")  # local | s3
    LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "instance/arquivos")
    S3_BUCKET = os.environ.get("S3_BUCKET")
    S3_REGION = os.environ.get("S3_REGION", "sa-east-1")
    S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL")  # vazio = AWS
    S3_ACCESS_KEY_ID = os.environ.get("S3_ACCESS_KEY_ID")
    S3_SECRET_ACCESS_KEY = os.environ.get("S3_SECRET_ACCESS_KEY")
    # Cópias do banco guardadas no bucket (comando `flask backup-banco`).
    BACKUP_KEEP_DAYS = int(os.environ.get("BACKUP_KEEP_DAYS", "30"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "15")) * 1024 * 1024

    # E-mail.
    MAIL_BACKEND = os.environ.get("MAIL_BACKEND", "console")  # console | smtp
    MAIL_FROM = os.environ.get("MAIL_FROM", "Ana Gabriela Consultoria Financeira <nao-responda@example.com>")
    SMTP_HOST = os.environ.get("SMTP_HOST")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USER = os.environ.get("SMTP_USER")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")

    # Lembretes: padrão inicial (a consultora pode mudar pela tela) e segredo do agendador.
    REMINDER_DEFAULT_DAYS = int(os.environ.get("REMINDER_DEFAULT_DAYS", "30"))
    CRON_SECRET = os.environ.get("CRON_SECRET")

    # Login social (cada provedor só aparece se estiver configurado).
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
    FACEBOOK_CLIENT_ID = os.environ.get("FACEBOOK_CLIENT_ID")
    FACEBOOK_CLIENT_SECRET = os.environ.get("FACEBOOK_CLIENT_SECRET")

    # Cloudflare Turnstile (opcional) no formulário de e-mail.
    TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY")
    TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY")

    # Atrás do proxy da Cloudflare / plataforma de hospedagem.
    TRUST_PROXY_HOPS = int(os.environ.get("TRUST_PROXY_HOPS", "1"))

    # Aviso de privacidade (LGPD): controladora e contato do encarregado.
    PRIVACY_CONTROLLER_NAME = os.environ.get(
        "PRIVACY_CONTROLLER_NAME", "Ana Gabriela Consultoria Financeira"
    )
    PRIVACY_CONTROLLER_DOCUMENT = os.environ.get("PRIVACY_CONTROLLER_DOCUMENT", "").strip()
    PRIVACY_DPO_EMAIL = os.environ.get("PRIVACY_DPO_EMAIL", "").strip()


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "teste"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
    COOKIE_SECURE = False
    SESSION_COOKIE_SECURE = False
    MAIL_BACKEND = "memory"
    CONSULTANT_EMAILS = ["gabriela@example.com"]
    BASE_URL = "http://localhost"
    CRON_SECRET = "segredo-do-agendador"
