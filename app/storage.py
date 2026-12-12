"""Armazenamento dos arquivos originais de extrato.

Todo arquivo é criptografado (Fernet: AES-128-CBC + HMAC-SHA256) antes de ser gravado,
seja no disco local (desenvolvimento) ou num bucket S3 (produção: bucket do Lightsail na
região de São Paulo). A chave fica só na variável de ambiente FILE_ENCRYPTION_KEYS; a
primeira da lista cifra, todas decifram, o que permite trocar a chave sem perder
arquivos antigos.
"""

import os
from pathlib import Path

from cryptography.fernet import Fernet, MultiFernet
from flask import current_app

# Prefixos dentro do bucket: os extratos e as cópias do banco ficam separados.
# As chaves dos extratos já começam com FILES_PREFIX (ver processing.store_upload).
FILES_PREFIX = "extratos/"
BACKUPS_PREFIX = "backups/"


def cipher() -> MultiFernet:
    keys = current_app.config["FILE_ENCRYPTION_KEYS"]
    if not keys:
        raise RuntimeError("Defina FILE_ENCRYPTION_KEYS (gere com: python -m app.keys).")
    return MultiFernet([Fernet(k) for k in keys])


def s3_client():
    """Cliente S3. Sem S3_ENDPOINT_URL usa a AWS (região S3_REGION); com ele, qualquer
    serviço compatível (R2, MinIO…)."""
    import boto3

    cfg = current_app.config
    return boto3.client(
        "s3",
        region_name=cfg["S3_REGION"],
        endpoint_url=cfg["S3_ENDPOINT_URL"] or None,
        aws_access_key_id=cfg["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=cfg["S3_SECRET_ACCESS_KEY"],
    )


def _use_s3() -> bool:
    return current_app.config["STORAGE_BACKEND"] == "s3"


def _local_path(key: str) -> Path:
    base = Path(current_app.config["LOCAL_STORAGE_DIR"])
    if not base.is_absolute():
        base = Path(current_app.root_path).parent / base
    path = (base / key).resolve()
    if base.resolve() not in path.parents:
        raise ValueError("chave inválida")
    return path


def save(key: str, data: bytes) -> None:
    blob = cipher().encrypt(data)
    if _use_s3():
        s3_client().put_object(Bucket=current_app.config["S3_BUCKET"], Key=key, Body=blob)
        return
    path = _local_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    os.chmod(path, 0o600)


def load(key: str) -> bytes:
    if _use_s3():
        obj = s3_client().get_object(Bucket=current_app.config["S3_BUCKET"], Key=key)
        blob = obj["Body"].read()
    else:
        blob = _local_path(key).read_bytes()
    return cipher().decrypt(blob)


def delete(key: str) -> None:
    if _use_s3():
        s3_client().delete_object(Bucket=current_app.config["S3_BUCKET"], Key=key)
        return
    path = _local_path(key)
    if path.exists():
        path.unlink()
