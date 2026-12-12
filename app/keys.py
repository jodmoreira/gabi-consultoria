"""Gera valores para SECRET_KEY e FILE_ENCRYPTION_KEYS.

Uso: python -m app.keys
"""

import secrets

from cryptography.fernet import Fernet

if __name__ == "__main__":
    print(f"SECRET_KEY={secrets.token_urlsafe(48)}")
    print(f"FILE_ENCRYPTION_KEYS={Fernet.generate_key().decode()}")
