import json
import sqlite3

import pytest

from sovereign.memory import MemoryStore


def test_add_get_and_search_memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("SOVEREIGN explores portable memory.", tags=["research"])

    assert store.get(created["id"])["content"] == "SOVEREIGN explores portable memory."
    assert store.search("portable")[0]["id"] == created["id"]
    assert store.search("RESEARCH")[0]["id"] == created["id"]


def test_search_matches_polish_unicode_case(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add(
        "Pamięć lokalna pozostaje pod kontrolą użytkownika.",
        tags=["Żółty-notatnik"],
    )

    assert store.search("PAMIĘĆ")[0]["id"] == created["id"]
    assert store.search("żółty")[0]["id"] == created["id"]


def test_search_uses_full_unicode_casefold(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Die Straße bleibt offen.")

    assert store.search("STRASSE")[0]["id"] == created["id"]


def test_update_and_delete_memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    item = store.add("Initial note")
    updated = store.update(item["id"], content="Revised note", tags=["updated"])

    assert updated["content"] == "Revised note"
    assert updated["tags"] == ["updated"]
    assert store.delete(item["id"]) is True
    assert store.get(item["id"]) is None
    assert store.delete(item["id"]) is False


def test_export_is_valid_json(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.add("Pamięć ma być przenośna.", tags=["polski"])
    exported = json.loads(store.export_json())

    assert exported[0]["content"] == "Pamięć ma być przenośna."


def test_reject_empty_content(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    with pytest.raises(ValueError):
        store.add("   ")


def test_in_memory_store_persists_across_operations():
    store = MemoryStore(":memory:")
    created = store.add("Ephemeral memory remains available to this instance.")

    assert store.get(created["id"])["content"] == (
        "Ephemeral memory remains available to this instance."
    )
    assert store.search("ephemeral")[0]["id"] == created["id"]

    store.close()


def test_context_manager_closes_store_and_close_is_idempotent():
    with MemoryStore(":memory:") as store:
        created = store.add("Context-managed memory is released on exit.")
        assert store.get(created["id"]) is not None

    store.close()
    with pytest.raises(RuntimeError, match="MemoryStore is closed"):
        store.get(created["id"])


def test_tags_are_normalized_and_reject_invalid_inputs(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Tagged note", tags=[" research ", "", "research", "lab"])

    assert created["tags"] == ["lab", "research"]
    with pytest.raises(TypeError, match="not a string"):
        store.add("Bad tags", tags="research")
    with pytest.raises(TypeError, match="only strings"):
        store.add("Bad tags", tags=["research", 3])


def test_update_rejects_string_tags_without_changing_record(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Original note", tags=["original"])

    with pytest.raises(TypeError, match="not a string"):
        store.update(created["id"], tags="changed")

    assert store.get(created["id"])["tags"] == ["original"]


def test_import_json_round_trips_into_an_empty_store(tmp_path):
    source = MemoryStore(tmp_path / "source.sqlite3")
    original = source.add(
        "Portable memory snapshot.",
        tags=["research", "portable"],
        source="approved-test-note",
    )
    snapshot = source.export_json()

    restored = MemoryStore(tmp_path / "restored.sqlite3")
    assert restored.import_json(snapshot) == 1
    assert restored.get(original["id"]) == original
    assert restored.export_json() == snapshot


def test_import_json_requires_an_empty_store(tmp_path):
    source = MemoryStore(tmp_path / "source.sqlite3")
    source.add("Snapshot record")
    snapshot = source.export_json()

    target = MemoryStore(tmp_path / "target.sqlite3")
    existing = target.add("Keep this existing record")
    with pytest.raises(ValueError, match="empty MemoryStore"):
        target.import_json(snapshot)

    assert target.get(existing["id"])["content"] == "Keep this existing record"
    assert len(json.loads(target.export_json())) == 1


def test_import_json_validates_all_records_before_writing(tmp_path):
    source = MemoryStore(tmp_path / "source.sqlite3")
    source.add("Valid first record")
    records = json.loads(source.export_json())
    invalid = dict(records[0])
    invalid["id"] = "invalid-record"
    invalid["tags"] = "not-a-list"
    payload = json.dumps(records + [invalid])

    target = MemoryStore(tmp_path / "target.sqlite3")
    with pytest.raises(ValueError, match="tags must be a list"):
        target.import_json(payload)

    assert target.export_json() == "[]"


def test_import_json_rejects_duplicate_ids_and_timezone_free_dates(tmp_path):
    source = MemoryStore(tmp_path / "source.sqlite3")
    source.add("A record")
    records = json.loads(source.export_json())
    duplicate = dict(records[0])

    target = MemoryStore(tmp_path / "target.sqlite3")
    with pytest.raises(ValueError, match="duplicated"):
        target.import_json(json.dumps(records + [duplicate]))

    records[0]["created_at"] = "2026-12-01T12:00:00"
    with pytest.raises(ValueError, match="include a timezone"):
        target.import_json(json.dumps(records))
    assert target.export_json() == "[]"


@pytest.mark.parametrize("invalid_content", [42, b"not text", "   "])
def test_update_rejects_invalid_content_without_changing_record(
    tmp_path, invalid_content
):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Original note", tags=["original"])
    before = store.get(created["id"])

    with pytest.raises(ValueError, match="content must be a non-empty string"):
        store.update(created["id"], content=invalid_content)

    assert store.get(created["id"]) == before


@pytest.mark.parametrize("invalid_query", [None, 42, b"portable"])
def test_search_rejects_non_string_query(tmp_path, invalid_query):
    store = MemoryStore(tmp_path / "memory.sqlite3")

    with pytest.raises(TypeError, match="query must be a string"):
        store.search(invalid_query)


@pytest.mark.parametrize("invalid_limit", [None, "2", 1.5, True])
def test_search_rejects_non_integer_limit(tmp_path, invalid_limit):
    store = MemoryStore(tmp_path / "memory.sqlite3")

    with pytest.raises(TypeError, match="limit must be an integer"):
        store.search("memory", limit=invalid_limit)


@pytest.mark.parametrize("invalid_limit", [0, -1])
def test_search_rejects_non_positive_limit(tmp_path, invalid_limit):
    store = MemoryStore(tmp_path / "memory.sqlite3")

    with pytest.raises(ValueError, match="limit must be at least 1"):
        store.search("memory", limit=invalid_limit)


@pytest.mark.parametrize("invalid_source", [42, True, b"not text"])
def test_add_rejects_non_string_source(tmp_path, invalid_source):
    store = MemoryStore(tmp_path / "memory.sqlite3")

    with pytest.raises(TypeError, match="source must be a string or None"):
        store.add("A note", source=invalid_source)

    assert store.export_json() == "[]"


@pytest.mark.parametrize("invalid_source", [42, True, b"not text"])
def test_update_rejects_non_string_source_without_changing_record(
    tmp_path, invalid_source
):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Original note", source="approved-test-note")
    before = store.get(created["id"])

    with pytest.raises(TypeError, match="source must be a string or None"):
        store.update(created["id"], source=invalid_source)

    assert store.get(created["id"]) == before


@pytest.mark.parametrize("operation", ["get", "update", "delete"])
@pytest.mark.parametrize("invalid_id", [None, 42, b"not-text"])
def test_crud_methods_reject_non_string_memory_ids_without_changes(
    tmp_path, operation, invalid_id
):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Preserve this record")

    if operation == "get":
        action = lambda: store.get(invalid_id)
    elif operation == "update":
        action = lambda: store.update(invalid_id, content="Must not be written")
    else:
        action = lambda: store.delete(invalid_id)

    with pytest.raises(TypeError, match="memory_id must be a string"):
        action()

    assert store.get(created["id"]) == created


@pytest.mark.parametrize("operation", ["get", "update", "delete"])
@pytest.mark.parametrize("invalid_id", ["", " ", " padded "])
def test_crud_methods_reject_empty_or_untrimmed_memory_ids_without_changes(
    tmp_path, operation, invalid_id
):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("Preserve this record")

    if operation == "get":
        action = lambda: store.get(invalid_id)
    elif operation == "update":
        action = lambda: store.update(invalid_id, content="Must not be written")
    else:
        action = lambda: store.delete(invalid_id)

    with pytest.raises(
        ValueError, match="memory_id must be a non-empty trimmed string"
    ):
        action()

    assert store.get(created["id"]) == created


def test_import_json_rolls_back_all_rows_when_insert_fails_mid_transaction(tmp_path):
    source = MemoryStore(tmp_path / "source.sqlite3")
    source.add("First fixture record")
    source.add("Second fixture record")
    snapshot = source.export_json()

    target = MemoryStore(tmp_path / "target.sqlite3")
    connection = sqlite3.connect(target.database)
    try:
        connection.execute(
            """
            CREATE TRIGGER reject_after_first_insert
            BEFORE INSERT ON memories
            WHEN (SELECT COUNT(*) FROM memories) >= 1
            BEGIN
                SELECT RAISE(ABORT, 'simulated fixture constraint failure');
            END;
            """
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(
        sqlite3.IntegrityError, match="simulated fixture constraint failure"
    ):
        target.import_json(snapshot)

    assert target.export_json() == "[]"
