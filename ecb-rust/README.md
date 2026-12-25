# ECB Rust — V0.1

Independent Rust implementation of Engineering Context Bridge (ECB), maintained on `feature/ecb-rust-v0.1`.

## Relationship to the Python baseline

The canonical functional requirements remain in `../ecb/BUILD.md` and `../ecb/build-v1.md` through `build-v6.md`. This branch implements the same product contract independently in Rust. The Python baseline on `main` is not modified.

## Stack

- Rust stable, edition 2024
- Axum + Tokio: HTTP API and async runtime
- Serde: serialization and boundary data structures
- SQLx: compile-time checked SQL and SQLite/PostgreSQL adapters
- SQLite: local persistence; PostgreSQL: cloud persistence
- MCP: select a Rust SDK only after a protocol/transport compatibility spike; do not ship a fake or incomplete MCP server.

## Start

```bash
cd ecb-rust
cargo run
```

The initial scaffold binds to `127.0.0.1:8080` by default. Configure with `ECB_BIND_ADDR`. Health endpoint: `GET /health`.

This is a bootstrap API only. Persistence, authentication, MCP, sync and the six product milestones are not yet implemented.

## Milestones

See `build-v1.md` through `build-v6.md`. Execute sequentially and record evidence in `output/output-vN.md`. The original Python output files remain separate and must not be edited by the Rust implementation.

## Engineering invariants

- Project-scoped authorization on every access.
- Frozen records are immutable in place; supersession creates a new revision.
- Mutations and audit/outbox records commit atomically.
- Offline writes remain durable and retryable.
- Sync delivery is idempotent; conflicts are preserved, never silently overwritten.
- No arbitrary shell execution through ECB.
- Never claim unimplemented MCP capabilities or unverified ChatGPT connectivity.
