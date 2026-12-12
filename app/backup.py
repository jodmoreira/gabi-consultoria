"""Cópia diária do banco para o bucket (mesma região, São Paulo).

A cópia é gerada com pg_dump, criptografada com a mesma chave dos extratos
(FILE_ENCRYPTION_KEYS) e enviada para `backups/` no bucket. Cópias com mais de
BACKUP_KEEP_DAYS dias são apagadas, para que dados excluídos a pedido do cliente (LGPD)
não fiquem guardados indefinidamente.

Restaurar: `flask baixar-backup NOME arquivo.dump` e depois pg_restore (ver README).
"""

import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import click
from flask import current_app
from sqlalchemy.engine import make_url

from .storage import BACKUPS_PREFIX, cipher, s3_client


def _pg_args() -> tuple[list[str], dict]:
    """Argumentos de conexão para pg_dump/pg_restore. A senha vai por variável de
    ambiente, não pela linha de comando, para não aparecer na lista de processos."""
    url = make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])
    if not url.drivername.startswith("postgresql"):
        raise click.ClickException("O backup só funciona com PostgreSQL.")
    args = ["--dbname", url.database or ""]
    if url.host:
        args += ["--host", url.host]
    if url.port:
        args += ["--port", str(url.port)]
    if url.username:
        args += ["--username", url.username]
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = url.password
    return args, env


def _bucket() -> str:
    if current_app.config["STORAGE_BACKEND"] != "s3":
        raise click.ClickException("Configure STORAGE_BACKEND=s3 para guardar as cópias no bucket.")
    return current_app.config["S3_BUCKET"]


def list_backups() -> list[dict]:
    client, items, token = s3_client(), [], None
    while True:
        kw = {"Bucket": _bucket(), "Prefix": BACKUPS_PREFIX}
        if token:
            kw["ContinuationToken"] = token
        page = client.list_objects_v2(**kw)
        items += page.get("Contents", [])
        if not page.get("IsTruncated"):
            break
        token = page["NextContinuationToken"]
    return sorted(items, key=lambda o: o["LastModified"])


def backup_database(now: datetime | None = None) -> tuple[str, int, int]:
    """Gera e envia a cópia. Devolve (nome, tamanho cifrado, cópias antigas apagadas)."""
    now = now or datetime.now(timezone.utc)
    args, env = _pg_args()
    dump = subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--no-privileges", *args],
                          env=env, check=True, capture_output=True).stdout
    blob = cipher().encrypt(dump)
    key = f"{BACKUPS_PREFIX}{now:%Y-%m-%dT%H%M%SZ}.dump.enc"
    client = s3_client()
    client.put_object(Bucket=_bucket(), Key=key, Body=blob)

    limit = now - timedelta(days=current_app.config["BACKUP_KEEP_DAYS"])
    removed = 0
    for obj in list_backups():
        if obj["Key"] != key and obj["LastModified"] < limit:
            client.delete_object(Bucket=_bucket(), Key=obj["Key"])
            removed += 1
    return key, len(blob), removed


def download_backup(name: str, dest: Path) -> int:
    key = name if name.startswith(BACKUPS_PREFIX) else BACKUPS_PREFIX + name
    blob = s3_client().get_object(Bucket=_bucket(), Key=key)["Body"].read()
    data = cipher().decrypt(blob)
    dest.write_bytes(data)
    os.chmod(dest, 0o600)
    return len(data)


def init_app(app):
    @app.cli.command("backup-banco")
    def backup_command():
        """Copia o banco (pg_dump), cifra e envia para o bucket. Rodar 1x por dia."""
        try:
            key, size, removed = backup_database()
        except subprocess.CalledProcessError as exc:
            raise click.ClickException("pg_dump falhou: " + exc.stderr.decode(errors="replace")[:500]) from exc
        click.echo(f"Cópia enviada: {key} ({size // 1024} KB). Cópias antigas apagadas: {removed}.")

    @app.cli.command("listar-backups")
    def list_command():
        """Lista as cópias do banco guardadas no bucket."""
        for obj in list_backups():
            click.echo(f"{obj['Key'].removeprefix(BACKUPS_PREFIX)}  {obj['Size'] // 1024} KB")

    @app.cli.command("baixar-backup")
    @click.argument("nome")
    @click.argument("destino", type=click.Path(dir_okay=False, path_type=Path))
    def download_command(nome, destino):
        """Baixa e decifra uma cópia (use o nome mostrado em listar-backups)."""
        size = download_backup(nome, destino)
        click.echo(f"{destino} gravado ({size // 1024} KB). Restaure com pg_restore (ver README).")
