FROM python:3.13-slim AS builder

RUN apt-get update \
    && apt-get install -y --no-install-recommends liblmdb-dev gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends liblmdb0 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system app \
    && useradd --system --gid app --home /app --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /install /usr/local
COPY app/ app/
COPY static/ static/

ENV HOST=0.0.0.0 \
    PORT=8080 \
    LMDB_PATH=/data/lmdb \
    LMDB_MAX_DBS=128

EXPOSE 8080

USER app

CMD ["sh", "-c", "uvicorn app.main:app --host ${HOST} --port ${PORT}"]
