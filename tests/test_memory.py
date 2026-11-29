import json

import pytest

from sovereign.memory import MemoryStore


def test_add_get_and_search_memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3")
    created = store.add("SOVEREIGN explores portable memory.", tags=["research"])

    assert store.get(created["id"])["content"] == "SOVEREIGN explores portable memory."
    assert store.search("portable")[0]["id"] == created["id"]
    assert store.search("RESEARCH")[0]["id"] == created["id"]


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
