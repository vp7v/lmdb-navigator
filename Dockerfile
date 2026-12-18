FROM python:3.13-slim

WORKDIR /app

# Official wheels statically link bundled LMDB, so no apt packages or compiler.
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt

COPY app/ app/
COPY static/ static/

RUN groupadd --system app \
    && useradd --system --gid app --home /app --shell /usr/sbin/nologin app

ENV HOST=0.0.0.0 \
    PORT=8080 \
    LMDB_PATH=/data/lmdb \
    LMDB_MAX_DBS=128

EXPOSE 8080

USER app

CMD ["sh", "-c", "uvicorn app.main:app --host ${HOST} --port ${PORT}"]
