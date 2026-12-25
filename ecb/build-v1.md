# ANTIGRAVITY EXECUTION PROMPT — M1 — Core Domain, Persistence, Migrations and Contracts

**Project:** ECB — Engineering Context Bridge  
**Milestone:** M1 / V0.1  
**Execution mode:** Inspect → plan → implement → test → report  
**Required output file:** `output-v1.md`

---

## 1. Your role

Act as the lead implementation engineer for ECB. You are modifying the actual repository, not writing a proposal. Make working, testable changes. Do not claim that a feature exists merely because a file or interface was generated.

## 2. Mandatory reading order

Read these files before changing code:

1. `BUILD.md` — complete master specification.
2. `build-v1.md` — this milestone prompt.
3. There are no earlier milestone output reports. Inspect the repository and establish the baseline.
4. Inspect all relevant source files, tests, migrations, configuration and Git history.

If the repository does not contain the required documents, stop and report the missing files instead of inventing prior milestone completion.

## 3. Current milestone objective

Build the foundational domain model and durable local/cloud persistence abstractions. Do not implement the MCP server or synchronization worker yet.

## 4. Required implementation tasks

1. Inspect the repository and preserve useful existing code.
2. Establish Python project configuration, dependency constraints, lint/type/test commands and package layout.
3. Implement domain models and Pydantic boundary schemas for projects, workspaces, specifications, decisions, context records, handoffs, implementation reports, test runs, experiments, sync events and audit events.
4. Implement PostgreSQL and SQLite persistence adapters behind repository interfaces. If both engines cannot be fully supported in this milestone, implement one completely and document the exact remaining adapter work; do not pretend both are complete.
5. Add SQLAlchemy models and Alembic migrations for PostgreSQL. Add SQLite-compatible initialization/migration handling appropriate to the chosen implementation.
6. Implement project-scoped CRUD and revision-aware services for projects, context, specifications and decisions.
7. Implement state-transition validation. Frozen records must not be mutated in place. Supersession must create a new revision and explicit link.
8. Implement append-only audit event recording for all mutations.
9. Add seed/demo fixtures only for tests; do not insert fabricated user projects into production data.
10. Add unit and integration tests, including persistence across restart and project isolation.
11. Add `.env.example`, setup instructions and initial data-model documentation.

## 5. Acceptance criteria

- [ ] Project registration and retrieval work.
- [ ] Project-scoped records cannot be retrieved across unauthorized project boundaries.
- [ ] Context records can be created, read, revised and searched using the initial supported search method.
- [ ] Specification and decision state transitions are validated.
- [ ] Frozen records cannot be silently overwritten.
- [ ] Supersession preserves the prior revision.
- [ ] Every successful mutation creates an audit record.
- [ ] Database schema is reproducible through migrations.
- [ ] Persistence survives process restart.
- [ ] Unit and integration tests pass; exact results are recorded.

Every checkbox must be marked `PASS`, `FAIL` or `NOT RUN` in `output-v1.md`, with evidence. Do not mark a criterion PASS based on code inspection alone when execution is required.

## 6. Engineering constraints

- Preserve all existing working functionality.
- Do not rewrite completed milestones without a demonstrated defect or documented migration need.
- Follow `BUILD.md` frozen architecture decisions.
- Keep domain logic independent from MCP/HTTP transport.
- Use migrations for schema changes.
- Add tests for every new behavior and regression.
- Never commit secrets or real credentials.
- Do not execute destructive operations without explicit user authorization.
- Do not fabricate test results, benchmark numbers, commits, endpoints or deployment status.
- If a dependency/API is uncertain, inspect its installed version and official documentation before coding.
- Keep changes scoped to this milestone.
- If a prerequisite is broken, make the smallest repair, record it, and explain why it was necessary.

## 7. Execution procedure

1. Inspect Git status. Do not discard uncommitted user work.
2. Record starting commit/branch and working-tree state.
3. Build a concise implementation plan based on actual repository state.
4. Implement the milestone in small, reviewable steps.
5. Run formatting, lint, type checking and relevant tests available in the project.
6. Add or update tests for all new functionality.
7. Run migrations against disposable test databases where applicable.
8. Inspect the final diff for accidental changes, secrets, dead code and scope creep.
9. Update documentation affected by the implementation.
10. Complete `output-v1.md` using the report template below.
11. Do not automatically start milestone M2. Stop and report.

## 8. Required output report format

Write `output-v1.md` with these headings:

```markdown
# ECB Milestone M1 Output

## 1. Status
- Status: COMPLETE / PARTIAL / BLOCKED
- Date/time UTC:
- Branch:
- Starting commit:
- Ending commit:
- Working tree status:

## 2. Executive summary

## 3. Repository inspection
- Prior outputs inspected:
- Prior claims verified:
- Existing defects or gaps:

## 4. Deliverables
| File/component | Change | Evidence |

## 5. Implementation details

## 6. Data model / API / protocol changes

## 7. Commands executed
| Command | Exit status | Notes |

## 8. Tests and verification
| Test | Result | Evidence |
Include counts and actual results. Use NOT RUN when not executed.

## 9. Acceptance criteria
Copy every criterion from this prompt and mark PASS / FAIL / NOT RUN with evidence.

## 10. Security and reliability review

## 11. Deviations and rationale

## 12. Known defects and limitations

## 13. Next milestone handoff
- What is ready:
- What is incomplete:
- Exact files the next milestone must inspect:
- Risks:
- Recommended first action:

## 14. Final assessment
COMPLETE / PARTIAL / BLOCKED, with a factual explanation.
```

## 9. Completion rule

A milestone is `COMPLETE` only when all required acceptance criteria pass. If any required criterion fails or is not run, use `PARTIAL` or `BLOCKED`. Be explicit.

**The output report is the handoff contract for the next milestone.** Write it accurately and preserve it in the repository.