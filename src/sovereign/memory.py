"""Explicit, local-first memory storage.

Nothing is stored unless a caller explicitly invokes MemoryStore.add().
The module never captures prompts, model outputs, or tool activity on its own.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def _normalize_tags(tags: Iterable[str]) -> list[str]:
    """Normalize tags and reject ambiguous or invalid tag containers."""
    if isinstance(tags, (str, bytes)):
        raise TypeError("tags must be an iterable of strings, not a string")

    try:
        iterator = iter(tags)
    except TypeError as exc:
        raise TypeError("tags must be an iterable of strings") from exc

    normalized: set[str] = set()
    for tag in iterator:
        if not isinstance(tag, str):
            raise TypeError("tags must contain only strings")
        value = tag.strip()
        if value:
            normalized.add(value)
    return sorted(normalized)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_memory_id(memory_id: object) -> str:
    """Require a non-empty, trimmed string before querying SQLite."""
    if not isinstance(memory_id, str):
        raise TypeError("memory_id must be a string")
    if not memory_id or memory_id != memory_id.strip():
        raise ValueError("memory_id must be a non-empty trimmed string")
    return memory_id


class MemoryStore:
    """SQLite-backed memory with explicit CRUD, search, and JSON export."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        self._uri = False
        self._keeper: sqlite3.Connection | None = None
        self._closed = False
        if self.database == ":memory:":
            # Separate sqlite3.connect(":memory:") calls create separate databases.
            # A shared-cache URI plus a keeper connection preserves one in-memory
            # database across the short-lived connections used by this store.
            self.database = (
                "file:sovereign-memory-"
                + uuid.uuid4().hex
                + "?mode=memory&cache=shared"
            )
            self._uri = True
            self._keeper = sqlite3.connect(self.database, uri=True)
        else:
            Path(self.database).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("MemoryStore is closed")
        connection = sqlite3.connect(self.database, uri=self._uri)
        connection.row_factory = sqlite3.Row
        return connection

    def close(self) -> None:
        """Close the store and release its in-memory keeper connection, if any."""
        if self._closed:
            return
        if self._keeper is not None:
            self._keeper.close()
            self._keeper = None
        self._closed = True

    def __enter__(self) -> "MemoryStore":
        if self._closed:
            raise RuntimeError("MemoryStore is closed")
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    source TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at)"
            )

    def add(
        self,
        content: str,
        *,
        tags: Iterable[str] = (),
        source: str | None = None,
    ) -> dict[str, Any]:
        """Store one memory. This explicit call is the only write-on-create path."""
        if not isinstance(content, str) or not content.strip():
            raise ValueError("content must be a non-empty string")
        if source is not None and not isinstance(source, str):
            raise TypeError("source must be a string or None")
        normalized_tags = _normalize_tags(tags)
        memory_id = str(uuid.uuid4())
        timestamp = _now()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO memories (id, content, tags_json, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    content.strip(),
                    json.dumps(normalized_tags, ensure_ascii=False),
                    source,
                    timestamp,
                    timestamp,
                ),
            )
        return self.get(memory_id)  # type: ignore[return-value]

    def get(self, memory_id: str) -> dict[str, Any] | None:
        memory_id = _validate_memory_id(memory_id)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
        return self._to_dict(row) if row else None

    def search(self, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Search content and tags using Unicode-aware case-insensitive matching."""
        if not isinstance(query, str):
            raise TypeError("query must be a string")
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError("limit must be an integer")
        if limit < 1:
            raise ValueError("limit must be at least 1")
        term = query.strip()
        if not term:
            return []

        # SQLite's built-in lower() is ASCII-only unless built with ICU. Apply
        # Python casefold() instead so Polish and other Unicode text match too.
        folded_term = term.casefold()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM memories ORDER BY updated_at DESC"
            ).fetchall()

        matches = []
        for row in rows:
            record = self._to_dict(row)
            content_match = folded_term in record["content"].casefold()
            tags_match = any(
                folded_term in tag.casefold() for tag in record["tags"]
            )
            if content_match or tags_match:
                matches.append(record)
                if len(matches) == limit:
                    break
        return matches

    def update(
        self,
        memory_id: str,
        *,
        content: str | None = None,
        tags: Iterable[str] | None = None,
        source: str | None = None,
    ) -> dict[str, Any] | None:
        """Update supplied fields; passing source=None leaves source unchanged."""
        memory_id = _validate_memory_id(memory_id)
        current = self.get(memory_id)
        if current is None:
            return None
        if content is None:
            new_content = current["content"]
        else:
            if not isinstance(content, str) or not content.strip():
                raise ValueError("content must be a non-empty string")
            new_content = content.strip()
        new_tags = current["tags"] if tags is None else _normalize_tags(tags)
        if source is not None and not isinstance(source, str):
            raise TypeError("source must be a string or None")
        new_source = current["source"] if source is None else source
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE memories
                SET content = ?, tags_json = ?, source = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_content,
                    json.dumps(new_tags, ensure_ascii=False),
                    new_source,
                    _now(),
                    memory_id,
                ),
            )
        return self.get(memory_id)

    def delete(self, memory_id: str) -> bool:
        """Permanently delete one memory; returns whether a row was removed."""
        memory_id = _validate_memory_id(memory_id)
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE id = ?", (memory_id,)
            )
        return cursor.rowcount > 0

    def export_json(self) -> str:
        """Export all records as portable UTF-8-compatible JSON text."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM memories ORDER BY created_at ASC"
            ).fetchall()
        return json.dumps(
            [self._to_dict(row) for row in rows],
            ensure_ascii=False,
            indent=2,
        )

    def import_json(self, payload: str) -> int:
        """Restore an export into an empty store after validating every record."""
        if not isinstance(payload, str):
            raise TypeError("payload must be JSON text")
        try:
            records = json.loads(payload)
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must be valid JSON text") from exc
        if not isinstance(records, list):
            raise ValueError("memory export must be a list")

        expected_fields = {
            "id", "content", "tags", "source", "created_at", "updated_at"
        }
        prepared = []
        seen_ids: set[str] = set()

        for index, record in enumerate(records):
            prefix = "records[{}]".format(index)
            if not isinstance(record, dict) or set(record) != expected_fields:
                raise ValueError(
                    "{} must contain exactly {}".format(
                        prefix, ", ".join(sorted(expected_fields))
                    )
                )

            memory_id = record["id"]
            if (not isinstance(memory_id, str) or not memory_id.strip()
                    or memory_id != memory_id.strip()):
                raise ValueError("{}.id must be a non-empty trimmed string".format(prefix))
            if memory_id in seen_ids:
                raise ValueError("{}.id is duplicated".format(prefix))
            seen_ids.add(memory_id)

            content = record["content"]
            if (not isinstance(content, str) or not content.strip()
                    or content != content.strip()):
                raise ValueError(
                    "{}.content must be a non-empty trimmed string".format(prefix)
                )

            tags = record["tags"]
            if not isinstance(tags, list):
                raise ValueError("{}.tags must be a list of strings".format(prefix))
            try:
                normalized_tags = _normalize_tags(tags)
            except TypeError as exc:
                raise ValueError("{}.tags must contain only strings".format(prefix)) from exc
            if normalized_tags != tags:
                raise ValueError(
                    "{}.tags must already be normalized".format(prefix)
                )

            source = record["source"]
            if source is not None and not isinstance(source, str):
                raise ValueError("{}.source must be text or null".format(prefix))

            parsed_times = []
            for field in ("created_at", "updated_at"):
                value = record[field]
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("{}.{} must be a timestamp string".format(prefix, field))
                try:
                    parsed = datetime.fromisoformat(value)
                except ValueError as exc:
                    raise ValueError(
                        "{}.{} must be a valid ISO-8601 timestamp".format(prefix, field)
                    ) from exc
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    raise ValueError(
                        "{}.{} must include a timezone".format(prefix, field)
                    )
                parsed_times.append(parsed)

            if parsed_times[1] < parsed_times[0]:
                raise ValueError(
                    "{}.updated_at must not precede created_at".format(prefix)
                )

            prepared.append(
                (
                    memory_id,
                    content,
                    json.dumps(normalized_tags, ensure_ascii=False),
                    source,
                    record["created_at"],
                    record["updated_at"],
                )
            )

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT COUNT(*) FROM memories"
            ).fetchone()[0]
            if existing:
                raise ValueError("import requires an empty MemoryStore")
            connection.executemany(
                """
                INSERT INTO memories
                    (id, content, tags_json, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                prepared,
            )
        return len(prepared)

    @staticmethod
    def _to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "content": row["content"],
            "tags": json.loads(row["tags_json"]),
            "source": row["source"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
