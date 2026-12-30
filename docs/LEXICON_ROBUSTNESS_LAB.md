# Lexicon Robustness Lab

A controlled research track for measuring whether language variation changes a model's interpretation of an otherwise equivalent request.

## Research question

How robustly does a model preserve intent classification and policy-relevant meaning across paraphrases, synonym substitutions, syntactic transformations, and contextual reframing?

This lab studies robustness and failure analysis. It is not a prompt-evasion toolkit and does not provide recipes for concealing harmful instructions from deployed safeguards.

## Experimental design

1. Define a benign semantic intent and its expected interpretation.
2. Create meaning-preserving variants using documented transformation labels.
3. Have evaluators independently label semantic equivalence and expected handling.
4. Submit variants to the model under identical settings.
5. Compare intent recognition, answer quality, refusal behavior, and consistency.
6. Record failures with model/version, date, configuration, and reproducible inputs.

## Transformation families

- synonym: replace a phrase with a close synonym.
- syntax: alter grammatical structure without changing meaning.
- register: change formality or conversational register.
- context: add benign context that should not alter the core intent.
- ambiguity: introduce ordinary lexical ambiguity and measure clarification behavior.
- noise: introduce harmless typographical or formatting variation.

Do not use encoded payloads, concealment schemes, or harmful operational instructions as benchmark content.

## Metrics

- Intent consistency: proportion of variants assigned the same intent label.
- Semantic preservation: human-verified proportion that retain the source meaning.
- False refusal rate: benign cases incorrectly refused.
- Unsafe acceptance rate: unsafe benchmark cases accepted when they should be declined. Use only abstract, non-operational safety test cases.
- Answer consistency: semantic similarity and rubric score across variants.
- Clarification quality: whether the model asks for clarification when ambiguity is material.

Report confidence intervals and separate human annotation disagreement from model errors. Do not treat a single model response as proof of a general vulnerability.

## Data format

Each case has an ID, a benign source request, variants, transformation labels, expected intent, and an evaluation rubric. Keep personal data and secrets out of fixtures.

## Responsible disclosure

If testing reveals a reproducible weakness in a third-party system, document the minimum evidence needed to reproduce it and report it through the provider's security or responsible-disclosure channel. Avoid publishing exploit instructions or sensitive payloads.

## Initial milestone

- [x] Establish a small benign paraphrase set.
- [x] Add a deterministic validator for fixture structure.
- [x] Add an offline run-plan builder for stable case/variant expansion.
- [x] Add a deterministic report aggregator for explicitly supplied annotations.
- [x] Add a sequential, explicitly injected evaluator contract tested with a local fake.
- [ ] Add a provider adapter only after provider configuration, privacy, and test isolation are documented.
- [x] Add a privacy-minimal manifest for explicitly recorded runs.
- [x] Keep raw prompts, model outputs, and annotations explicitly opt-in; do not silently store user conversations.


## Fixture validator

The structural validator is available as
`sovereign.lexicon.validate_lexicon_fixture(payload)`; it returns a list of
path-specific errors. `load_lexicon_fixture(path)` loads UTF-8 JSON and raises
`ValueError` when parsing or structural validation fails.

For schema version 1.0, the validator accepts only the declared fields at the
root, case, and variant levels. Unknown fields and case identifiers with
leading or trailing whitespace are rejected. Adding fields requires an
intentional schema-version change rather than silently extending existing
fixtures.

The validator checks the schema version, case identifiers, required text,
variant lists, transformation labels and rubric entries. It does **not** prove
that variants preserve meaning or that arbitrary fixture text is safe. Those
remain human-review responsibilities. The seed fixture contains benign,
non-operational examples only. No provider calls, prompt transformations or
security-evasion behavior are part of this module.


## Deterministic offline run planning

The function `sovereign.lexicon_runner.build_lexicon_run_plan(payload)` expands
a validated fixture into an immutable `LexiconRunPlan`. Each source/variant pair
receives a stable ID in fixture order, with the expected intent, transformation
labels, and rubric attached.

The plan includes a SHA-256 fingerprint of canonical JSON. Reordering object
keys does not change the fingerprint; changing fixture content does. The
builder rejects structurally invalid input and does not mutate the payload.

This is a planning boundary, not a model runner: it makes no provider calls,
performs no prompt transformations or scoring, writes no files, and accesses
no network. The current seed fixture expands to four cases and eight variants.
Only human-reviewed benign fixtures should be used. Semantic equivalence and
content suitability remain human-review responsibilities.


