# L11-C1 — persistent lexical snapshot

Run `python -m unittest -v tests.test_persistent_index` in an isolated copy, synthetic data only. Record tree, exit status, timing and RSS. L11-B is an oracle on new fixtures; no prior suite is rerun. PC qualification requires exact admission and existing guards.

Separate trusted SQLite cache; one serialized index per project, digest and exact source/epoch/time/checkpoint identity. Load without source event decoding; search still uses L11-B proof verification. Atomic replacement and explicit byte/posting limits; no automatic rebuild. Cache is not authenticated against an adversary and is not an incremental disk index. Serialized index is materialized in memory; limits do not guarantee physical CPU/RAM or database file size. Caller serializes operations and manages source epochs. No action authorization or LLM quality claim.
