import re

import pytest
from cryptography.fernet import Fernet

from app import create_app
from app.config import TestConfig
from app.mail import outbox
from app.models import User, db


@pytest.fixture
def app(tmp_path):
    class Cfg(TestConfig):
        LOCAL_STORAGE_DIR = str(tmp_path / "arquivos")
        FILE_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]

    app = create_app(Cfg)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()
    outbox.clear()


@pytest.fixture
def client(app):
    return app.test_client()


def make_user(email="cliente@example.com", **kw):
    user = User(email=email, **kw)
    db.session.add(user)
    db.session.commit()
    return user


def login(client, email):
    outbox.clear()
    client.post("/entrar", data={"email": email})
    body = outbox[-1].get_body(preferencelist=("plain",)).get_content()
    code = re.search(r"\b(\d{6})\b", body).group(1)
    return client.post("/entrar/codigo", data={"codigo": code})


@pytest.fixture
def logged_client(app, client):
    from app.models import utcnow

    make_user(consent_at=utcnow(), name="Ana Souza")
    login(client, "cliente@example.com")
    return client
