# Imagem do app. Debian 13 (trixie): o postgresql-client é da versão 17, a mesma do
# banco no docker-compose, o que o pg_dump do backup exige.
FROM python:3.13-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY wsgi.py .
COPY app ./app
COPY migrations ./migrations

RUN useradd --system --uid 10001 --home-dir /app app \
    && mkdir -p /app/instance && chown app /app/instance
USER app

EXPOSE 8000
# 2 processos cabem bem num servidor de 1 GB. Sem log de acesso: ele guardaria IPs e
# links de e-mail. --max-requests recicla o processo e evita que a memória vá crescendo.
# --no-control-socket: o socket de controle do gunicorn não é usado e /app é só leitura.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "60", \
     "--max-requests", "500", "--max-requests-jitter", "50", "--no-control-socket", "wsgi:app"]
