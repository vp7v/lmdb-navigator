from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import settings
from app.lmdb_reader import LmdbReader

reader: LmdbReader | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global reader
    if settings.lmdb_path:
        reader = LmdbReader(
            settings.lmdb_path,
            max_dbs=settings.lmdb_max_dbs,
            map_size_factor=settings.lmdb_map_size_factor,
        )
    yield
    if reader is not None:
        reader.close()
        reader = None


app = FastAPI(title="LMDB Navigator", lifespan=lifespan)


class DatabaseOut(BaseModel):
    name: str
    label: str
    entries: int


class KeyOut(BaseModel):
    key_b64: str
    key_display: str
    value_size: int


class KeysResponse(BaseModel):
    keys: list[KeyOut]
    has_more: bool


class ValueResponse(BaseModel):
    key_b64: str
    key_display: str
    size: int
    text: str | None
    json_value: Any | None
    hex: str


class StatusResponse(BaseModel):
    connected: bool
    path: str | None
    stats: dict[str, Any] | None
    error: str | None = None


def _require_reader() -> LmdbReader:
    if reader is None:
        raise HTTPException(
            status_code=503,
            detail="LMDB is not connected. LMDB_PATH is not configured.",
        )
    return reader


@app.get("/api/status", response_model=StatusResponse)
def get_status() -> StatusResponse:
    if reader is None:
        return StatusResponse(
            connected=False,
            path=settings.lmdb_path or None,
            stats=None,
            error="LMDB_PATH is not set",
        )
    try:
        return StatusResponse(
            connected=True,
            path=reader.path,
            stats=reader.stats(),
        )
    except Exception as exc:
        return StatusResponse(
            connected=False,
            path=settings.lmdb_path,
            stats=None,
            error=str(exc),
        )


@app.get("/api/databases", response_model=list[DatabaseOut])
def list_databases() -> list[DatabaseOut]:
    r = _require_reader()
    return [
        DatabaseOut(
            name=db.name,
            label="(default)" if not db.name else db.name,
            entries=db.entries,
        )
        for db in r.list_databases()
    ]


@app.get("/api/keys", response_model=KeysResponse)
def list_keys(
    db: str = Query("", description="Sub-database name; empty = default"),
    prefix: str = Query("", description="Key prefix filter"),
    after: str | None = Query(None, description="Pagination cursor: base64 of last key"),
    limit: int = Query(100, ge=1, le=500),
) -> KeysResponse:
    r = _require_reader()
    keys, has_more = r.list_keys(db, prefix=prefix, after_key_b64=after, limit=limit)
    return KeysResponse(
        keys=[KeyOut(**key.__dict__) for key in keys],
        has_more=has_more,
    )


@app.get("/api/search", response_model=list[KeyOut])
def search_keys(
    db: str = Query(""),
    q: str = Query(..., min_length=1),
    limit: int = Query(100, ge=1, le=500),
) -> list[KeyOut]:
    r = _require_reader()
    keys = r.search_keys(db, q, limit=limit)
    return [KeyOut(**key.__dict__) for key in keys]


@app.get("/api/value", response_model=ValueResponse)
def get_value(
    db: str = Query(""),
    key: str = Query(..., description="Base64-encoded key"),
) -> ValueResponse:
    r = _require_reader()
    value = r.get_value(db, key)
    if value is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return ValueResponse(
        key_b64=value.key_b64,
        key_display=value.key_display,
        size=value.size,
        text=value.text,
        json_value=value.json_value,
        hex=value.hex,
    )


static_dir = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(static_dir / "index.html")