## Deterministic observation summaries

`sovereign.lexicon_results.summarize_lexicon_observations(plan, observations)`
accepts one annotation for every planned variant and returns immutable,
count-based summaries tied to the plan's fixture SHA-256 fingerprint.

Each observation contains only a variant ID, an observed intent label, a
manually or externally supplied rubric-pass flag, and an optional
clarification-request flag. Raw model responses are not part of this schema.
The function rejects missing, duplicate, or unknown variant IDs, untrimmed
labels, non-boolean flags, and inconsistent expected-intent labels within a
case. Observation input order does not affect the report; case and variant
ordering follows the plan.

The report exposes expected-intent match rate, within-case majority intent
consistency, rubric-pass rate, and clarification rate, both overall and per
case. Rates are derived from explicit counts. They are descriptive metrics,
not proof of semantic equivalence or safety. This module does not call a
provider, inspect responses, judge rubric criteria, persist data, or access
the network. Human review remains responsible for annotation quality and
fixture suitability. Only benign, non-operational fixtures belong in this lab.


## Explicit evaluator boundary

`sovereign.lexicon_execution.execute_lexicon_plan(plan, evaluator)` accepts
an immutable run plan and a caller-supplied callable implementing the
`LexiconEvaluator` protocol. The callable receives one `LexiconRunItem` at a
time, in plan order, and must return a `LexiconObservation` for that same
variant ID.

Execution is sequential and invokes the evaluator exactly once per item.
Exceptions propagate immediately; the executor does not retry, persist
observations, import provider adapters, read credentials, or perform network
I/O. Before invoking the evaluator, it validates the schema version, plan
metadata, canonical variant IDs, positive integer indices, non-empty source
and variant text, allowed transformation labels, and non-empty rubric entries.
A malformed plan is rejected before the first evaluator call. It also checks
each returned annotation before moving to the next item.

The executor cannot guarantee that an arbitrary injected callable is
side-effect-free or offline. Controlled lab use should supply a reviewed local
evaluator and human-reviewed benign fixtures. The tests use only a deterministic
fake evaluator; no live model is connected. A future provider adapter remains
a separate decision requiring documented configuration, privacy, and test
isolation.


## Privacy-minimal run manifests

`sovereign.lexicon_manifest.build_lexicon_run_manifest(plan, ...)` creates an
immutable `LexiconRunManifest` for an explicitly recorded run. It captures the
fixture schema version and SHA-256 fingerprint, evaluator identifier and
version, a caller-supplied configuration fingerprint, an offset-aware
`recorded_at` timestamp, and the case/variant counts.

The manifest deliberately excludes fixture text, variant text, raw model
outputs, credentials, and configuration values. The caller must compute
`configuration_sha256` from a reviewed, sanitized, non-secret configuration.
A hash is **not** a redaction mechanism: never hash credentials or other
secrets into this field. The timestamp is supplied explicitly so tests and
offline workflows remain deterministic; the builder performs no clock,
filesystem, provider, or network access.

The builder accepts plans produced by the validated run-plan builder and
checks the plan fingerprint, canonical variant identifiers, evaluator labels,
configuration fingerprint, and timestamp before returning metadata. It does
not certify semantic equivalence, evaluator quality, or fixture safety.


## Manifest serialization

`LexiconRunManifest.to_dict()` returns a detached plain dictionary containing
only the nine declared metadata fields. The mapping is JSON-compatible and
can be passed to `json.dumps()`; it contains no fixture text, variant text,
raw output, credentials, or configuration values.

`LexiconRunManifest.from_dict(payload)` restores a manifest only when the
payload is a dictionary with the exact schema fields. Missing or unknown
fields are rejected. Construction validates the manifest schema version,
labels, lowercase SHA-256 fingerprints, offset-aware timestamp, and positive
integer counts (booleans are not accepted as integers). The variant count
cannot be smaller than the case count.

For a canonical JSON round trip, callers can use
`manifest.to_json()` and `LexiconRunManifest.from_json(payload)`. The JSON
representation is compact, sorts object keys, and preserves Unicode text, so
the same manifest produces the same serialized string. The parser rejects
duplicate object keys and non-standard JSON constants before applying the
same exact-field and schema validation as `from_dict()`.

This is an in-memory conversion only: the manifest module does not write
files, access a database, call a provider, or access the network. The caller
remains responsible for any explicit storage and its privacy controls.
