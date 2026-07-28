from __future__ import annotations

import base64
import json
import os
import threading
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, TypeVar

import lmdb

T = TypeVar("T")

PAGE_SIZE = 4096


def _map_size_with_headroom(path: str, factor: float) -> int:
    file_size = os.path.getsize(os.path.join(path, "data.mdb"))
    target = int(file_size * factor)
    return ((target + PAGE_SIZE - 1) // PAGE_SIZE) * PAGE_SIZE


@dataclass(frozen=True)
class DatabaseInfo:
    name: str
    entries: int


@dataclass(frozen=True)
class KeyEntry:
    key_b64: str
    key_display: str
    value_size: int


@dataclass(frozen=True)
class ValueView:
    key_b64: str
    key_display: str
    size: int
    text: str | None
    json_value: Any | None
    hex: str


def _retry_on_resize(method: Callable[..., T]) -> Callable[..., T]:
    @wraps(method)
    def wrapper(self: LmdbReader, *args: Any, **kwargs: Any) -> T:
        while True:
            try:
                return method(self, *args, **kwargs)
            except lmdb.MapResizedError:
                self._reopen()

    return wrapper


class LmdbReader:
    """Read-only LMDB access. Uses lock=False for live production databases."""

    def __init__(self, path: str, max_dbs: int = 128, map_size_factor: float = 2.0) -> None:
        self.path = path
        self._max_dbs = max_dbs
        self._map_size_factor = map_size_factor
        self._lock = threading.Lock()
        self._env: lmdb.Environment
        self._named_dbs: dict[str, Any]
        self._open()

    def close(self) -> None:
        with self._lock:
            self._env.close()

    @_retry_on_resize
    def stats(self) -> dict[str, Any]:
        with self._env.begin() as txn:
            info = self._env.info()
            stat = txn.stat()
            return {
                "path": self.path,
                "map_size": info["map_size"],
                "last_pgno": info["last_pgno"],
                "last_txnid": info["last_txnid"],
                "entries": stat["entries"],
                "psize": stat["psize"],
                "depth": stat["depth"],
                "branch_pages": stat["branch_pages"],
                "leaf_pages": stat["leaf_pages"],
                "overflow_pages": stat["overflow_pages"],
            }

    @_retry_on_resize
    def list_databases(self) -> list[DatabaseInfo]:
        default_count = self._count_entries(None) - len(self._named_dbs)
        databases = [DatabaseInfo(name="", entries=max(default_count, 0))]

        for name, db in self._named_dbs.items():
            databases.append(DatabaseInfo(name=name, entries=self._count_entries(db)))

        return databases

    @_retry_on_resize
    def list_keys(
        self,
        db_name: str,
        *,
        prefix: str = "",
        after_key_b64: str | None = None,
        limit: int = 100,
    ) -> tuple[list[KeyEntry], bool]:
        db = self._open_db(db_name)
        prefix_bytes = prefix.encode("utf-8") if prefix else b""
        after_key = base64.b64decode(after_key_b64) if after_key_b64 else None
        limit = max(1, min(limit, 500))

        keys: list[KeyEntry] = []
        has_more = False

        with self._env.begin() as txn:
            cursor = txn.cursor(db=db)
            if after_key is not None:
                if not cursor.set_range(after_key):
                    return [], False
                if cursor.key() == after_key:
                    if not cursor.next():
                        return [], False
            elif prefix_bytes:
                if not cursor.set_range(prefix_bytes):
                    return [], False
            else:
                if not cursor.first():
                    return [], False

            while True:
                key = cursor.key()
                if prefix_bytes and not key.startswith(prefix_bytes):
                    break
                if db is None and self._is_named_db_registry_key(key):
                    if not cursor.next():
                        break
                    continue

                value = cursor.value()
                keys.append(
                    KeyEntry(
                        key_b64=base64.b64encode(key).decode("ascii"),
                        key_display=_format_key(key),
                        value_size=len(value) if value else 0,
                    )
                )

                if len(keys) >= limit:
                    has_more = cursor.next()
                    break
                if not cursor.next():
                    break

        return keys, has_more

    @_retry_on_resize
    def search_keys(
        self,
        db_name: str,
        query: str,
        *,
        limit: int = 100,
    ) -> list[KeyEntry]:
        if not query:
            return self.list_keys(db_name, limit=limit)[0]

        prefix_matches, _ = self.list_keys(db_name, prefix=query, limit=limit)
        if len(prefix_matches) >= limit or len(query) >= 4:
            return prefix_matches

        query_lower = query.lower()
        results: list[KeyEntry] = []
        seen: set[str] = set()

        for entry in prefix_matches:
            results.append(entry)
            seen.add(entry.key_b64)

        with self._env.begin() as txn:
            cursor = txn.cursor(db=self._open_db(db_name))
            if not cursor.first():
                return results

            while True:
                key = cursor.key()
                if self._is_named_db_registry_key(key):
                    if not cursor.next():
                        break
                    continue

                key_b64 = base64.b64encode(key).decode("ascii")
                if key_b64 not in seen:
                    display = _format_key(key)
                    if query_lower in display.lower():
                        value = cursor.value()
                        results.append(
                            KeyEntry(
                                key_b64=key_b64,
                                key_display=display,
                                value_size=len(value) if value else 0,
                            )
                        )
                        seen.add(key_b64)
                        if len(results) >= limit:
                            break

                if not cursor.next():
                    break

        return results

    @_retry_on_resize
    def get_value(self, db_name: str, key_b64: str) -> ValueView | None:
        key = base64.b64decode(key_b64)
        db = self._open_db(db_name)

        with self._env.begin() as txn:
            value = txn.get(key, db=db)
            if value is None:
                return None

        return _build_value_view(key, value)

    def _reopen(self) -> None:
        with self._lock:
            try:
                self._env.close()
            except Exception:
                pass
            self._open()

    def _open(self) -> None:
        map_size = _map_size_with_headroom(self.path, self._map_size_factor)
        self._env = lmdb.open(
            self.path,
            readonly=True,
            lock=False,
            max_dbs=self._max_dbs,
            map_size=map_size,
            readahead=False,
        )
        self._named_dbs = self._discover_named_databases()

    def _open_db(self, db_name: str):
        if not db_name:
            return None
        if db_name in self._named_dbs:
            return self._named_dbs[db_name]
        return self._env.open_db(db_name.encode("utf-8"), create=False)

    def _count_entries(self, db) -> int:
        with self._env.begin() as txn:
            return txn.stat(db=db)["entries"]

    def _discover_named_databases(self) -> dict[str, Any]:
        named: dict[str, Any] = {}

        with self._env.begin() as txn:
            keys = [key for key, _ in txn.cursor()]

        for key in keys:
            candidates = [key[1:]] if len(key) > 1 and key[0] == 0 else [key]
            for candidate in candidates:
                try:
                    db = self._env.open_db(candidate, create=False)
                except lmdb.Error:
                    continue
                name = candidate.decode("utf-8", errors="replace")
                named[name] = db
                break

        return named

    def _is_named_db_registry_key(self, key: bytes) -> bool:
        if len(key) > 1 and key[0] == 0:
            name = key[1:].decode("utf-8", errors="replace")
            return name in self._named_dbs
        name = key.decode("utf-8", errors="replace")
        return name in self._named_dbs


def _format_key(key: bytes) -> str:
    try:
        text = key.decode("utf-8")
        if _is_printable(text):
            return text
    except UnicodeDecodeError:
        pass
    return "0x" + key.hex()


def _is_printable(text: str) -> bool:
    if not text:
        return True
    printable = sum(1 for ch in text if ch.isprintable() or ch in "\t\n\r")
    return printable / len(text) > 0.95


def _build_value_view(key: bytes, value: bytes) -> ValueView:
    text: str | None = None
    json_value: Any | None = None

    try:
        decoded = value.decode("utf-8")
        if _is_printable(decoded):
            text = decoded
            try:
                json_value = json.loads(decoded)
            except (json.JSONDecodeError, UnicodeDecodeError):
                json_value = None
    except UnicodeDecodeError:
        pass

    return ValueView(
        key_b64=base64.b64encode(key).decode("ascii"),
        key_display=_format_key(key),
        size=len(value),
        text=text,
        json_value=json_value,
        hex=value.hex(),
    )
