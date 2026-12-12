import io
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import backup, storage
from app.models import Statement, db
from test_app import upload


class FakeS3:
    """Imitação mínima do cliente S3 do boto3, em memória."""

    def __init__(self):
        self.objects = {}  # (bucket, key) -> (bytes, LastModified)
        self.now = datetime.now(timezone.utc)

    def put_object(self, Bucket, Key, Body):
        self.objects[(Bucket, Key)] = (Body, self.now)

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)][0])}

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)

    def list_objects_v2(self, Bucket, Prefix, **_):
        return {"Contents": [{"Key": k, "Size": len(v[0]), "LastModified": v[1]}
                             for (b, k), v in self.objects.items() if b == Bucket and k.startswith(Prefix)]}


@pytest.fixture
def s3(app, monkeypatch):
    fake = FakeS3()
    app.config.update(STORAGE_BACKEND="s3", S3_BUCKET="extratos-sp")
    monkeypatch.setattr(storage, "s3_client", lambda: fake)
    monkeypatch.setattr(backup, "s3_client", lambda: fake)
    return fake


def test_statement_goes_encrypted_to_bucket(app, s3, logged_client):
    upload(logged_client)
    [(bucket, key)] = s3.objects
    stmt = db.session.scalars(select(Statement)).one()
    assert bucket == "extratos-sp" and key == f"extratos/{stmt.user_id}/{stmt.id}" == stmt.storage_key
    assert b"SALARIO" not in s3.objects[(bucket, key)][0]  # cifrado
    stmt_id = stmt.id
    assert logged_client.get(f"/extratos/{stmt_id}/arquivo").status_code == 200
    logged_client.post(f"/extratos/{stmt_id}/apagar")
    assert s3.objects == {}


def test_backup_encrypts_uploads_and_prunes(app, s3, monkeypatch, tmp_path):
    app.config["SQLALCHEMY_DATABASE_URI"] = "postgresql+psycopg://gabi:s3nh4@db:5432/gabi"
    calls = []

    def fake_run(cmd, env, check, capture_output):
        calls.append((cmd, env))
        return subprocess.CompletedProcess(cmd, 0, stdout=b"PGDMP conteudo do banco", stderr=b"")

    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    s3.now = datetime.now(timezone.utc) - timedelta(days=40)
    s3.put_object(Bucket="extratos-sp", Key="backups/antigo.dump.enc", Body=b"x")
    s3.now = datetime.now(timezone.utc)

    key, _size, removed = backup.backup_database()
    cmd, env = calls[0]
    assert "s3nh4" not in " ".join(cmd) and env["PGPASSWORD"] == "s3nh4"  # senha fora do ps
    assert removed == 1 and [k for _, k in s3.objects] == [key]
    assert b"PGDMP" not in s3.objects[("extratos-sp", key)][0]

    dest = tmp_path / "copia.dump"
    backup.download_backup(key.removeprefix("backups/"), dest)
    assert dest.read_bytes() == b"PGDMP conteudo do banco"


def test_backup_refuses_sqlite(app, s3):
    result = app.test_cli_runner().invoke(args=["backup-banco"])
    assert result.exit_code != 0 and "PostgreSQL" in result.output
