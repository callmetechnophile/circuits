# Antigravity Execution Prompt — ECB Rust V0.1

Build the Rust implementation of Engineering Context Bridge in this repository on branch `feature/ecb-rust-v0.1`.

## Mandatory reading

1. Read `ecb-rust/BUILD.md` completely.
2. Read the Python functional baseline in `ecb/BUILD.md` and `ecb/build-v1.md` through `ecb/build-v6.md`.
3. Read the Rust milestone prompt for the current milestone and all earlier `ecb-rust/output/output-v*.md` reports.
4. Inspect the actual repository, Git status, current branch, commits, code, migrations and tests. Do not discard uncommitted work.

## Implementation requirements

- Implement an independent, idiomatic Rust version under `ecb-rust/`; do not modify the Python implementation or existing CIRCUITS functionality.
- Preserve ECB's domain entities, state transitions, logical API/MCP contracts, project isolation, audit/provenance, hybrid topology, synchronization semantics and security boundaries.
- Use the frozen Rust stack in `ecb-rust/BUILD.md`: Axum, Tokio, Serde and SQLx, with SQLite locally and PostgreSQL in the cloud.
- Verify the Rust MCP SDK's current protocol, tool, stdio and Streamable HTTP support before selecting it. Do not fake unsupported capabilities.
- Implement the six milestones sequentially. Complete and verify each milestone before starting the next.
- Add shared contract fixtures so Rust and Python payloads remain interoperable.
- Use migrations, transactional entity/audit/outbox writes, idempotency constraints, optimistic revision checks and explicit conflict preservation.
- Never overwrite frozen decisions in place. Never add arbitrary shell execution. Never commit credentials.
- Add meaningful unit, integration, synchronization, contract and security tests.
- Run `cargo fmt --check`, `cargo clippy --all-targets --all-features -- -D warnings`, `cargo test`, and relevant database/protocol integration tests. Record commands and actual exit statuses.
- Update the matching `ecb-rust/output/output-vN.md` with actual deliverables, evidence, defects, deviations and handoff. Use NOT RUN where a check was not executed. Never invent test results, benchmarks, commits or integrations.

## Execution mode

Work autonomously through all six milestones without routine approval requests. Stop only for an essential unresolved design decision, unavailable credentials, destructive action requiring authorization, or external dependency that blocks progress. Do not silently skip a milestone or mark incomplete work COMPLETE.

## Final deliverable

A tested Rust ECB V0.1 implementation in `ecb-rust/`, with setup/configuration, migrations, API and MCP integration, Antigravity instructions, offline synchronization, GitHub context exchange, deterministic policy, security hardening, six evidence-based milestone reports and a final engineering readiness report.

Keep all work on `feature/ecb-rust-v0.1`. Do not merge into `main`. Open a draft PR targeting `main` only after the implementation is reviewed and tested.
