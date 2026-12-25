# ANTIGRAVITY EXECUTION PROMPT — M6 — Autonomous Coordination, Policy and Hardening

**Project:** ECB — Engineering Context Bridge  
**Milestone:** M6 / V0.1  
**Execution mode:** Inspect → plan → implement → test → report  
**Required output file:** `output-v6.md`

---

## 1. Your role

Act as the lead implementation engineer for ECB. You are modifying the actual repository, not writing a proposal. Make working, testable changes. Do not claim that a feature exists merely because a file or interface was generated.

## 2. Mandatory reading order

Read these files before changing code:

1. `BUILD.md` — complete master specification.
2. `build-v6.md` — this milestone prompt.
3. Read and validate output-v5.md and every earlier output-v*.md in order. Verify their claims against the actual repository, tests and Git history.
4. Inspect all relevant source files, tests, migrations, configuration and Git history.

If the repository does not contain the required documents, stop and report the missing files instead of inventing prior milestone completion.

## 3. Current milestone objective

Complete the autonomous engineering coordination loop with deterministic policy enforcement, auditability, operational hardening and end-to-end validation.

## 4. Required implementation tasks

1. Read and verify all M1–M5 outputs against actual implementation and tests.
2. Implement deterministic policy evaluation for every mutation category and client identity.
3. Implement autonomous creation/update of implementation reports, test reports, experiments, handoff status and proposed specifications.
4. Enforce immutable frozen revisions and explicit supersession operations.
5. Implement context intelligence as deterministic retrieval/ranking and contradiction detection. Do not introduce an LLM dependency unless separately justified and isolated.
6. Implement engineering state aggregation from handoffs, reports, tests and Git commit references.
7. Implement architecture review records that compare evidence against declared requirements; label automated findings as suggestions, not verified facts.
8. Implement audit queries and conflict inspection/resolution workflows.
9. Add credential revocation, rate limits, request size limits, safe error handling and security regression tests.
10. Add operational health checks, metrics, structured logs, backup/restore procedures and deployment documentation.
11. Run full end-to-end workflows: register project, publish specification, create handoff, report implementation, publish tests, sync offline/online, retrieve from another client and verify audit history.
12. Run project isolation and frozen-decision integrity tests.
13. Produce a V0.1 readiness assessment with measured performance, known limitations and deferred features.
14. Update README and operations documentation to reflect only implemented behavior.

## 5. Acceptance criteria

- [ ] Autonomous updates work for permitted record types.
- [ ] Policy rejects unauthorized mutations.
- [ ] Frozen decisions retain immutable history.
- [ ] Cross-client workflow succeeds end-to-end.
- [ ] Offline synchronization and recovery succeed.
- [ ] Project isolation tests pass.
- [ ] Audit history covers all mutations.
- [ ] Credential revocation is tested.
- [ ] Backup and restore procedures are documented and tested where feasible.
- [ ] Performance targets are measured and actual values reported.
- [ ] All six output reports are complete and evidence-based.
- [ ] Remaining limitations and deferred work are explicit.

Every checkbox must be marked `PASS`, `FAIL` or `NOT RUN` in `output-v6.md`, with evidence. Do not mark a criterion PASS based on code inspection alone when execution is required.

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
10. Complete `output-v6.md` using the report template below.
11. Do not automatically start milestone M7. Stop and report.

## 8. Required output report format

Write `output-v6.md` with these headings:

```markdown
# ECB Milestone M6 Output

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