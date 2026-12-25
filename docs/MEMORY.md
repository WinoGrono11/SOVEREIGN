# Memory subsystem: first implementation

## Scope

The first memory backend is local SQLite. It is intentionally simple and does not require embeddings, a hosted service, or provider-specific features.

## Privacy and control

- No memory is created automatically.
- The application must call `MemoryStore.add()` explicitly.
- Records can be inspected with `get()` and `search()`.
- Records can be edited with `update()` or permanently removed with `delete()`.
- The full store can be exported with `export_json()`.
- Prompts, completions, credentials and tool traces are not captured by this module.

## Example

```python
from sovereign.memory import MemoryStore

memory = MemoryStore("./data/sovereign-memory.sqlite3")
record = memory.add(
    "The user prefers concise technical explanations.",
    tags=["preference", "communication"],
    source="explicit-user-approved-note",
)

matches = memory.search("technical")
print(matches)

snapshot = memory.export_json()
restored = MemoryStore("./data/sovereign-memory-restored.sqlite3")
restored.import_json(snapshot)
```

## Current limitations

Search uses Unicode-aware, case-insensitive substring matching via Python casefold(), including in content and individual tags. It scans records in updated-time order and applies the result limit after matching; it is not semantic retrieval. `import_json()` restores an `export_json()` snapshot only into an empty store; it validates the complete record set before writing and inserts it in one SQLite transaction. There is no encryption, multi-user access control, retention scheduler, or automatic relevance ranking yet. The database file should be protected using normal operating-system permissions, and secrets should not be stored in it.

## Design decision

Memory is an explicit subsystem outside the model provider. Replacing the model does not require replacing the memory store. Conversely, this store does not recreate a model's weights, hidden state, or personal identity.


## In-memory mode

`MemoryStore(":memory:")` uses a shared in-process SQLite database so separate
store operations see the same records for the lifetime of the instance. Call
`close()` when the store is no longer needed, or use it as a context manager so
it closes automatically on exit. Closing is idempotent; later operations on a
closed store raise `RuntimeError`. This mode is ephemeral and is not a substitute
for a persistent database file or an export.

## Search input validation

`MemoryStore.search()` requires a string query and a positive integer limit.
Boolean values are rejected as limits even though Python treats `bool` as a
subclass of `int`. A whitespace-only string query returns an empty result list.
Invalid argument types raise `TypeError`; a zero or negative integer limit
raises `ValueError`.

## Tag validation

Tags must be supplied as an iterable of strings. A single string or bytes
object is rejected instead of being split into individual characters; non-string
items are rejected. Blank tags are ignored, whitespace is trimmed, and
duplicates are removed and sorted for stable storage.


## Source validation

The optional `source` field must be either a string or `None` when adding
a record. During update, `None` means that the existing source is retained;
a supplied value must be a string. Invalid values raise `TypeError` before
a write occurs, so an existing record remains unchanged.
